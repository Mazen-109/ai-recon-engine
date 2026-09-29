# Phase 1 Data Model: Target Management

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Research**: [research.md](./research.md)

Migration **0008_targets** (0001–0007 exist; projects landed in 0005). Eight tables, every one
tenant-owned, every one through `migrations/helpers/rls.py`.

## Why eight tables

The plan's Complexity Tracking is empty and this is the thing most likely to be mistaken for
complexity, so the reasoning is here rather than implied.

| Table | Distinct because |
|---|---|
| `targets` | The subject. Mutable. |
| `target_attestations` | **Immutable and append-only.** It records a claim as it was worded when made. Storing it on `targets` would let an edit to the target silently rewrite the claim — and the claim is the legal artifact. |
| `authorization_grants` | The second basis (D4). One grant covers many targets across many projects, so it cannot live on `targets`. |
| `grant_scope_entries` | What a grant covers, queried by the same containment and ancestry operators as targets. A grant whose scope is free text cannot enforce FR-042. |
| `target_exclusions` | Queried by **containment** (`>>=`) and by domain ancestry. A JSON column cannot be indexed for either, and the resolver calls this path once per candidate host (R5). |
| `verification_challenges` | One live challenge per target, with a secret and an expiry. Different lifetime from the target. |
| `verification_attempts` | **History.** A target that verified once and now fails is a different situation from one that never verified, and only a table can say which. |
| `derived_targets` | Defined here, populated by Spec 005. Inherits authorization; holds none of its own, and **ships empty**. |

Three of the eight — `targets`, `grant_scope_entries`, `target_exclusions` — share one column shape
and one set of operators on purpose. The resolver's containment and ancestry logic is written once
and pointed at all three, which is what keeps the grant model from becoming a second scope system
running alongside the first.

### Why labels are not a ninth table

The same test the eight tables pass, labels fail. A label has no lifetime of its own — it is created
and destroyed with the target that carries it — and it is queried by **equality**, not by containment
or ancestry. `target_exclusions` earns its table precisely because a JSON or array column cannot be
indexed for `>>=`; a label lookup is `labels @> ARRAY['prod']`, which a GIN index serves directly.

So labels are a bounded array column on `targets` (FR-036, FR-037). Two consequences worth stating,
because the spec's earlier wording implied a table:

- **Organization scoping is inherited, not declared.** A label is not a row and carries no
  `organization_id` of its own; it is reachable only through a target that has one, and the same RLS
  policy that protects the target protects its labels. There is no label vocabulary shared across an
  organization to leak, because this spec defines none — no rename, no list-all-labels endpoint, no
  autocomplete. If a later spec wants one, that is when a table earns its place.
- **The bounds are enforced by the column, not by the form.** FR-036 requires length and count
  bounded *at the storage layer*, and the spec's edge case says so in as many words: "bounded and
  enforced in the database, not only in the form."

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
| `verified_at` | `timestamptz` NULL | Non-null iff the target is verified **or was verified when retired** |
| `verification_expires_at` | `timestamptz` NULL | FR-024, 90-day default |
| `retired_at` | `timestamptz` NULL | Non-null iff `status = 'retired'` |
| `retired_from_status` | `target_status` NULL | Non-null iff `status = 'retired'`. The state retirement interrupted, so restore has something to return to |
| `note` | `varchar(2000)` NULL | FR-036 |
| `labels` | `varchar(32)[]` NOT NULL DEFAULT `'{}'` | FR-036, FR-037. Element length is the column type's own job — see below |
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

ck_targets_retired_at_consistent     (status='retired') = (retired_at IS NOT NULL)

ck_targets_retired_from_status_consistent
   (status='retired') = (retired_from_status IS NOT NULL)
   AND (retired_from_status IS DISTINCT FROM 'retired')

ck_targets_verified_at_consistent
   (verified_at IS NOT NULL)
 = (status='verified' OR retired_from_status IS NOT DISTINCT FROM 'verified')

ck_targets_authorized_has_grant                                        -- added by T015
   authorization_grant_id IS NOT NULL
OR (status <> 'authorized' AND retired_from_status IS DISTINCT FROM 'authorized')

