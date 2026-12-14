# ADR 0007: Deployment and environments

- **Status:** Proposed
- **Date:** 2026-11-26
- **Amended:** 2026-11-27 (step 5h: image registry, region check, uptime); 2026-12-02 (step 5i:
  Neon connections, TLS, owner role); 2026-12-03 (step 5j: Railway configuration, pre-deploy,
  health check, access log; then the first apply to staging, with its evidence); 2026-12-10
  (PR B: the deploy script and the `deploy staging` job, with their evidence); 2026-12-10 (step 5k:
  production bootstrap and the `deploy production` job, with their evidence); 2026-12-10 (deploys
  move to the Deploy workflow, ADR 0006); 2026-12-10 (step 5l: the SPA on Cloudflare Workers
  static assets, with its evidence); 2026-12-11 (staging moves to its own domain,
  `accrubook-staging.com`, ADR 0008)
- **Related:** ADR 0002 (hosting), ADR 0003 (sync Django), ADR 0005 (frontend, isolated tools),
  ADR 0006 (CI and quality gates)
- **Spike:** Railway project `accrubook-spike`, deleted after the spike

## Context

Slice 0 ends with the API, the database and the SPA running on the internet. ADR 0002 chose
Railway (API), Neon (PostgreSQL) and Cloudflare (SPA). This ADR decides how we deploy to them.
Six facts, checked against the providers' documentation on 2026-11-26, shaped the decisions:

1. **Railway Config as Code is deprecated.** `railway.toml` / `railway.json` stop being read on
   2026-12-01. The replacement is Infrastructure as Code: a TypeScript file applied with
   `railway config plan` / `apply`.
2. **Railway has no "promote this deployment" feature.** "Deploy Latest Commit" deploys the head
   of the branch, which may not be the commit that was tested in staging.
3. **Railway runs health checks only during a deploy**, from the host `healthcheck.railway.app`,
   and runs the pre-deploy command in a separate container whose files are not kept.
4. **Neon's pooler uses PgBouncer in transaction mode.** Session-level `SET`, `LISTEN/NOTIFY`
   and server-side cursors do not work through it; migrations must use the direct endpoint.
5. **Neon roles created in the console belong to `neon_superuser`, which has `BYPASSRLS`.**
   An application connecting with such a role ignores row-level security.
6. **A Cloudflare Pages apex domain requires the zone on Cloudflare.** The registrar
   (Vercel) can stay; only the nameservers move.

A spike on Railway (project `accrubook-spike`) added six more facts:

7. **A prebuilt image can be promoted.** The same image was deployed to a second environment
   without Railway rebuilding it.
8. **`railway config plan` ignores region changes.** A service's region is fixed when the
   service is created; editing it in `railway.ts` shows no change in the plan.
9. **The Free plan forces serverless.** Every service sleeps when idle. On Hobby,
   `sleepApplication` can be set per environment.
10. **The SDK file is an ES module.** `infra/railway/package.json` needs `"type": "module"`, and
    any machine that runs the Railway CLI with it needs Node.
11. **Variables managed in Railway need `preserve()`.** A variable set in Railway, not in
    `railway.ts`, must still be declared in the file with `preserve()`.
12. **Containers see the host's CPUs.** Inside a Railway container the CPU count is 48, so a
    value derived from it scales with the host, not with the service.

Step 5h (image registry) added two more:

13. **Private registry pulls need Railway Pro.** Railway's docs: "Private Docker registry
    deployments require the Pro plan", with a classic personal access token for GHCR. Hobby
    can pull public images only.
14. **A package that a workflow creates in a public repository starts public.** A public package
    can never be made private again; it can only be deleted (while no version has more than
    5,000 downloads).

Step 5i (Neon) added four more, checked from the production image against Neon staging:

15. **psycopg's binary wheel does not find the system CA bundle.** `psycopg[binary]` 3.3.9 bundles
    libpq 18.0.6 and its own OpenSSL, which looks for trusted CAs in `/usr/lib/psycopg-openssl`, a
    folder the image does not have. With `sslrootcert=system`, `verify-full` fails until
    `SSL_CERT_FILE` points to Debian's bundle; with an empty CA file it fails again (negative
    control).
16. **Neon's owner role has `BYPASSRLS` itself.** `neondb_owner` has `rolbypassrls`,
    `rolcreaterole`, `rolcreatedb` and `rolreplication`, is not a superuser, and is a member of
    `neon_superuser` (refines fact 5).
17. **Neon's console connection strings use `sslmode=require`.** It encrypts but does not verify
    the server: with it, a connection succeeded even with an empty CA file.
18. **Neon Free limits.** Scale to zero after 5 minutes cannot be disabled; each project gets 100
    CU-hours a month; a suspended compute wakes in "a few hundred milliseconds".

Step 5j added ten more, from Railway's documentation and the source of its SDK (3.17.0) and CLI
(5.75.0), checked on 2026-12-03:

