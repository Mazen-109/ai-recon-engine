# Phase 1 Data Model: Target Management

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Research**: [research.md](./research.md)

Migration **0008_targets** (0001–0007 exist; projects landed in 0005). Five tables, every one
tenant-owned, every one through `migrations/helpers/rls.py`.

## Why five tables

The plan's Complexity Tracking is empty and this is the thing most likely to be mistaken for
complexity, so the reasoning is here rather than implied.

| Table | Distinct because |
|---|---|
| `targets` | The subject. Mutable. |
| `target_attestations` | **Immutable and append-only.** It records a claim as it was worded when made. Storing it on `targets` would let an edit to the target silently rewrite the claim — and the claim is the legal artifact. |
| `target_exclusions` | Queried by **containment** (`>>=`) and by domain ancestry. A JSON column on `targets` cannot be indexed for either, and the resolver calls this path once per candidate host (R5). |
| `verification_challenges` | One live challenge per target, with a secret and an expiry. Different lifetime from the target. |
| `verification_attempts` | **History.** A target that verified once and now fails is a different situation from one that never verified, and only a table can say which. |
| `derived_targets` | Defined here, populated by Spec 005. Inherits authorization; holds none of its own. |

That is six names for five new tables plus one that stays empty — `derived_targets` is the sixth and
the plan is explicit that it ships empty (Principle I note).

---

## `targets`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | `new_id()` |
| `organization_id` | `uuid` NOT NULL → `organizations.id` | RLS column |
| `project_id` | `uuid` NOT NULL → `projects.id` `ON DELETE CASCADE` | FR-035: deleting a project removes its targets |
| `kind` | `target_kind` NOT NULL | `domain` \| `address` \| `range` |
| `raw_value` | `text` NOT NULL | Exactly what the user typed (R1 — needed to reveal confusables) |
| `normalized_value` | `text` NULL | A-label domain, lowercased, dot-stripped. NULL for address/range |
| `address` | `inet` NULL | Set for `address` |
| `network` | `cidr` NULL | Set for `range` |
| `status` | `target_status` NOT NULL | see state machine below |
| `verified_at` | `timestamptz` NULL | Non-null iff `status = 'verified'` |
| `verification_expires_at` | `timestamptz` NULL | FR-024, 90-day default |
| `retired_at` | `timestamptz` NULL | Non-null iff `status = 'retired'` |
| `note` | `varchar(2000)` NULL | FR-036 |
| `version` | `integer` NOT NULL DEFAULT 1 | R10 — `If-Match`, 409 on mismatch |
| `created_by_user_id` | `uuid` NOT NULL → `users.id` `ON DELETE RESTRICT` | Matches `projects` |
| `created_at` / `updated_at` | `timestamptz` NOT NULL | `server_default=now()`, `onupdate` |

**Constraints** — the lifecycle decisions live in the schema, matching how `projects.py` argues for
`CHECK` over service-layer enforcement:

```text
ck_targets_kind_value_consistent
   (kind='domain' AND normalized_value IS NOT NULL AND address IS NULL AND network IS NULL)
OR (kind='address' AND address IS NOT NULL AND normalized_value IS NULL AND network IS NULL)
OR (kind='range'   AND network IS NOT NULL AND normalized_value IS NULL AND address IS NULL)

ck_targets_verified_at_consistent    (status='verified') = (verified_at IS NOT NULL)
ck_targets_retired_at_consistent     (status='retired')  = (retired_at IS NOT NULL)
ck_targets_attested_is_address       status='attested' IMPLIES kind IN ('address','range')
```

The last one is the D2 exception expressed as a constraint: `attested` is the terminal state for
address kinds only, and a domain can never reach it. If the D2 exception is later closed by an
equivalent proof (R7), this constraint is the single place that changes.

**Uniqueness** — a partial unique index per project over active rows, mirroring `projects`' three
decisions:

```text
ux_targets_project_value  UNIQUE (project_id, kind, COALESCE(normalized_value, host(address), text(network)))
                          WHERE status <> 'retired'
```

