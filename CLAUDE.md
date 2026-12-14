# Accrubook

Multi-tenant SaaS for the finance operations of consultancies: time reporting, approvals,
payment runs, accounts payable and the ledger. Monorepo with a Django REST API and a React SPA.

## Repository layout

- `backend/`: Django project (`config/`) and apps (`core/`, `accounts/`, `tenants/`,
  `currencies/`). `openapi.yaml` is generated.
- `frontend/`: React + TypeScript + Vite app. `frontend/tools/openapi-typescript/` is an isolated
  tool pinned to TypeScript 5 (see ADR 0005).
- `infra/railway/`: Railway infrastructure as code (`railway.ts`), an isolated Node tool with its
  own lockfile and `tsconfig.json` (ADR 0007).
- `infra/cloudflare/`: Wrangler and `wrangler.jsonc` for the SPA (Workers static assets), an
  isolated Node tool installed with `--ignore-scripts` (ADR 0007).
- `docs/adr/`: Architecture Decision Records. `docs/agents/`: how the engineering skills use this
  repository (issue tracker, triage labels, domain docs).
- `.github/`: CI workflow (`workflows/ci.yml`), Commit messages workflow
  (`workflows/commit-messages.yml`), Deploy workflow (`workflows/deploy.yml`) and `dependabot.yml`.
- `scripts/`: shell scripts called by the Makefile (`smoke-image.sh`, `deploy-railway.sh`,
  `deploy-spa.sh`, `install-railway-cli.sh`) and the commit message lint
  (`commit_message_lint.py`, stdlib-only Python, with its tests).
- Root: `docker-compose.yml`, `Makefile`, `.pre-commit-config.yaml`, `README.md`, `CONTRIBUTING.md`.

## Commands

The Makefile is the single source of commands. Run `make` from the repository root; `make help`
lists every target.

- `make setup`, `make up`, `make down`, `make restart`, `make logs`
- `make check`: everything CI runs (backend lint + tests, frontend check + tests, infra type check,
  guardrail hook and commit lint tests); `make guardrails-test`: test
  `.claude/hooks/git_guardrails.py`; `make commit-lint-test`: test `scripts/commit_message_lint.py`
- `make infra-install`, `make infra-check`: install `infra/railway/` from its lockfile, type-check it
- `make railway-cli`: install the pinned Railway CLI (SHA-256 checked); `make deploy`: deploy a
  CI-attested image to one Railway environment (`DEPLOY_ENV`, `IMAGE_DIGEST`, `REVISION`)
- `make frontend-build`: build the SPA once for every environment; `make spa-files`: add one
  environment's `config.json` and `_headers` to a build; `make cloudflare-install`: install
  Wrangler; `make deploy-spa`: deploy a CI-attested SPA archive to one Cloudflare environment
  (`DEPLOY_ENV`, `SPA_ARCHIVE`, `REVISION`)
- `make image`: build the production image; `make smoke-image`: run it against a throwaway
  PostgreSQL and check `/api/health/` and its revision label
- `make format`: auto-fix lint and formatting (backend + frontend)
- `make hooks`: install the git pre-commit hook; `make precommit`: run every hook on all files
- `make makemigrations`, `make migrate`, `make schema`, `make api-types`

Backend commands run inside the `backend` container (`docker compose exec backend ...`); the source
is bind-mounted at `/app`. The frontend runs on the host with Node 26 (`frontend/.nvmrc`).

## Stack

- Backend: Python 3.13, Django 5.2 LTS, Django REST Framework, drf-spectacular, PostgreSQL 17,
  uv 0.13.x (`required-version` in `backend/pyproject.toml`, exact pin in `backend/Dockerfile`;
  `uv.lock` committed), Ruff, pytest + pytest-django, gunicorn.
- Frontend: Node 26, npm (`package-lock.json` committed), Vite 8, React 19, TypeScript 7
  (`strict`, `noUncheckedIndexedAccess`), TanStack Query 5, openapi-fetch, oxlint,
  Prettier (exact version, pinned in `frontend/package.json`), Vitest, Testing Library, MSW 3.
- Infra: Railway IaC SDK (`railway`, exact version), checked with TypeScript 7 and Node 26 types;
  Railway CLI 5.75.0 from its GitHub release, never the npm package (its install script downloads
  the binary unchecked). Wrangler (exact version) in `infra/cloudflare/`.
