# Contributing

## Workflow

1. Once per clone, install the git hooks: `make hooks` (needs
   [uv](https://docs.astral.sh/uv/getting-started/installation/) on your machine, in the range
   set by `required-version` in `backend/pyproject.toml`). It installs a `pre-commit` hook (the
   staged files) and a `commit-msg` hook (the message). A clone that ran `make hooks` before the
   `commit-msg` hook existed runs it once more.
2. Create a branch from `main`: `feat/<short-description>`, `fix/...`, `chore/...`, `docs/...`,
   `test/...`.
3. Make small, focused commits. The hooks check the staged files and the message on every
   commit. If a hook fixes a file, the commit stops: review the change, `git add` the file and
   commit again. If the message breaks a rule in [Commit messages](#commit-messages), the commit
   stops and your message stays in `.git/COMMIT_EDITMSG`.
4. Run `make check` before pushing.
5. Open a pull request into `main`. It can only be merged when CI passes (see below). Open it as
   a draft if it must wait for a production approval (see
   [Deploying to production](#deploying-to-production)).

## Tools on your machine

- Docker with Compose, Node 26 (`frontend/.nvmrc`) and uv in the `required-version` range.
- Railway CLI **5.75.0**, the version pinned for CI (ADR 0007). On Linux x86_64 (including WSL),
  `make railway-cli` installs it into `~/.local/bin` the same way CI does: it downloads the release,
  checks its SHA-256 and reported version, and installs nothing if a check fails. On other
  platforms, install the standalone binary from its
  [GitHub release](https://github.com/railwayapp/cli/releases/tag/v5.75.0) and compare the
  archive's SHA-256 with the digest GitHub lists for it:
  `gh release view v5.75.0 -R railwayapp/cli --json assets`. Don't use the npm package
  `@railway/cli`: its install script downloads the binary without checking it. Then run
  `railway autoupdate disable`: otherwise the CLI replaces itself with the latest release, also
  without checking it. CI needs no setting, because the CLI never updates itself there.
- Run `railway` directly, never through `env` (`env -u NAME railway …`): the Railway SDK checks
  the CLI version through `$_` and fails with "requires Railway CLI 5.42.1 or newer" (ADR 0007,
  fact 39). To drop a variable for one command, `unset` it in a subshell:
  `( unset NAME; railway … )`.
- GitHub CLI (`gh`) 2.105.0 or later, for pull requests and `gh attestation verify`.

## Quality gates

| Where                | What runs                                                | When                     |
| -------------------- | -------------------------------------------------------- | ------------------------ |
| Your machine         | pre-commit hooks on staged files (hygiene, Ruff, Prettier, oxlint); the commit-msg hook on the message | `git commit`   |
| CI, `make check` job | Backend lint + tests, frontend check + tests, infra type check, guardrail hook and commit lint tests | Every pull request and push to `main` |
| CI, `pre-commit` job | Every hook on all files (`make precommit`)               | Every pull request and push to `main` |
| Commit messages, `commit messages` job | Every commit message in the pull request, its title and its body (`scripts/commit_message_lint.py`) | Every pull request, and every edit of its title or body |
| CI, `production image` job | Build the production image and smoke-test it (`make image`, `make smoke-image`) | Every pull request |
| CI, `publish image` job | The same build and smoke test, then push to GHCR, record the digest and attest provenance | Every push to `main` |
| CI, `SPA build` job | Build the SPA once (`make frontend-build`) and upload it as `spa.tar.gz` | Every pull request and push to `main` |
| CI, `attest SPA` job | Attest the provenance of that archive (installs and runs nothing else) | Every push to `main` |
| Deploy, `resolve image` job | Read the digest `publish image` recorded and check its shape; keep the SPA archive for 30 days | After CI succeeds on a push to `main` |
| Deploy, `deploy staging` job | `make deploy` with that digest: verify the attestation, plan and apply on Railway, wait for the digest, check `/api/health/`. Then `make deploy-spa`: verify the archive's attestation, deploy it to Cloudflare, check the live headers, `config.json` and CORS | After `resolve image` |
| Deploy, `deploy production` job | The same `make deploy` and `make deploy-spa`, same digest and archive, on production | After `deploy staging`, once a reviewer approves |

The deploys live in their own workflow, Deploy (`.github/workflows/deploy.yml`), which starts when
a CI run on `main` succeeds. They run after the merge, so they are not required checks, and the
CI badge in the README tracks code quality only: a deploy waiting for approval, rejected or failed
never turns it red. If a deploy fails, that environment keeps running the previous image and SPA;
read the job log, fix the cause in a new pull request, and the next merge deploys again.

Changes to `deploy.yml` take effect only once they are on `main`: GitHub starts a `workflow_run`
workflow from the default branch's copy, so a pull request cannot run its own version.

Don't use `git commit --no-verify` to get past a failing hook. CI runs the same hooks, and the
pull request can't be merged until they pass. To run every hook on all files locally:
`make precommit`.

### Branch protection on `main`

A repository ruleset protects `main` (Settings → Rules → Rulesets → `main`):

- Changes arrive only through pull requests. Required approvals are 0 because the project has one
  maintainer, and GitHub doesn't let authors approve their own pull requests.
- The `make check`, `pre-commit`, `production image`, `SPA build` and `commit messages` checks
  must pass on a branch
  that is up to date with `main`.
- Force pushes and deleting the branch are blocked. Nobody can bypass the rule, admins included.

**Renaming a CI job:** the ruleset waits for a check with the job's exact `name:` in
`.github/workflows/ci.yml`. A pull request that renames a job stays blocked until the required
check in the ruleset is renamed too. Change it right before merging that pull request.

The reasons behind these rules are in [ADR 0006](docs/adr/0006-ci-and-quality-gates.md).

## Coding agents

`.claude/settings.json` configures Claude Code for everyone who uses it in this repository:

- `attribution` is empty, so the agent adds no trailer, footer or link to commits and pull
  requests. Authors sign their own work.
- A `PreToolUse` hook, `.claude/hooks/git_guardrails.py`, refuses the commands reserved for the
  maintainer: force pushes, pushes to `main`, `git reset --hard`, `git clean -f`,
  `git branch -D`, discarding uncommitted changes, `gh pr merge`, `gh secret`, GitHub API calls
  that merge, approve deployments or change settings, `make deploy`, `make deploy-spa`,
  `make railway-cli`, the deploy scripts, and the Railway, Wrangler and Neon CLIs (except
  `--version`, `--help` and `wrangler ... --dry-run`). Pushing a feature branch is allowed.
  It parses the command as a shell would (operators, substitutions, here-documents, `bash -c`,
  wrappers such as `env` or `sudo`) and fails closed: a command it cannot check is refused.
  `make guardrails-test` runs its tests, and `make check` includes them.

The hook prevents mistakes; it is not a sandbox. It reads shell syntax only, so a program that
runs commands itself (a Python or Node script, a git alias) is outside its reach. Keep deny rules
in your own `.claude/settings.local.json` as a second layer.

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

`scripts/commit_message_lint.py` enforces these rules in the `commit-msg` hook and in the
`commit messages` CI job:

- **Header**: a type among `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`,
  `revert`, `style`, `test`; an optional lowercase scope; `!` before the colon for a breaking
  change; one space, then the summary. The second line is blank when there is a body. Headers
  that git and GitHub write (`Merge pull request #n from ...`, `Merge branch '...'`,
  `Revert "..."`) are accepted. `fixup!` and `squash!` commits are squashed before pushing.
- **No AI attribution**: no `Co-authored-by` trailer for an AI tool, no "Generated with ..."
  line, no link to an AI tool. Human co-authors are welcome.
- **No emojis**, as characters or as GitHub `:shortcodes:`.
- **Pull requests**: the title follows the header rule, because the merge commit carries it.
  The body follows the attribution and emoji rules. Dependabot's body is skipped: it quotes
  other projects' release notes. Its commits and title are still checked.

What reaches `main` is the merge commit (`Merge pull request #n from <branch>`, then the pull
request title) and the pull request's commits, so every part of it was linted before the merge.

## Local database roles

The local and CI database has the same two roles as staging and production (ADR 0008):

| Role | Used by | Can |
|---|---|---|
| `accrubook_owner` | `make migrate` (`DATABASE_DIRECT_URL`), creating the test database | own the database, create tables; `BYPASSRLS` like Neon's `neondb_owner` |
| `accrubook_app` | the running API and the test suite (`DATABASE_URL`) | read and write rows only |

`infra/postgres/init/10-roles.sh` creates them when the `db` volume is first created, and the
application role's privileges come from `infra/postgres/app-role-privileges.sql`, the only place
they are defined (#22 runs the same file in Neon). The script also sets those privileges as
defaults in `template1`, so the test database that pytest-django creates gets exactly the same
ones. **That `template1` change is for the throwaway local and CI container only: never apply
it, or the init script, to Neon.**

The init script runs only on an empty volume. A database created before the roles existed has
to be recreated, which deletes its local data:

```sh
make down
docker volume rm accrubook_postgres_data
make up
make migrate
```

`core/tests/test_database_role.py` fails the suite when it runs as a role that is a superuser,
has `BYPASSRLS`, owns a table, can create tables or can `TRUNCATE`. The suite therefore has no
transactional tests (`django_db(transaction=True)`, `TransactionTestCase`): Django resets the
database after each of them with `TRUNCATE`, which ignores row-level security, and the
application role does not have it in any environment (ADR 0008). Use `TestCase` and
`captureOnCommitCallbacks` for `on_commit` code.

One module is an exception, and the only one: `accounts/tests/test_migrate_with_user_swap.py`
connects as the owner role to a scratch database of its own, because the switch to the custom
user model drops and creates tables (ADR 0009). The default connection stays the application
role. #66 deletes that module.

### Switching an existing local database to the custom user model

`make migrate` runs `migrate_with_user_swap` (ADR 0009). A local database created before the
switch needs it once after pulling that change; until then `migrate` and `makemigrations` fail
with `InconsistentMigrationHistory`. It refuses to run if `auth_user` or the admin log hold
rows: recreate the database instead (see above), which deletes its local data.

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

## Creating a tenant

Until self-serve sign-up exists, the operator onboards each consultancy with one command
(ADR 0008, #59). It creates the tenant, its settings and its first owner in one transaction.
If the owner's email already belongs to a user (in any letter case), that user becomes the
owner and keeps their password; otherwise the command asks for a new password. It never takes
the password as an argument.

Locally:

```sh
docker compose exec backend python manage.py create_tenant \
  --name "Acme Consulting" --owner-email owner@example.com
```

If the email belongs to an existing user and `--password-stdin` is given, the command does not
read standard input and says so on stderr: the user is reused and their password is unchanged.

Production changes go through the deploy pipeline. Operator commands such as `create_tenant`
are the documented exception: they change data, never schema or code, and run inside the
deployed `api` container with that environment's variables, through `railway ssh`. The
environment must run an image that contains the command.

`railway ssh` connects with an SSH key registered on a Railway account, and project tokens
cannot manage SSH keys (Railway CLI docs, `railway ssh`). The docs do not say that a project
token can open the connection, so the runbook uses your personal session, which also reaches
production: log in, run the command, log out.

1. Log in: `railway login`.
2. From a real terminal (the prompt needs one), open a shell in the container:

   ```sh
   railway ssh --project accrubook --environment staging --service api
   ```

3. Inside the container:

   ```sh
   python manage.py create_tenant --name "Acme Consulting" --owner-email owner@example.com
   ```

   Type the password twice at the prompt. The command prints the tenant's id.

4. Leave the container and log out: `railway logout`. It deletes the session the CLI saved on
   your machine.
5. Check the tenant, its settings and the owner's membership in `/admin/`.

If the prompt does not work over `railway ssh`, replace steps 2 and 3 with a piped password. It
is read without echo, never appears on a command line, and is removed from the shell afterwards:

```sh
read -rs PW && printf '%s\n' "$PW" | railway ssh --project accrubook --environment staging \
  --service api -- python manage.py create_tenant --name "Acme Consulting" \
  --owner-email owner@example.com --password-stdin; unset PW
```

For production, replace `staging` with `production`.

## Setting Railway secrets

Secrets live in Railway, per environment. `infra/railway/railway.ts` only declares them with
`preserve()`, and they never enter the repository (ADR 0007). Link the folder once with
`railway link --project accrubook --environment staging` (stored in `~/.railway/`, not in the
repository). Then pipe each value into the CLI, so it never appears on a command line, on screen
or in the shell history:

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(50), end="")' \
  | railway variable set DJANGO_SECRET_KEY --stdin --skip-deploys \
    --service api --environment staging >/dev/null
cut -d= -f2- ~/.config/accrubook/neon-staging-pooled.env | tr -d '\n' \
  | railway variable set DATABASE_URL --stdin --skip-deploys \
    --service api --environment staging >/dev/null
cut -d= -f2- ~/.config/accrubook/neon-staging-direct.env | tr -d '\n' \
  | railway variable set DATABASE_DIRECT_URL --stdin --skip-deploys \
    --service api --environment staging >/dev/null
```

- The **pooled** file goes to `DATABASE_URL` (the app) and the **direct** one to
  `DATABASE_DIRECT_URL` (`bin/predeploy`). Both files use the key `DATABASE_URL`, so the file name
  decides.
- `DJANGO_SECRET_KEY` is kept nowhere else. To rotate it, run its command again; existing sessions
  end.
- `--skip-deploys` changes the value without a deploy. Deploy afterwards, on purpose:
  `railway deployment redeploy --service api --environment staging`.
- Check the names without the values (`--json` and `--kv` print raw values):

  ```sh
  railway variable list --service api --environment staging --json \
    | python3 -c 'import json, sys; print(*json.load(sys.stdin), sep="\n")'
  ```

- Then `railway config plan --file infra/railway/railway.ts --environment staging
  --detailed-exit-code` (with `ACCRUBOOK_IMAGE` set) must exit `0`. A variable set in Railway but
  not declared with `preserve()` would be planned for deletion.

For production, use `--environment production` and the `neon-prod-*` files.

## Deploying to production

Every push to `main` that reaches a healthy staging stops at `deploy production` in its Deploy
workflow run, waiting for a reviewer of the GitHub environment `production` (ADR 0007). Before
approving, check:

1. `deploy staging` in the same run is green: it deployed this digest and `/api/health/` answered,
   then deployed the SPA and its live checks passed. Open the staging site once: the currency list
   loads.
2. Dependency updates merged since the last production deploy are at least 7 days old (the same
   cooldown Dependabot uses), or you have checked their advisories.
3. Migrations in the change are backward compatible (expand/contract), so the previous version
   keeps working while the new one starts.

Then, in the Deploy workflow run: **Review deployments** → `production` → **Approve and deploy**.

If a check is not met yet, for example an update still inside its cooldown, leave the approval
pending: production keeps its current image, and CI and staging deploys go on for the next merges.
**Reject** only to refuse that digest for good. A rejected run is not retried; the next merge asks
again.

A pending approval does not hold its place. `deploy production` waits in the concurrency group
`deploy-production`, and the next merge's Deploy run replaces the pending job and cancels it
(seen with run 49338741661). The run to approve is always the newest one, and it deploys
everything merged since production's current image.

**Pull requests that must wait for a production approval** (for example, a change that must not
reach production in the same deploy as the one pending) are opened as drafts. A draft cannot be
merged; mark it ready for review only after the approval.

**Rollback:** revert the change on `main` with a pull request. The revert is a new image that goes
through CI, staging and approval like any other change. Never fix production by hand in Railway:
the next deploy would undo it, and nothing would record it.

## Railway deploy tokens

CI deploys with a Railway **project token** scoped to one environment, stored as `RAILWAY_TOKEN` in
the GitHub environment of the same name (ADR 0007). The deploy script refuses an account or
workspace token (`RAILWAY_API_TOKEN`), because those reach every environment.

- One token per user: the CI token lives only in the GitHub environment. Local checks use a
  separate token, kept in `~/.config/accrubook/railway-staging-token` (`chmod 600`). Name tokens
  in Railway after who uses them and where, for example `ci-deploy-staging`,
  `ci-deploy-production` and `local-<name>-staging`, so you know which one to revoke.
- There is no local production token. `ci-deploy-production` exists only in GitHub; work that needs
  production by hand, such as its one-time setup, uses your personal `railway login`. Run
  `railway logout` as soon as that work is done: it deletes the session the CLI saved on your
  machine, so the only Railway credential left on disk is your staging token. It does not call
  Railway to revoke the session.
- Pass a token from its file, so it never appears on a command line or in the shell history:
  `RAILWAY_TOKEN="$(tr -d '\n' < ~/.config/accrubook/railway-staging-token)" railway …`.

**Your local staging token** (once per person, and again if it may have leaked):

1. In Railway, create a project token for the project `accrubook` and the environment `staging`,
   named `local-<name>-staging`.
2. Save it at a hidden prompt, in a file only you can read. The shell history records the
   command, never the token:
   `( umask 077; IFS= read -rsp 'Token: ' t; printf '%s' "$t" > ~/.config/accrubook/railway-staging-token.new; echo )`
3. Check that it reads staging and is refused for production (the negative control):
   `RAILWAY_TOKEN="$(tr -d '\n' < ~/.config/accrubook/railway-staging-token.new)" railway deployment list --service api --environment staging --limit 1 --json`
   lists the newest staging deployment; the same command with `--environment production` fails.
4. Replace the old file:
   `mv ~/.config/accrubook/railway-staging-token.new ~/.config/accrubook/railway-staging-token`.
   Then revoke in Railway the token the old file held. If it was a CI token, rotate that token
   first (below), because its value has been on disk.

**Rotating the CI token** (on a schedule, or at once if it may have leaked):

1. In Railway, create a new project token for the project `accrubook` and the environment,
   named like the old one.
2. Replace the GitHub secret, typing the value at the hidden prompt:
   `gh secret set RAILWAY_TOKEN --env <environment> --repo oscaralfaguz47/accrubook`.
3. Re-run the latest deploy job of that environment in the Deploy workflow on `main`
   (`deploy production` asks for approval again). It must pass: the attestation, the plan
   ("already up to date") and the health check all run with the new token.
4. Only then revoke the old token in Railway. Until step 3 passes, the old one still works, so a
   wrong new token never leaves CI without a way to deploy.

If the token may have leaked, revoke the old token first and accept that deploys fail until the
new one is in place.

## Cloudflare deploy tokens

Each environment's SPA is a Worker in its own Cloudflare account, because a Workers deploy
permission covers a whole account (ADR 0007, fact 50). CI deploys with an API token for one account,
stored as `CLOUDFLARE_API_TOKEN` in the GitHub environment of the same name. There is no local
Cloudflare token: the SPA is deployed only by the Deploy workflow, and the deploy script refuses a
Global API Key (`CLOUDFLARE_API_KEY`, `CLOUDFLARE_EMAIL`).

**Creating or rotating a token** (on a schedule, at expiry, or at once if it may have leaked):

1. In the Cloudflare dashboard: My Profile → API Tokens → Create Token → Custom token. Name it
   `ci-deploy-spa-<environment>`. Permission: Account → Workers Scripts → Edit, and nothing else.
   Account resources: include that environment's account only. No IP filtering (GitHub's runners
   change address). Set an end date about a year away.
2. Check it at a hidden prompt: it must list Workers in its own account (`"success":true`) and be
   refused by the other one (`"success":false`, the negative control). Replace `<own>` and
   `<other>` with the two account IDs from `scripts/deploy-spa.sh`:

   ```sh
   ( IFS= read -rsp 'Token: ' t; echo
     for id in <own> <other>; do
       printf 'Authorization: Bearer %s\n' "$t" |
         curl --silent --header @- "https://api.cloudflare.com/client/v4/accounts/$id/workers/scripts" |
         jq -c '{account: "'"$id"'", success, errors: [.errors[]?.code]}'
     done )
   ```

   `curl` reads the header from stdin, so the token never appears on a command line.
3. Store it, typing the value at the hidden prompt:
   `gh secret set CLOUDFLARE_API_TOKEN --env <environment> --repo oscaralfaguz47/accrubook`.
4. When rotating: re-run the latest deploy job of that environment in the Deploy workflow on
   `main`. It must pass. Only then delete the old token in Cloudflare. If the token may have
   leaked, delete the old one first and accept that deploys fail until the new one is in place.

Turn on two-factor authentication for the Cloudflare login: it owns both accounts.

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
