# 8. Multi-tenancy and authentication

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** Oscar Alfaro
- **Related:** ADR 0003 (sync Django, background jobs), ADR 0004 (API conventions; this ADR
  replaces its "JWT in Slice 1" plan), ADR 0006 (CI), ADR 0007 (environments, database roles,
  DNS)

## Context

Slice 1 turns Accrubook into a multi-tenant application. The vocabulary (tenant, user,
membership, role, tenant settings, active tenant) is defined in `CONTEXT.md`.

Constraints set before the design:

- The tenant of a request always comes from the authenticated identity, never from a request
  argument (URL, query string or body).
- Tenant isolation is proven with negative controls, not assumed.
- A tenant needs a place for its own settings; a later slice adds an "AI enabled" option.
- One person may work for several consultancies.
- Accrubook becomes a self-serve SaaS, but not in Slice 1 (see "Deferred").

Facts that shaped the decision:

1. Neon's owner role, and every role created in the Neon console, has `BYPASSRLS` (ADR 0007,
   facts 5 and 16). An application connected with it ignores row-level security.
2. The application reaches PostgreSQL through PgBouncer in transaction mode (ADR 0007, fact 4):
   a session-level `SET` can reach another client through a reused server connection.
3. Until custom domains exist, the SPA (`*.workers.dev`) and the API (`*.up.railway.app`) are on
   different sites, so a browser treats an API cookie as a third-party cookie and a `SameSite`
   cookie is not sent. With `accrubook.com` and `api.accrubook.com` they are the same site.
4. DRF's `SessionAuthentication` returns no `WWW-Authenticate` challenge, so an unauthenticated
   request gets `403`, not the `401` that ADR 0004 promises for Slice 1 (checked in
   `rest_framework/authentication.py`: it inherits `authenticate_header`, which returns `None`).
5. The project uses Django's default `auth.User`, and its tables already exist in staging and
   production because `django.contrib.admin` is installed. Django recommends a custom user
   model from the start, and changing `AUTH_USER_MODEL` after its tables exist is not supported
   by `makemigrations`.
6. `uuid.uuid7()` is in the standard library from Python 3.14; the project runs Python 3.13.
7. Local development and CI run the `postgres:17-alpine` image from `docker-compose.yml`, and the
   application connects as `POSTGRES_USER`, which that image creates as a superuser. Checked on
   2026-12-11 in the local stack: the application's role has `rolsuper` and `rolbypassrls` both
   true. A superuser bypasses row-level security even with `FORCE ROW LEVEL SECURITY`, so a test
   suite connected as it proves nothing about RLS.

## Decision

### Scope of Slice 1

Slice 1 delivers: tenants, users, memberships with the roles `owner` and `member`, sign-in and
sign-out with Django sessions, an active tenant checked again on every request, row-level
security with an application role without `BYPASSRLS`, tenant settings, and a management command
that creates a tenant with its first owner. Accounts exist only when the operator creates them:
an invite-only demo.

### Tenants, users and memberships

- **Tenant** is the canonical term in code, database and API. The user interface says
  "organization"; no other synonym is used.
- **User** is a global identity: one person, one sign-in, keyed by an email address that is
  unique without regard to case. A custom user model replaces `auth.User` in Slice 1.
- **Membership** `(user, tenant, role, is_active)` links a user to a tenant, unique per
  `(user, tenant)`. A user may have memberships in any number of tenants. Roles in Slice 1:
  `owner` and `member`. A tenant always keeps at least one active owner.
- **Tenant settings** is a separate table, one row per tenant, with typed columns (no JSON
  bag), so each option gets model and database validation. Later options, such as "AI
  enabled", are new columns.
- A management command creates a tenant, its settings and its first owner in one transaction.
  The owner's password is never passed on the command line.

### Authentication: Django sessions, not JWT

- The SPA authenticates with Django's session cookie: `HttpOnly`, `Secure`, `SameSite=Lax`,
  host-only (no `Domain` attribute) and named with the `__Host-` prefix where HTTPS is on.
  Django's CSRF protection applies to every unsafe request; the SPA gets the CSRF token from an
  API endpoint and sends it in a header, and `CSRF_TRUSTED_ORIGINS` lists only the SPA's origin.
