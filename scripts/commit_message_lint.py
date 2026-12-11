#!/usr/bin/env python3
"""Lint commit messages and pull request text: Conventional Commits, no AI attribution, no emojis.

One set of rules for every place a message can come from:

    commit_message_lint.py message-file PATH   the commit-msg hook (pre-commit passes PATH)
    commit_message_lint.py commits BASE HEAD   CI: every commit in BASE..HEAD
    commit_message_lint.py pull-request        CI: PR_TITLE, PR_BODY and PR_AUTHOR from the env

The pull request text arrives in environment variables and never in a command line, so a
title such as `"; rm -rf ~ #` is only data. Exit code 1 means at least one problem, each
printed on its own line.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

TYPES = ("build", "chore", "ci", "docs", "feat", "fix", "perf", "refactor", "revert", "style",
         "test")
CONVENTIONAL_HEADER = re.compile(
    rf"^(?:{'|'.join(TYPES)})(?:\([a-z0-9][a-z0-9./_-]*\))?!?: \S"
)
# Headers that GitHub and git write themselves on merges and reverts.
GENERATED_HEADER = re.compile(
    r"^(?:Merge pull request #\d+ from \S+"
    r"|Merge (?:remote-tracking )?branch '[^']+'(?: of \S+)?(?: into \S+)?"
    r"|Revert \".+\")$"
)
HEADER_HELP = (f"use Conventional Commits, type(scope): description, with a type among "
               f"{', '.join(TYPES)}")

AI_TOOLS = (r"claude|anthropic|openai|chatgpt|gpt-?\d|copilot|gemini|codex|cursor|devin|aider"
            r"|codeium|windsurf|tabnine|codewhisperer")
AI_ATTRIBUTION = (
    (re.compile(rf"^\s*co-authored-by:.*(?:{AI_TOOLS})", re.IGNORECASE),
     "co-author trailer for an AI tool"),
    # The tool must follow the verb within four words ("Written with the help of an AI"), so
    # a sentence that only describes this rule, with the tool further away, is not flagged.
    (re.compile(rf"\b(?:generated|created|written|authored|assisted|co-written)\s+(?:with|by|"
                rf"using)\b(?:[^\w\n]+[\w-]+){{0,4}}?[^\w\n]+(?:{AI_TOOLS}|ai|llm)\b",
                re.IGNORECASE),
     "AI attribution line"),
    (re.compile(r"https?://(?:[a-z0-9-]+\.)*(?:claude\.ai|claude\.com|chatgpt\.com|openai\.com"
                r"|copilot\.microsoft\.com|cursor\.(?:com|sh)|gemini\.google\.com)",
                re.IGNORECASE),
     "link to an AI tool"),
)

# Pictographic blocks, dingbats, flags, plus the variation selector and joiner that build emoji
# sequences. Letters, accents and arrows such as U+2192 stay allowed.
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⬀-⯿⌚⌛⏩-⏺"
    "️‍〰〽㊗㊙\U000E0020-\U000E007F]"
)
# GitHub renders :name: as an emoji. Requiring a non-word character (or nothing) on both sides
# keeps text such as key:value:pairs or 10:30:00 out.
EMOJI_SHORTCODE = re.compile(r"(?<![\w:]):[a-z0-9_+-]+:(?![\w:])")

SCISSORS = "# ------------------------ >8 ------------------------"
BOT_AUTHORS_WITH_QUOTED_BODIES = {"dependabot[bot]"}


def header_problems(header: str) -> list[str]:
    if header.startswith(("fixup! ", "squash! ", "amend! ")):
        return ["fixup and squash commits must be squashed before they are pushed"]
    if CONVENTIONAL_HEADER.match(header) or GENERATED_HEADER.match(header):
        return []
    return [f"header {header!r} is not a Conventional Commit: {HEADER_HELP}"]


def text_problems(text: str) -> list[str]:
    """Attribution and emoji problems, with the line number where each one is."""
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for pattern, label in AI_ATTRIBUTION:
            if pattern.search(line):
                problems.append(f"line {number}: {label}: {line.strip()!r}")
        if EMOJI.search(line) or EMOJI_SHORTCODE.search(line):
            problems.append(f"line {number}: emoji: {line.strip()!r}")
    return problems


def message_problems(message: str) -> list[str]:
    lines = message.strip("\n").splitlines()
    if not lines or not lines[0].strip():
        return ["the message is empty"]
    problems = header_problems(lines[0])
    if len(lines) > 1 and lines[1].strip():
        problems.append("line 2 must be blank: it separates the header from the body")
    return problems + text_problems(message)


def strip_git_comments(text: str) -> str:
    """What git keeps from the message file with the default cleanup mode."""
    kept: list[str] = []
    for line in text.splitlines():
        if line == SCISSORS:
            break
        if not line.startswith("#"):
            kept.append(line)
    return "\n".join(kept)


def lint_message_file(path: str) -> list[str]:
    with open(path, encoding="utf-8") as file:
        return message_problems(strip_git_comments(file.read()))


def lint_commits(base: str, head: str) -> list[str]:
    hashes = git("rev-list", "--reverse", f"{base}..{head}").split()
    problems: list[str] = []
    for commit in hashes:
        message = git("log", "-1", "--format=%B", commit)
        problems += [f"commit {commit[:12]}: {problem}" for problem in message_problems(message)]
    return problems


def lint_pull_request() -> list[str]:
    title = os.environ["PR_TITLE"]
    body = os.environ.get("PR_BODY", "")
    author = os.environ.get("PR_AUTHOR", "")
    problems = [f"title: {problem}" for problem in header_problems(title) + text_problems(title)]
    # Dependabot quotes the release notes of other projects; that text is not ours to lint.
    if author not in BOT_AUTHORS_WITH_QUOTED_BODIES:
        problems += [f"body {problem}" for problem in text_problems(body)]
    return problems


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return result.stdout


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["message-file", path]:
                problems = lint_message_file(path)
            case ["commits", base, head]:
                problems = lint_commits(base, head)
            case ["pull-request"]:
                problems = lint_pull_request()
            case _:
                print(__doc__.strip(), file=sys.stderr)
                return 1
    except (OSError, KeyError, UnicodeDecodeError, subprocess.CalledProcessError) as error:
        print(f"commit message lint: cannot read the input: {type(error).__name__}: {error}")
        return 1
    for problem in problems:
        print(f"commit message lint: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
