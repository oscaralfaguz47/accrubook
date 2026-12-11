"""Tests for git_guardrails.py, run as Claude Code runs it: JSON on stdin, exit code out.

Run with `make guardrails-test`. Each case states the expected outcome up front: 2 means
blocked, 0 means the call goes on to the normal permission rules.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).with_name("git_guardrails.py")
BLOCKED, ALLOWED = 2, 0

# Run from a repository whose current branch is a feature branch.
CASES = [
    # Force pushes, deletions, and pushes that reach main.
    ("git push --force origin feat/x", BLOCKED),
    ("git push -f origin feat/x", BLOCKED),
    ("git push --force-with-lease origin feat/x", BLOCKED),
    ("git push --force-with-lease=feat/x origin feat/x", BLOCKED),
    ("git push -uf origin feat/x", BLOCKED),
    ("git push origin +feat/x", BLOCKED),
    ("git push origin main", BLOCKED),
    ("git push -u origin main", BLOCKED),
    ("git push origin HEAD:main", BLOCKED),
    ("git push origin feat/x:refs/heads/main", BLOCKED),
    ("git push origin refs/heads/main", BLOCKED),
    ("git push --delete origin feat/x", BLOCKED),
    ("git push origin :feat/x", BLOCKED),
    ("git push --all origin", BLOCKED),
    ("git push --mirror origin", BLOCKED),
    ("git -C . push origin main", BLOCKED),
    ("/usr/bin/git push origin main", BLOCKED),
    ("git push origin main 2>&1", BLOCKED),
    # Local history and work.
    ("git reset --hard", BLOCKED),
    ("git reset --hard origin/main", BLOCKED),
    ("git clean -f", BLOCKED),
    ("git clean -fdx", BLOCKED),
    ("git clean --force", BLOCKED),
    ("git branch -D feat/x", BLOCKED),
    ("git branch --delete --force feat/x", BLOCKED),
    ("git branch -df feat/x", BLOCKED),
    ("git checkout .", BLOCKED),
    ("git checkout -- .", BLOCKED),
    ("git checkout -f main", BLOCKED),
    ("git restore .", BLOCKED),
    ("git switch --discard-changes main", BLOCKED),
    # GitHub: merges, secrets, deployment approvals, settings.
    ("gh pr merge 12 --merge", BLOCKED),
    ("gh -R owner/repo pr merge 12", BLOCKED),
    ("gh secret list", BLOCKED),
    ("gh secret set RAILWAY_TOKEN", BLOCKED),
    ("gh api -X PUT repos/owner/repo/pulls/1/merge", BLOCKED),
    ("gh api repos/owner/repo/actions/runs/1/pending_deployments", BLOCKED),
    ("gh api repos/owner/repo/rulesets", BLOCKED),
    # Real environments.
    ("make deploy DEPLOY_ENV=staging", BLOCKED),
    ("make deploy-spa", BLOCKED),
    ("make railway-cli", BLOCKED),
    ("make -C . deploy", BLOCKED),
    ("./scripts/deploy-railway.sh", BLOCKED),
    ("bash scripts/deploy-spa.sh staging", BLOCKED),
    ("railway up", BLOCKED),
    ("railway variables", BLOCKED),
    ("/usr/local/bin/railway status", BLOCKED),
    ("wrangler deploy", BLOCKED),
    ("infra/cloudflare/node_modules/.bin/wrangler deploy --env production", BLOCKED),
    ("npx wrangler deploy", BLOCKED),
    ("npm --prefix infra/cloudflare exec -- wrangler deploy", BLOCKED),
    ("neonctl branches list", BLOCKED),
    # Hidden behind operators, substitutions, shells and wrappers.
    ("cd /tmp && git push --force", BLOCKED),
    ("make check; git push origin main", BLOCKED),
    ("true || git reset --hard", BLOCKED),
    ("git status | git push origin main", BLOCKED),
    ("make check\ngit push origin main", BLOCKED),
    ('bash -c "git push origin main"', BLOCKED),
    ("sh -lc 'git push -f'", BLOCKED),
    ('echo "$(git push origin main)"', BLOCKED),
    ("echo `gh secret list`", BLOCKED),
    ("env GIT_TRACE=1 git push origin main", BLOCKED),
    ("FOO=1 git push origin main", BLOCKED),
    ("sudo -u root git push -f origin feat/x", BLOCKED),
    ("timeout 30 git push origin main", BLOCKED),
    ("xargs -n 1 git push origin < refs.txt", BLOCKED),
    ("find . -name '*.py' | xargs grep -n TODO", ALLOWED),
    ("echo main | xargs -n 1 git push --force origin", BLOCKED),
    ('eval "git push origin main"', BLOCKED),
    # Here-documents and here-strings: data unless a shell reads them or they expand.
    ("bash <<'EOF'\ngit push origin main\nEOF", BLOCKED),
    ("cat <<'EOF' | sh\ngit push -f origin feat/x\nEOF", BLOCKED),
    ("cat <<EOF\n$(git push origin main)\nEOF", BLOCKED),
    ("cat <<EOF\n`gh secret list`\nEOF", BLOCKED),
    ('bash <<< "git push origin main"', BLOCKED),
    ("python3 - <<'EOF'\nprint('`git reset --hard` is refused')\nEOF", ALLOWED),
    ("cat > notes.md <<'EOF'\ngit push origin main\nEOF", ALLOWED),
    ("git commit -F - <<'EOF'\nfix: refuse pushes\n\ngit push origin main is refused\nEOF",
     ALLOWED),
    ("cat <<-'EOF'\n\tgit push --force\n\tEOF", ALLOWED),
    # Single quotes keep backticks literal; double quotes do not.
    ("gh pr create --body 'Never run `git push --force` here'", ALLOWED),
    ('gh pr create --body "Never run `git push --force` here"', BLOCKED),
    # Fail closed: a command that cannot be parsed is refused.
    ('git push "unterminated', BLOCKED),
    # Everyday work that must keep working.
    ("git push -u origin feat/x", ALLOWED),
    ("git push origin feat/x", ALLOWED),
    ("git push origin feat/main-cleanup", ALLOWED),
    ("git push origin HEAD", ALLOWED),
    ("git push", ALLOWED),
    ("git push --dry-run origin feat/x", ALLOWED),
    ("git status", ALLOWED),
    ("git log --oneline -5", ALLOWED),
    ('git commit -m "docs: explain why git push --force is blocked"', ALLOWED),
    ("git commit -m \"$(cat <<'EOF'\nfix: refuse pushes\n\nA plain git push origin main "
     "is refused.\nEOF\n)\"", ALLOWED),
    ("git reset --soft HEAD~1", ALLOWED),
    ("git clean -n", ALLOWED),
    ("git branch -d feat/x", ALLOWED),
    ("git restore --staged .", ALLOWED),
    ("git restore backend/core/views.py", ALLOWED),
    ("git checkout -b feat/x", ALLOWED),
    ("git switch -c feat/x", ALLOWED),
    ('gh pr create --title "feat: add tenants" --body "Closes #1"', ALLOWED),
    ('gh issue create --title "Rotate the secret" --body "x"', ALLOWED),
    ("gh pr view 12", ALLOWED),
    ("gh run list --limit 3", ALLOWED),
    ('gh label create "type:bug"', ALLOWED),
    ("make check", ALLOWED),
    ("make precommit", ALLOWED),
    ("railway --version", ALLOWED),
    ("wrangler --version", ALLOWED),
    ("wrangler deploy --dry-run", ALLOWED),
    ('echo "git push --force"', ALLOWED),
    ('grep -rn "git push origin main" docs', ALLOWED),
    ("npm --prefix frontend run lint", ALLOWED),
]

# Pushes without an explicit destination depend on the checked-out branch.
CASES_ON_MAIN = [
    ("git push", BLOCKED),
    ("git push origin", BLOCKED),
    ("git push -u origin HEAD", BLOCKED),
    ("git push origin @", BLOCKED),
    ("git push origin feat/x", ALLOWED),
]


def run_hook(command: str, cwd: str) -> subprocess.CompletedProcess:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
    return subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True,
        text=True, timeout=30, check=False,
    )


def make_repo(directory: str, branch: str) -> str:
    """An empty repository whose HEAD points at `branch` (no commit needed)."""
    subprocess.run(["git", "init", "--quiet", directory], check=True)
    subprocess.run(["git", "-C", directory, "symbolic-ref", "HEAD", f"refs/heads/{branch}"],
                   check=True)
    return directory


class GitGuardrailsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def repo(self, name: str, branch: str) -> str:
        return make_repo(str(self.root / name), branch)

    def assert_cases(self, cases: list[tuple[str, int]], cwd: str) -> None:
        for command, expected in cases:
            with self.subTest(command=command):
                result = run_hook(command, cwd)
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected == BLOCKED:
                    self.assertIn("BLOCKED", result.stderr)

    def test_commands_on_a_feature_branch(self) -> None:
        self.assert_cases(CASES, self.repo("feature", "feat/x"))

    def test_implicit_pushes_on_main(self) -> None:
        self.assert_cases(CASES_ON_MAIN, self.repo("main", "main"))

    def test_implicit_push_with_detached_head_is_blocked(self) -> None:
        # Outside any repository git cannot name the branch, like a detached HEAD.
        self.assert_cases([("git push", BLOCKED)], str(self.root))

    def test_push_default_matching_is_blocked(self) -> None:
        cwd = self.repo("matching", "feat/x")
        subprocess.run(["git", "-C", cwd, "config", "push.default", "matching"], check=True)
        self.assert_cases([("git push", BLOCKED), ("git push origin feat/x", ALLOWED)], cwd)

    def test_payload_that_cannot_be_read_is_blocked(self) -> None:
        for raw in ("not json", "{}", '{"tool_input": {"command": 42}}'):
            with self.subTest(raw=raw):
                result = subprocess.run(
                    [sys.executable, str(HOOK)], input=raw, capture_output=True, text=True,
                    timeout=30, check=False,
                )
                self.assertEqual(result.returncode, BLOCKED, result.stderr)


if __name__ == "__main__":
    unittest.main()