ck_targets_label_count               cardinality(labels) <= 16
ck_targets_label_non_empty           '' <> ALL(labels)
```

**`IS DISTINCT FROM` rather than `<>`, and that is not style.** A CHECK passes when it evaluates to
NULL, so `retired_from_status <> 'verified'` on a row where that column is NULL yields UNKNOWN and
the constraint silently admits the row it was written to reject. Every comparison against this
nullable column is therefore NULL-safe, and the schema tests assert the NULL case directly rather
than only the populated one — a constraint that passes by evaluating to UNKNOWN looks exactly like a
constraint that passed.

`ck_targets_authorized_has_grant` is marked for **T015**: it references `authorization_grant_id`,
which arrives with `authorization_grants`, so it cannot exist in the revision that creates `targets`.

The **per-label length bound is carried by the column type**, not by a CHECK: `varchar(32)[]` applies
its type modifier to each element. That is one fewer constraint to write and one more thing to prove
rather than assume — the migration test inserts a 33-character label and expects the write to fail,
because a bound nobody has watched reject anything is indistinguishable from a comment. The count and
the empty-string rule need explicit CHECKs, since no type modifier expresses either.

`ck_targets_authorized_has_grant` ties status to basis in **one direction only**: `authorized`
requires an attached grant, so the status cannot claim an authority no row backs. This is FR-046 at
the schema level — the state that means "scan-eligible without an ownership proof" is unreachable
without a grant to point at.

**It is an implication, not an equality, and the difference is FR-041.** When a grant expires or is
revoked the target returns to `unverified`, and the grant stays attached: it is the record of what
authorized the traffic that was already sent, and the audit trail is unreadable without it. An
equality would force the service to null the column at exactly the moment the history becomes
interesting, so `unverified` with a grant attached is a legal and expected row — a target whose basis
has lapsed. What the constraint forbids is the reverse, an `authorized` target with nothing backing
it. The same implication covers `retired_from_status = 'authorized'`, so retiring an authorized
target cannot launder away the grant it stood on.

Eligibility therefore never reads `authorization_grant_id` as a permission by itself. The resolver
asks whether the grant is *live* — inside its window, unrevoked, and still covering the value — which
is why an attached grant on an ineligible target is not a contradiction.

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
gin_targets_labels        GIN       (labels)                                 -- label filter, FR-037
```

**Every GiST index here requires the `btree_gist` extension**, and requires it to exist at all
rather than as an optimisation: each leads with `organization_id`, which is a `uuid`, and core
PostgreSQL ships no GiST operator class for `uuid`. It is a trusted extension from PostgreSQL 13,
so a database owner can install it without superuser. Migration `0001` already creates `citext`.

**⚠️ The containment indexes do not serve the application role *directly*, and that is a property
of RLS rather than of the indexes. Reached through migration `0009`'s resolver functions, they
do** — see the note after this one. T017 measured it: for the owner these plans are
`Index Scan using gix_targets_network … Index Cond: (organization_id = … AND network >>= …)`; for
`recon_app` the same query demotes `>>=` to a `Filter` and scans the tenant's rows. The cause is
that `>>=` and `@>` are not marked leakproof, and PostgreSQL will not evaluate a non-leakproof
expression ahead of a row-security qual — an index condition is evaluated inside the access method,
which is ahead of everything. `texteq` **is** leakproof, so `ix_targets_org_normalized`,
`ix_grant_scope_domain` and `ix_exclusions_org_normalized` are unaffected and the ancestry step
indexes normally. The behaviour is pinned by
`backend/tests/integration/test_targets_indexes.py::TestContainmentIsFilteredUnderRowLevelSecurity`.

**Every containment read therefore goes through migration `0009`'s resolver functions** — D7,
ruled 2026-08-10. Four fixed `LANGUAGE sql` `SECURITY DEFINER` functions owned by a `NOLOGIN`
`recon_resolver` role read these four tables under a permissive policy, which is constant and so
folds away, leaving no security qual for `>>=` and `@>` to be ordered behind. Each function takes an
`organization_id` and returns nothing unless it equals the tenant context bound on the connection,
so `EXECUTE` confers no reach beyond the caller's own organization. `recon_app` keeps its tenant
policy, gains no `BYPASSRLS`, and `FORCE ROW LEVEL SECURITY` is untouched everywhere.

The application-side boundary is `backend/src/repositories/resolution.py`, and it is the only place
containment SQL is written: a second copy against `targets` would silently be the scanning version
again while reading identically.

### State machine

```text
                       ┌──────────────────────────────────────┐
  create (domain) ──▶ unverified ──verify ok──▶ verified ──────┤
                          ▲  │                    │            │
              check fails │  │            expiry / value edit  │
                          │  ▼                    │            ├──retire──▶ retired ──restore──▶ (prior state if its basis still holds, else unverified)
                    verification_failed ◀─────────┘            │
                                                               │
  attach to a live grant ──▶ authorized ───────────────────────┘
        (any kind — D4)          │
                       grant expires / revoked / scope narrowed
                                 ▼
                            unverified
```

`authorized` means the basis is a live grant, and it is reachable by **any** kind — a bug bounty
program's scope names domains as often as ranges. It is not terminal: expiry, revocation, or a
narrowed grant scope return the target to `unverified`, which is FR-041 expressed in the state
machine. `verification_failed` is distinct
from `unverified` because FR-022 requires the outcome to be visible — a target nobody has tried and
a target that failed are different facts, and collapsing them is how "we tried and it did not work"
becomes invisible.

