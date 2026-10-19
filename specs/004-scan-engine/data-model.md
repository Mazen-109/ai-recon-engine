# Data Model: Scan Engine

**Phase 1 output for** [plan.md](./plan.md). Five new tables in two migrations, plus seven audit
actions. Every table carries a non-nullable `organization_id`, has RLS enabled and **forced**
through `migrations/helpers/rls.py`, and is reachable only through an organization-scoped parent.
None is exempt, so Complexity Tracking stays empty.

| Migration | Tables | Why separate |
|---|---|---|
| `0013_scan_engine` | `scans`, `scan_transitions`, `scan_attempts`, `outbox_instructions`; role `recon_relay`; seven `audit_action` labels | The scan lifecycle and the queue it runs on |
| `0014_outbound_messages` | `outbound_messages` | US6 changes the authentication path, so it ships and rolls back on its own |

`0013`'s downgrade inherits `0010`'s property: `ALTER TYPE … ADD VALUE` cannot be undone while an
audit row uses a new label, and the downgrade refuses, loudly, once a scan has been audited.

---

## `scans`

One request to perform reconnaissance against one target (spec: Key Entities → Scan).

| Column | Type | Rules |
|---|---|---|
| `id` | uuid (v7) | PK |
| `organization_id` | uuid | NOT NULL, FK `organizations` |
| `project_id` | uuid | NOT NULL, FK `projects` **ON DELETE CASCADE** (FR-034) |
| `target_id` | uuid | NOT NULL, FK `targets` **ON DELETE CASCADE** (FR-034) |
| `target_value` | text | NOT NULL. The target's normalized value **at creation** (FR-003). Compared before every step (FR-018) |
| `target_kind` | `target_kind` | NOT NULL. Decides the preflight branch (research R5) |
| `state` | text | NOT NULL, CHECK in `queued`, `running`, `cancelling`, `succeeded`, `failed`, `blocked`, `cancelled` |
| `reason` | text | NULL while non-terminal. CHECK in the closed set below. Required when `state` is `failed`, `blocked` or `cancelled` |
| `eligibility_reason` | text | NULL unless `reason = target_no_longer_eligible` or the creation refusal. Holds Spec 003's `Reason` verbatim |
| `basis` | text | NOT NULL, CHECK in `ownership`, `grant`. Snapshot (research R6) |
| `basis_grant_id` | uuid | NULL unless `basis = grant`. **No FK**: the snapshot must survive the grant's deletion |
| `basis_target_id` | uuid | The `matched_target_id` the decision named. No FK, same reason |
| `created_by_user_id` | uuid | NOT NULL, FK `users` |
| `cancelled_by_user_id` | uuid | NULL, FK `users` |
| `retry_of_scan_id` | uuid | NULL, FK `scans` ON DELETE SET NULL (FR-026) |
| `correlation_id` | uuid | NOT NULL. The creating request's ID (FR-032) |
| `idempotency_key` | text | NULL. ≤ 128 chars (FR-007) |
| `attempt_count` | smallint | NOT NULL, default 0. Automatic attempts so far (FR-024) |
| `lease_owner` | text | NULL. Worker identity holding the scan (research R3) |
| `lease_expires_at` | timestamptz | NULL |
| `deadline_at` | timestamptz | NULL until first Running. `started_at + max duration` (FR-022) |
| `created_at`, `started_at`, `finished_at` | timestamptz | `created_at` NOT NULL. The others are set by transitions |

**Indexes and constraints**

- `uq_scans_active_target` — **partial unique** on `(target_id)` WHERE `state IN ('queued','running','cancelling')`. This is FR-008, enforced by the database (research R9).
- `uq_scans_idempotency` — unique on `(organization_id, idempotency_key)` WHERE `idempotency_key IS NOT NULL`. Keys are kept for 24 hours; older keys are nulled by the retention job.
- `ix_scans_target_listing` — `(target_id, created_at DESC, id DESC)`. Target history, FR-029.
- `ix_scans_project_listing` — `(project_id, created_at DESC, id DESC)`. Project history, FR-029. The same shape as `0012`'s target listing index, which was measured.
- `ix_scans_org_active` — `(organization_id)` WHERE `state = 'running'`. The FR-019 count.
- A trigger refuses any `UPDATE` that changes `state` on a row whose current state is terminal (FR-012, research R10).

