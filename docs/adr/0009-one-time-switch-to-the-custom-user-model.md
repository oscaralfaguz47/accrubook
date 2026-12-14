# 9. One-time switch to the custom user model

- **Status:** Accepted
- **Date:** 2026-12-14
- **Deciders:** Oscar Alfaro
- **Related:** ADR 0007 (expand/contract, pre-deploy migrations), ADR 0008 (fact 5, the user
  model), #57 (spike), #65 (the switch), #66 (removal of the swap)

## Context

ADR 0008 replaces Django's `auth.User` with a custom user model: a UUID key, the email as the
sign-in name, unique without regard to case, and no username. The `auth` and `admin` tables
already exist in staging and production, and Django does not support changing
`AUTH_USER_MODEL` once they do. The spike in #57 established these facts locally on
PostgreSQL 17:

1. **`migrate` stops before it runs anything.** `admin.0001_initial` depends on the swappable
   user model. With the new setting, an applied migration gains an unapplied parent
   (`accounts.0001_initial`), and `MigrationLoader.check_consistent_history` raises
   `InconsistentMigrationHistory`. The check runs before any migration, so no migration can fix
   it. `makemigrations` runs the same check, so existing local databases are affected too.
2. **The old tables are empty.** `auth_user`, `auth_user_groups`,
   `auth_user_user_permissions` and `django_admin_log` hold no rows in staging or production
   (read-only check by the maintainer, 2026-12-14).
3. **Old sessions break the new model.** A session that stores an integer user id makes
   `/admin/` return 500 (`"1" is not a valid UUID`).
4. **PostgreSQL DDL is transactional.** An error forced after `migrate` rolled back the dropped
   tables, the edited migration history and the new tables alike.
5. **The switch cannot be backward compatible.** `AUTH_USER_MODEL` names one model at a time.
   With the previous image against a switched database, `migrate` applies nothing and the API
   answers 200, but the admin sign-in returns 500 (`relation "auth_user" does not exist`).
6. **The `auth.E003` system check requires `unique=True` on `USERNAME_FIELD`** with the default
   authentication backend. A functional `UniqueConstraint(Lower("email"))` does not satisfy it.

## Decision

### A one-time swap before `migrate`, in one transaction

A management command, `migrate_with_user_swap`, replaces `migrate` in `bin/predeploy` and
`make migrate` while any database may still hold the old schema. In one transaction it does
the following:

1. Decides whether a swap is needed: admin's first migration is applied and `accounts`'s is
   not. Otherwise it only runs `migrate`.
2. Locks the four old tables and refuses with an error if any of them holds a row. The swap
   never deletes a user or an admin log entry. Rows there call for a different, data-preserving
   plan.
3. Deletes every session (fact 3). Nobody can be signed in while `auth_user` is empty.
4. Drops `django_admin_log` and the old user tables, and deletes admin's rows from
   `django_migrations`.
5. Runs `migrate`. That creates the `accounts` tables and reapplies admin's migrations against
   the new model.

A failure at any step leaves the database as it was (fact 4). The command is removed once
staging and production have switched (#66).

### Email uniqueness in both layers

The whole email address is lowercased on save. In the database, `unique=True` satisfies
`auth.E003` (fact 6), and `UniqueConstraint(Lower("email"))` enforces uniqueness without
regard to case even for rows written outside the model. Sign-in matches the email without
regard to case.

### The one exception to expand/contract

The switch ships alone: its own ticket (#65), pull request and deploy, with no other schema
change. If it goes wrong, the fix is to roll forward. A rollback keeps the API up and leaves
the admin down until the next deploy (fact 5). Before production is approved, the maintainer
repeats the read-only check and creates a Neon branch of production as a restore point. Every
other Slice 1 change stays backward compatible with the previous image (ADR 0007).

Production has been frozen since `bb7dd46`, and #59 was merged before production approved the
switch, so in production the switch ships together with #59 and everything else merged to
`main` since `bb7dd46`. #59 is additive only (three `CREATE TABLE`, no `ALTER` or `DROP` on an
existing table), so the switch is still the only change in that deploy that is not backward
compatible. Until production has approved that deploy, only docs-only changes are merged to
`main`. Each merge starts a new Deploy run whose production job replaces the pending one
(CONTRIBUTING, "Deploying to production"); with docs-only merges, the run that is approved
deploys the code that was already reviewed.

## Alternatives considered

- **Keep the `auth_user` table and convert it in place** (`db_table = "auth_user"`, then
  migrate): this keeps rows, but it edits `django_migrations` by hand and needs integer-to-UUID
  key changes for no benefit while the tables are empty.
- **Leave the old tables in place for a later contract step:** the previous image's admin
  still fails, because `django_admin_log` then points to the new table. Until the later step, a
  switched database and a new database would differ.
- **A custom authentication backend instead of `unique=True`:** this removes the duplicate
  index, but it trades the `auth.E003` error for the `auth.W004` warning and adds a backend to
  maintain.
- **Lowercasing on save only:** the database would not enforce the rule for rows written
  outside the model.
- **Recreating the databases:** this would lose the data that is not about users, and it would
  hide the problem every existing local database has.

## Consequences

**Positive**

- The switch is proven from scratch and from the deployed schema, ends in the same schema, and
  is safe to run again.
- It cannot lose a user row, and a failure leaves nothing half done.

**Negative / trade-offs**

- One deploy in which the admin does not work under the previous image.
- Two unique indexes on `email`.
- Until #66, `bin/predeploy` runs a command that exists for one deploy per environment.
- Each existing local database needs `make migrate` once after the switch.
- Switched databases keep a stale `auth.user` content type until #66 removes it.
