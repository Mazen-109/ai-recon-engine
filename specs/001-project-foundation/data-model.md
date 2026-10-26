# Phase 1 Data Model: Project Foundation

**Feature**: `001-project-foundation` | **Date**: 2026-07-29

Derived from the Key Entities section of [spec.md](./spec.md) and the decisions in
[research.md](./research.md). Table definitions are indicative, not migration source; the
migrations themselves are produced during implementation.

---

## Conventions

- Primary keys are UUIDv7 (`uuid` column type) — time-ordered, so they index well and do not leak
  a sequential row count the way `bigserial` does.
- All timestamps are `timestamptz`, stored UTC. Presentation converts to the user's time zone.
- Every tenant-owned table carries a non-nullable `organization_id` (Principle III, FR-014).
- Soft deletion is used only where the spec requires retrievability (projects). Everything else
  deletes hard on its retention schedule.
- Secret material is stored as a SHA-256 digest, never in plaintext (R1, R8).

---

## Entity relationship overview

```text
organizations 1 ──────< users
      │                   │
      │                   ├──< sessions
      │                   ├──< one_time_tokens
      │                   │
      ├──────< projects    │
      └──────< audit_entries >── (actor: users)
```

`organizations` is the tenant root. Every other table traces to exactly one organization, so a
single `organization_id` predicate is sufficient for the RLS policy on each.

---

## organizations

The tenant boundary. Created automatically with its first user (FR-013).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `name` | text | NOT NULL | Defaults to the owner's email local-part at registration |
| `slug` | text | NOT NULL, UNIQUE | URL-safe; reserved words rejected |
| `owner_user_id` | uuid | NOT NULL, FK → users(id) DEFERRABLE | Circular with `users`; see note below |
| `created_at` | timestamptz | NOT NULL, default now() | |
| `updated_at` | timestamptz | NOT NULL, default now() | |

**Circular dependency**: `organizations.owner_user_id` references `users`, and
`users.organization_id` references `organizations`. The FK is declared `DEFERRABLE INITIALLY
DEFERRED` so registration can insert both inside one transaction. This is the one place in the
schema where ordering matters; it is worth the deferral because the alternative — a nullable
owner, backfilled later — allows an ownerless organization to exist.

**RLS**: enabled and forced. Policy: `id = current_setting('app.current_org_id')::uuid`.

---

## users

A person who can sign in. Belongs to exactly one organization in this specification.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK → organizations(id) | |
| `email` | citext | NOT NULL, UNIQUE | `citext` gives case-insensitive uniqueness (FR-003) |
| `email_normalized` | citext | NOT NULL, UNIQUE | Lowercased, whitespace-trimmed; see note |
| `password_hash` | text | NOT NULL | Argon2id, encoded parameters included (R3) |
| `status` | enum | NOT NULL, default `pending_confirmation` | `pending_confirmation` \| `active` \| `suspended` |
| `display_name` | text | NULL | FR-025 |
| `timezone` | text | NOT NULL, default `'UTC'` | IANA identifier, validated against the tz database |
| `email_confirmed_at` | timestamptz | NULL | Non-null implies `status = active` |
| `password_changed_at` | timestamptz | NOT NULL, default now() | Sessions issued before this are invalid (FR-009) |
| `last_login_at` | timestamptz | NULL | |
| `created_at` | timestamptz | NOT NULL, default now() | |
| `updated_at` | timestamptz | NOT NULL, default now() | |

**On `email` vs `email_normalized`**: the address is preserved as typed for display and delivery;
uniqueness is enforced on the normalized form. Normalization lowercases and trims — it does
**not** strip plus-suffixes or dots. `user+recon@gmail.com` is treated as distinct from
`user@gmail.com`. Provider-specific alias-collapsing is a deliberate non-goal: the rules differ
per provider, change without notice, and getting them wrong locks a legitimate user out of an
address they own.