19. **Railway's US East (Virginia) region is `us-east4-eqdc4a`.** `iad` exists only as a bucket
    region in the SDK. Railway's docs also say a service's region "can be changed at any time" in
    the dashboard; fact 8, from the spike, is about `railway config plan`.
20. **The CLI reads `.railway/railway.ts` unless `--file` names another file.**
21. **The npm package `@railway/cli` does not contain the CLI.** Its install script downloads the
    binary from the GitHub release without checking it. GitHub lists a SHA-256 digest for every
    release asset.
22. **The pre-deploy command runs in a separate container with the service's variables.** A
    non-zero exit stops the deploy, and there is no time limit unless one is set. The docs do not
    say whether a shell runs the command or which directory it starts in.
23. **Health checks wait 300 seconds by default** and use the `PORT` that Railway injects. The docs
    do not say whether they send `X-Forwarded-Proto`.
24. **The first request to a sleeping service may get a 502.**
25. **Variables can reference others with `${{ NAME }}`**, and `RAILWAY_PUBLIC_DOMAIN` holds the
    service's generated domain. The docs show such references only across services.
26. **The CLI updates itself.** It downloads the latest release in the background and swaps it in
    on a later command, checking only that the binary matches the platform, not a checksum. It
    does not do this in CI, with `RAILWAY_NO_AUTO_UPDATE=1`, or after `railway autoupdate disable`.
27. **`railway config` does not manage domains in 5.75.0.** The SDK turns `domains` into custom
    domains, and the CLI leaves all domains out of the plan. A generated `*.up.railway.app`
    domain is created with `railway domain`.
28. **A plan shows no details for a new resource, even with `--verbose`.** `--json` prints the
    configuration Railway would build (`desiredGraph`), with variable values redacted.

The first apply to staging, on 2026-12-03 with CLI 5.75.0 and image
`sha256:1a66fd55fba2bfe85805cc1822d1846e674714f6766e1f064f91cfc41dff1b21`, added nine more, each
from a deployment record, Railway's logs or a request:

29. **Railway resolves `${{RAILWAY_PUBLIC_DOMAIN}}` within the same service** (refines fact 25).
    The variable exists only once `railway domain` has created the domain; requests with that
    `Host` reached Django instead of failing `ALLOWED_HOSTS`.
30. **The health check sends neither `X-Forwarded-Proto` nor `X-Real-IP`.** Its access-log line
    has the user agent `RailwayHealthCheck/1.0` and `"-"` for both headers (answers fact 23).
31. **Railway's edge redirects plain HTTP to HTTPS** with a 301 before the app sees the request,
    even on `/api/health/`, which Django exempts from its own redirect.
32. **Railway overwrites a client-sent `X-Real-IP` and `X-Forwarded-Proto`.** A request with
    `X-Real-IP: 203.0.113.7` and `X-Forwarded-Proto: http` reached gunicorn with the client's
    real address and `https`. The same request sent straight to the image, with no proxy, logged
    `203.0.113.7` and `http` (negative control). `X-Forwarded-For` was not checked; the app does
    not read it.
33. **The pre-deploy runs in its own container.** Within one deployment, DNS logs show one
    instance resolving Neon's direct host before gunicorn starts, and the app's instance resolving
    the `-pooler` host. A failed pre-deploy names the script and line in the deploy logs
    (`/app/bin/predeploy: 12: … DATABASE_DIRECT_URL is required …`), and the deployment ends
    `FAILED`.
34. **The deployment record names the digest it ran.** `meta.image` holds the reference and
    `meta.imageDigest` the resolved digest. Other fields are undocumented and can mislead:
    `runtimePick.failureStage` said `build` for a deploy that failed in its pre-deploy.
35. **`preserve()` keeps variables set outside the file** (fact 11, with CLI 5.75.0). After the
    secrets were set with `railway variable set`, `plan --detailed-exit-code` printed "already up
    to date" and exited 0. `--skip-deploys` set them without a deploy, and `railway domain` did
    not start one either.
36. **Health check results are in the build logs; container output is in the deploy logs.**
    `railway logs --build` and `--deployment` read one or the other. Without a deployment ID they
    show the latest successful deployment; `--latest` includes failed ones.
37. **`railway autoupdate status` does not describe the binary.** With auto-update disabled, it
    reported "Installed version: v5.77.1 (active on next command)" while the binary on disk was
    byte-identical to the 5.75.0 release asset. The binary's SHA-256 is the check.

PR B (the deploy script and the `deploy staging` job) added five more, checked on 2026-12-10 with
CLI 5.75.0 and SDK 3.17.0:

38. **The CLI refuses a project token for another environment.** With the staging project token,
    `railway config plan --environment staging --detailed-exit-code` printed "Your Railway
    configuration is already up to date" and exited 0. The same command with `--environment
    production` printed "This token is scoped to staging; it cannot target production." and
    exited 1, before evaluating `railway.ts` (negative control). The message is built into the CLI
    binary, so this proves a client-side refusal. Whether Railway's API refuses a direct request
    with that token is not verified yet.
39. **The SDK finds the CLI through `$_`.** Before evaluating `railway.ts`, SDK 3.17.0 runs
    `$_ --version` and requires CLI 5.42.1 or newer. bash sets `$_` to the program it starts, so
    `env -u NAME railway …` makes the SDK read the version of `env` and fail with "requires Railway
    CLI 5.42.1 or newer". Run `railway` directly; to drop a variable, `unset` it in a subshell.
40. **A healthy service that sleeps reports `SLEEPING`.** Staging deployment `38e404c6` runs
    `sha256:336c6e35826dcd3f3f2461823433339b466ed1475b3cbd6d87552877b619612f` with status
    `SLEEPING`; Railway also reports statuses its docs do not list (`INITIALIZING`). The deploy
    script accepts `SUCCESS` or `SLEEPING` for the expected digest, fails on `FAILED`, `CRASHED`,
    `REMOVED` or `SKIPPED`, and keeps waiting on anything else.
41. **What staging runs is what CI built on `main`.** `gh attestation verify` with the deploy
    script's flags passed for that digest: built by `.github/workflows/ci.yml` on
    `refs/heads/main` from commit `965b988c3661d57d48c68826cc50cff6c9cfe2a2`, on a GitHub-hosted
    runner.
42. **A GitHub environment's branch policy stops a job before any step runs.** The `staging`
    environment allows the `main` branch only. A throwaway pull request (#38) that ran
    `deploy staging` got a failed job with zero steps (run 48404032627), so `RAILWAY_TOKEN` never
    reached it. Read back from GitHub's API on 2026-12-10: `can_admins_bypass: false` and one
    custom branch policy, `main`, so an administrator cannot skip the policy either.

Step 5k (production) added six more, checked on 2026-12-10 with CLI 5.75.0 and SDK 3.20.1:

43. **A deployment that fails before it runs records no digest.** The first production deployment
    (`4171c197`) failed in the pre-deploy ("DATABASE_DIRECT_URL is required"), as planned. Its
    record has `meta.image` (the reference with `@sha256:…`) but no `meta.imageDigest`; the
    successful one after it (`d954139c`) has both. The deploy script matches either field, so a
    failed migration fails the deploy at once instead of at the time limit.
44. **Reading attestations needs no permission on a public repository.** Two jobs in a throwaway
    pull request (#41, run 48643556275) ran the deploy script's `gh attestation verify` with
    `contents: read` only and with `attestations: read` added: both passed.
45. **The `production` environment refuses a pull request and waits for a person.** Read back
    from GitHub's API: a `required_reviewers` rule with one reviewer, `prevent_self_review: false`,
    `can_admins_bypass: false`, and a branch policy for `main` only. A job in #41 that used the
    environment failed with zero steps: "Branch "refs/pull/41/merge" is not allowed to deploy to
    production due to environment protection rules."
46. **The deployment record holds the region in `multiRegionConfig`.** In
    `meta.serviceManifest.deploy`, `region` is `null` and `multiRegionConfig` is
    `{"us-east4-eqdc4a": {"numReplicas": 1}}`, in production and staging alike.
47. **What production runs is what CI built on `main`.** Production deployment `d954139c` runs
    `sha256:ddc808db693bb64cdbc17e2e932b8acd133a2a7b1b0d80c3e9d97185595dcc2b` with status
    `SUCCESS`; `gh attestation verify` with the deploy script's flags passed for that digest (commit
    `bb7dd4670c9ff5a10b9cf522c530f41dde837495`). On its public domain, `/api/health/` reports the
    database ok, `/api/docs/` and `/api/schema/` return 404 (200 on staging), and plain HTTP gets a
    301 to HTTPS.
48. **Railway's API refuses a project token for another environment** (completes fact 38). Sent
    straight to `https://backboard.railway.com/graphql/v2` with the `Project-Access-Token` header,
    the staging token's `projectToken` query returned the staging environment, and
    `environment(id:)` returned it by name (control). The same query for the production
    environment returned "Not Authorized" with `data: null`. Only reads were tried: a write to
    production was not attempted on purpose.
49. **A rejected approval turns the CI badge red.** The first `deploy production` on `main` (run
    48645960467) waited for a reviewer and was rejected, because the image carried a uv release
    still inside the 7-day cooldown. Every other job that ran in that run passed, but it concluded
    `failure`, and the README badge (`ci.yml/badge.svg?branch=main`) served "CI - failing". The
    same run proves the approval gate: production did not change. The API's record of that run
    has `event: push`, `head_branch: main`, `head_sha` and `head_repository`, the fields the
    Deploy workflow checks.

Step 5l (the SPA) added four more, checked on 2026-12-10 with Wrangler 4.171.0:

50. **A Workers deploy permission covers a whole Cloudflare account.** "Workers Scripts: Edit" is
    an account-level permission: a token that holds it can change every Worker in the account.
    So staging and production each get their own Cloudflare account, as they each get their own
    Neon project.