**Reason set** (FR-014, closed):

| `state` | Allowed `reason` |
|---|---|
| `blocked` | `target_no_longer_eligible`, `denied_by_denylist`, `target_changed` |
| `failed` | `unresolvable`, `timed_out`, `retries_exhausted`, `internal_error` |
| `cancelled` | `cancelled_by_user`, `target_deleted` |

`target_deleted` exists for the instant between FR-034's stop and the cascade, so the audit entry
written for that stop names the cause. The row itself is then deleted. The stop uses only FR-010
edges: a Running scan passes through Cancelling, inside the deleting transaction.

## `scan_transitions`

Append-only. One row per state change (FR-011). `recon_app` has `INSERT` and `SELECT` only, the
same arrangement as `audit_entries`.

| Column | Type | Rules |
|---|---|---|
| `id` | uuid (v7) | PK. Ordering within a scan is by `id` |
| `organization_id` | uuid | NOT NULL |
| `scan_id` | uuid | NOT NULL, FK `scans` ON DELETE CASCADE |
| `from_state` | text | NULL only for the creation row |
| `to_state` | text | NOT NULL |
| `reason` | text | Same closed set as `scans.reason`, plus `retry_scheduled` (Running → Queued) and `worker_lost` (lease lapse) |
| `attempt` | smallint | The attempt this transition belongs to, if any |
| `occurred_at` | timestamptz | NOT NULL, default `now()` |

## `scan_attempts`

One execution of the scan's work by a worker (spec: Key Entities → Scan attempt).

| Column | Type | Rules |
|---|---|---|
| `id` | uuid (v7) | PK |
| `organization_id`, `scan_id` | uuid | NOT NULL. `scan_id` FK CASCADE |
| `number` | smallint | NOT NULL. Unique with `scan_id`. 1-based |
| `worker` | text | NOT NULL |
| `started_at`, `ended_at` | timestamptz | `ended_at` NULL while running |
| `outcome` | text | NULL while running. Otherwise `succeeded`, `transient_error`, `failed`, `blocked`, `cancelled`, `lease_lost` |
| `error_code` | text | Machine-readable. Never free text from a tool or resolver (Principle V) |
| `resolved_addresses` | `inet[]` | What preflight resolved (research R5). Bounded to 64 entries |

## `outbox_instructions`

A unit of work written with what it concerns, and published only after commit (research R1).

| Column | Type | Rules |
|---|---|---|
| `id` | uuid (v7) | PK |
| `organization_id` | uuid | NOT NULL |
| `kind` | text | CHECK in `scan.run`, `scan.lease_check`, `scan.deadline`, `message.deliver` |
| `subject_id` | uuid | The scan or message. **No FK**: an instruction may outlive its subject, and the worker must find a deleted scan and do nothing |
| `correlation_id` | uuid | NOT NULL. Copied from the originating request (FR-032) |
| `available_at` | timestamptz | NOT NULL, default `now()`. Future for retries, capacity waits and deadlines |
| `status` | text | CHECK in `pending`, `dispatched`, `done`, `dead` |
| `attempts` | smallint | Publish and delivery attempts |
| `last_error` | text | Machine-readable code |
| `created_at`, `dispatched_at`, `finished_at` | timestamptz | |

- `ix_outbox_due` — `(available_at)` WHERE `status = 'pending'`. The relay's only query.
- Payload is **ids only** (research R4). Nothing here is tenant data beyond the fact that work exists.
- `dead` is FR-025's dead-letter record. It stays until a retention decision is made; it is not deleted on a timer.
- `recon_relay` sees every row through a dedicated policy, and has `SELECT` and `UPDATE (status, attempts, last_error, dispatched_at)` and nothing else. `recon_app` sees only its organization's rows.

## `outbound_messages`  *(migration 0014)*

An account email waiting for, or past, delivery (FR-035, FR-036, research R7).