**Retirement preserves the prior state, and `retired_from_status` is where it is kept.** Retiring a
target writes the state it interrupted into that column and **leaves `verified_at` and
`authorization_grant_id` intact** — the proof and the basis are facts about what happened, and
deleting them to satisfy a status column would destroy the audit trail retirement is supposed to
suspend rather than erase.

**Restore is conditional, not automatic.** It returns the target to `retired_from_status` only if
that basis is *still* good:

| Retired from | Restores to | When |
|---|---|---|
| `verified` | `verified` | `verification_expires_at` is still in the future |
| `verified` | `unverified` | verification lapsed while retired |
| `authorized` | `authorized` | the attached grant is live — inside its window, unrevoked, still covering the value |
| `authorized` | `unverified` | the grant expired, was revoked, or its scope no longer covers the target |
| `unverified` / `verification_failed` | that state | nothing to re-check |

**Downgrading to `unverified` is the default, and it is the safe direction.** A target comes back
from retirement no more trusted than it was when it left, and never more trusted than its basis
currently justifies. Restoring straight to `verified` on a lapsed proof would hand back scan
eligibility that expired while nobody was looking, which is exactly what FR-024 and FR-041 exist to
prevent — the whole point of an expiring basis is that time passing revokes it without anyone acting.

This is why the retirement columns are checked rather than trusted: `verified_at` surviving
retirement is what makes the first row of that table answerable at all, and
`verification_expires_at` sitting beside it is what makes the second row answerable without a
network call.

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

**The wording in force is ruling D5, version `2026-08-09`** — held in `Settings` so it is
deployment-visible, and reproduced verbatim in the spec. Changing the text without moving the
version is the one corruption this table cannot detect: every stored row would be accurate and every
label on it wrong.

**`ON DELETE CASCADE` deliberately.** FR-022 keeps the *audit* entries after a target is deleted, not
the attestation row — the audit log is the append-only record that survives, and duplicating that
guarantee in two places invites them to disagree. The audit entry for `target.created` carries the
attestation's identifying fields in its metadata.

---

## `authorization_grants` — the second basis (D4)

The record of an external right to test assets the tenant does not control.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `kind` | `grant_kind` NOT NULL | `bounty_program` \| `pentest_engagement` \| `customer_authorization` |
| `name` | `varchar(120)` NOT NULL | "Acme Public Bug Bounty", "Q3 external assessment" |
| `evidence_kind` | `evidence_kind` NOT NULL | `url` \| `document` |
| `evidence_ref` | `text` NOT NULL | Program URL, or storage key of the uploaded authorization |
| `scope_statement` | `varchar(4000)` NULL | The scope as published, verbatim. Human context |
| `effective_from` | `timestamptz` NOT NULL | |
| `expires_at` | `timestamptz` NOT NULL | **Not nullable.** FR-041 |
| `revoked_at` | `timestamptz` NULL | |
| `recorded_by_user_id` | `uuid` NOT NULL → `users.id` `ON DELETE RESTRICT` | |
| `created_at` / `updated_at` | `timestamptz` NOT NULL | |

```text
ck_grants_evidence_present    length(btrim(evidence_ref, E' \t\r\n')) > 0
ck_grants_window_ordered      expires_at > effective_from
ix_grants_org_live            (organization_id, expires_at) WHERE revoked_at IS NULL
```

**`expires_at` is NOT NULL, and that is the whole design.** A nullable expiry means "forever", and
an engagement that authorizes traffic forever is the thing this basis most easily degrades into.
The constraint is in the schema rather than the service for the same reason `projects` puts its
name check there — it must hold for any caller.

**`evidence_ref` is required by a `CHECK`, not by a Pydantic model.** FR-040 says a grant without a
retained artifact is not recordable; a validator can be bypassed by a future service path, a
constraint cannot.

**The trim character set is named explicitly, and that was a correction.** This constraint read
`length(btrim(evidence_ref)) > 0` until T015's tests were run against it: single-argument `btrim`
trims **spaces only**, so a tab or a newline satisfied the rule. A required field that a user can
fill with an invisible character is the exact bypass the CHECK was written to close, so the rule now
names what it trims rather than relying on a default that means less than it reads as.

## `grant_scope_entries`

What the grant actually covers. A target is authorized by a grant only if it falls inside one of
these (FR-042).

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `grant_id` | `uuid` NOT NULL → `authorization_grants.id` `ON DELETE CASCADE` | |
| `kind` | `target_kind` NOT NULL | `domain` \| `address` \| `range` |
| `normalized_value` | `text` NULL | Domain, A-label |
| `network` | `cidr` NULL | Addresses as `/32`/`/128`, as in exclusions |