51. **A Cloudflare API token reaches only the account it names.** Each environment's token, with
    "Workers Scripts: Edit" on its own account only, listed that account's Workers
    (`success: true`) and was refused by the other account (`success: false`, error `10000`),
    in both directions. The tokens went straight from a hidden prompt to the request headers and
    to `gh secret set`, never to disk.
52. **Wrangler needs no install scripts.** Of its dependencies, only `workerd`, `esbuild` and
    `fsevents` have one. `workerd`'s script is a fallback that downloads a binary without checking
    it (`esbuild`'s fallback checks a SHA-256). With `npm ci --ignore-scripts`, the platform
    binaries come from the lockfile, with integrity hashes, and `wrangler deploy --dry-run` reads
    the build. All 133 locked versions were published before the 7-day cooldown cutoff.
53. **The Vite build has no inline script or style.** Its `index.html` loads one module script and
    one stylesheet from `/assets/`, so the CSP can be `script-src 'self'` and `style-src 'self'`
    without `'unsafe-inline'`.

## Decision

### Two environments: staging and production

| Layer    | Staging                          | Production                 |
| -------- | -------------------------------- | -------------------------- |
| SPA      | `accrubook-staging.com`          | `accrubook.com`            |
| API      | `api.accrubook-staging.com`      | `api.accrubook.com`        |
| Railway  | environment `staging`            | environment `production`   |
| Neon     | project `accrubook-staging`      | project `accrubook-prod`   |
| Database | PostgreSQL 17                    | PostgreSQL 17              |
| Region   | US East (Virginia)               | US East (Virginia)         |
| Sleep    | on                               | off                        |

- Both environments run the same code and image; they differ only in environment variables
  (`config/env.py`). There is no environment branch: everything ships from `main`.
- Staging and production use **separate Neon projects**, so they have separate credentials and
  separate compute quotas. A leaked staging credential cannot reach production data.
- PostgreSQL 17 matches local development and CI. Neon defaults to 18; a major upgrade stays a
  deliberate, separate change.
- Railway and Neon run in the same region to keep query latency low. Neon regions cannot be
  changed after creation.
- Each Railway service gets its region when it is created, because `railway config plan` ignores
  region changes (fact 8). For go-live, the region is checked by hand when each service is
  created and recorded in that pull request. A CI check that reads it from the deployment record
  replaces the manual check later (#17).
- Sleep is explicit per environment (fact 9): `sleepApplication` is `false` in production and
  `true` in staging. Production needs the Hobby plan, because Free forces every service to sleep.
- Until DNS moves to Cloudflare, each environment answers on its generated domain: staging on
  `https://api-staging-35e97a35.up.railway.app`, production on
  `https://api-production-b56116b0.up.railway.app`. Both regions, `us-east4-eqdc4a`, were checked
  in the deployment record when each service was created (2026-12-03 and 2026-12-10; fact 46).
- Production was bootstrapped by hand, once, like staging: the first `apply` with a personal
  `railway login` (no production token on disk), then the secrets, the domain and a redeploy.
  It started from the image of commit `bb7dd46`, the last one before the uv 0.13.14 update, which
  was still inside Dependabot's 7-day cooldown (fact 47).

### Build once, promote the same image

1. A pull request merges to `main` only with CI green (ADR 0006).
2. On `main`, CI builds the production backend image once, smoke-tests it (`make smoke-image`:
   gunicorn, production settings, a real PostgreSQL) and pushes that same image to GitHub
   Container Registry, tagged with the full commit SHA and labeled with its source and revision.
   It records the registry digest and signs a build provenance attestation for it. Pull requests
   run the same build and smoke test without pushing.
3. When that CI run succeeds, the Deploy workflow (`deploy.yml`) starts and deploys the image to
   staging automatically: `resolve image` reads the digest CI recorded, and `deploy staging` runs
   `make deploy` with it (see "Deploy script"). Deploys sit outside CI so that the CI badge reports
   code quality only, and a pending approval never holds CI (ADR 0006, fact 49).
4. After `deploy staging` succeeds, the `deploy production` job deploys **the same image
   digest** with `make deploy`. It runs in the GitHub environment `production`, which allows
   `main` only and waits for a required reviewer, with no admin bypass (fact 45). Nothing is
   rebuilt for production.

Rollback means deploying a previous digest. This is only safe because of the next rule.

### Image registry

- The image is `ghcr.io/oscaralfaguz47/accrubook/backend`, a **public** package (fact 14), so
  Railway Hobby pulls it without credentials (fact 13). The repository is public, so the image
  exposes no code that is not public already, and it contains no secrets.
- Only the `publish image` job, which runs on `main` only, has `packages: write`. Pull request
  jobs build and test with read-only permissions.
- Deploys reference the digest, never a tag. There is no moving tag such as `latest` or `main`:
  Railway watches image tags and offers (or, with automatic updates, applies) a redeploy when
  a tag's digest changes.
- Before deploying a digest anywhere, the deploy script verifies its attestation with
  `gh attestation verify --source-ref refs/heads/main --source-digest <commit>
  --signer-workflow oscaralfaguz47/accrubook/.github/workflows/ci.yml
  --deny-self-hosted-runners`. An image built from a pull request, from another commit, by
  another workflow or on a self-hosted runner is refused before Railway is contacted. The
  repository, image and workflow are fixed in the script, never read from the environment.
- If the repository becomes private: publish to a new private package, give Railway (Pro) a
  read-only token, and delete the public package.

### Migrations

- `python manage.py migrate` runs as Railway's **pre-deploy command**, after the build and before
  the new version takes traffic. If it fails, the deployment stops and the old version keeps
  serving.
- Migrations must be **backward compatible** (expand/contract): the old version keeps serving
  traffic against the migrated schema while the new one starts, and during a rollback.
- Migrations connect through Neon's **direct** endpoint; the application uses the **pooled**
  endpoint. Settings read one variable, `DATABASE_URL`: the process that runs `migrate` gets the
  direct URL in it. Step 5i ran `migrate` this way on staging from the production image, and a
  second run applied nothing.
- The pre-deploy command is `backend/bin/predeploy` (`/app/bin/predeploy` in the image). It copies
  `DATABASE_DIRECT_URL` into `DATABASE_URL` for its own process only and refuses to run without
  it, so it never migrates through the pooler. It needs no shell syntax and no working directory
  from Railway (fact 22). The image smoke test checks the refusal, a migration while
  `DATABASE_URL` points to a host that cannot resolve, and a second run that applies nothing.
  `migrate` prints plain text, not JSON: command output, not application logs.

### Database connections

- TLS with `sslmode=verify-full` on every connection. URLs end with
  `sslmode=verify-full&sslrootcert=system&channel_binding=require`; with `sslrootcert=system`,
  libpq rejects any weaker mode. The image sets `SSL_CERT_FILE` to Debian's CA bundle (fact 15),
  and the image smoke test fails without it.
- Through the pooler: `disable_server_side_cursors=True`; `conn_max_age` (60 seconds) stays below
  Neon's 5-minute scale-to-zero window; `conn_health_checks=True`; `connect_timeout` is 10
  seconds. They are set in `settings.py`, not in the URL, and each one has a test.
- Tenant context (Slice 1) is set with transaction-local settings (`SET LOCAL`), never with
  session-level `SET`, so it cannot leak to another tenant through a reused connection.
- Roles (implemented in Slice 1, with RLS): an owner role runs migrations; the application
  connects with a role created in SQL, without `BYPASSRLS`. The owner role has `BYPASSRLS`
  itself (fact 16), so the application never connects with it.

### Railway configuration as code

- The Railway project is described in `infra/railway/railway.ts` and applied with the Railway
  CLI. The SDK is an isolated tool with its own `package.json` and lockfile (same pattern as
  ADR 0005).
- `infra/railway/package.json` declares `"type": "module"` (fact 10). The CI job that runs
  `railway config plan` / `apply` sets up Node itself; jobs do not share machines.
- The Railway CLI is pinned to an exact version (5.75.0), in CI and in `CONTRIBUTING.md`.
- Secrets never appear in the file: they are set in Railway per environment. Every variable
  managed in Railway, secret or not, is declared with `preserve()` (fact 11). CI authenticates
  with project tokens scoped to one environment, stored as GitHub environment secrets.
- One file, `infra/railway/railway.ts`, passed with `--file` (fact 20), describes both
  environments: `ctx.isEnvironment()` switches only sleep and API docs, and an unknown environment
  throws. The SDK is pinned exactly, and `make check` type-checks the file (ADR 0006).
- The image comes from `ACCRUBOOK_IMAGE`, which must be
  `ghcr.io/oscaralfaguz47/accrubook/backend@sha256:<digest>`: a tag throws before Railway is
  contacted. Image auto-updates are disabled, so only an apply changes what runs.
- The CLI is installed from its GitHub release and checked against GitHub's SHA-256 digest, never
  from npm (fact 21).
- The service is created with `replicas: { "us-east4-eqdc4a": 1 }` (fact 19).
- `PORT` is fixed at 8000, the Dockerfile's default, so the domain and the health check target a
  known port. Each environment's domain is created once, outside IaC (fact 27):
  `railway domain --service api --environment <env> --port 8000`. `DJANGO_ALLOWED_HOSTS` picks it
  up on the next deploy.
- The first `apply` creates the service before its secrets exist, so its first deploy fails in the
  pre-deploy ("DATABASE_DIRECT_URL is required"). It deploys once the secrets are set in Railway.
  On staging, that failure was the negative control (fact 33).
- Secrets are set per environment with `railway variable set <NAME> --stdin --skip-deploys`, the
  value piped from a local file or generated in the pipe, so it never appears on a command line,
  on screen or in the shell history. `DJANGO_SECRET_KEY` comes from `secrets.token_urlsafe(50)`
  and is kept nowhere else: if it is lost, a new one replaces it.
- Health check: `/api/health/` (readiness, checks the database), 120-second timeout.
  `DJANGO_ALLOWED_HOSTS` is `${{RAILWAY_PUBLIC_DOMAIN}},healthcheck.railway.app`. The health path
  is exempt from the HTTPS redirect (`SECURE_REDIRECT_EXEMPT`): the check arrives without
  `X-Forwarded-Proto` (fact 30), so a 301 would fail every deploy. It sets no cookies and returns
  no private data. Public clients still get HTTPS, because Railway's edge redirects plain HTTP
  (fact 31).

### Deploy script

- `scripts/deploy-railway.sh <environment> <digest> <commit>` (`make deploy`) is the only way an
  image reaches Railway, from CI or from a laptop. In order, it:
  1. refuses an unknown environment, a malformed digest or commit, a missing `RAILWAY_TOKEN` and
     any `RAILWAY_API_TOKEN` (an account or workspace token reaches every environment);
  2. verifies the attestation (see "Image registry");
  3. runs `railway config plan --detailed-exit-code` and applies only when it reports changes,
     never with `--confirm-destructive`, so a plan that removes a service or variable stops for a
     person;
  4. waits until the newest deployment of `api` runs that digest (fact 40), and fails at once if
     that deployment failed before it ran (fact 43);
  5. checks `/api/health/` on the environment's public domain over HTTPS, retrying because a
     sleeping service may answer 502 first (fact 24).
- Each environment's health URL is fixed in the script, because `railway config` does not manage
  domains (fact 27).
- The Railway CLI is installed with `scripts/install-railway-cli.sh` (`make railway-cli`): release
  5.75.0 for Linux x86_64, checked against its SHA-256 and its reported version before it is
  installed. Any failed check installs nothing.
- In GitHub Actions, only the `deploy staging` and `deploy production` jobs of the Deploy
  workflow run it, after a successful CI run for a push to `main`, each in the GitHub environment
  of the same name. They pass the commit that CI run tested (`workflow_run.head_sha`), never the
  newest `main`, so the attestation's `--source-digest` matches even when another merge lands
  during a deploy. Both environments allow the `main` branch only (facts 42
  and 45) and hold a project token scoped to that environment as `RAILWAY_TOKEN`. The production
  token exists only in GitHub. Both jobs keep `attestations: read`: public repositories do not
  need it (fact 44), but it names what the job reads and keeps working if the repository becomes
  private.
- Rollback is a revert on `main`: it goes through CI, staging and approval like any change.
  Expand/contract migrations (see "Migrations") keep the previous code working on the migrated
  schema.

### Application server

- gunicorn runs a fixed number of workers, set explicitly per environment. It is never derived
  from the CPU count, because containers see the host's 48 CPUs (fact 12).

### Static files

- WhiteNoise serves the Django admin's static files from gunicorn, with
  `CompressedManifestStaticFilesStorage` (hashed names, cached forever, gzip).
- `collectstatic` runs at image build time, so the image is complete and immutable.
- Swagger UI and the schema endpoint are disabled unless an environment variable enables them
  (local and staging). Where enabled, the Swagger UI version is pinned instead of `@latest`.

### Django production hardening

- `python manage.py check --deploy` must pass with production-like settings.
- HTTPS is enforced (HSTS, secure cookies). Railway terminates TLS, so Django trusts the
  forwarded protocol header only from Railway's proxy, which overwrites a client-sent value
  (fact 32).
- gunicorn's access log adds the `X-Real-IP` and `X-Forwarded-Proto` request headers, so the logs
  show what reached the app, for example a client-sent value the proxy failed to overwrite.

### SPA

- The SPA is an assets-only **Cloudflare Worker** (Workers static assets), configured in
  `infra/cloudflare/wrangler.jsonc`: no server code, `not_found_handling:
  "single-page-application"` (a deep link gets `index.html`), and `_headers` for the response
  headers. Each environment is its own Worker in its own Cloudflare account (fact 50):
  `accrubook-staging` and `accrubook`. Until DNS moves, they answer on `workers.dev`:
  `https://accrubook-staging.accrubook-staging.workers.dev` and
  `https://accrubook.accrubook.workers.dev`.
- **Build once, like the image.** CI's `SPA build` job builds `frontend/dist` once, for every
  environment, and archives it (`spa.tar.gz`). On `main`, `attest SPA` signs the archive's
  provenance in a separate job that installs nothing and runs no project code, so no package's
  install script runs with the right to sign. Nothing environment-specific is built in: the app
  reads its API URL from `/config.json` at start (ADR 0005).
- `scripts/deploy-spa.sh <environment> <archive> <commit>` (`make deploy-spa`) is the only way a
  build reaches Cloudflare. In order, it:
  1. refuses an unknown environment, a malformed commit, a missing `CLOUDFLARE_API_TOKEN`, and a
     Global API Key (`CLOUDFLARE_API_KEY` or `CLOUDFLARE_EMAIL`), which reaches every account;
  2. verifies the archive's attestation with the same flags as the image (`ci.yml` on `main`
     from this commit, GitHub-hosted runner);
  3. extracts it and writes that environment's `config.json` and `_headers`
     (`frontend/deploy/`), refusing a build with no top-level `index.html` or one that already
     holds either file;
  4. runs `wrangler deploy` with the account ID fixed in the script and the commit as the
     version tag;
  5. checks the live site, retrying for up to 5 minutes: `config.json` names the API, `/` and a
     deep link send the exact CSP, framing is refused, `config.json` is never cached, the API's
     CORS allows the site's origin and refuses a look-alike.
- The account ID, site URL and API URL of each environment are fixed in the script: they are
  trust anchors, like the image's repository and signer workflow.
- The deploy jobs of the Deploy workflow run it right after `make deploy`, in the same job and
  GitHub environment, so the SPA never reaches an environment whose API failed its deploy, and
  the API's new CORS origin is live before the SPA's CORS check. `resolve image` uploads the
  archive again to the Deploy run, kept 30 days, so a production approval that waits does not
  depend on CI's 7-day artifact. Each environment holds its own token as `CLOUDFLARE_API_TOKEN`:
  "Workers Scripts: Edit" on that environment's account only (fact 51), and nothing else.
- Headers (`_headers`): a CSP that allows scripts, styles and fonts from the site only and
  connections to the site and that environment's API only (`connect-src`), no framing, no
  plugins, no `<base>`; HSTS for one year; `nosniff`; `strict-origin-when-cross-origin`;
  `Cross-Origin-Opener-Policy: same-origin`; a Permissions-Policy that turns off the camera,
  microphone, geolocation, payment and USB. Hashed files in `/assets/` are cached for a year;
  `config.json` is `no-store`, so a changed API URL applies on the next page load.
- CORS: each API allows exactly its own SPA's origin (`CORS_ALLOWED_ORIGINS` in
  `infra/railway/railway.ts`). The API also accepts `CORS_ALLOWED_ORIGIN_REGEXES` for future
  previews: each pattern must start with `^https://` and end with `$`, or the app refuses to
  start, because Django CORS matches from the start of the origin only. Production sets no
  pattern, and staging sets none while previews are off.