- CORS allows credentials for the SPA's exact origin only.
- A session authentication class that sends a `WWW-Authenticate` challenge keeps ADR 0004's
  `401` for unauthenticated requests.
- The session key rotates on sign-in, sign-out, password change and active tenant switch.
  Sessions have an idle and an absolute timeout. A password change ends every other session of
  that user.
- Passwords use Django's default hasher and its password validators. No new dependency.
- Sign-in is throttled per client IP and per email address. Throttle counters move to Django's
  database cache, shared by every worker (closes issue #21), instead of a new service.
- A failed sign-in gives the same answer whether the email or the password was wrong.

### The active tenant

- The active tenant is stored in the server-side session, set only by sign-in or by an explicit
  switch that checks for an active membership.
- On every request, the membership of `(user, active tenant)` is read again and must be active.
  A removed or deactivated member loses access on their next request, without waiting for a
  session to expire.
- Requests never name the tenant. A tenant ID sent in a URL, query string or body is not used to
  scope data.
- Data of another tenant, or of a tenant without an active membership, answers `404`
  (ADR 0004).

### Row-level security from Slice 1

- Every tenant-owned table has a `tenant_id`, `ENABLE ROW LEVEL SECURITY` and
  `FORCE ROW LEVEL SECURITY`, and a policy that matches `tenant_id` to the transaction's tenant
  setting. With no tenant set, the policy matches no rows: it fails closed. Tenant settings is
  the first such table.
- The tenant setting is applied with `SET LOCAL` (transaction-scoped) inside the request's
  transaction, never with a session-level `SET` (fact 2).
- The application connects with a role created in SQL without `BYPASSRLS` and without
  `SUPERUSER`; the owner role runs migrations only, through the direct endpoint (issue #22).
- `User`, `Membership` and the session table are global by design (they are read before a tenant
  is known, for example to list a user's tenants at sign-in) and stay outside RLS. Code and
  tests protect them.
- Amendment (2026-12-14, #59): `Tenant` is global too, for the same reason: listing a user's
  tenants at sign-in needs each tenant's name before any tenant is set, and a policy that
  matched the tenant setting would hide them. It holds no business data, only the name and the
  creation time. The trade-off: the application role can read every tenant's name, so the
  query that lists a user's tenants is the only thing that scopes that list; #61 tests that it
  returns only tenants where the user has an active membership. Tenant settings stays the first
  tenant-owned table under RLS (#62).

### RLS is tested as the application role

- Local development and CI create the same two roles as production: an owner role that runs
  migrations and an application role without `SUPERUSER` and without `BYPASSRLS`. The test
  suite and the running application connect as the application role (fact 7).
- A test fails the suite when the connection's role has `rolsuper` or `rolbypassrls`, so a
  configuration change cannot silently turn the isolation tests into no-ops.
- Amendment (2026-12-14, #58): the application role has no `TRUNCATE` in any environment, the
  test database included, because `TRUNCATE` ignores row-level security. Its privileges live
  in one file, `infra/postgres/app-role-privileges.sql`, used locally, in CI and in Neon. As a
  consequence the suite has no transactional tests (`TransactionTestCase`,
  `django_db(transaction=True)`): Django flushes after them with `TRUNCATE`, through the test
  connection. Granting `TRUNCATE` in the test database only was rejected: the tests would no
  longer run with production's privileges. A guard test fails the suite if the role can
  `TRUNCATE` any table.
- Isolation tests read tenant-owned tables with raw SQL as the application role, without
  Django's filters: no rows with no tenant set, and none of tenant Y's rows with tenant X set.
- Negative control, run when the RLS tests are written and recorded in their pull request:
  the isolation tests must fail with RLS disabled on the table, and must fail when they connect
  as a superuser. A suite that passes in either case is not testing RLS.

### Identifiers

- New domain tables use UUID primary keys, generated in Python with `uuid4`. The default moves
  to `uuid7` with the deliberate upgrade to Python 3.14 (fact 6); existing values stay valid.
- Standard codes keep natural keys (ISO 4217 currencies).

### Prerequisite: custom domains

Custom domains for the SPA and the API, in staging and in production, are a hard prerequisite of
Slice 1, not an option: a `SameSite=Lax` session cookie is only sent when the SPA and the API
are on the same site (fact 3). Slice 1 cannot be deployed to an environment before its custom
domains answer, and the deploy scripts' fixed URLs (ADR 0007, "Deploy script" and "SPA") move to
them in the same change.

| Environment | SPA                     | API                         | Cloudflare account |
| ----------- | ----------------------- | --------------------------- | ------------------ |
| Staging     | `accrubook-staging.com` | `api.accrubook-staging.com` | staging            |
| Production  | `accrubook.com`         | `api.accrubook.com`         | production         |

Staging has its own registrable domain, so its zone lives in the staging Cloudflare account and
its cookies are never same-site with production. ADR 0007 first named `staging.accrubook.com`,
but each environment's Worker lives in its own Cloudflare account (ADR 0007, fact 50), a zone
belongs to one account, and a separate zone for a subdomain needs Cloudflare Enterprise
(Cloudflare DNS docs, "Subdomain setup").

### Deferred to a later slice

These are part of the self-serve product but not of Slice 1. Each needs its own design when its
slice starts:

- Self-serve sign-up, which creates a tenant and its first owner.
- Email verification.
- Invitations from an owner to an email address.
- Password reset by email.
- A transactional email provider (Resend was the first choice, through Django's SMTP backend,
  one sending domain and credential per environment) and how email is sent before the job
  runner of ADR 0003 exists.

Until then, the operator creates tenants and owners with the management command, and an owner's
password is changed while signed in.

## Alternatives considered

- **One tenant per user:** simpler, but someone who works for two consultancies would need two
  accounts, and moving to many memberships later would touch authentication, sessions and RLS
  at once.
- **Tenant in the URL (`/tenants/{id}/...`):** a request argument; safe only if every endpoint
  checks it, so one missed check leaks data.
- **JWT access token in memory and refresh token in an `HttpOnly` cookie:** needs the same
  custom domains, a new dependency, refresh rotation and reuse detection. Its main benefit,
  authenticating without a database read, is lost because every request reads the membership
  again.
- **JWT in `localStorage`:** any script injected into the SPA could read and send away the
  tokens.
- **Isolation in Django only, RLS later:** retrofitting RLS would mean re-proving every table of
  Slices 2 to 5 and changing the production database role with real data in it.
- **Integer keys, or integer keys plus a public UUID:** sequential IDs reveal how much data the
  system holds and are easy to guess; two IDs per row make it easy to expose the wrong one.
- **Self-serve sign-up, invitations and email in Slice 1:** the full product at once, but a much
  larger slice with a public attack surface and an external provider; deferred so that Slice 1
  proves isolation first.
- **A separate cache service (Redis) for throttling:** one more service and secret per
  environment for counters that PostgreSQL can hold at this scale.

## Consequences

**Positive**

- A missed tenant filter in code returns no rows instead of another tenant's data, and CI proves
  it with the same kind of role that production uses.
- No token is ever readable by JavaScript in the SPA; revoking access is immediate.
- No new Python dependency.
- The tenant model already supports people who work for several consultancies.

**Negative / trade-offs**

- Custom domains become a blocking prerequisite of Slice 1.
- Every authenticated request reads the membership, and every request runs in a transaction.
- Local development and CI need a database initialisation step that creates two roles, and
  existing local databases must be recreated.
- Replacing `auth.User` while its tables exist in staging and production needs a migration plan
  proven first (fact 5); ADR 0009 records it.
- Until the deferred slice, nobody can join without the operator, and a forgotten password needs
  the operator.
- UUID v4 keys are larger than integers and insert in random index order until `uuid7`.
- Mobile or third-party API clients, if they ever exist, need a separate token mechanism.
- The README roadmap says sessions instead of JWT, and ADR 0004 gets an amendment that points
  here for its Slice 1 authentication plan.