Scoped to `project_id` because FR-006 is per-project and the spec permits the same value in two
projects. `WHERE status <> 'retired'` because FR-033 frees the value on retirement — the same
argument archival makes for project names.

**Indexes**

```text
ix_targets_project_status_created   (project_id, status, created_at DESC)   -- list, FR-016
ix_targets_org_normalized           (organization_id, normalized_value)     -- resolver ancestry, R4
gix_targets_network       GIST      (organization_id, network inet_ops)      -- resolver containment
gix_targets_address       GIST      (organization_id, address inet_ops)
```

### State machine

```text
                       ┌──────────────────────────────────────┐
  create (domain) ──▶ unverified ──verify ok──▶ verified ──────┤
                          ▲  │                    │            │
              check fails │  │            expiry / value edit  │
                          │  ▼                    │            ├──retire──▶ retired ──restore──▶ (prior state)
                    verification_failed ◀─────────┘            │
                                                               │
  create (address/range) ──▶ attested ─────────────────────────┘
```

`attested` is terminal and reachable only by address kinds (D2). `verification_failed` is distinct
from `unverified` because FR-022 requires the outcome to be visible — a target nobody has tried and
a target that failed are different facts, and collapsing them is how "we tried and it did not work"
becomes invisible.

**Retirement preserves the prior state** so restore returns a verified target to verified rather
than making the user re-prove it. Verification expiry still applies on restore.

---

## `target_attestations`

Append-only. No `UPDATE`, no `DELETE` from application code — same treatment as `audit_entries`.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `target_id` | `uuid` NOT NULL → `targets.id` `ON DELETE CASCADE` | |
| `attested_by_user_id` | `uuid` NOT NULL → `users.id` `ON DELETE RESTRICT` | |
| `statement_text` | `text` NOT NULL | **Verbatim, as shown.** FR-002 |
| `statement_version` | `varchar(32)` NOT NULL | Which wording was in force |
| `attested_at` | `timestamptz` NOT NULL | |

`statement_text` is stored in full rather than referenced by version id. A reference would make the
claim mean whatever that version says *today*; the point of the record is what the user was actually
shown. `statement_version` is kept alongside for grouping, not for resolution.

**`ON DELETE CASCADE` deliberately.** FR-022 keeps the *audit* entries after a target is deleted, not
the attestation row — the audit log is the append-only record that survives, and duplicating that
guarantee in two places invites them to disagree. The audit entry for `target.created` carries the
attestation's identifying fields in its metadata.

---

## `target_exclusions`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `target_id` | `uuid` NOT NULL → `targets.id` `ON DELETE CASCADE` | |
| `kind` | `target_kind` NOT NULL | `domain` \| `address` \| `range` |
| `normalized_value` | `text` NULL | Domain form, A-label |
| `network` | `cidr` NULL | Addresses stored as `/32` or `/128` so one column and one operator serve both |
| `created_by_user_id` | `uuid` NOT NULL | |
| `created_at` | `timestamptz` NOT NULL | |

```text
ck_exclusions_kind_value_consistent   (as for targets, address folded into network)
ux_exclusions_target_value            UNIQUE (target_id, kind, COALESCE(normalized_value, text(network)))
ix_exclusions_org_normalized          (organization_id, normalized_value)
gix_exclusions_network      GIST      (organization_id, network inet_ops)
```

**Addresses are stored as `/32` and `/128` networks** rather than in a second `inet` column. One
column means the resolver's containment test is one operator against one index, and an exclusion of
a single address is genuinely a range of one — the distinction the `targets` table draws between
`address` and `range` exists there because users think of them differently, which does not apply to
an exclusion the resolver only ever tests for containment.

**Organization-scoped indexes, not target-scoped**, because FR-013's precedence is evaluated
**organization-wide** (spec Edge Cases): a host excluded on one target and included by another
target's inheritance is ineligible. Indexing by `target_id` alone would make the resolver's
first step a per-target scan.

---

## `verification_challenges`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `target_id` | `uuid` NOT NULL → `targets.id` `ON DELETE CASCADE` | |
| `method` | `verification_method` NOT NULL | `dns_txt` \| `http_file` |
| `token` | `varchar(64)` NOT NULL | **Secret.** Never logged (Principle VI) |
| `expected_record` | `text` NOT NULL | Rendered instruction the user must publish |
| `issued_at` / `expires_at` | `timestamptz` NOT NULL | |
| `consumed_at` | `timestamptz` NULL | Set when it succeeds |