- **No preview deployments yet** (`preview_urls: false`). Previews need a build that runs
  pull-request code without secrets, kept apart from the deploy that holds a token; they will
  point to staging only.
- Wrangler is an isolated Node tool, `infra/cloudflare/`, installed with `npm ci
  --ignore-scripts` (`make cloudflare-install`, fact 52) and updated by Dependabot with the
  7-day cooldown. It only runs in the deploy jobs.

### DNS

- Each domain's zone is on **Cloudflare (Free plan)**, in the account of its environment:
  `accrubook.com` in the production account, `accrubook-staging.com` in the staging account
  (ADR 0008, "Prerequisite: custom domains"). For `accrubook.com`, Vercel stays the registrar;
  only the nameservers move. The API records are
  **DNS only**, so Railway terminates TLS with its own certificate. Proxying through Cloudflare
  would require weakening the origin certificate check ("Full" instead of "Full (strict)").

## Alternatives considered

- **Production only:** cheaper, but every migration would meet the real database first in
  production.
- **Staging as a Neon branch of the production project:** shares the compute quota and the
  roles with production.
- **Railway dashboard configuration:** fast, but not reviewed in pull requests and not
  reproducible.
- **"Deploy Latest Commit" for production:** simpler, but production could get a commit that
  never ran in staging.