| Column | Type | Rules |
|---|---|---|
| `id` | uuid (v7) | PK |
| `organization_id` | uuid | NOT NULL. The organization of the addressed account |
| `kind` | text | CHECK in `confirmation`, `confirmation_resend`, `password_reset`, `duplicate_registration`, `password_changed` |
| `recipient_hash` | text | HMAC of the normalized address. The operator can correlate deliveries without the address |
| `sealed_body` | bytea | AES-GCM ciphertext of the rendered message. **NULL after delivery, and after `expires_at`** |
| `expires_at` | timestamptz | The carried token's expiry, or 24 h for notices |
| `state` | text | CHECK in `pending`, `delivered`, `undelivered` |
| `attempts` | smallint | |
| `last_error` | text | Machine-readable code. Never the provider's free text |
| `created_at`, `delivered_at` | timestamptz | |

- `ck_outbound_messages_scrubbed` — `state = 'pending' OR sealed_body IS NULL`. A finished row cannot hold a link. An undelivered message is scrubbed when its retries run out, not only at `expires_at`, since nothing will read it again.
- `ix_outbound_messages_state` — `(state, created_at)`, for `messages_undelivered` and the operator's "what is stuck" query.
- `recon_app` has `SELECT`, `INSERT` and `UPDATE`, and no `DELETE`: the row is the operator's record. `recon_relay` has nothing; it sees only the `message.deliver` instruction.

The message body is never logged and never returned by any endpoint (FR-036).

---

## State machine

FR-009 and FR-010. Terminal states are boxed, and the clarified **Blocked** state is separate from
**Failed**.

```text
             ┌──────────── cancel ───────────────► [Cancelled]
             │                                         ▲
 create ─► Queued ──take──► Running ──step ok──► [Succeeded]
             │ ▲              │  │ │
             │ └─retry/lapse──┘  │ └──cancel──► Cancelling ──► [Cancelled]
             │                   │                  │
             ├─ineligible/──► [Blocked] ◄──ineligible/denylist/changed
             │  changed          │                  │
             └─────────────► [Failed] ◄──unresolvable/timeout/exhausted
                                                    └──timeout──► [Failed]
```

| From → To | Trigger | Reason recorded |
|---|---|---|
| Queued → Running | Worker take (R3) | — |
| Queued → Cancelled | User cancel, or target/project deletion (FR-034) | `cancelled_by_user` / `target_deleted` |
| Queued → Blocked | Eligibility no, or target value changed, at take | `target_no_longer_eligible` / `target_changed` |
| Queued → Failed | `internal_error` only. The deadline is set at take, so it never fails a scan that has not started | `internal_error` |
| Running → Succeeded | Preflight completes clean | — |
| Running → Failed | `unresolvable`, `timed_out`, `retries_exhausted`, `internal_error` | as named |
| Running → Blocked | Eligibility no, denylist hit, target changed | as named |
| Running → Cancelling | User cancel, or deletion | `cancelled_by_user` / `target_deleted` |
| Running → Queued | Transient step error with retries left; or a lapsed lease, found by `scan.lease_check` or by a take of an expired lease (followed at once by Queued → Running) | `retry_scheduled` / `worker_lost` |
| Cancelling → Cancelled | Worker observes the request before its next step; or deletion completes it in the same transaction | `cancelled_by_user` / `target_deleted` |
| Cancelling → Failed | Deadline passes while Cancelling | `timed_out` |

A scan that is **Cancelling** and would be Blocked ends **Cancelled**. The user asked first, and a
cancelled scan already sends nothing.

## Audit actions

Seven new `audit_action` labels (CR-Audit, FR-033). Each entry carries `resource_type='scan'`,
`resource_id`, the scan's `correlation_id`, and metadata
`{target_id, project_id, basis, basis_grant_id, reason?, eligibility_reason?}`. The basis is in
metadata because the clarified FR-034 requires the audit entries alone to say which basis authorized
a scan whose row has been deleted.

| Action | When | Actor |
|---|---|---|
| `scan.created` | Scan committed | the user |
| `scan.refused` | Creation refused by eligibility, or by FR-008 | the user. `resource_id` is null and `target_id` is in metadata |
| `scan.cancelled` | Reached Cancelled | the cancelling user, or the system for `target_deleted`, with the originating user in metadata |
| `scan.retried` | User retry created a new scan | the user. Metadata names both scans |
| `scan.succeeded` | Terminal | system. The originating user is in metadata |
| `scan.failed` | Terminal | system |
| `scan.blocked` | Terminal | system |

`sanitize_metadata`'s allowlist gains exactly the keys above. Spec 001 made that allowlist the
reason no raw payload can enter an audit row.
