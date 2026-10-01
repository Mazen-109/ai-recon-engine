# Data Model: Scan Engine

**Feature**: 004-scan-engine | **Date**: 2026-10-01 | **Plan**: [plan.md](./plan.md)

Six new tables, all tenant-owned. Each carries a non-nullable `organization_id`, has RLS enabled
**and forced** via `migrations/helpers/rls.py`, and is added to `core/db.py`'s `TENANT_TABLES`.
`tests/security/test_cross_tenant.py` checks that list against `pg_attribute`.

```text
projects ─┐
          ├─< scans ─┬─< scan_targets >── targets   (SET NULL; value snapshotted)
targets ──┘          ├─< scan_jobs ──── probe_results   (1 : 0..1)
                     └─< scan_state_transitions >── scan_jobs (nullable)
users ──< outbound_messages
```

## Enums

| Enum | Values |
|---|---|
| `scan_type` | `reachability` (FR-002: recorded on every scan; Spec 005 adds values) |
| `scan_scope_kind` | `target`, `project` |
| `scan_state` | `queued`, `running`, `cancelling`, `succeeded`, `partially_succeeded`, `failed`, `refused`, `cancelled` |
| `scan_job_state` | `pending`, `running`, `retrying`, `succeeded`, `refused`, `failed`, `dead_lettered`, `cancelled` |
| `outbound_message_purpose` | `email_confirmation`, `confirmation_resend`, `password_reset`, `duplicate_registration_notice`, `password_changed_notice` |
| `outbound_message_state` | `pending`, `sending`, `retrying`, `sent`, `discarded`, `dead_lettered` |

`failed` is the job state for a **non-retryable** fault: one that a retry would reproduce
exactly. In this spec there is one, `observation_invalid`, which means the probe produced output
that `ProbeObservation` rejects. That is a defect in the engine, not in the network. Every
transient failure goes `retrying` → `dead_lettered` instead (R8).