```text
ux_grant_scope_value    UNIQUE (grant_id, kind, COALESCE(normalized_value, text(network)))
ix_grant_scope_domain   (organization_id, normalized_value)
gix_grant_scope_network GIST (organization_id, network inet_ops)
```

Same shape, same operators, same indexes as `targets` and `target_exclusions` — deliberately. The
resolver's containment and ancestry logic is written once and applied to three tables, which is
what keeps D4 from being a second scope system bolted alongside the first.

**Scope entries are validated by the same rules as targets** (FR-039 → FR-003 to FR-005). A grant
cannot declare reserved space into scope, which is the schema-level half of "the denylist applies
regardless of basis".

## Target ↔ grant attachment

`targets` gains one nullable column:

| Column | Type | Notes |
|---|---|---|
| `authorization_grant_id` | `uuid` NULL → `authorization_grants.id` `ON DELETE RESTRICT` | Set when the basis is a grant |

`RESTRICT` rather than `SET NULL` or `CASCADE`: silently nulling the column would leave a target
that *looks* attested and is no longer authorized by anything, which is precisely the state FR-046
exists to make impossible. Deleting a grant with attached targets must be refused; **revoking** it
is the supported action, and revocation is what FR-041 requires anyway — it preserves the record of
what was authorized when.

A target is authorized by **at most one grant at a time** in this specification. The spec's edge
case for a target inside two grants is answered by the resolver rather than the schema: overlapping
grants are a scope question, and the attachment records which one is the *basis of record*.

## `target_exclusions`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` PK | |
| `organization_id` | `uuid` NOT NULL | RLS column |
| `target_id` | `uuid` NULL → `targets.id` `ON DELETE CASCADE` | Set for a target-level exclusion |
| `grant_id` | `uuid` NULL → `authorization_grants.id` `ON DELETE CASCADE` | Set for a grant-level exclusion — a program's published out-of-scope list (FR-043) |
| `kind` | `target_kind` NOT NULL | `domain` \| `address` \| `range` |
| `normalized_value` | `text` NULL | Domain form, A-label |
| `network` | `cidr` NULL | Addresses stored as `/32` or `/128` so one column and one operator serve both |
| `created_by_user_id` | `uuid` NOT NULL | |
| `created_at` | `timestamptz` NOT NULL | |

Exactly one of `target_id` / `grant_id` is set — `ck_exclusions_one_owner`. Grant-level exclusions
exist because a bug bounty program's out-of-scope list belongs to the *program*, and copying it onto
every target from that program is duplication that drifts the moment the program updates it.
Precedence does not change: FR-013 is absolute and organization-wide, so both levels are read by the
same first step of the resolver and neither outranks the other.

```text
ck_exclusions_kind_value_consistent   (as for targets, address folded into network)
ux_exclusions_target_value            UNIQUE (target_id, kind, COALESCE(normalized_value, text(network)))
ux_exclusions_grant_value             UNIQUE (grant_id,  kind, COALESCE(normalized_value, text(network)))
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

**`ux_exclusions_grant_value` was added by T016, and its absence was a gap rather than a choice.**
Uniqueness over `target_id` alone leaves the grant side unconstrained: a grant-level row carries
NULL there, NULLs are distinct in a unique index, and a program's published out-of-scope list could
therefore be entered twice. FR-015 puts an exclusion count in the list view, so the duplicate
reaches the user as a wrong number rather than as harmless redundancy. Each index constrains only
its own kind of exclusion, for the same NULL reason.

**`created_by_user_id` references `users` with `ON DELETE RESTRICT`**, as every other `*_by_user_id`
column in this schema does. The table above originally gave it no target, which would have admitted
an exclusion attributed to a user who does not exist.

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

Fourteen new members on `AuditAction`, following the existing `project.*` naming:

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
grant.recorded                  # metadata carries kind, scope size, evidence kind — never the artifact
grant.amended
grant.revoked
grant.target_attached           # the moment a target gains a basis
grant.target_detached
```

`target.created` is named in the constitution's own list of security-relevant events. The
`sanitize_metadata` allowlist in `services/audit.py` gains entries for each — and the sanitizer is
where "never the token" is enforced, not the call site, because a call site can be forgotten.

---

## RLS

All eight tables through `enable_tenant_rls(...)` + `grant_app_crud(...)`, forced, per the helper's
own documentation about `FORCE` and the `NULLIF` empty-string trap.

**The cross-tenant test must fail when `FORCE` is removed.** That is the Phase B gate, not the
presence of the policy — `relrowsecurity` reporting true while the owner bypasses it is the exact
failure mode the helper's docstring warns about, and a test that passes either way proves nothing.
This project has recorded twice that a guard which cannot be shown to fail is worse than none.
