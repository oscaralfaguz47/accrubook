# ADR 0006: CI and quality gates

- **Status:** Accepted
- **Date:** 2026-11-25
- **Amended:** 2026-11-25 (uv version policy, noreply commit email), 2026-12-02 (uv floor follows
  Dependabot), 2026-12-03 (infra/railway), 2026-12-10 (deploy staging, deploy production; then
  the Deploy workflow; then the SPA build); see "Amendments"
- **Related:** ADR 0005 (frontend stack, TypeScript 5 in the isolated tool)

## Context

Every change to `main` must be linted, formatted and tested, and the result must not depend on
what is installed on one developer's machine. Four facts shaped the decisions below:

1. **Local checks can be skipped.** Git hooks only run if they are installed, and anyone can
   bypass them with `git commit --no-verify`. Bots such as Dependabot never run them.
2. **CI runs as a different user.** On GitHub-hosted runners the checked-out code belongs to
   uid 1001, while the backend container runs as uid 1000, so tools cannot write caches inside the
   bind-mounted `backend/`.
3. **CI dependencies are a supply-chain risk.** A tag such as `v7` can be moved to point at
   different code; a commit SHA cannot.
4. **A green check is only advice** unless the repository blocks merging when it is red.

## Decision

### CI runs the Makefile, nothing else

GitHub Actions (`.github/workflows/ci.yml`) runs on every pull request and on pushes to `main`.
The workflow only prepares a clean machine and calls `make`, so CI and local development run the
same commands. There are two jobs, which run in parallel and report separately:

| Job (check name) | Runs              | Environment                                                  |
| ---------------- | ----------------- | ------------------------------------------------------------ |
| `make check`     | `make check`      | The same Docker Compose stack used locally                   |
| `pre-commit`     | `make precommit`  | uv from `required-version` in `backend/pyproject.toml`, Node from `.nvmrc` |

Tool caches (Ruff, pytest) are written to `/tmp` inside the container, never to `backend/`.

### pre-commit for fast local feedback

`.pre-commit-config.yaml` runs hygiene hooks (whitespace, end of file, line endings, YAML/TOML
syntax, merge conflicts, large files, private keys) plus Ruff, Prettier and oxlint on staged
files. Ruff, Prettier and oxlint are **local hooks** that run the versions locked in `uv.lock`
and `package-lock.json`, so each tool has one version to maintain. Type checks and tests stay in
CI because they are too slow for every commit. The `pre-commit` CI job runs every hook on all
files, which closes the `--no-verify` gap.

### Everything pinned, updated by Dependabot

GitHub Actions and pre-commit hook repositories are pinned to full commit SHAs with a
`# vX.Y.Z` comment. Dependabot proposes updates weekly for every dependency manifest (Actions,
uv, four npm projects, Dockerfile, Docker Compose, pre-commit) with a 7-day cooldown, so a
compromised release has time to be detected before it reaches us. Deliberate upgrades are
excluded: Python minor and major, PostgreSQL major, `@types/node` major (in `frontend/` and
`infra/railway/`) and TypeScript major in the isolated tool.

### `main` is protected by a ruleset

A repository ruleset on the default branch requires a pull request, requires the `make check` and
`pre-commit` checks to pass on a branch that is up to date with `main`, and blocks force pushes and
deletion. Required approvals are 0 because GitHub does not let authors approve their own pull
requests, and the project has one maintainer. The bypass list is empty, so admins follow the same
rule.

Rulesets are not available for private repositories on the free plan, so the repository is
public. Before that change, the full git history was checked for committed secrets.

## Consequences

**Positive**

- A change reaches `main` only through a pull request with both checks green.
- CI failures are reproducible locally with the same `make` target.
- Moved tags and freshly published malicious releases do not reach CI immediately.
- A formatting failure and a test failure show up as different checks.

**Negative / trade-offs**

- Required checks match job names: renaming a job in `ci.yml` blocks every pull request until
  the ruleset is updated.
- SHAs are harder to read than tags; the version comment must be kept in sync (Dependabot does it).
- The `pre-commit` job duplicates part of `make check` (Ruff, Prettier, oxlint) in exchange for a
  clearer failure and coverage of the hygiene hooks.
- The repository is public: the history, including author emails, is visible to anyone. New
  commits use the GitHub noreply address; older commits keep the original email, because
  rewriting a protected `main` would cost more than it protects.

## Alternatives considered

- **pre-commit.ci**: rejected; it runs hooks in its own environment with separately pinned tool
  versions, while we want the versions from our lockfiles and no extra external service.
- **Hooks only in `make check`**: rejected; one job would mix formatting and test failures.
- **Actions pinned to tags**: rejected; tags are mutable.
- **Classic branch protection**: rejected in favour of rulesets, which GitHub recommends for new
  setups and which can be read through the API.
- **GitHub Pro to keep the repository private**: rejected; a public repository is free and the
  project is meant to be shown.
- **Required approvals set to 1**: rejected; a single maintainer could never merge.

## Amendments

- **2026-11-25, uv version policy.** uv ran with a different version on each machine (0.11 in
  Docker and CI, 0.12 on the host), and nothing updated the pins, because Dependabot does not
  read `COPY --from=` or action inputs. Now `required-version` in `backend/pyproject.toml`
  declares the allowed range (0.13.x), and every uv refuses to run outside it. The Dockerfile
  pins the exact version on a `FROM` line that Dependabot updates. CI reads the range through
  `setup-uv`'s `version-file`. The image build runs `uv sync --locked`, so a stale `uv.lock`
  fails the build.
