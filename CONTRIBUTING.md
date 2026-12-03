# Contributing

## Workflow

1. Once per clone, install the git hook: `make hooks` (needs
   [uv](https://docs.astral.sh/uv/getting-started/installation/) on your machine, in the range
   set by `required-version` in `backend/pyproject.toml`).
2. Create a branch from `main`: `feat/<short-description>`, `fix/...`, `chore/...`, `docs/...`,
   `test/...`.
3. Make small, focused commits. The hook checks the staged files on every commit. If a hook fixes
   a file, the commit stops: review the change, `git add` the file and commit again.
4. Run `make check` before pushing.
5. Open a pull request into `main`. It can only be merged when CI passes (see below).

## Tools on your machine

- Docker with Compose, Node 26 (`frontend/.nvmrc`) and uv in the `required-version` range.
- Railway CLI **5.75.0**, the version pinned for CI (ADR 0007). Install the standalone binary from
  its [GitHub release](https://github.com/railwayapp/cli/releases/tag/v5.75.0) and compare the
  archive's SHA-256 with the digest GitHub lists for it:
  `gh release view v5.75.0 -R railwayapp/cli --json assets`. Don't use the npm package
  `@railway/cli`: its install script downloads the binary without checking it. Then run
  `railway autoupdate disable`: otherwise the CLI replaces itself with the latest release, also
  without checking it. CI needs no setting, because the CLI never updates itself there.
- GitHub CLI (`gh`) 2.105.0 or later, for pull requests and `gh attestation verify`.

## Quality gates

| Where                | What runs                                                | When                     |
| -------------------- | -------------------------------------------------------- | ------------------------ |
| Your machine         | pre-commit hooks on staged files (hygiene, Ruff, Prettier, oxlint) | `git commit`   |
| CI, `make check` job | Backend lint + tests, frontend check + tests, infra type check | Every pull request and push to `main` |
| CI, `pre-commit` job | Every hook on all files (`make precommit`)               | Every pull request and push to `main` |
| CI, `production image` job | Build the production image and smoke-test it (`make image`, `make smoke-image`) | Every pull request |
| CI, `publish image` job | The same build and smoke test, then push to GHCR, record the digest and attest provenance | Every push to `main` |

Don't use `git commit --no-verify` to get past a failing hook. CI runs the same hooks, and the
pull request can't be merged until they pass. To run every hook on all files locally:
`make precommit`.

### Branch protection on `main`

A repository ruleset protects `main` (Settings → Rules → Rulesets → `main`):

- Changes arrive only through pull requests. Required approvals are 0 because the project has one
  maintainer, and GitHub doesn't let authors approve their own pull requests.
- The `make check`, `pre-commit` and `production image` checks must pass on a branch that is up to
  date with `main`.
- Force pushes and deleting the branch are blocked. Nobody can bypass the rule, admins included.

**Renaming a CI job:** the ruleset waits for a check with the job's exact `name:` in
`.github/workflows/ci.yml`. A pull request that renames a job stays blocked until the required
check in the ruleset is renamed too. Change it right before merging that pull request.

The reasons behind these rules are in [ADR 0006](docs/adr/0006-ci-and-quality-gates.md).

## Commit messages

We follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<optional scope>): <imperative summary>

feat(ledger): add journal entry balancing validation
fix(auth): reject expired refresh tokens
chore: bump Django to 5.2.x
docs: document local setup
test(timesheets): cover rejection workflow
refactor(payments): extract pricing service
```

## Running commands against Neon staging

Some checks need the real staging database, for example running `migrate` from the production
image before a deploy does it (ADR 0007). Connection strings are secrets:

1. Keep them in a password manager. Locally, put each one in its own file outside the repository,
   for example `~/.config/accrubook/neon-staging-pooled.env` and `neon-staging-direct.env`, with
   one line: `DATABASE_URL=<url>`, without quotes. Create the files in an editor, never with `echo`
   or `cat >`, and run `chmod 600` on them.
2. End every URL with `?sslmode=verify-full&sslrootcert=system&channel_binding=require`.
3. Pass the file with `--env-file`, so the URL never appears on a command line or in the shell
   history:

   ```sh
   make image
   docker run --rm --env-file ~/.config/accrubook/neon-staging-direct.env \
     --env DJANGO_SECRET_KEY=local-only-not-a-secret \
     accrubook-backend:local python manage.py migrate
   ```

Use the direct URL (host without `-pooler`) for `migrate` and the pooled one for everything else.
Never run these commands against production: production changes only through the deploy pipeline.

Check the files without printing them: `grep -c -- -pooler <file>` prints `0` for the direct URL
and `1` for the pooled one.

## Definition of done

A change is done when:

- [ ] It has tests (unit and/or integration) and `make test` passes
- [ ] `make lint` passes
- [ ] Migrations are included and reversible (when models change)
- [ ] New environment variables are added to `.env.example`
- [ ] Docs (README / ADR) are updated if behavior or architecture changed
- [ ] It is deployed and verified in production

- [ ] If you changed the API (serializers, views, URLs), you ran `make api-types` and committed
      `backend/openapi.yaml` and `frontend/src/api/schema.d.ts`.
- [ ] New frontend data fetching uses TanStack Query (`queryOptions` in the feature's
      `queries.ts`), never `useEffect`.
- [ ] Components that load data are tested in their loading, error, empty and success states,
      with MSW for the network (no module mocks).
- [ ] UI uses native HTML elements before ARIA roles, and errors are announced (`role="alert"`).

## Code guidelines

- Business logic lives in service modules, not in views or serializers.
- Use enums / `TextChoices` for statuses and types, never display strings.
- Money uses `Decimal`, never `float`.
- Every tenant-scoped query must filter by tenant. Isolation is covered by tests.
- No secrets in code or in the repository. Configuration comes from environment variables.
