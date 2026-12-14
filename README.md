# Accrubook

[![CI](https://github.com/oscaralfaguz47/accrubook/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/oscaralfaguz47/accrubook/actions/workflows/ci.yml?query=branch%3Amain)

Multi-tenant finance operations platform for consultancies: from approved hours to consultant payouts, client invoices and double-entry journals.

> **Status:** early development (walking skeleton). See the [roadmap](#roadmap).

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Django 5.2 LTS |
| Database | PostgreSQL 17 |
| Frontend | React 19, TypeScript 7, Vite 8, TanStack Query 5 |
| Tooling | uv (Python packages), Ruff (lint + format), pytest |
| Local environment | Docker Compose |
| Hosting | Railway (API), Neon (PostgreSQL), Cloudflare Workers static assets (frontend) |

Architecture decisions are recorded in [`docs/adr/`](docs/adr/).

## Live environments

| Environment | App | API health |
|---|---|---|
| Staging | https://accrubook-staging.com | https://api.accrubook-staging.com/api/health/ |
| Production | https://accrubook.accrubook.workers.dev | https://api-production-b56116b0.up.railway.app/api/health/ |

Every merge to `main` deploys to staging; production follows once a reviewer approves
([ADR 0007](docs/adr/0007-deployment-and-environments.md)). Staging sleeps when idle, so its first
request can take a few seconds.

## Getting started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) with Compose v2
- `make`
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.x on the host, for the pre-commit hooks and editor autocompletion. Install it with the standalone installer. The allowed range is `required-version` in `backend/pyproject.toml`.

You do **not** need Python or PostgreSQL installed locally. Everything runs in containers.

### First-time setup

```bash
git clone https://github.com/<your-user>/accrubook.git
cd accrubook
make setup      # creates .env from .env.example and builds the images
make up         # starts PostgreSQL and the API
make migrate    # applies database migrations
```

A local database created before the custom user model (ADR 0009) needs `make migrate` once; see
CONTRIBUTING, "Switching an existing local database to the custom user model".

Check that it works:

```bash
curl http://localhost:8000/api/health/
# {"status": "ok", "database": "ok"}
```

| Service | URL |
|---|---|
| API | http://localhost:8000/api/ |
| Health check | http://localhost:8000/api/health/ |
| Django admin | http://localhost:8000/admin/ (create a user with `make superuser`) |

### Connecting a database client (pgAdmin, DBeaver…)

| Setting | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `POSTGRES_HOST_PORT` from your `.env` (default `5432`) |
| Database | `POSTGRES_DB` from your `.env` |
| User / password | `accrubook_app` / `DB_APP_PASSWORD` to see the data as the application does; `accrubook_owner` / `DB_OWNER_PASSWORD` to change the schema |

The database has two roles besides the container's bootstrap superuser (`POSTGRES_USER`): the
application and the tests connect as `accrubook_app`, which row-level security applies to, and
`make migrate` runs as `accrubook_owner` (ADR 0008). See CONTRIBUTING, "Local database roles".

Use `127.0.0.1` rather than `localhost`: the port is published on IPv4 only, and some clients try IPv6 first.

### Editor setup (optional)

Your editor needs a local virtual environment to resolve imports and run linters:

```bash
cd backend
uv sync         # creates backend/.venv from uv.lock
```

Then point your editor's Python interpreter to `backend/.venv`. This environment is only for the editor. The application always runs in Docker.

## Common commands

Run `make help` to see them all.

| Command | What it does |
|---|---|
| `make up` / `make down` | Start / stop all services |
| `make restart` | Recreate services (picks up `.env` changes) |
| `make logs` | Follow service logs |
| `make migrate` | Apply migrations |
| `make makemigrations` | Create migrations from model changes |
| `make test` | Run the test suite |
| `make lint` | Check linting and formatting |
| `make format` | Auto-fix lint issues and format code |
| `make check` | Run everything CI runs (lint + tests) |
| `make image` | Build the production image (no dev dependencies) |
| `make smoke-image` | Run the production image against a throwaway PostgreSQL and check `/api/health/` |

## Managing dependencies

Python dependencies are managed with **uv**:

- `backend/pyproject.toml` declares the direct dependencies and their allowed version ranges.
- `backend/uv.lock` pins the **exact** version of every package, including transitive ones. It is committed, so every machine and every environment installs the same thing.
- The Docker image installs strictly from the lockfile (`uv sync --locked`): the build fails if `uv.lock` is out of date with `pyproject.toml`. Production images skip development tools (`--no-dev`).

To add or remove a package:

```bash
cd backend
uv add <package>             # runtime dependency
uv add --dev <package>       # development-only dependency (tests, linters)
uv remove <package>
cd .. && make setup && make restart   # rebuild the image with the new lockfile
```

Always commit `pyproject.toml` and `uv.lock` together.

## Project structure

```
accrubook/
├── .github/                 # CI and Deploy workflows, Dependabot
├── backend/                 # Django API
│   ├── config/              # Settings, root URLs, WSGI/ASGI, env helpers
│   ├── core/                # Cross-cutting code: health check, error handling
│   ├── currencies/          # Currencies API
│   ├── Dockerfile
│   ├── openapi.yaml         # Generated API contract (make schema)
│   ├── pyproject.toml       # Dependencies and tool configuration
│   └── uv.lock              # Locked dependency versions
├── docs/adr/                # Architecture Decision Records
├── frontend/                # React SPA (see Frontend below)
├── infra/
│   ├── cloudflare/          # Wrangler config for the SPA (wrangler.jsonc)
│   └── railway/             # Railway infrastructure as code (railway.ts)
├── scripts/                 # Shell scripts called by the Makefile
├── .pre-commit-config.yaml  # Git pre-commit hooks
├── docker-compose.yml       # Local development environment
├── Makefile                 # Developer commands
└── .env.example             # Environment variables template
```

## Configuration

All configuration comes from environment variables ([12-factor](https://12factor.net/config)). See [`.env.example`](.env.example) for the full list. The app refuses to start if a required variable is missing.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ports are not available ... 5432` | Another PostgreSQL is using the port. Set `POSTGRES_HOST_PORT=5433` in `.env` and run `make restart` |
| `Makefile: *** missing separator` | Makefile recipes must be indented with tabs: `sed -i 's/^    /\t/' Makefile` |
| `Missing required environment variable: ...` | Your `.env` is missing that variable. Compare it with `.env.example` |
| `Missing staticfiles manifest entry for '...'` (500 on an admin page) | The image was built without `collectstatic`, or `STATIC_ROOT` is empty. Rebuild the image. Tests get the manifest from the root `conftest.py` |
| `UserWarning: No directory at: /app/staticfiles/` | Expected in local development: the source bind mount hides the image's `staticfiles/`, and WhiteNoise serves the files from the apps instead. Nothing to fix |

## Roadmap

Built as vertical slices, each one deployed to production:

- [ ] **Slice 0:** walking skeleton
  - [x] Backend: Django API, PostgreSQL, Docker Compose
  - [x] Frontend: React + TypeScript + Vite
  - [x] CI and quality gates: GitHub Actions, pre-commit, Dependabot, protected `main`
  - [ ] Deploy: Railway (API), Neon (PostgreSQL), Cloudflare Workers (frontend)
    - [x] API on Railway staging and production, Neon PostgreSQL, production deploys approved by
          a person
    - [ ] Frontend on Cloudflare Workers: one attested build, deployed to staging and production
    - [ ] Custom domains: required before Slice 1, because session cookies need the SPA and the
          API on the same site (ADR 0008)
- [ ] **Slice 1:** tenants and authentication (sessions)
- [ ] **Slice 2:** legal entities, clients and projects
- [ ] **Slice 3:** consultants and effective-dated rate cards
- [ ] **Slice 4:** time reporting and approval workflow
- [ ] **Slice 5:** payment runs, accounts payable and double-entry ledger

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## API

- Interactive docs (Swagger UI): http://127.0.0.1:8000/api/docs/
- OpenAPI 3 schema: http://127.0.0.1:8000/api/schema/
- Conventions (versioning, errors, pagination): [ADR 0004](docs/adr/0004-api-conventions.md)


## Frontend

React 19 + TypeScript 7 + Vite 8 single-page app in `frontend/`. It runs directly on your
machine (WSL), not in Docker. Design decisions are in
[ADR 0005](docs/adr/0005-frontend-stack.md).

### Requirements

- Node 26 LTS. With nvm: `cd frontend && nvm install && nvm use` (reads `.nvmrc`).
  npm refuses to install with another Node version (`engine-strict`).

### Run it

```bash
make frontend-install   # npm ci for the app and the isolated OpenAPI generator
make frontend-dev       # http://localhost:5173
```

The backend must be running, and `CORS_ALLOWED_ORIGINS` in your `.env` must include
`http://localhost:5173` (see `.env.example`).

The app reads its API URL at runtime from `/config.json`, so one build serves every environment
(ADR 0007). In development, Vite serves the committed `frontend/config.development.json` there
(`http://localhost:8000`); each deploy writes its own. The app refuses to start, with a message
on the page, if the file is missing or its `apiBaseUrl` is not an http/https URL.

### Checks and tests

| Command               | What it does                                                              |
| --------------------- | ------------------------------------------------------------------------- |
| `make frontend-check` | API types drift check, lint (oxlint), format check (Prettier), type check |
| `make frontend-test`  | Vitest: unit and component tests (jsdom + Testing Library + MSW)          |
| `make check`          | Everything, backend and frontend. This is what CI runs                    |
| `make format`         | Formats backend and frontend                                              |

### API types

The frontend's API types are generated from the backend, never written by hand:

```bash
make api-types   # backend/openapi.yaml + frontend/src/api/schema.d.ts
```

Run it whenever you change a serializer, view or URL, and commit both files.
If you forget, `make check` fails.

### Project structure

```
frontend/src/
├── api/           # typed client, errors, unwrap, query client, generated schema.d.ts
├── features/      # one folder per feature (queries, components, tests)
│   └── currencies/
├── test/          # test setup, MSW server and handlers, render helper
├── config.ts      # loads and validates /config.json (runtime config)
├── bootstrap.tsx  # startup: config, API client, query client, then the app
└── main.tsx       # entry point
```

### Troubleshooting

- **VS Code shows "Cannot find module" but the file exists:** check with `npm --prefix frontend
run typecheck`. If the CLI passes, run "TypeScript: Restart TS Server" in VS Code.
  The CLI is the source of truth.
- **A test fails with an unhandled request error:** MSW has no handler for that URL. Add one to
  `src/test/handlers.ts`, or override it in the test with `server.use(...)`.
- **The page shows "Cannot reach the server":** the backend is not running, or CORS does not
  allow `http://localhost:5173`.