- **Cloudflare Pages for the SPA** (the first choice of this ADR): with its Git integration,
  Cloudflare builds each environment on its own machines from `VITE_*` variables, so the files
  that reach production would be neither the files CI tested nor attested. Direct upload from CI
  avoids that, but Cloudflare recommends Workers for new projects, and Workers static assets
  covers everything the SPA needs (SPA fallback, `_headers`).
- **Build-time API URL (`VITE_API_BASE_URL`):** one build per environment, so staging would test
  different files from the ones production gets. A runtime `config.json` keeps one build.
- **One Cloudflare account with a token per Worker:** Workers deploy permissions cover the whole
  account (fact 50), so a leaked staging token could change production.
- **Object storage for static files:** more moving parts and credentials for a few admin files.
- **Private repository:** on GitHub Free, a personal private repository has no required reviewers
  or environment secrets, cannot give read-only access to a collaborator, and its image would need
  a private package that Railway pulls only on Pro.

## Consequences

**Positive**

- What runs in production is provably what passed CI and staging.
- Infrastructure changes are reviewed in pull requests like code.
- Staging is isolated from production, including credentials.

**Negative / trade-offs**

- Cost: Railway Hobby is $5/month including $5 of usage, and production requires it (fact 9).
  The estimate of $5–6/month assumed two always-on services; with staging asleep when idle it
  is an upper bound. Neon Free and Cloudflare Free cost $0.
