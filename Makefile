.DEFAULT_GOAL := help

COMPOSE := docker compose
BACKEND := $(COMPOSE) exec backend
FRONTEND := npm --prefix frontend
OPENAPI_TOOL := npm --prefix frontend/tools/openapi-typescript
INFRA_RAILWAY := npm --prefix infra/railway
INFRA_CLOUDFLARE := npm --prefix infra/cloudflare
PRE_COMMIT := uv run --project backend --frozen pre-commit

.PHONY: help setup hooks precommit up down restart logs ps migrate makemigrations schema api-types superuser shell test lint format check image smoke-image frontend-install frontend-dev frontend-check frontend-test frontend-build spa-files infra-install infra-check guardrails-test commit-lint-test cloudflare-install railway-cli deploy deploy-spa


help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# --- Environment ------------------------------------------------------------

setup: ## First-time setup: create .env (if missing), build images, install frontend and infra deps
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example")
	$(COMPOSE) build
	$(MAKE) frontend-install
	$(MAKE) infra-install

hooks: ## Install the git pre-commit and commit-msg hooks (once per clone, needs uv on the host)
	$(PRE_COMMIT) install

up: ## Start all services in the background
	$(COMPOSE) up -d

down: ## Stop all services
	$(COMPOSE) down

restart: ## Recreate all services (picks up .env changes)
	$(COMPOSE) down
	$(COMPOSE) up -d

logs: ## Follow logs of all services
	$(COMPOSE) logs -f

ps: ## List running services
	$(COMPOSE) ps

# --- Django -----------------------------------------------------------------

migrate: ## Apply database migrations as the owner role (DATABASE_DIRECT_URL), as production does
	$(BACKEND) bin/predeploy

makemigrations: ## Create new migrations from model changes (and format them)
	$(BACKEND) python manage.py makemigrations
	$(BACKEND) ruff format .

schema: ## Regenerate backend/openapi.yaml (the API contract) from the code
	$(BACKEND) python manage.py spectacular --file openapi.yaml --validate --fail-on-warn

api-types: schema ## Regenerate the API contract and the frontend types in one step
	$(FRONTEND) run generate:api

superuser: ## Create a Django admin superuser
	$(BACKEND) python manage.py createsuperuser

shell: ## Open a Django shell
	$(BACKEND) python manage.py shell

# --- Quality ----------------------------------------------------------------

test: ## Run the backend test suite
	$(BACKEND) pytest

lint: ## Check backend linting and formatting (no changes)
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .

format: ## Auto-fix lint issues and format code (backend + frontend)
	$(BACKEND) ruff check --fix .
	$(BACKEND) ruff format .
	$(FRONTEND) run format

precommit: ## Run every pre-commit hook on all files (not just staged ones)
	$(PRE_COMMIT) run --all-files

check: lint test frontend-check frontend-test infra-check guardrails-test commit-lint-test ## Run everything CI runs (backend, frontend, infra, guardrails, commit lint)

guardrails-test: ## Test the Claude Code hook that refuses maintainer-only commands (.claude/hooks/)
	python3 -m unittest discover --start-directory .claude/hooks --pattern 'test_*.py'

commit-lint-test: ## Test the commit message lint (scripts/commit_message_lint.py)
	python3 -m unittest discover --start-directory scripts --pattern 'test_commit_message_lint.py'

# --- Production image -------------------------------------------------------

IMAGE ?= accrubook-backend:local
# Commit the image is built from, stored as an OCI label so any image in the registry
# can be traced back to its source. CI checks out a clean tree, so HEAD is exact there.
REVISION ?= $(shell git rev-parse HEAD)
IMAGE_SOURCE := https://github.com/oscaralfaguz47/accrubook

image: ## Build the production backend image (no dev dependencies)
	docker build --tag $(IMAGE) \
		--label org.opencontainers.image.source=$(IMAGE_SOURCE) \
		--label org.opencontainers.image.revision=$(REVISION) \
		--label "org.opencontainers.image.description=Accrubook backend API (Django, gunicorn)" \
	backend

smoke-image: ## Run the production image against a throwaway PostgreSQL and check /api/health/
	./scripts/smoke-image.sh $(IMAGE) $(REVISION)

# --- Frontend ---------------------------------------------------------------

frontend-install: ## Install frontend deps exactly as in package-lock.json
	$(FRONTEND) ci
	$(OPENAPI_TOOL) ci

frontend-dev: ## Start the Vite dev server (http://localhost:5173)
	$(FRONTEND) run dev

frontend-check: ## Check API types are up to date, then lint, format and type check
	$(FRONTEND) run check

frontend-test: ## Run the frontend test suite (Vitest)
	$(FRONTEND) test

frontend-build: ## Build the SPA into frontend/dist (the same files for every environment)
	$(FRONTEND) run build

spa-files: ## Add config.json and _headers for one API to a build (SPA_DIR, API_BASE_URL)
	node frontend/deploy/writeDeployFiles.ts "$(SPA_DIR)" "$(API_BASE_URL)"

# --- Infrastructure ---------------------------------------------------------

infra-install: ## Install the Railway IaC tool exactly as in its package-lock.json
	$(INFRA_RAILWAY) ci --ignore-scripts

infra-check: ## Type-check the Railway infrastructure code (infra/railway/railway.ts)
	$(INFRA_RAILWAY) run typecheck

# --ignore-scripts: no install script runs. Wrangler's binaries (workerd, esbuild) still come
# from the lockfile, integrity-checked; workerd's script would download one unchecked if its
# platform package were missing (ADR 0007).
cloudflare-install: ## Install Wrangler exactly as in infra/cloudflare/package-lock.json
	$(INFRA_CLOUDFLARE) ci --ignore-scripts

# Where `make railway-cli` installs the CLI. CI passes a folder of its own.
RAILWAY_CLI_DIR ?= $(HOME)/.local/bin

railway-cli: ## Install the pinned Railway CLI (SHA-256 checked) into RAILWAY_CLI_DIR
	./scripts/install-railway-cli.sh $(RAILWAY_CLI_DIR)

# Deploys an image CI published and attested on main (ADR 0007), for example:
#   make deploy DEPLOY_ENV=staging IMAGE_DIGEST=sha256:<64 hex> REVISION=<main commit>
# Needs RAILWAY_TOKEN, that environment's project token, and gh signed in. Quoted, so a
# missing value reaches the script as empty and fails with its usage line.
deploy: ## Deploy a CI-attested image to Railway (DEPLOY_ENV, IMAGE_DIGEST, REVISION)
	./scripts/deploy-railway.sh "$(DEPLOY_ENV)" "$(IMAGE_DIGEST)" "$(REVISION)"

# Deploys an SPA build archive CI attested on main to Cloudflare (ADR 0007). Needs
# CLOUDFLARE_API_TOKEN, that environment's account token, gh signed in and make cloudflare-install.
deploy-spa: ## Deploy a CI-attested SPA build to Cloudflare (DEPLOY_ENV, SPA_ARCHIVE, REVISION)
	./scripts/deploy-spa.sh "$(DEPLOY_ENV)" "$(SPA_ARCHIVE)" "$(REVISION)"