- Production: Railway (API), Neon (PostgreSQL), Cloudflare Workers static assets (SPA), with one
  Cloudflare account per environment.

## Backend conventions

- The backend is a virtual uv project (`package = false`): uv installs its dependencies, never the
  project itself. The image builds with `uv sync --locked`, so a `uv.lock` out of date with
  `pyproject.toml` fails the build. The floor of `required-version` is the uv that Dependabot
  bundles, never higher, or Dependabot stops updating the backend. Moving to uv 0.14 is a
  deliberate upgrade that waits until Dependabot ships 0.14 (ADR 0006).
- Configuration comes only from environment variables, read through `config/env.py`, and fails
  fast when a required value is missing. There is one `settings.py`.
- Ruff rules: E, F, I, B, UP, DJ, S, SIM; line length 100.
- Each app keeps its tests in `<app>/tests/`; cross-cutting code and its tests live in `core/`.
- Surrogate primary keys by default; natural keys only for standard codes such as ISO 4217.
- Validation in two layers: model/serializer validators and database constraints.
- Data migrations use `apps.get_model`, are idempotent and always define `reverse_code`.
- Synchronous Django (WSGI + gunicorn); async only where it clearly pays off (ADR 0003).
- Multi-tenancy (from Slice 1): shared schema + `tenant_id` + PostgreSQL row-level security.
  Requests for another tenant's data return 404, not 403.

## Production runtime (ADR 0007)

- One image runs in every environment; environments differ only in variables, all listed in
  `.env.example`. Secure defaults: `DJANGO_HTTPS_ONLY` is on and `DJANGO_API_DOCS_ENABLED` is off
  unless set; local development sets both in `.env`.