- Staging sleeps when idle, so its first request after a quiet period waits for it to wake.
- `railway config plan` does not catch a wrong region (fact 8). Until the CI check exists (#17),
  only the manual check at service creation does.
- Railway runs health checks only during a deploy (fact 3). Until an external uptime monitor
  exists (#16), nothing reports that production is down.
- The image package is public for good (fact 14); going private means a new package.
- Neon Free compute scales to zero after 5 minutes; the first query after that takes a few
  hundred milliseconds. Free projects have no IP allow list. Each project gets 100 CU-hours a
  month (fact 18): an uptime monitor that queries the database keeps the compute awake, so the
  monitor in #16 must account for it.
- Expand/contract migrations take two deploys for a destructive schema change.
- Two more isolated Node tools (`infra/railway/`, `infra/cloudflare/`) to keep updated with
  Dependabot.
- Two Cloudflare accounts, each with its own token to rotate (CONTRIBUTING).
- No pull request previews yet: frontend changes are first seen on staging, after the merge.
- The SPA goes to production only with an approved `deploy production`, together with the API
  image of the same commit.
- Hobby keeps 7 days of logs.
- Throttle counters live in each gunicorn worker's memory: limits are approximate (up to one
  counter per worker) and reset on deploy. Revisit with a shared cache in Slice 1.
- The access log holds client IP addresses, which are personal data; Hobby keeps logs for 7 days.
- The Railway CLI is upgraded by hand: Dependabot does not update a release pinned by its digest.

## To verify before implementation

- [x] Railway CLI plans `railway.ts` with the SDK installed in `infra/railway/` (spike, fact 10).
- [x] A project token scoped to one environment plans that environment, and the CLI refuses it for
      another one (fact 38).
- [x] Railway's API refuses a project token for another environment (a direct read; fact 48).
- [x] `deploy staging` applies from CI on `main` with the staging project token (run
      48602894051).
- [x] A prebuilt image is promoted to a second environment without a rebuild (spike, fact 7).
- [x] CI pushes the tested image to GHCR, tagged with the commit SHA, and records its digest;
      the registry serves that digest to anonymous clients (PR #23).
- [x] Railway runs an image set by digest in one environment, and that digest is attested on
      `main` (facts 40 and 41).
- [x] CI sets the image by digest on `main` (run 48602894051).
- [x] Whether `gh attestation verify` in CI needs `attestations: read` on a public repository: it
      does not (fact 44).
- [x] Railway accepts an image reference by digest (`image@sha256:…`); the deployment record
      shows the resolved digest (fact 34).
- [x] Where the deployment record holds a service's region: `multiRegionConfig` (fact 46). The CI
      check that reads it is #17.
- [x] How the pre-deploy command receives the direct database URL: `DATABASE_DIRECT_URL`, set in
      Railway and swapped in by `bin/predeploy`; DNS logs show the direct host (fact 33).
- [x] Which forwarded-protocol header Railway sets: `X-Forwarded-Proto: https` (Railway docs,
      "Specs and limits").
- [x] Railway sets `X-Real-IP` to the client address and overwrites a client-sent value
      (staging, with a local negative control; fact 32).
- [x] GitHub environment required reviewers on a public repository with one maintainer: set up and
      read back (fact 45); the first `deploy production` on `main` waited for approval and was
      rejected (run 48645960467, fact 49).
- [x] The Deploy workflow deploys staging after CI succeeds on `main`, and the `staging` branch
      policy accepts its `workflow_run` job (run 48661584694: `resolve image` and
      `deploy staging` passed for commit `fd83a8a`).
- [x] A pull request's CI run never reaches a deploy job (negative control). The PR CI run
      48685601830 (branch `feat/spa-cloudflare-workers`) succeeded and started no Deploy run
      at all: `branches: [main]` filters on the CI run's branch. A fork's branch named `main`
      would pass that filter; the conditions of `resolve image` are there for that case (not
      tested).
- [x] The image trusts Debian's CA bundle for `verify-full`; the bundled libpq is 18.0.6
      (fact 15, PR #25).
- [x] ~~Pages applies preview variables at build time (test build).~~ Obsolete: the SPA reads its
      API URL at runtime and runs on Workers.
- [x] A Cloudflare token for one account is refused by the other, in both directions (fact 51).
- [ ] The Deploy workflow deploys the SPA to staging and every live check passes, including the
      CSP on a deep link (the SPA fallback gets `_headers`) and the CORS refusal of a look-alike
      origin (the merge of this change).
- [ ] The deploy jobs download the archive from their own run without `actions: read` (the merge
      of this change).
- [ ] Production loads the currency list from the production API (the first approved
      `deploy production` of this change).
- [ ] DNSSEC status of `accrubook.com` before changing nameservers.
- [x] `neondb_owner` attributes: `rolbypassrls` is true (fact 16, PR #25).
- [x] Railway resolves `${{RAILWAY_PUBLIC_DOMAIN}}` in the same service's variables (fact 29).
- [x] Whether Railway's health check sends `X-Forwarded-Proto`: it does not (fact 30).
