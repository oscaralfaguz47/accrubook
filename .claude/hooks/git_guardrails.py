#!/usr/bin/env python3
"""Claude Code PreToolUse hook: refuses the Bash commands reserved for the maintainer.

Claude Code sends each Bash call as JSON on stdin. Exit code 2 blocks the call and returns
stderr to the agent as the reason; exit 0 leaves the decision to the permission rules. Any
other exit code lets the call run, so every unexpected error exits 2: the hook fails closed.

Refused: rewriting or deleting remote history, pushing to main, discarding local work,
merging pull requests, secrets, deployment approvals, and anything that reaches a real
Railway, Cloudflare or Neon environment. Pushing a feature branch is allowed.

The command is split into simple commands the way a shell would (operators, command
substitution, `bash -c`, wrappers such as `env` and `sudo`), so a commit message that
mentions `git push` is not mistaken for a push. This guards against mistakes; it is not a
sandbox. Permission deny rules stay in place as a second layer.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

PROTECTED_BRANCH = "main"
MAX_DEPTH = 5

SHELLS = {"bash", "sh", "zsh", "dash"}
WRAPPERS = {"sudo", "command", "builtin", "nohup", "exec", "time", "nice", "env", "xargs",
            "timeout", "stdbuf"}
PACKAGE_RUNNERS = {"npx", "pnpx", "bunx"}
PACKAGE_MANAGERS = {"npm", "pnpm", "yarn"}

DEPLOY_TARGETS = {"deploy", "deploy-spa", "railway-cli"}
DEPLOY_SCRIPTS = {"deploy-railway.sh", "deploy-spa.sh", "install-railway-cli.sh"}
ENVIRONMENT_CLIS = {"railway", "wrangler", "neon", "neonctl"}
# Arguments with which those CLIs only print local information.
LOCAL_ONLY_CLI_ARGS = {"--version", "-v", "-V", "version", "--help", "-h", "help"}

GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                          "--config-env"}
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
# Each of these overwrites, deletes, or pushes every branch (main included).
UNSAFE_PUSH_OPTIONS = {"--force", "--force-with-lease", "--force-if-includes", "--mirror",
                       "--delete", "--prune", "--all", "--branches"}
GH_OPTIONS_WITH_VALUE = {"-R", "--repo", "--hostname"}
# GitHub REST paths that merge, approve deployments, or touch secrets and repo settings.
GH_API_RESERVED_PATH = re.compile(
    r"/pulls/\d+/merge|/pending_deployments|/secrets|/rulesets|/environments|/protection"
)
MAKE_OPTIONS_WITH_VALUE = {"-C", "--directory", "-f", "--file", "--makefile", "-I",
                           "--include-dir", "-o", "-W"}

SEPARATOR_CHARS = frozenset(";&|()")
REDIRECT_CHARS = frozenset("<>")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
# `<<EOF`, `<<-EOF`, `<<'EOF'`, `<<"EOF"` or `<<\EOF`, but not the here-string `<<<`.
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(?:'(\w+)'|\"(\w+)\"|\\(\w+)|(\w+))")
HERE_STRING = "<<<"


class Blocked(Exception):
    """A command the agent must leave to the maintainer; the message is the reason."""


def check(command: str, cwd: str, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise Blocked("the command nests shells too deeply to check")
    command = check_heredocs(command, cwd, depth)
    # Substitutions inside double quotes stay one word for shlex, so check them on their own.
    for match in SUBSTITUTION.finditer(blank_single_quoted(command)):
        check(match.group(1) or match.group(2) or "", cwd, depth + 1)
    for words in split_commands(command):
        check_simple(words, cwd, depth)


def check_heredocs(command: str, cwd: str, depth: int) -> str:
    """Check here-document bodies for what they really are and remove them from the command.

    A body is data for the command that reads it. It runs only when a shell reads it, and
    expands command substitutions only when its delimiter is unquoted.
    """
    lines = command.split("\n")
    kept: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        for match in HEREDOC.finditer(line):
            strip_tabs, delimiter = match.group(1) == "-", next(filter(None, match.groups()[1:]))
            quoted = match.group(5) is None
            body: list[str] = []
            while index < len(lines):
                candidate = lines[index].lstrip("\t") if strip_tabs else lines[index]
                index += 1
                if candidate == delimiter:
                    break
                body.append(lines[index - 1])
            text = "\n".join(body)
            if any(os.path.basename(word.strip("'\"$()`;|&")) in SHELLS
                   for word in line.split()):
                check(text, cwd, depth + 1)
            elif not quoted:
                for found in SUBSTITUTION.finditer(text):
                    check(found.group(1) or found.group(2) or "", cwd, depth + 1)
    return "\n".join(kept)


def blank_single_quoted(text: str) -> str:
    """Replace the inside of single-quoted strings with spaces: the shell expands nothing there."""
    result: list[str] = []
    in_single = in_double = escaped = False
    for char in text:
        if in_single:
            if char == "'":
                in_single = False
                result.append(char)
            else:
                result.append(" ")
            continue
        result.append(char)
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            in_double = not in_double
        elif char == "'" and not in_double:
            in_single = True
    return "".join(result)


def split_commands(command: str) -> list[list[str]]:
    """Split a command line into simple commands, dropping redirections."""
    text = command.replace("\\\n", " ").replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    commands: list[list[str]] = []
    current: list[str] = []
    skip_target = False
    for token in lexer:
        if skip_target:
            skip_target = False
            continue
        chars = set(token)
        if chars <= SEPARATOR_CHARS:
            if current:
                commands.append(current)
            current = []
        elif token == HERE_STRING:
            # Keep it with its word: a shell reading a here-string runs it (check_simple).
            current.append(token)
        elif chars <= SEPARATOR_CHARS | REDIRECT_CHARS:
            # A redirection such as `2>&1`: its descriptor and target are not arguments.
            if current and current[-1].isdigit():
                current.pop()
            skip_target = True
        else:
            current.append(token)
    if current:
        commands.append(current)
    return commands


def check_simple(words: list[str], cwd: str, depth: int) -> None:
    here_strings: list[str] = []
    while HERE_STRING in words:
        index = words.index(HERE_STRING)
        here_strings.extend(words[index + 1:index + 2])
        words = words[:index] + words[index + 2:]
    words = strip_wrappers(words)
    if not words:
        return
    program, args = os.path.basename(words[0]), words[1:]
    if program in SHELLS or program == "eval":
        for text in here_strings:
            check(text, cwd, depth + 1)
    if program in SHELLS:
        check_shell(args, cwd, depth)
    elif program == "eval":
        check(" ".join(args), cwd, depth + 1)
    elif program == "git":
        check_git(args, cwd)
    elif program == "gh":
        check_gh(args)
    elif program == "make":
        check_make(args)
    elif program in DEPLOY_SCRIPTS:
        raise Blocked(f"{program} deploys to or installs tooling for a real environment")
    elif program in ENVIRONMENT_CLIS:
        check_environment_cli(program, args)
    elif program in PACKAGE_RUNNERS:
        check_simple(drop_leading_flags(args), cwd, depth + 1)
    elif program in PACKAGE_MANAGERS:
        for keyword in ("exec", "x", "dlx"):
            if keyword in args:
                rest = args[args.index(keyword) + 1:]
                check_simple(drop_leading_flags(rest), cwd, depth + 1)
                break


def strip_wrappers(words: list[str]) -> list[str]:
    """Remove leading variable assignments and wrappers such as `env`, `sudo` or `xargs`."""
    while words and ASSIGNMENT.match(words[0]):
        words = words[1:]
    if not words or os.path.basename(words[0]) not in WRAPPERS:
        return words
    # Wrapper options may take values (`sudo -u root`), so resume at the first word that
    # names a program this hook knows; anything else cannot be one of the refused commands.
    known = SHELLS | WRAPPERS | PACKAGE_RUNNERS | PACKAGE_MANAGERS | ENVIRONMENT_CLIS | {
        "eval", "git", "gh", "make"} | DEPLOY_SCRIPTS
    for index, word in enumerate(words[1:], start=1):
        if os.path.basename(word) in known:
            if os.path.basename(words[0]) == "xargs":
                raise Blocked(f"xargs would add arguments to {word} that cannot be checked")
            return strip_wrappers(words[index:])
    return []


def drop_leading_flags(args: list[str]) -> list[str]:
    index = 0
    while index < len(args) and args[index].startswith("-"):
        index += 1
    return args[index:]


def has_short_flag(args: list[str], letter: str) -> bool:
    """True when a short option cluster such as `-fd` contains the letter."""
    return any(arg.startswith("-") and not arg.startswith("--") and letter in arg[1:]
               for arg in args)


def positional(args: list[str], options_with_value: set[str]) -> list[str]:
    words: list[str] = []
    skip_value = False
    for arg in args:
        if skip_value:
            skip_value = False
        elif arg in options_with_value:
            skip_value = True
        elif not arg.startswith("-"):
            words.append(arg)
    return words


def check_shell(args: list[str], cwd: str, depth: int) -> None:
    for index, arg in enumerate(args):
        if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
            if index + 1 < len(args):
                check(args[index + 1], cwd, depth + 1)
            return
    for arg in args:
        if os.path.basename(arg) in DEPLOY_SCRIPTS:
            raise Blocked(f"{os.path.basename(arg)} deploys to or installs tooling for a "
                          "real environment")


def check_git(args: list[str], cwd: str) -> None:
    args = list(args)
    while args and args[0].startswith("-"):
        option = args.pop(0)
        if option in GIT_OPTIONS_WITH_VALUE and args:
            value = args.pop(0)
            if option == "-C":
                cwd = os.path.join(cwd, value)
    if not args:
        return
    subcommand, rest = args[0], args[1:]
    if subcommand == "push":
        check_push(rest, cwd)
    elif subcommand == "reset" and "--hard" in rest:
        raise Blocked("git reset --hard discards local work")
    elif subcommand == "clean" and ("--force" in rest or has_short_flag(rest, "f")):
        raise Blocked("git clean -f deletes untracked files")
    elif subcommand == "branch" and deletes_unmerged_branch(rest):
        raise Blocked("git branch -D deletes a branch even when it is not merged")
    elif subcommand in ("checkout", "restore", "switch") and discards_changes(subcommand, rest):
        raise Blocked(f"git {subcommand} would discard uncommitted changes")


def deletes_unmerged_branch(args: list[str]) -> bool:
    if has_short_flag(args, "D"):
        return True
    deletes = "--delete" in args or has_short_flag(args, "d")
    forces = "--force" in args or has_short_flag(args, "f")
    return deletes and forces


def discards_changes(subcommand: str, args: list[str]) -> bool:
    whole_tree = "." in args or ":/" in args
    if subcommand == "restore":
        staged_only = ("--staged" in args or has_short_flag(args, "S")) and not (
            "--worktree" in args or has_short_flag(args, "W"))
        return whole_tree and not staged_only
    forced = "--force" in args or has_short_flag(args, "f")
    if subcommand == "switch":
        return forced or "--discard-changes" in args
    return forced or whole_tree


def check_push(args: list[str], cwd: str) -> None:
    words: list[str] = []
    skip_value = False
    for arg in args:
        if skip_value:
            skip_value = False
        elif arg in PUSH_OPTIONS_WITH_VALUE:
            skip_value = True
        elif arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name in UNSAFE_PUSH_OPTIONS:
                raise Blocked(f"git push {name} can overwrite, delete or push main")
        elif arg.startswith("-") and arg != "-":
            if "f" in arg[1:] or "d" in arg[1:]:
                raise Blocked(f"git push {arg} force-pushes or deletes a remote branch")
        else:
            words.append(arg)

    refspecs = words[1:]
    if not refspecs:
        check_implicit_push(cwd)
        return
    for refspec in refspecs:
        if refspec.startswith("+"):
            raise Blocked(f"the refspec {refspec} force-pushes")
        source, colon, destination = refspec.partition(":")
        if colon and not source:
            raise Blocked(f"the refspec {refspec} deletes a remote branch")
        target = (destination if colon else source).removeprefix("refs/heads/")
        if target in ("HEAD", "@"):
            target = current_branch(cwd) or ""
            if not target:
                raise Blocked("cannot tell which branch HEAD is; push a named branch")
        if target == PROTECTED_BRANCH:
            raise Blocked(f"pushing to {PROTECTED_BRANCH} is reserved for the maintainer; "
                          "open a pull request instead")


def check_implicit_push(cwd: str) -> None:
    """`git push` with no refspec: work out where git would push."""
    if git_output(cwd, "config", "--get", "push.default") == "matching":
        raise Blocked("push.default=matching pushes every matching branch, main included")
    branch = current_branch(cwd)
    if branch is None:
        raise Blocked("cannot tell which branch git push would push; name it explicitly")
    if branch == PROTECTED_BRANCH:
        raise Blocked(f"git push from {PROTECTED_BRANCH} would push {PROTECTED_BRANCH}")
    # @{push} is the remote ref git would update; it differs from the branch name when the
    # push.default mode pushes to the upstream (for example a branch tracking origin/main).
    push_ref = git_output(cwd, "rev-parse", "--symbolic-full-name", "@{push}")
    if push_ref and push_ref.rsplit("/", 1)[-1] == PROTECTED_BRANCH:
        raise Blocked(f"this branch pushes to {push_ref}")


def current_branch(cwd: str) -> str | None:
    """The checked-out branch, or None when HEAD is detached or git fails."""
    return git_output(cwd, "symbolic-ref", "--quiet", "--short", "HEAD") or None


def git_output(cwd: str, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def check_gh(args: list[str]) -> None:
    words = positional(args, GH_OPTIONS_WITH_VALUE)
    if words[:1] == ["secret"]:
        raise Blocked("gh secret handles secrets")
    if words[:2] == ["pr", "merge"]:
        raise Blocked("merging a pull request is reserved for the maintainer")
    if words[:1] == ["api"] and any(GH_API_RESERVED_PATH.search(word) for word in words[1:]):
        raise Blocked("this GitHub API path merges, approves deployments or changes secrets "
                      "or repository settings")


def check_make(args: list[str]) -> None:
    targets = [word for word in positional(args, MAKE_OPTIONS_WITH_VALUE) if "=" not in word]
    refused = sorted(DEPLOY_TARGETS.intersection(targets))
    if refused:
        raise Blocked(f"make {' '.join(refused)} acts on a real environment")


def check_environment_cli(program: str, args: list[str]) -> None:
    if all(arg in LOCAL_ONLY_CLI_ARGS for arg in args):
        return
    if program == "wrangler" and "--dry-run" in args:
        return
    raise Blocked(f"{program} talks to a real environment")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        command = payload["tool_input"]["command"]
        if not isinstance(command, str):
            raise TypeError("tool_input.command is not a string")
        check(command, payload.get("cwd") or os.getcwd())
    except Blocked as reason:
        print(f"BLOCKED by .claude/hooks/git_guardrails.py: {reason}. This action is reserved "
              "for the maintainer: stop and ask them to run it.", file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - any failure must block, not allow
        print(f"BLOCKED by .claude/hooks/git_guardrails.py: the command could not be checked "
              f"({type(error).__name__}: {error}).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