Reasons (job terminal reasons, skip reasons, discard reasons) are `text` checked against
`contracts/dispatch.md`'s tables in the application rather than PostgreSQL enums, because Spec 005
adds reasons, and every enum label is a migration (T025a's lesson, measured twice).

---

## `scans`

One request to run one scan type over a scope fixed at creation (FR-006).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK |
| `organization_id` | uuid | no | FK `organizations` `ON DELETE CASCADE` |
| `project_id` | uuid | no | FK `projects` `ON DELETE RESTRICT`. A project with scan history cannot be hard-deleted (FR-034) |
| `scan_type` | `scan_type` | no | |
| `scope_kind` | `scan_scope_kind` | no | |
| `scope_target_id` | uuid | yes | FK `targets` `ON DELETE SET NULL`. Set iff `scope_kind = 'target'` at creation |
| `scope_label` | text | no | Snapshot: the target's value or the project's name at creation, so history survives deletion |
| `state` | `scan_state` | no | default `queued` |
| `hosts_total` | integer | no | After de-duplication (FR-007), ≤ the per-scan cap (FR-007a) |
| `targets_skipped` | integer | no | Targets skipped at creation (IPv6 ranges), default 0 |
| `created_by_user_id` | uuid | yes | FK `users` `ON DELETE SET NULL`. The scan outlives the user (spec edge case) |
| `created_at` | timestamptz | no | |
| `started_at` | timestamptz | yes | Set on `queued → running` |
| `finished_at` | timestamptz | yes | Set iff the state is terminal |
| `cancel_requested_at` | timestamptz | yes | |
| `cancel_requested_by_user_id` | uuid | yes | FK `users` `ON DELETE SET NULL` |
| `correlation_id` | uuid | no | The creating request's `X-Request-ID` (FR-035) |
| `retry_of_scan_id` | uuid | yes | FK `scans` `ON DELETE RESTRICT` (FR-027) |
| `origin_correlation_id` | uuid | yes | Set iff `retry_of_scan_id` is set |
| `updated_at` | timestamptz | no | Bumped on every state change and job completion; the poll's change marker (R13) |

**Constraints**
- `ck_scans_scope`: `scope_kind = 'project'` ⇒ `scope_target_id IS NULL`. A target scan's
  `scope_target_id` may later become null when the target is deleted; `scope_label` keeps its
  identity.
- `ck_scans_finished`: `finished_at IS NOT NULL` ⇔ `state` is terminal.
- `ck_scans_started`: `state = 'queued'` ⇒ `started_at IS NULL`.
- `ck_scans_retry`: `(retry_of_scan_id IS NULL) = (origin_correlation_id IS NULL)`.
- `ck_scans_cancel`: `cancel_requested_by_user_id IS NOT NULL` ⇒ `cancel_requested_at IS NOT NULL`
  (the user may later be removed, which nulls only the first).

**Indexes**
- `ix_scans_org_project_created` on `(organization_id, project_id, created_at DESC, id DESC)`:
  history list, newest first, cursor-paged (FR-031).
- `ix_scans_org_created` on `(organization_id, created_at)`: the hourly creation cap (FR-016).
- `ix_scans_org_state` partial on `(organization_id, state, created_at) WHERE state IN ('queued','running','cancelling')`:
  promotion and the concurrency cap (FR-014).

**State machine (FR-017)**

```text
            ┌───────── cancel ─────────┐
            │                          ▼
 queued ──promote──► running ──cancel──► cancelling ──all jobs terminal──► cancelled
   │                    │
   │                    └──all jobs terminal──► succeeded | partially_succeeded | failed | refused
   └──cancel──► cancelled
```

Terminal states are never left; the transition SQL is conditional on the source state. The
terminal state is derived from the jobs by FR-019's ordered rule:
1. cancellation recorded before every job was terminal → `cancelled`;
2. all `succeeded` → `succeeded`;
3. all `refused` → `refused`;
4. none `succeeded` and at least one `failed`/`dead_lettered` → `failed`;
5. otherwise → `partially_succeeded`.

Cancelled jobs count as "not succeeded" for rules 2–5, which are only reached when no
cancellation was recorded.

---

## `scan_targets`

The scope snapshot (FR-006): which targets a scan covers, and the database's enforcement of one
active scan per target (FR-013).

| Column | Type | Null | Notes |
|---|---|---|---|
| `scan_id` | uuid | no | PK part, FK `scans` `ON DELETE CASCADE` |
| `target_ref` | uuid | no | PK part. The target's id at creation, kept after deletion |
| `target_id` | uuid | yes | FK `targets` `ON DELETE SET NULL`. Null once the target is deleted |
| `organization_id` | uuid | no | |
| `target_value` | text | no | Snapshot of the normalized value |
| `target_kind` | `target_kind` | no | Spec 003's enum |
| `hosts` | integer | no | Hosts this target contributed after de-duplication (0 if skipped) |
| `skip_reason` | text | yes | `ipv6_range_not_enumerated`, the only creation-time skip |
| `active` | boolean | no | True while the scan is `queued`/`running`/`cancelling`; cleared in the transaction that makes the scan terminal |

**Constraints and indexes**
- `uq_scan_targets_active_target`: unique partial index on `(target_id) WHERE active`. This **is**
  FR-013. A second concurrent creation for the same target fails here, and the API maps the
  violation to `409 scan_already_active`, naming the holder.
- `ix_scan_targets_target` on `(organization_id, target_ref, scan_id)`: "scans that covered this
  target" (FR-032).

**Why a target with an active scan cannot be deleted.** Spec 003's delete would set `target_id`
null and release the index slot mid-scan. The target delete service refuses with
`409 target_has_active_scan` instead. That is a one-line check added to `lifecycle.py`, with a
test.

---

## `scan_jobs`

One host within one scan: the unit of dispatch, checking, rate limiting and retry (ruling D2).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK |
| `organization_id` | uuid | no | |
| `scan_id` | uuid | no | FK `scans` `ON DELETE CASCADE` |
| `host` | text | no | Normalized hostname (A-label) or address literal |
| `host_kind` | text | no | `hostname` or `address` |
| `source_target_ref` | uuid | no | The scope target that contributed this host (the first, when several did) |
| `state` | `scan_job_state` | no | default `pending` |
| `attempt_count` | smallint | no | default 0; incremented by each claim |
| `next_attempt_at` | timestamptz | no | default `now()`; pushed out by the backoff (R8) |
| `enqueued_at` | timestamptz | yes | Last time the tick published it; suppresses republishing for 60 s (`contracts/queue.md`) |
| `lease_token` | uuid | yes | Set by a claim; every later write is fenced on it (R1) |
| `lease_expires_at` | timestamptz | yes | Set iff `state = 'running'` |
| `terminal_reason` | text | yes | Set iff the state is terminal (FR-018); values in `contracts/dispatch.md` |
| `last_failure` | text | yes | Most recent transient failure reason, kept through `retrying` |
| `decision_eligible` | boolean | yes | The dispatch check's answer for the **host** (FR-012). Null until dispatched |
| `decision_reason` | text | yes | The resolver's `reason` |
| `decision_basis` | text | yes | `ownership` / `grant` / null |
| `decision_grant_id` | uuid | yes | **No FK**: a grant may later be deleted, and the record of what authorized the traffic must not change or vanish when it is |
| `decision_target_id` | uuid | yes | The deciding target (`matched_target_id`), no FK, same reason |
| `dispatched_at` | timestamptz | yes | First claim that reached the dispatch check |
| `finished_at` | timestamptz | yes | Set iff the state is terminal |

**Constraints**
- `uq_scan_jobs_scan_host`: unique `(scan_id, host)`, so a host is probed once per scan
  (FR-007).
- `ck_scan_jobs_lease`: `(state = 'running') = (lease_expires_at IS NOT NULL)`.
- `ck_scan_jobs_terminal`: terminal ⇔ `finished_at IS NOT NULL` ⇔ `terminal_reason IS NOT NULL`.
- `ck_scan_jobs_basis`: `decision_basis IS NOT NULL` ⇒ `decision_eligible`. This is the
  database's echo of `Decision.deny` being unable to carry a basis (FR-046 in Spec 003).
- `ck_scan_jobs_grant`: `decision_basis = 'grant'` ⇔ `decision_grant_id IS NOT NULL`.

**Indexes**
- `ix_scan_jobs_scan_state` on `(scan_id, state)`: progress counts and finalization.
- `ix_scan_jobs_due` partial on `(organization_id, next_attempt_at) WHERE state IN ('pending','retrying')`:
  the scheduler's enqueue.
- `ix_scan_jobs_lease` partial on `(lease_expires_at) WHERE state = 'running'`: the lease
  sweep.

**State machine (FR-018)**

```text
pending ──claim──► running ──observation──► succeeded
   ▲                  │ ├──refusal──────────► refused
   │                  │ ├──cancel seen──────► cancelled
   │                  │ └──transient fault──► retrying ──next claim──► running …
   │                  │                         └──attempts exhausted──► dead_lettered
   └──(never re-entered)
pending | retrying ──scan cancelled──► cancelled
running ──lease lapses──► retrying   (or cancelled, if the scan is cancelling)
```

---

## `probe_results`

The observation for one host (FR-020 to FR-022). **At most one per job**, by primary key, which
is SC-008's "no host has more than one result record" held by the schema.

| Column | Type | Null | Notes |
|---|---|---|---|
| `job_id` | uuid | no | PK, FK `scan_jobs` `ON DELETE CASCADE` |
| `organization_id` | uuid | no | |
| `scan_id` | uuid | no | FK `scans` `ON DELETE CASCADE`; denormalized for the per-host listing |
| `resolved` | boolean | no | False ⇒ "did not resolve" (FR-022); also true for an address host |
| `observation` | jsonb | no | A `ProbeObservation`, validated by Pydantic on write **and** on read |
| `complete` | boolean | no | False when written by a cancelled job (Story 4 scenario 3) |
| `observed_at` | timestamptz | no | |

`ProbeObservation` (schema version 1):

```text
{
  "v": 1,
  "addresses": [
    { "address": "93.184.215.14",
      "disposition": "probed" | "skipped" | "not_probed",
      "skip_reason": "denylisted" | "excluded" | "no_authorization_basis" | "address_limit" | null,
      "ports": [ { "port": 443, "outcome": "accepted" | "refused" | "timed_out" | "unreachable",
                   "elapsed_ms": 41 } ] }
  ]
}
```

**Why `jsonb` and not a per-port table.** The observation is read whole, and only on the scan
detail. Spec 006 normalizes ports into an asset inventory, and that is the spec that needs
queryable ports. A table now would be a schema decision made a spec early. The Pydantic model is
the contract, and `v` is what lets Spec 006 migrate it.

---

## `scan_state_transitions`

The timeline (FR-017, FR-030, FR-033): one append-only row per state change of a scan or a job.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK (time-ordered UUIDv7 from `core/ids.py`, so `id` order is insertion order) |
| `organization_id` | uuid | no | |
| `scan_id` | uuid | no | FK `scans` `ON DELETE CASCADE` |
| `job_id` | uuid | yes | FK `scan_jobs` `ON DELETE CASCADE`. Null for a scan transition |
| `from_state` | text | yes | Null for the creation row |
| `to_state` | text | no | |
| `reason` | text | yes | |
| `actor_user_id` | uuid | yes | Set for user-caused transitions (cancel); null for engine ones |
| `occurred_at` | timestamptz | no | |

**Append-only for the application**: `recon_app` holds `SELECT, INSERT` only. `UPDATE`/`DELETE`
are revoked, matching how `0002` treats `audit_entries`, without its trigger, since this is a
timeline and not the compliance record.

**Index**: `ix_scan_transitions_scan` on `(scan_id, job_id NULLS FIRST, id)`, giving the scan
timeline first and then each job's.

---

## `outbound_messages`

The outbox (FR-038 to FR-042, research R10). **Carries no body and no token.**

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | uuid | no | PK |
| `organization_id` | uuid | no | The recipient's organization (R10: always known) |
| `user_id` | uuid | yes | FK `users` `ON DELETE SET NULL`. Null ⇒ discarded `recipient_gone` at delivery |
| `purpose` | `outbound_message_purpose` | no | |
| `state` | `outbound_message_state` | no | default `pending` |
| `attempt_count` | smallint | no | default 0 |
| `next_attempt_at` | timestamptz | no | default `now()` |
| `enqueued_at` | timestamptz | yes | As for jobs |
| `lease_token` | uuid | yes | As for jobs |
| `lease_expires_at` | timestamptz | yes | Set iff `state = 'sending'` |
| `last_failure` | text | yes | A failure **code** (`smtp_timeout`, `smtp_4xx`, …), never provider text |
| `discard_reason` | text | yes | Set iff `discarded`: `recipient_gone`, `superseded`, `already_confirmed`, `expired` |
| `correlation_id` | uuid | no | The originating request's |
| `created_at` | timestamptz | no | |
| `sent_at` | timestamptz | yes | Set iff `sent` |

**Constraints**: `ck_outbound_sending_lease`, `ck_outbound_sent`, `ck_outbound_discard`, in the
same shape as the job constraints.

**Indexes**
- `ix_outbound_due` partial on `(next_attempt_at) WHERE state IN ('pending','retrying')`: the
  relay.
- `ix_outbound_lease` partial on `(lease_expires_at) WHERE state = 'sending'`.
- `ix_outbound_user_purpose` on `(user_id, purpose, created_at DESC)`: the `superseded`
  check.

**No recipient address column.** The address is read from `users` at delivery. A user who changes
their address before delivery therefore receives the message at the new address, and the outbox
never holds a copy of personal data that would outlive its owner's edits.

---

## Roles and functions (migration-level, research R3)

| Object | Kind | Holds |
|---|---|---|
| `recon_dispatch` | `LOGIN` role | `EXECUTE` on the five functions below; **no table privilege** |
| `recon_dispatch_reader` | `NOLOGIN` role | `SELECT` on `scans`, `scan_jobs`, `outbound_messages`, plus column-level `UPDATE (enqueued_at)` on the last two; owns the functions; RLS policies for this role only (`USING (true)`) on those three tables |
| `dispatch_orgs_with_queued_scans()` | `SECURITY DEFINER`, `LANGUAGE sql` | `→ (organization_id)` |
| `dispatch_due_jobs(per_org_window int)` | same, `VOLATILE` | `→ (organization_id, job_id)`, at most `window − in flight` per organization; stamps `enqueued_at` |
| `dispatch_expired_leases()` | same | `→ (kind text, organization_id, id)` for jobs and messages |
| `dispatch_due_messages(max int)` | same, `VOLATILE` | `→ (organization_id, message_id)`; stamps `enqueued_at` |
| `dispatch_queue_depth()` | same | `→ (queue text, state text, n bigint)`: aggregates only, no org |

`tests/security/test_dispatch_boundary.py` asserts each property, mirroring
`test_resolver_boundary.py`:
- `recon_dispatch` cannot `SELECT` any table;
- no function returns a column beyond those listed;
- every function is `LANGUAGE sql` and `SECURITY DEFINER` with a pinned `search_path`;
- `recon_app` cannot `EXECUTE` any of them.

The per-organization usage gauge (FR-043) is computed by the tenant-scoped path after discovery,
not by these functions. The only cross-tenant aggregate is `dispatch_queue_depth`, which carries
no organization identity.

---

## Audit actions (seven new `AuditAction` members, enum migration)

| Action | Written when | `audit_metadata` |
|---|---|---|
| `scan.created` | Scan inserted | `scope_kind`, `hosts_total`, `targets_skipped`, preview counts are **not** stored (the preview is not part of the record) |
| `scan.job_dispatched` | A job passed the dispatch check and is about to connect | `host`, `basis`, `basis_grant_id`, `decision_target_id`, `addresses_probed` |
| `scan.job_refused` | A job ended `refused` | `host`, `reason`, `decision_target_id` |
| `scan.cancel_requested` | Cancel accepted | `from_state` |
| `scan.retry_requested` | A retry scan created | `retry_of_scan_id`, `hosts` |
| `scan.finished` | Scan reached a terminal state | `state`, counts by job state |
| `scan.job_dead_lettered` | A job exhausted its retries | `host`, `last_failure`, `attempts` |

`actor_user_id` is the scan's `created_by_user_id` for engine-written entries. The traffic was sent
on that user's request and under the organization's basis (spec edge case: a removed user's scan
continues). It is the cancelling or retrying user for those two actions. `resource_type = 'scan'`,
`resource_id = scan.id`. `correlation_id` is the scan's (FR-035). A new `SCAN_ACTIONS` group joins
`ACTION_GROUPS`.

**Volume.** A 4,096-host scan writes about 4,100 audit rows. That is the constitution's cost of
"every dispatched scan MUST be attributable", stated rather than avoided. Per-job attribution is
what SC-007 measures.

---

## Validation rules carried from the spec

| Rule | Where |
|---|---|
| Scope target must belong to the path's project, and the project must not be archived (Story 1 sc. 6, Story 3 sc. 5) | Service, before expansion |
| Host count ≤ cap after de-duplication (FR-007a) | Expansion, early exit |
| ≥ 1 eligible target at creation (FR-004) | Creation, early exit |
| One active scan per target (FR-013) | `uq_scan_targets_active_target` |
| ≤ 30 creations per org per hour (FR-016) | Creation, under advisory lock |
| Retry only from a terminal scan with ≥ 1 `failed`/`dead_lettered` job (FR-027) | Service; `409 nothing_to_retry` otherwise |
| Cancel only `queued`/`running` (FR-029) | Conditional update; `409 scan_not_cancellable` |
| Observations validated on write and read | `ProbeObservation` (Pydantic, `extra="forbid"`) |