**Password change invalidates sessions by revoking each one by id**, not by deletion and not
by timestamp comparison.

⚠️ **Corrected during implementation (T165).** This section previously described the
mechanism as "any session whose `issued_at` precedes `password_changed_at` is rejected".
That is what shipped, and it was wrong in a way that only appears under load: both
timestamps resolve to one second, so an access token issued *in the same second* as the
password change compared equal rather than earlier and survived the change meant to end it.
The window is small and entirely attacker-reachable — changing a password is exactly what a
user does after a compromise, and the racing session is the attacker's.

`revoke_all_for_user` now returns the revoked session ids and each is revoked explicitly, so
correctness no longer depends on clock resolution. `password_changed_at` is still recorded; it
is evidence, not the enforcement point.

**RLS**: enabled and forced. Policy: `organization_id = current_setting('app.current_org_id')::uuid`.

**Pre-authentication access** (R2): sign-in must find a user by email before any organization
context exists. The `recon_auth` role holds `SELECT` on
`(id, organization_id, email_normalized, password_hash, status, password_changed_at)` and nothing
else — no `display_name`, no other table.

⚠️ **Corrected during implementation.** This section previously read "RLS does not apply to it for
this narrow read". That was false and it cost a working sign-in: the role is created
`NOBYPASSRLS` (migration 0001) and every tenant table is `FORCE ROW LEVEL SECURITY`, so RLS
applied exactly as it does to any other role and returned **zero rows** absent a tenant context.
The column grant governs which *columns* the role may read; it says nothing about *rows*.

Row visibility comes from explicit **role-scoped permissive policies** in migration
`0004_preauth_policies`: `SELECT` on `users`, and `SELECT` plus `UPDATE` on `one_time_tokens`, for
`recon_auth` only. `BYPASSRLS` would have been one line but is permanent, table-wide, and
all-operations — it would lift RLS on `projects`, `sessions`, and `audit_entries` too, the moment
anyone granted this role access to them. A policy is enumerable in `pg_policies` and cannot
silently widen.

This is not a hole in tenant isolation. The role still sees no column beyond the six sign-in
needs and holds no privilege at all on the other four tenant tables; confinement is the column
grant's job. But it *is* a deliberate exception, so it belongs in the compliance record — see
`plan.md` Constitution Check gate III.

**Indexes**: unique on `email_normalized`; `(organization_id)`.

---

## projects

A named container within an organization (FR-016 to FR-021).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK → organizations(id) | |
| `name` | text | NOT NULL, CHECK length 1–64 | FR-017 |
| `description` | text | NULL, CHECK length ≤ 2000 | |
| `status` | enum | NOT NULL, default `active` | `active` \| `archived` |
| `archived_at` | timestamptz | NULL | Non-null iff `status = archived` |
| `created_by_user_id` | uuid | NOT NULL, FK → users(id) | FR-021 |
| `created_at` | timestamptz | NOT NULL, default now() | |
| `updated_at` | timestamptz | NOT NULL, default now() | |

**Name uniqueness** (FR-017): a partial unique index on
`(organization_id, lower(btrim(name))) WHERE status = 'active'`. Three deliberate choices:

- Scoped to the organization, not global — two tenants may both have a "Acme Corp" project.
- Case- and whitespace-insensitive — "Acme " and "acme" collide, which is what a user expects.
- Restricted to active projects — archiving frees the name for reuse. Otherwise an archived
  project permanently squats a name the user can no longer see.

**Deletion** (FR-020) is hard. Archive already covers "remove from view but keep"; a second
soft-delete tier would mean "deleted" does not mean deleted, which is worse than either.

**RLS**: enabled and forced. Policy: `organization_id = current_setting('app.current_org_id')::uuid`.

**Indexes**: `(organization_id, status, updated_at DESC)` — serves the default dashboard listing
and its stable ordering (FR-024).

---

## sessions

