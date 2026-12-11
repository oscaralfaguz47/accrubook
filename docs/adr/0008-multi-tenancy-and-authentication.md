# 8. Multi-tenancy and authentication

- **Status:** Proposed
- **Date:** 2026-12-11
- **Deciders:** Oscar Alfaro
- **Related:** ADR 0003 (sync Django, background jobs), ADR 0004 (API conventions; this ADR
  replaces its "JWT in Slice 1" plan), ADR 0007 (environments, database roles, DNS)

## Context

Slice 1 turns Accrubook into a multi-tenant SaaS. The vocabulary (tenant, user, membership,
role, invitation, tenant settings, active tenant) is defined in `CONTEXT.md`.

Constraints set before the design:

- The tenant of a request always comes from the authenticated identity, never from a request
  argument (URL, query string or body).
- Tenant isolation is proven with negative controls, not assumed.
- A tenant needs a place for its own settings; a later slice adds an "AI enabled" option.
- One person may work for several consultancies.
- Anyone can sign up and create a tenant (self-serve SaaS).

Facts that shaped the decision:

1. Neon's owner role, and every role created in the Neon console, has `BYPASSRLS` (ADR 0007,
   facts 5 and 16). An application connected with it ignores row-level security.
2. The application reaches PostgreSQL through PgBouncer in transaction mode (ADR 0007, fact 4):
   a session-level `SET` can reach another client through a reused server connection.
3. Until custom domains exist, the SPA (`*.workers.dev`) and the API (`*.up.railway.app`) are on
   different sites, so a browser treats an API cookie as a third-party cookie. With
   `accrubook.com` and `api.accrubook.com` they are the same site.
4. DRF's `SessionAuthentication` returns no `WWW-Authenticate` challenge, so an unauthenticated
   request gets `403`, not the `401` that ADR 0004 promises for Slice 1 (checked in
   `rest_framework/authentication.py`: it inherits `authenticate_header`, which returns `None`).
5. The project uses Django's default `auth.User`, and its tables already exist in staging and
   production because `django.contrib.admin` is installed. Django recommends a custom user
   model from the start, and changing `AUTH_USER_MODEL` after its tables exist is not supported
   by `makemigrations`.
6. `uuid.uuid7()` is in the standard library from Python 3.14; the project runs Python 3.13.
7. ADR 0003 plans background jobs (Slice 6) for slow integrations such as email; no job runner
   exists yet.

## Decision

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

### Authentication: Django sessions, not JWT

- The SPA authenticates with Django's session cookie: `HttpOnly`, `Secure`, `SameSite=Lax`,
  host-only (no `Domain` attribute) and named with the `__Host-` prefix where HTTPS is on.
  Django's CSRF protection applies to every unsafe request; the SPA gets the CSRF token from an
  API endpoint and sends it in a header, and `CSRF_TRUSTED_ORIGINS` lists only the SPA's origin.
- CORS allows credentials for the SPA's exact origin only.
- A session authentication class that sends a `WWW-Authenticate` challenge keeps ADR 0004's
  `401` for unauthenticated requests.
- The session key rotates on sign-in, sign-out, password change and active tenant switch.
  Sessions have an idle and an absolute timeout. A password change or reset ends every other
  session of that user.
- Passwords use Django's default hasher and its password validators. No new dependency.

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
- The application connects with a role created in SQL without `BYPASSRLS`; the owner role runs
  migrations only, through the direct endpoint (issue #22).
- `User`, `Membership`, `Invitation` and the session table are global by design (they are read
  before a tenant is known, for example to list a user's tenants at sign-in) and stay outside
  RLS. Code and tests protect them.

### Identifiers

- New domain tables use UUID primary keys, generated in Python with `uuid4`. The default moves
  to `uuid7` with the deliberate upgrade to Python 3.14 (fact 6); existing values stay valid.
- Standard codes keep natural keys (ISO 4217 currencies).

### Sign-up, invitations and email

- Self-serve sign-up: a person gives an email, a password and a tenant name. The tenant and its
  first owner membership are created only after the email address is verified.
- Owners invite people by email to one tenant with a role. An invitation is single-use, expires,
  and is stored as a hash of its token. Accepting it creates the user if none exists.
- Password reset uses Django's token generator.
- Sign-up, sign-in, password reset and invitation answers never reveal whether an email address
  has an account; a sign-up for an existing address sends that address an email instead.
- Sign-up, sign-in, password reset and invitations are throttled per client IP and per email
  address. Throttle counters move to Django's database cache, shared by every worker (closes
  issue #21) instead of a new service.
- Email goes through Django's SMTP backend to a transactional provider (Resend at the start),
  one sending domain and one credential per environment. No provider SDK: changing provider
  changes environment variables only.
- Until the job runner of ADR 0003 exists, email is sent after the transaction commits, with a
  short SMTP timeout. A failed send is logged and the user can ask for it again; it never
  rolls back the sign-up.

### Prerequisites

- Custom domains for the SPA and the API in staging and production (ADR 0007, "DNS"), because
  session cookies need both on the same site (fact 3).
- A transactional email provider account with a verified sending domain per environment.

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
- **Operator-created tenants only:** a smaller attack surface, but no self-serve product.
- **A separate cache service (Redis) for throttling:** one more service and secret per
  environment for counters that PostgreSQL can hold at this scale.

## Consequences

**Positive**

- A missed tenant filter in code returns no rows instead of another tenant's data.
- No token is ever readable by JavaScript in the SPA; revoking access is immediate.
- No new Python dependency for authentication, email or throttling.
- The tenant model already supports people who work for several consultancies.

**Negative / trade-offs**

- Custom domains and an email provider become blocking prerequisites of Slice 1.
- Every authenticated request reads the membership, and every request runs in a transaction.
- Replacing `auth.User` while its tables exist in staging and production needs a migration plan
  proven first (fact 5).
- Signing up blocks on an SMTP call until the job runner exists, bounded by the timeout.
- UUID v4 keys are larger than integers and insert in random index order until `uuid7`.
- Mobile or third-party API clients, if they ever exist, need a separate token mechanism.
- The README roadmap says sessions instead of JWT, and ADR 0004 gets an amendment that points
  here for its Slice 1 authentication plan.