- gunicorn reads `backend/gunicorn.conf.py` at start time. `GUNICORN_WORKERS` is required and fixed
  per environment, never derived from the CPU count (containers see the host's CPUs).
- Logs: one JSON object per line on stdout, from Django and gunicorn alike (`DJANGO_LOG_JSON`,
  default on). Nothing goes to stderr, which Railway marks as error.
- Static files: WhiteNoise with `CompressedManifestStaticFilesStorage`; `collectstatic` runs at
  image build time. Tests collect once per session (root `conftest.py`), so pages that use
  `{% static %}` need no extra setup.
- Anonymous API requests are throttled per client IP. The IP comes from Railway's `X-Real-IP`
  only when `DJANGO_HTTPS_ONLY` is on; counters live in each worker's memory until Slice 1.
- Database (Neon): the app uses the pooled endpoint (PgBouncer, transaction mode), so
  `settings.py` disables server-side cursors and sets `connect_timeout`; `migrate` uses the direct
  endpoint. TLS comes from the URL (`sslmode=verify-full&sslrootcert=system`). psycopg's bundled
  OpenSSL finds the CA bundle only through `SSL_CERT_FILE`, set in the Dockerfile and checked by
  `make smoke-image`.

## API conventions (ADR 0004)

- Base path `/api/v1/`; plural, kebab-case resource names with a trailing slash; JSON only.
- Secure by default: `IsAuthenticated` globally; public endpoints opt out explicitly.
- Serializers list `Meta.fields` explicitly; read-only serializers set `read_only_fields = fields`.
- Lists are paginated (page size 50) and deterministically ordered.
- Errors follow RFC 9457 Problem Details (`application/problem+json`), built in `core/errors.py`.
- The OpenAPI schema is generated from code (`make schema`) and committed; a drift test fails when
  it is stale.

## Frontend conventions (ADR 0005)

- `src/api/`: the generic API layer (client, errors, unwrap, query client, error view, generated
  `schema.d.ts`). `src/features/<feature>/`: queries, components and tests of one feature.
  `src/test/`: test setup and MSW handlers.
- Server state only through TanStack Query (never `useEffect` for fetching): one query-key factory
  per feature, `queryOptions`, and the shared `shouldRetry` policy.
- API types are generated (`make api-types`) and never edited by hand.
- Every data-loading component is tested in its four states (loading, error, empty, success) with MSW.
- Accessibility: native elements before ARIA roles, `role="alert"` for errors, tables with
  `<caption>` and `scope="col"`.

## Quality gates

- pre-commit runs fast checks on staged files: hygiene hooks, Ruff, Prettier and oxlint, using the
  tool versions locked in `uv.lock` and `package-lock.json`. Type checks and tests stay in CI. Its
  `commit-msg` hook lints the message with `scripts/commit_message_lint.py`.
- The Commit messages workflow (job `commit messages`) runs the same lint on every commit of a pull
  request and on its title and body, on every pull request event, including title and body edits.
  Title and body reach the script only through environment variables.
- CI (`.github/workflows/ci.yml`) runs `make check` and `pre-commit` on every pull request and on
  `main`, with the same Docker Compose stack used locally. Then pull requests build and smoke-test
  the production image (`production image`). On `main`, `publish image` does the same, pushes that
  image to GHCR tagged with the commit SHA, records its digest and attests its provenance
  (ADR 0007). Only `publish image` has `packages: write`. It uploads the attested digest as an
  artifact. `SPA build` builds the SPA once on every run and uploads `spa.tar.gz`; on `main`,
  `attest SPA` (installs and runs nothing) attests that archive. CI deploys nothing, so its badge
  tracks code quality only.
- Deploys live in `.github/workflows/deploy.yml` (Deploy), started by `workflow_run` after a
  successful CI run for a push to `main` (ADR 0006). `resolve image` (the only job with
  `actions: read`, no environment, no secret) reads and checks the digest and the tested commit,
  and keeps the SPA archive in the Deploy run for 30 days. Then `deploy staging` deploys that
  digest to Railway staging with `make deploy`: verify the attestation, plan and apply, wait for
  the digest, check `/api/health/` on the public domain. Then `make deploy-spa` verifies the
  archive's attestation, deploys it to Cloudflare and checks the live headers, `config.json` and
  CORS. It is the only job in the GitHub environment `staging` (branch policy: `main` only),
  which holds `RAILWAY_TOKEN`, a project token scoped to staging, and `CLOUDFLARE_API_TOKEN`
  ("Workers Scripts: Edit" on the staging account only). Changes to `deploy.yml` take effect only
  once merged.
- After staging, `deploy production` deploys the same digest and SPA archive in the GitHub
  environment `production` (branch policy: `main` only, a required reviewer, no admin bypass);
  its `RAILWAY_TOKEN` and `CLOUDFLARE_API_TOKEN` are scoped to production and exist only in
  GitHub. An approval may stay pending; reject only to refuse a digest for good.
- GitHub Actions and pre-commit hook repositories are pinned to full commit SHAs with a
  `# vX.Y.Z` comment. Dependabot proposes updates weekly with a 7-day cooldown; deliberate upgrades
  (Python minor and major, Django and PostgreSQL major, `@types/node` major, TypeScript major in
  the isolated tool) are excluded on purpose.
- Never edit generated files by hand: `backend/openapi.yaml`, `frontend/src/api/schema.d.ts`.
- Tests must not write inside `backend/` (use `tmp_path`): in CI the mounted code belongs to a
  different user (uid 1001) than the container user (uid 1000).

## Git and documentation

- Every change goes through a branch (`feat/`, `fix/`, `chore/`, `docs/`, `test/`) and a pull request.
- Conventional Commits: one logical change per commit, one subject line. Types: `build`, `chore`,
  `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`, `revert`, `style`, `test`. Pull request titles
  follow the same header rule.
- No AI attribution anywhere: no `Co-authored-by` trailers for AI tools, no "Generated with ..."
  lines and no links to AI tools, in commits, pull requests, issues, code, docs or comments.
- No emojis in code, docs, commits, pull requests or issues.
- Comments explain why, not what, in plain engineering language, without filler or
  self-congratulatory wording.
- The Definition of Done lives in `CONTRIBUTING.md`. Significant decisions get an ADR in
  `docs/adr/`. The README roadmap is updated in the pull request that completes a step.
- Never commit secrets or `.env` files. `.env.example` and `frontend/config.development.json` are
  committed on purpose and contain no secrets.

## Agent skills

### Issue tracker

GitHub Issues through the `gh` CLI: one milestone per slice, `type:`/`area:`/`priority:` labels,
blocking edges in a `## Blocked by` section of each ticket. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles with their default names (`needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` at the root (created during Slice 1) and `docs/adr/`. See
`docs/agents/domain.md`.