One authenticated period of access, one device. Backed by a rotating refresh token (R1).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK → organizations(id) | |
| `user_id` | uuid | NOT NULL, FK → users(id) | |
| `refresh_token_hash` | bytea | NOT NULL, UNIQUE | SHA-256 of the whole token; token itself never stored. Token is shaped `<organization_id>.<secret>` so a refresh can bind a tenant context before this row is readable — see research R1 |
| `family_id` | uuid | NOT NULL | Constant across rotations; reuse revokes the family |
| `previous_session_id` | uuid | NULL, FK → sessions(id) | Rotation chain |
| `auth_factors` | text[] | NOT NULL, default `'{password}'` | FR-035 — MFA lands here without a migration |
| `issued_at` | timestamptz | NOT NULL, default now() | Compared to `users.password_changed_at` |
| `last_active_at` | timestamptz | NOT NULL, default now() | FR-027 |
| `expires_at` | timestamptz | NOT NULL | Idle expiry — `last_active_at + 30 min` (FR-008) |
| `absolute_expires_at` | timestamptz | NOT NULL | Hard cap of 30 days, survives rotation |
| `revoked_at` | timestamptz | NULL | |
| `revoked_reason` | enum | NULL | `logout` \| `password_change` \| `user_revoked` \| `reuse_detected` \| `expired` \| `rotated` |
| `user_agent` | text | NULL | Truncated; for the session list (FR-027) |
| `ip_address` | inet | NULL | Coarse location display only |

**`rotated` is a distinct reason from `logout`** *(added during implementation)*. Rotation happens
on every refresh, so recording it as a sign-out would fill the session list (FR-027) and any
forensic read of this table with logouts the user never performed — and would hide the real ones.

**Rotation and reuse detection**: refreshing revokes the presented session and inserts a
successor sharing the `family_id`. Presenting an already-revoked token whose family is still live
means the token leaked — the whole family is revoked and an audit entry is written. This is what
turns a stolen refresh token from a silent, indefinite compromise into a detected event.

**`auth_factors` exists now, on purpose.** FR-035 requires the session model not to preclude a
second factor. Adding the column here costs nothing; adding it later means migrating a live
sessions table.

**RLS**: enabled and forced.

**Indexes**: unique on `refresh_token_hash`; `(user_id, revoked_at)`; `(family_id)`;
`(expires_at)` for the purge job.

---

## one_time_tokens

Email confirmation and password reset, unified (R8).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK → organizations(id) | |
| `user_id` | uuid | NOT NULL, FK → users(id) | |
| `purpose` | enum | NOT NULL | `email_confirmation` \| `password_reset` |
| `token_hash` | bytea | NOT NULL, UNIQUE | SHA-256; the token exists only in the email |
| `expires_at` | timestamptz | NOT NULL | 24 h confirmation, 1 h reset |
| `consumed_at` | timestamptz | NULL | |
| `created_at` | timestamptz | NOT NULL, default now() | |

**Single-use under concurrency**: redemption is
`UPDATE one_time_tokens SET consumed_at = now() WHERE token_hash = $1 AND consumed_at IS NULL AND expires_at > now() RETURNING user_id`.
Zero rows returned means expired, already used, or nonexistent — the caller cannot distinguish,
and two simultaneous redemptions cannot both succeed. No explicit lock required.

**Superseding**: issuing a token marks the user's outstanding tokens of the same purpose consumed,
so the most recent link is the only working one.

**RLS**: enabled and forced. The `recon_auth` role has the narrow access needed to redeem a
confirmation token before an organization context exists.

**Indexes**: unique on `token_hash`; `(user_id, purpose, consumed_at)`; `(expires_at)` for purge.

---

## audit_entries

