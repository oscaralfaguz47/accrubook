# Issue tracker: GitHub

Issues and PRDs for this repository live as GitHub issues. Use the `gh` CLI for all operations;
it infers the repository from `git remote -v` when run inside a clone.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body-file -` with a heredoc for the body.
  Titles follow the Conventional Commits header rule where they describe a change
  (`feat(tenants): ...`); a PRD is titled `PRD: <feature>`.
- **Read an issue**: `gh issue view <number> --comments`.
- **List issues**: `gh issue list --state open --json number,title,body,labels,milestone,comments`
  with `--label`, `--milestone` and `--state` filters as needed.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: a merged pull request closes its issue through `Closes #<number>` in its body.
  Close by hand only to refuse or deduplicate: `gh issue close <number> --comment "..."`.

## Labels

Every issue gets one `type:` label, one or more `area:` labels and, once triaged, one
`priority:` label. Triage state uses the labels in `docs/agents/triage-labels.md`.

- `type:feature`, `type:bug`, `type:chore`, `type:docs`
- `area:backend`, `area:frontend`, `area:infra`, `area:ci`
- `priority:p1` (blocks the current slice), `priority:p2` (this slice), `priority:p3` (later)

Dependabot's labels (`dependencies`, `github_actions`, `python:uv`, `javascript`, `docker`) are
referenced by `.github/dependabot.yml` and stay as they are.

## Milestones and blocking

- Each slice has one milestone (for example `Slice 1 - Tenants and auth`). Its PRD and every
  ticket split from it belong to that milestone: `gh issue create --milestone "<title>"`.
- Blocking edges are written in the ticket body, in a `## Blocked by` section listing `#<number>`
  of each blocking issue, or "None - can start immediately". Tickets are published blockers
  first, so the numbers exist. Native issue dependencies and sub-issues are not used: they need
  write calls to the REST API, which stay with the maintainer.
- A ticket is unblocked when every issue in its `## Blocked by` section is closed.

## Pull requests

One branch and one pull request per ticket, with `Closes #<number>` in the body.

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature
requests; `/triage` reads this flag.)_

When set to `yes`, PRs run through the same labels and states as issues, using the `gh pr`
equivalents: `gh pr view <number> --comments`, `gh pr diff <number>`, `gh pr comment`,
`gh pr edit --add-label`/`--remove-label`, `gh pr close`. List external PRs with
`gh pr list --state open --json number,title,body,labels,author,authorAssociation,comments` and
keep only `authorAssociation` of `CONTRIBUTOR`, `FIRST_TIME_CONTRIBUTOR` or `NONE`.

GitHub shares one number space across issues and PRs, so a bare `#42` may be either: resolve
with `gh pr view 42` and fall back to `gh issue view 42`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue with its labels and milestone.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <number> --comments`.