- **2026-11-25, commit email.** New commits use the GitHub noreply address, and GitHub blocks
  pushes that would expose the personal email. Older commits are unchanged (see Consequences).
- **2026-12-02, uv floor follows Dependabot.** Dependabot runs its own bundled uv, not ours, and
  uv refuses to run outside `required-version`. Dependabot bundled 0.13.7 while the floor was
  0.13.10, so every backend update job failed with `tool_version_not_supported` and the backend got
  no dependency or security pull requests. The floor is now the uv that Dependabot bundles
  (`uv/helpers/requirements.txt` in `dependabot/dependabot-core`), never higher. The Dockerfile
  still pins the exact version and CI installs the highest version in the range, so the image and
  CI are unchanged. Before the change, 0.13.7 was shown to write the same lockfile format (version
  1, revision 5) as 0.13.10, and a lockfile it upgraded passed `uv lock --locked` with 0.13.10.
  Consequence: moving to uv 0.14 waits until Dependabot ships 0.14.
- **2026-12-03, infra/railway.** A third isolated npm project, `infra/railway/` (ADR 0007), has its
  own Dependabot entry. `make setup` installs it with `npm ci`, and `make check` type-checks
  `railway.ts`. CI therefore fails when its lockfile is out of sync with `package.json` or the file
  has a type error, before any plan or deploy reads it. The first commit of that folder had a
  mismatched lockfile, and CI did not notice because nothing installed it.
- **2026-12-10, deploy staging.** A fourth job, `deploy staging`, runs after `publish image` on
  pushes to `main` only and deploys the digest that job pushed with `make deploy` (ADR 0007,
  "Deploy script"). It is the only job in the GitHub environment `staging`, whose branch policy
  allows `main` only and which holds the Railway project token as its only secret. A throwaway pull
  request that ran the job was refused before any step ran (ADR 0007, fact 42). The job's
  permissions are `contents: read` and `attestations: read`, nothing else. Deploys share the
  concurrency group `deploy-staging` with `cancel-in-progress: false`: a running deploy is never
  cancelled halfway, and a waiting one is replaced by a newer one. It is not a required check,
  because it runs only after the merge; a red `deploy staging` on `main` means staging still runs
  the previous image.
- **2026-12-10, deploy production.** A fifth job, `deploy production`, runs after `deploy staging`
  succeeds, on pushes to `main` only, and deploys the same digest with `make deploy` (ADR 0007).
  It is the only job in the GitHub environment `production`, which allows `main` only, waits for
  a required reviewer and has no admin bypass (ADR 0007, fact 45). Permissions and concurrency
  follow `deploy staging`, with its own group `deploy-production`. A pull request never reaches
  it: the job is skipped there, and a throwaway pull request that used the environment directly
  was refused with zero steps. It is not a required check either: a rejected or failed
  `deploy production` leaves production on the previous image.
- **2026-12-10, Deploy workflow.** Both deploy jobs moved out of CI into their own workflow,
  Deploy (`.github/workflows/deploy.yml`), started by `workflow_run` when CI completes. Two
  problems made the move necessary. First, a status badge reports a whole workflow, so rejecting
  the first `deploy production` turned the README's CI badge red although every quality job had
  passed (ADR 0007, fact 49). Second, CI's concurrency group for `main` keeps one run in progress
  and one pending: an approval left waiting would have held the next merges' CI runs, and their
  staging deploys, until someone decided. Now CI ends with `publish image`, which uploads the
  attested digest as an artifact, and the badge reports code quality only. In Deploy, a first
  job, `resolve image`, runs only when the CI run succeeded for a push to `main` of this
  repository: `workflow_run` also fires after pull request runs, including runs from forks, and
  its jobs can get secrets. It is the only job with `actions: read` (to download the artifact),
  has no environment and no secret, checks the digest and the commit SHA against strict patterns,
  and passes them on as job outputs, so a production approval that waits for days does not
  depend on the artifact still existing. The deploy jobs keep their environments, permissions and
  concurrency groups, and check out the commit CI tested, not the newest `main`. The attestation
  gate in the deploy script did not change: it still requires `ci.yml` as the signer workflow.
  Rejected alternatives: leaving production pending inside CI (it blocks CI), and filtering the
  badge (no badge filter excludes one job).
- **2026-12-10, SPA build.** A job `SPA build` runs `make frontend-build` on every pull request
  and push to `main`, because `make check` type-checks the frontend but never runs `vite build`.
  It uploads the build as one archive, the same for every environment (ADR 0007, "SPA"). On
  `main`, `attest SPA` signs that archive's provenance. It is a separate job, with `id-token:
  write` and `attestations: write`, that downloads the archive and runs nothing else: `npm ci`
  runs the install scripts of the frontend's dependencies, and none of them should run where a
  token can sign as this workflow. `resolve image` in Deploy now also downloads the archive and
  uploads it again to the Deploy run, and the deploy jobs deploy it to Cloudflare after the API.
  `SPA build` is a required check in the ruleset, so a build that breaks cannot merge.
  Wrangler lives in a fourth isolated npm project, `infra/cloudflare/`, with its own Dependabot
  entry; it is installed only in the deploy jobs, with `--ignore-scripts`.
- **2026-12-11, required checks.** The ruleset section above names two required checks; the
  ruleset on `main` requires five, all from GitHub Actions: `make check`, `pre-commit`,
  `production image`, `SPA build` and `commit messages`. The branch must be up to date with
  `main` before merging, merge commits are the only merge method, and force pushes and deletion
  stay blocked with an empty bypass list. Read back with `gh ruleset view` on 2026-12-11.
