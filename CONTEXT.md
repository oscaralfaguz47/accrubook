# Accrubook

Finance operations for consultancies: time reporting, approvals, payment runs, accounts payable
and the ledger. Each consultancy works in its own isolated space, and one person can work for
several consultancies.

## Language

### Tenants and people

**Tenant**:
A consultancy that uses Accrubook; the boundary inside which all of its data lives and is
isolated from every other tenant. The user interface calls it "organization".
_Avoid_: Organization (outside UI text), company, account, firm, workspace

**User**:
One person with one sign-in, independent of any tenant.
_Avoid_: Account, login, member

**Membership**:
The link that gives a user access to one tenant. A user has at most one membership per tenant
and may have memberships in many tenants.
_Avoid_: Seat, access, tenant user

**Role**:
What a membership allows its user to do in that tenant. Slice 1 has two: **Owner**, who manages
the tenant, its settings and its memberships, and **Member**. A tenant always has at least one
owner.
_Avoid_: Permission level, user type

**Invitation**:
An offer, sent by an owner to an email address, to join one tenant with a given role. It can be
accepted once and expires.
_Avoid_: Invite link, referral

**Tenant settings**:
The options that one tenant chooses for itself and that apply to all of its users.
_Avoid_: Preferences, configuration, tenant config

**Active tenant**:
The one tenant a user is working in at a given moment, chosen from the tenants where that user
has an active membership.
_Avoid_: Current organization, selected company

## Relationships

- A **User** has zero or more **Memberships**; each **Membership** belongs to exactly one
  **Tenant**.
- A **User** works in exactly one **Active tenant** at a time, and only one where their
  **Membership** is active.
- A person who signs up creates a **Tenant** and becomes its first **Owner**.
- An **Invitation** turns into a **Membership** when accepted; the person creates a **User**
  first if they have none.
- Each **Tenant** has exactly one set of **Tenant settings**.
- Every piece of business data (from Slice 2 on) belongs to exactly one **Tenant**.