```text
ux_challenges_one_live   UNIQUE (target_id) WHERE consumed_at IS NULL AND expires_at > now()
```

A partial unique index gives "one live challenge per target" without a service-layer check that two
concurrent requests could both pass — the same argument `projects` makes for its name index. The
predicate is not immutable (`now()`), so this is expressed as a service-level guard plus an
`IntegrityError` catch on a simpler `UNIQUE (target_id) WHERE consumed_at IS NULL`; the expiry half
is enforced in the query, not the index. *Recorded because the obvious index is not creatable and
the reason is easy to rediscover the hard way.*

Tokens are generated with the same CSPRNG path as `one_time_token`, and the token is **not** stored
in `verification_attempts` — an attempt records the outcome and the evidence observed, never the
secret.

---

## `verification_attempts`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `target_id` | `uuid` NOT NULL → `targets.id` `ON DELETE CASCADE` | |
| `challenge_id` | `uuid` NULL → `verification_challenges.id` `ON DELETE SET NULL` | Survives challenge cleanup |
| `method` | `verification_method` NOT NULL | |
| `outcome` | `verification_outcome` NOT NULL | `succeeded` \| `record_absent` \| `record_mismatch` \| `lookup_failed` \| `refused_rate_limit` |
| `observed_evidence` | `varchar(1000)` NULL | What was actually found. Truncated, never the token |
| `attempted_at` | `timestamptz` NOT NULL | |

`refused_rate_limit` is an outcome rather than a silent drop, because FR-023 requires the refusal to
perform no outbound lookup **and** the spec requires every attempt recorded. A refusal that leaves no
trace makes a rate limit unauditable.

---

## `derived_targets` — defined here, populated by Spec 005

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `parent_target_id` | `uuid` NOT NULL → `targets.id` `ON DELETE CASCADE` | FR-011 — inherited authorization cannot outlive its parent |
| `normalized_value` | `text` NOT NULL | The discovered host, A-label |
| `discovered_by` | `varchar(64)` NOT NULL | Tool/source. Spec 005 fills this |
| `first_seen_at` / `last_seen_at` | `timestamptz` NOT NULL | |

```text
ux_derived_parent_value   UNIQUE (parent_target_id, normalized_value)
ix_derived_org_normalized (organization_id, normalized_value)
```

**No attestation column, and that is the design.** A derived target inherits its parent's
authorization (FR-010) and holds none of its own; a nullable attestation here would eventually be
filled in by something and the inheritance would quietly stop being the rule.

**This table ships empty.** Nothing in Spec 003 inserts into it. It exists now because FR-027 must
already answer for hosts that are not stored targets, and because giving Spec 005 a compliant place
to put them is cheaper than reshaping the resolver later. The plan's Gate I note says so explicitly.

---

## Audit actions

Nine new members on `AuditAction`, following the existing `project.*` naming:

```text
target.created              # metadata carries the attestation: attesting user, statement version
target.updated
target.retired
target.restored
target.deleted
target.exclusion_added
target.exclusion_removed
target.verification_issued
target.verification_attempted   # metadata carries outcome; never the token
```

`target.created` is named in the constitution's own list of security-relevant events. The
`sanitize_metadata` allowlist in `services/audit.py` gains entries for each — and the sanitizer is
where "never the token" is enforced, not the call site, because a call site can be forgotten.

---

## RLS

All six tables through `enable_tenant_rls(...)` + `grant_app_crud(...)`, forced, per the helper's
own documentation about `FORCE` and the `NULLIF` empty-string trap.

**The cross-tenant test must fail when `FORCE` is removed.** That is the Phase B gate, not the
presence of the policy — `relrowsecurity` reporting true while the owner bypasses it is the exact
failure mode the helper's docstring warns about, and a test that passes either way proves nothing.
This project has recorded twice that a guard which cannot be shown to fail is worse than none.