Append-only record of security-relevant actions (R5, CR-Audit).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK → organizations(id) | |
| `actor_user_id` | uuid | NULL, FK → users(id) | Null for anonymous or system actions |
| `action` | text | NOT NULL | See the enumerated list below |
| `resource_type` | text | NULL | e.g. `project`, `session`, `user` |
| `resource_id` | uuid | NULL | |
| `outcome` | enum | NOT NULL | `success` \| `failure` |
| `correlation_id` | uuid | NOT NULL | Ties the entry to the request logs (SC-007) |
| `ip_address` | inet | NULL | |
| `user_agent` | text | NULL | |
| `metadata` | jsonb | NOT NULL, default `'{}'` | Non-sensitive detail only |
| `occurred_at` | timestamptz | NOT NULL, default now() | |

**Immutability** is enforced by revoking `UPDATE` and `DELETE` from `recon_app`, plus a
`BEFORE UPDATE OR DELETE` trigger that raises. Purge runs under a separate maintenance role.

**`metadata` is a leak risk.** It is populated from an allowlist per action type — never from an
arbitrary request body — and a unit test asserts that no credential-shaped key can reach it
(FR-032, SC-008).

**Actions audited** (the full CR-Audit list): `user.registered`, `user.email_confirmed`,
`auth.login_succeeded`, `auth.login_failed`, `auth.logout`, `auth.throttled`,
`auth.password_changed`, `auth.password_reset_requested`, `auth.password_reset_completed`,
`session.revoked`, `session.reuse_detected`, `project.created`, `project.renamed`,
`project.archived`, `project.restored`, `project.deleted`.

**RLS**: enabled and forced, `SELECT` only for the application role.

**Indexes**: `(organization_id, occurred_at DESC)`; `(actor_user_id, occurred_at DESC)`;
`(correlation_id)`.

---

## State transitions

**User account**

```text
[registered] ──> pending_confirmation ──(valid token)──> active
                        │                                  │
                        └──(token expired, resend)──┘      └──(admin action, Spec 013)──> suspended
```

`pending_confirmation` cannot sign in (FR-004). `suspended` is defined here but has no
transition into it in this specification — the enum value exists so Spec 013 does not migrate it.

**Project**

```text
        create
          ↓
      ┌────────┐  archive   ┌──────────┐
      │ active │ ─────────> │ archived │
      └────────┘ <───────── └──────────┘
          │       restore         │
          └────────┬──────────────┘
                   ↓ delete (confirmed)
              [hard deleted]
```

Delete is reachable from both states. Archive→delete without an intermediate restore is
permitted; requiring restore first would be ceremony without safety.

**Session**

```text
issued ──refresh──> rotated (new row, same family; predecessor revoked)
   │
   ├── logout / user revokes ──> revoked
   ├── password changed ────────> invalid by issued_at comparison
   ├── idle or absolute expiry ─> expired
   └── revoked token replayed ──> entire family revoked + audit entry
```

---

## Validation rules

| Field | Rule | Source |
|---|---|---|
| `users.email` | RFC 5322 shape, ≤ 254 chars, deliverable domain (MX present) | FR-001 |
| password (transient) | 8–128 chars, ≥1 uppercase, ≥1 lowercase, ≥1 digit, ≥1 symbol, not in the compromised corpus | FR-002, R3 |
| `users.timezone` | Valid IANA identifier | FR-025 |
| `users.display_name` | ≤ 100 chars, no control characters, trimmed | FR-025 |
| `projects.name` | 1–64 chars after trim, no control characters, unique per org (active) | FR-017 |
| `projects.description` | ≤ 2000 chars | FR-016 |
| `one_time_tokens` | Unexpired, unconsumed, purpose matches the endpoint | FR-005, FR-011 |

The ≤ 128-character password cap is a denial-of-service control, not a security policy: Argon2id
cost scales with input length, so an unbounded password is a cheap way to burn server CPU.

---

## Seed and reference data

No seed data. There is no bootstrap administrator: registration is open self-serve (spec
Assumptions), so the first account is created through the ordinary public flow with no
privileged path to protect.
