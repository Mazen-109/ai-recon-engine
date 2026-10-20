# Tasks: Scan Engine

**Input**: Design documents from `/specs/004-scan-engine/`

**Prerequisites**: [plan.md](./plan.md) (required), [spec.md](./spec.md) (7 user stories, 40 FRs,
4 clarifications), [research.md](./research.md) (R1–R10), [data-model.md](./data-model.md)
(5 tables, 7 audit actions), [contracts/](./contracts/) (openapi.yaml · component-states.md),
[quickstart.md](./quickstart.md)

**Tests**: Required, and tiered by risk under Constitution Principle IV.

- **Test-first (NON-NEGOTIABLE)** covers the eligibility gate at creation **and before every step**,
  tenant scoping of every route and of the worker's session, the `recon_relay` policy, and US6's
  change to the authentication path. Each such task is marked ⚠️ and **MUST be written and
  observed failing before** its implementation task.
- **Required before merge**: a contract test per operation (six in `openapi.yaml`, five
  id-addressed); an integration test per tenant-isolation boundary; **a state test per
  scan-lifecycle transition, including failure and cancellation paths**. T009 generates those from
  the transition table, so a transition without a test cannot exist.
- **Two security reviews are required before merge** (constitution gate 7): one for the scan-dispatch path (T093a) and one for US6's change to the authentication path (Phase 8).
- **No test touches a real host.** DNS goes through the resolver port's fake adapter (research R5),
  and email through the existing filesystem adapter.
- CI enforces ≥80% line coverage on `src/`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to
- ⚠️: Test-first and NON-NEGOTIABLE. It must fail before its implementation task

## Path Conventions

Web app layout per plan.md: `backend/src/`, `backend/tests/`, `frontend/src/`, `frontend/tests/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Dependencies, configuration, processes, and a measured baseline.

- [X] T001 Add `celery[redis]` and `cryptography` (declared directly, research R7) to `backend/pyproject.toml`, refresh `backend/uv.lock`, and confirm `pip-audit --strict` stays clean. **Three things the task did not anticipate.** (1) `kombu[redis]` caps redis-py below 6.5 while testcontainers 4.15's `redis` extra requires 7 or newer, and uv resolved the conflict by silently downgrading testcontainers to 4.13.3, which lacks `testcontainers.community`, so every integration test errored. The `redis` extra is dropped and the suite starts Redis as a generic container waiting on its ready line. redis-py is now 6.4 (from 8.0). (2) The sync moved the venv from Python 3.14 to 3.12, as `.python-version` had long required, and that surfaced a real bug in `AuthThrottle.record_source_failure`: sorted-set members were `f"{time.time()}:{id(self)}"`, and on Windows under 3.12 the clock advances in about 15 ms steps, so five failures in one step counted as one. Members now carry a `uuid4`. (3) redis-py 6.4 leaves `from_url` unannotated (one `type: ignore`, explained). `pip-audit --strict` clean
- [X] T002 [P] Add the scan engine settings to `backend/src/core/config.py`: broker URL, per-organization running limit (5), retry ceiling (3), backoff base and cap (5 s × 3ⁿ, ≤ 5 min), scan deadline (15 min), lease (45 s) and renewal (15 s), relay poll interval (500 ms), message sealing key, and the three dev switches `DEV_RESOLVER_OVERRIDES`, `DEV_RESOLVER_FAIL` and `DEV_PREFLIGHT_HOLD_SECONDS`. **Settings validation refuses to start when any dev switch is set and `environment` is `production`**. Test it in `backend/tests/unit/test_scan_settings.py`. *(Done. The task first cited a production guard on the console email adapter as precedent; there is none, so this is the first.)*
- [X] T003 [P] Add `relay` and `worker` services to `docker-compose.yml`. They use the API's image with a different command, run as a non-root user with a read-only root filesystem, and have CPU and memory limits (Principle V). Behind an `engine` profile, so `docker compose up -d` still starts infrastructure only, as Spec 001's quickstart says
- [X] T004 [P] Add scan, outbox-instruction and outbound-message factories to `backend/tests/conftest.py`. Also add a `scan_eligible_target` fixture that produces a verified domain **and** a grant-covered address through Spec 003's real services, never by writing `status` directly. *Done: `seed_scan_tenant`, `insert_scan`, `insert_instruction`, and `role_sessions`/`sessionmaker_for` (one engine per role URL for the session, since the loop is session-scoped). Two parts moved to their first consumer: the outbound-message factory to US6 (T080), and `scan_eligible_target` to US1 (T033), because it needs the API path and no Phase 2 test asks eligibility*
- [X] T005 Record the pre-change baseline (backend and frontend test counts and both coverage figures) in `PROJECT-LOG.md` *Recorded in PROJECT-LOG 2026-10-18: 1,669 passed and 4 failed on Python 3.12, the venv's first run on CI's interpreter. The four were a real throttle bug (see T001). The run's 85.69% coverage is not a clean baseline, because the new modules were already in `src/` at 0%.*

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The lifecycle core, the schema and roles, the outbox and relay, the Celery app, and the
resolver port. **No user story can begin until this phase completes.**

### Lifecycle core: pure, written first (plan Phase A)

- [X] T006 Create `backend/src/models/scan.py`, starting with the enums only: `ScanState` (seven values), `ScanReason` (the closed set in data-model.md §Reason set, plus `retry_scheduled` and `worker_lost`), and `TERMINAL_STATES`
- [X] T007 Write the transition table as one frozen mapping in `backend/src/services/scans/lifecycle.py`, exactly FR-010's set, with an `allowed_reasons(from, to)` lookup. It holds no I/O and no database code yet
- [X] T008 Write the rule that a scan which is Cancelling and would become Blocked ends **Cancelled** (data-model.md §State machine) in `backend/src/services/scans/lifecycle.py`, as a function of the table, not as a special case at call sites
- [X] T009 Generate the state tests in `backend/tests/unit/test_scan_transitions.py` **from the table**. There is one test per allowed transition, one per disallowed `(from, to)` pair over all 49 pairs (refused, nothing changes), and one asserting that every terminal state has no outgoing edge. **Prove they bite**: deleting one edge from the table must fail exactly the test named for it (research R10) *Done, with one change of method: the tests are generated from **FR-010's own sentence in spec.md**, not from the table. Generating from the table is circular, since deleting an edge deletes its test. Mutation-checked: removing Running → Cancelling fails three named tests.*

### Schema, roles and audit (plan Phase B)

- [X] T010 Create `backend/migrations/versions/0013_scan_engine.py` with `scans`, `scan_transitions`, `scan_attempts` and `outbox_instructions`, column for column as in data-model.md. Include the `CHECK`s on state, reason, `basis` and `kind`; the partial unique index `uq_scans_active_target` (FR-008); `uq_scans_idempotency`; the two listing indexes; `ix_scans_org_active`; and `ix_outbox_due`
- [X] T011 In `0013`, add the trigger that refuses an `UPDATE` changing `state` on a row whose current state is terminal (FR-012). Make `scan_transitions` append-only: `recon_app` gets `INSERT` and `SELECT` only, as with `audit_entries`
- [X] T012 In `0013`, apply `enable_tenant_rls` and `grant_app_crud` to all four tables, and **extend `TENANT_TABLES` in `backend/src/core/db.py`** so the startup assertion covers them. Spec 003's T018 records why the migration half alone is not the task
- [X] T013 In `0013`, create role `recon_relay` (research R4). Grant it `SELECT` and a column-level `UPDATE (status, attempts, last_error, dispatched_at)` on `outbox_instructions` **only**, through a dedicated policy that admits every row of that table. It gets no `BYPASSRLS`, following the `0007_maintenance_role.py` precedent. Add the role's DSN to settings
- [X] T014 In `0013`, add the seven `audit_action` labels (data-model.md §Audit actions). Write `downgrade()` to rebuild the type the way `0010` does, so it **refuses while any row uses a new label**
- [X] T015 Verify `0013` applies from empty and round-trips through `downgrade base` in `backend/tests/integration/test_migration_downgrade.py`. Seed one row in each new table, including an active scan. Assert that `recon_relay` is gone at base, because a role is cluster-wide
- [X] T016 [P] Complete `backend/src/models/scan.py` with the `Scan`, `ScanTransition` and `ScanAttempt` mappings. `basis_grant_id` and `basis_target_id` have **no** FK (data-model.md: the snapshot must outlive the grant)
- [X] T017 [P] Create `backend/src/models/outbox.py` with `OutboxInstruction`. `subject_id` has no FK
- [X] T018 Register both modules in `backend/src/models/__init__.py` and confirm `backend/tests/integration/test_model_metadata.py` passes against the migrated schema: columns in both directions, nullability, every `CHECK` and index, and enum-label parity for `audit_action` *Plus `test_text_state_columns_admit_exactly_their_enums`: the enum-label parity gate cannot see text columns, so the same parity is asserted against each CHECK's `pg_get_constraintdef`.*
- [X] T019 Add the seven `AuditAction` members to `backend/src/models/audit_entry.py`, in a `SCAN_ACTIONS` group that `test_audit_grouping.py` asserts is disjoint from the others. Extend `sanitize_metadata`'s allowlist in `backend/src/services/audit.py` with exactly `target_id`, `project_id`, `basis`, `basis_grant_id`, `reason`, `eligibility_reason`, `retry_of_scan_id` and `originating_user_id`. Add Spec 004's `## Audit actions` block in `data-model.md` as a **third authority** in `backend/tests/integration/test_audit_completeness.py`
- [X] T020 ⚠️ Write `backend/tests/integration/test_rls_scan_tables.py`. RLS is **forced** on all four tables, proven by removing `FORCE` from each in turn and watching the startup assertion refuse. A session bound to organization A sees none of B's scans, transitions, attempts or instructions
- [X] T021 ⚠️ Write `backend/tests/integration/test_outbox_relay.py`. `recon_relay` reads `outbox_instructions` across two organizations, and is **denied** `SELECT` on `scans`, `targets` and `audit_entries`. It cannot update any column outside the four granted. Removing its policy makes it see zero rows
- [X] T022 Create `backend/src/repositories/scan.py`, org-scoped through `OrganizationContext` and mirroring `repositories/target.py`. Write `get` here; the history listing is T075. Map the `uq_scans_active_target` violation to a typed `ScanAlreadyActiveError` carrying the active scan's id
- [X] T023 Implement `apply_transition(session, scan, to, reason, *, lease_owner=None)` in `backend/src/services/scans/lifecycle.py`: one conditional `UPDATE … WHERE id = :id AND state = :expected [AND lease_owner = :owner]`, plus the `scan_transitions` insert in the same transaction. Zero rows updated returns `Lost` and never raises (research R3). **A transition into a terminal state writes its audit entry in the same transaction**: `scan.succeeded`, `scan.failed`, `scan.blocked`, or `scan.cancelled`, with actor `system` and `originating_user_id` in metadata, plus the basis (FR-033). It lives here, not at call sites, so no terminal path can skip it
- [X] T024 Write `backend/tests/integration/test_scan_transitions_db.py`. Two sessions race the same transition and exactly one wins (FR-013). A transition guarded on a stale lease owner does nothing (FR-012). The terminal-state trigger refuses a direct `UPDATE`. Every terminal transition writes exactly one audit entry, and a `Lost` transition writes none *The first race test had no race: `gather` let one cancel commit before the other read. A barrier makes both read first.*

### The outbox, the relay and the Celery app

- [X] T025 Create `backend/src/repositories/outbox.py` with `enqueue(kind, subject_id, available_at=now)` for the app role, which binds `correlation_id` from the current request context, and `claim_due(limit)` for the relay role (`FOR UPDATE SKIP LOCKED` over `ix_outbox_due`)
- [X] T026 Create `backend/src/workers/app.py`: the Celery app on the Redis broker, `acks_late=True`, `task_reject_on_worker_lost=True`, and at `worker_process_init` one event loop and one async engine per child process (research R2). Set the Redis transport's `visibility_timeout` above the scan deadline, so broker redelivery never races an attempt that is still running legitimately. Recovering a lost worker's scan is the lease check's job (T041a), not the broker's. Expose `run(coro)` for tasks *Configuration is lazy (`add_defaults` with a callable). Reading settings at import crashed pytest collection. A forked child forgets the parent's engines through a new public `db.forget_engines()` instead of closing shared sockets.*
- [X] T027 Create `backend/src/workers/relay.py` with `run_once()` (claim due rows, publish each to its Celery task, mark `dispatched`; **publish then mark**, research R1) and a polling loop with `__main__`. Each pass records the pending-row count as the `queue_depth` gauge
- [X] T028 Extend `test_outbox_relay.py`. A row inserted in a rolled-back transaction is never published (FR-004). A row with a future `available_at` is skipped until due. A crash between publish and mark republishes, and the duplicate is tolerated downstream (T043)
- [X] T029 ⚠️ Write `backend/tests/integration/test_worker_tenancy.py`. A task's session runs **no tenant query before** `app.current_org_id` is bound from the instruction. Prove it with a session that raises on any statement touching a `TENANT_TABLES` table while unbound. The same test asserts the correlation ID and organization are bound into structlog context before the first log line (FR-032)
- [X] T030 Create `backend/src/workers/tasks.py` with the shared task prologue: load the instruction, bind the organization and the correlation ID, and if the subject is missing, mark the instruction `done` and return (a deleted scan, FR-034). The three task bodies follow in their stories
- [X] T031 Create `backend/src/services/scans/resolver.py` with the port (`resolve(name) -> ResolvedSet | Unresolvable | Transient`), the `dnspython` adapter (A and AAAA, 5 s total, at most 64 addresses, answers parsed into `ipaddress` objects), the fake adapter used by every test, and the dev-switch adapter driven by T002's settings *The table adapter is `TableResolver`, not a "fake": the dev switches use it in non-production processes, and the tests use it too.*
- [X] T032 [P] Unit-test the adapter's classification in `backend/tests/unit/test_scan_resolver.py`: NXDOMAIN or NODATA on both families is `Unresolvable`; timeout and SERVFAIL are `Transient`; a 65-address answer is truncated to 64; nothing from the answer text reaches a log line

**Checkpoint**: The schema, roles, relay and worker exist and can be tested without any story.

---

## Phase 3: User Story 1: Launch a scan and watch it finish (P1) 🎯 MVP

**Goal**: An eligible target can be scanned. The scan goes Queued → Running → Succeeded, and every
change is visible without a reload.

**Independent Test**: With `scan_eligible_target`, start a scan and observe the three states in
order, with the basis named on the scan.

**US1 and US2 ship together.** The spec makes them inseparable: a scan engine that can launch before
it can refuse has already sent traffic it should not have. US1 is the first phase only because
there must be a scan before anything can stop one.

### Tests

- [X] T033 [P] [US1] ⚠️ Contract tests for `POST /projects/{project_id}/targets/{target_id}/scans` and `GET /scans/{scan_id}` in `backend/tests/contract/test_scans_api.py`: `202` with `Location`, the body shape against `contracts/openapi.yaml`, `401`, and `404` for an unknown or foreign id *Done. The bodies are checked against the contract's `required` lists, following `allOf`. `scan_eligible_target` (moved here from T004) reaches eligibility through Spec 003's own API: a challenge checked against a faked TXT answer, or a grant recorded and attached.*
- [X] T034 [P] [US1] ⚠️ Extend `backend/tests/security/test_cross_tenant.py`. The new id-addressed routes join the matrix automatically; add the case the generator cannot produce: **organization A's project with organization B's target id** on an otherwise valid create request, which must answer `404` and create nothing *Done, plus a second case: another organization's real scan id, seeded as the owner, is `404`. The foreign-target case also asserts no `scan.refused` entry: a foreign target is absent, not refused.*
- [X] T035 [P] [US1] ⚠️ Write `backend/tests/integration/test_scan_dispatch.py`. Creating a scan stores the basis snapshot (`basis`, `basis_grant_id`, `basis_target_id`) from the eligibility decision for **both** an ownership-verified domain and a grant-covered address. Force a failure after the scan is flushed but before commit, and confirm no scan and no instruction exist afterward (FR-004, US1 AS6)
- [X] T036 [P] [US1] Write `backend/tests/integration/test_scan_execution.py`, happy path: relay `run_once()` then the task, run inline, takes Queued → Running (sets the lease, `deadline_at` and attempt 1), runs preflight with the fake resolver, and reaches Running → Succeeded. Attempt 1 records the resolved addresses

### Implementation

- [X] T037 [US1] Implement `create_scan` in `backend/src/services/scans/dispatch.py`. Ask `eligibility.resolve` (refusal is T050), then insert the scan, its creation transition, its `scan.run` outbox row and the `scan.created` audit entry **in one transaction**
- [X] T038 [US1] Implement idempotency (FR-007): an `Idempotency-Key` that repeats within 24 h returns the original scan with `200`. Test this in `test_scan_dispatch.py`, including two concurrent requests with one key producing one scan *A key older than 24 h is released at lookup, so it names a new scan even before a retention job exists.*
- [X] T039 [US1] Create `backend/src/api/v1/scans.py` with the create and detail operations, registered in `backend/src/main.py`. The detail returns transitions oldest-first and attempts *Spec 004's contract joins `CONTRACT_PATHS` here rather than at T090, with its four unbuilt operations in `NOT_YET_IMPLEMENTED`: otherwise the two new routes fail `test_no_undocumented_routes`.*
- [X] T040 [US1] Implement the take in `backend/src/services/scans/execution.py`. From Queued, use one conditional update, Queued → Running. **Taking over a Running scan whose lease has expired is two transitions in one transaction**, Running → Queued `worker_lost` then Queued → Running, so every recorded change is an FR-010 edge and T009's table needs no Running → Running. Both run under a transaction-scoped **advisory lock on the organization**. Count Running scans first, and at or above the limit leave the scan Queued and enqueue a deferred `scan.run` 5 s later (FR-019, research R9)
- [X] T041 [US1] Implement lease renewal every 15 s while a step runs, guarded on `lease_owner`, in `execution.py` *A renewal that finds the scan no longer Running abandons the step, so a Cancelling scan stops at the next tick.*
- [X] T041a [US1] Implement the `scan.lease_check` instruction in `backend/src/services/scans/execution.py` and its task in `backend/src/workers/tasks.py`. It is enqueued at take for `lease_expires_at + 5 s`. When it fires and the lease has been renewed, it re-enqueues itself at the new expiry. When the lease has lapsed and the scan is still Running, it performs Running → Queued `worker_lost` and enqueues `scan.run`. **This is what recovers a scan whose whole worker died.** Celery redelivers an unacknowledged message only after `visibility_timeout`, which T026 sets above the deadline, and a recovery path that waits that long would fail SC-007's spirit while passing its letter
- [X] T042 [US1] Implement `preflight` in `backend/src/services/scans/preflight.py`, happy path: resolve a domain, or take the address or range as its own set, and record the set on the attempt. The denylist and failure branches are T053 and T066
- [X] T043 [US1] Implement the `scan.run` task body in `backend/src/workers/tasks.py`: take, then the per-step guard (T056), preflight, then Succeeded. Delivering the same instruction twice produces one attempt and one Succeeded transition, asserted in `test_scan_execution.py` *Also delivered twice concurrently: the organization advisory lock and the row lock leave one attempt.*
- [X] T044 [US1] Prove the organization limit in `test_scan_execution.py` (SC-011): with the limit at 2, start 6 scans across 6 targets. At most 2 are Running at any observation, and all 6 reach Succeeded *Observed both ways: a resolver that counts overlapping lookups peaked at exactly 2, and a poller counting Running rows never saw more than 2.*
- [X] T045 [US1] Write `backend/tests/integration/test_celery_roundtrip.py`, the **one** real-worker test: a Celery worker against the test Redis, the relay loop, and a scan driven from `POST` to Succeeded *A `celery worker --pool=solo` subprocess; its resolver is `DEV_RESOLVER_OVERRIDES`, because a test cannot install a fake in another process. Passes in about 40 s including startup.*
- [X] T046 [US1] Add `active_scan` and `last_scan` to the `Target` schema and its responses in `backend/src/schemas/target.py` and `backend/src/api/v1/targets.py` (FR-030), additively per the `openapi.yaml` footer, with contract assertions in `backend/tests/contract/test_targets_api.py` *Spec 003's body-shape gate now accepts exactly these two served-not-documented fields on target bodies, citing Spec 004's contract footer, rather than Spec 003's contract being edited.*

### Frontend: patterns before screens

- [X] T047 [P] [US1] Build `ScanState` per `contracts/component-states.md` §1 in `frontend/src/components/ScanState.tsx`. Every state carries its word and icon, Blocked and Failed differ without color, there is a polite live region, and a terminal change is announced once. Show every state on `/_styleguide` and cover it in `frontend/tests/scan-state.test.tsx`
- [X] T048 [P] [US1] Build `ScanTimeline` per §2 in `frontend/src/components/ScanTimeline.tsx`. It is an ordered list, `aria-current="step"` marks the live item, and times wrap at 375 px. Show it on `/_styleguide` and test it in `frontend/tests/scan-timeline.test.tsx`
- [X] T049 [US1] Create `frontend/src/services/scans.ts`, with the client and `useScan(id)` polling every 2 s while non-terminal and stopping once terminal (research R8). Then create `frontend/src/pages/scans/ScanDetail.tsx`, register its route in `frontend/src/routes.tsx`, and add the **Start scan** action and the active and last scan to the target detail page (§3). The route-reachability test must find a link to the new route. Test the polling with fake timers in `frontend/tests/scan-polling.test.tsx`: a state change in the mocked API appears within one 2 s interval (SC-003, FR-028), polling stops at a terminal state, and a page with no live scan never polls *Two deliberate differences from the task text. (1) The route is `/scans?id=…`, not `/scans/:id`: `route-reachability.test.ts` matches links to declared paths by string. (2) Polling is `useState` + `useEffect` + `setTimeout`, not TanStack Query's `refetchInterval` (R8): no page here calls `useQuery`, and `shell.test.tsx` renders the routes without a client.*

**Checkpoint**: A scan can be started and watched to Succeeded. Do not ship it without Phase 4.

---

## Phase 4: User Story 2: Be refused, with a reason (P1)

**Goal**: An ineligible target is refused before a scan exists. A target that loses eligibility
mid-scan is **Blocked** before its next step, and the denylist is applied to every resolved address.

**Independent Test**: An attestation-only target is refused with `no_authorization_basis`. A grant
revoked while the scan is Queued ends the scan Blocked with no attempt.

### Tests (all test-first: this is the basis path)

- [X] T050 [P] [US2] ⚠️ In `test_scan_dispatch.py`, a create against a target is **refused for every ineligible `Reason` Spec 003 defines** (parametrized from that enum, so a reason added later joins automatically). Each refusal returns `422` `scan_target_ineligible` with `eligibility_reason` verbatim, creates no scan and no instruction, and writes `scan.refused` with the reason (FR-002, FR-006, SC-002)
- [X] T051 [P] [US2] ⚠️ In `test_scan_execution.py`, test the **per-step guard**. Before the step, for a Queued scan whose grant expired, whose grant was revoked, whose target was retired, whose project was archived, or whose target value changed: the scan ends **Blocked** with `target_no_longer_eligible` (with `eligibility_reason`) or `target_changed`, records **no attempt**, and writes `scan.blocked` (SC-004)
- [X] T052 [P] [US2] ⚠️ Same file: a Running scan whose eligibility is lost between take and step performs no step and ends Blocked. An eligibility answer of `resolution_failed` is Blocked and **not retried** (research R6)
- [X] T053 [P] [US2] ⚠️ In `backend/tests/unit/test_preflight.py`, the denylist applies per resolved address. One reserved address among several makes the scan Blocked `denied_by_denylist`, **including for a scan with a current ownership basis**. Address and range targets are checked the same way. Assert the module imported is `services/targets/denylist.py` itself (FR-021) *The integration half is in `test_scan_execution.py`: a verified domain resolving to `169.254.169.254` among routable addresses ends Blocked `denied_by_denylist`.*
- [X] T054 [P] [US2] ⚠️ `409` `scan_already_active` for a second scan of a target, with `active_scan_id`. Two concurrent creates produce exactly one scan, with the database index deciding (FR-008, research R9). Test in `test_scan_dispatch.py`

### Implementation

- [X] T055 [US2] Implement refusal in `dispatch.py` and its problem mapping in `backend/src/api/errors.py`. The `scan.refused` audit entry has a null `resource_id` and `target_id` in metadata, and it is committed **even though the request fails**, through the same pattern Spec 001 used for failure audits (first-test-run bug #4)
- [X] T056 [US2] Implement the per-step guard in `execution.py`: `eligibility.resolve` plus a comparison of `target_value` with the current target value, run before **every** step. Any *no* goes through `apply_transition(→ blocked)`
- [X] T057 [US2] Add the denylist branch to `preflight.py` (FR-020)
- [X] T058 [US2] On the target page, **Start scan** is disabled when the target is ineligible, with the eligibility sentence beneath it through `aria-describedby`. Show `409` and `422` inline and refetch the target (§3). Add one sentence per `ScanReason` and per Spec 003 `Reason` in `frontend/src/lib/scanReasons.ts`, and test that every enum value has one in `frontend/tests/scan-reasons.test.ts` *`no_authorization_basis` is worded differently from the target panel's existing "An affirmed claim is not an authorization" line, so the panel does not say the same sentence twice.*

**Checkpoint**: The MVP (US1 + US2). Scans run only while authorized, and stop the moment they are not.

*Built 2026-10-18. **The ⚠️ tests in Phases 3–4 were written after the code in that session, not before it**, which Principle IV forbids. What stands in for the observed failure is mutation, run against the finished code: disabling the guard's eligibility check fails exactly the six eligibility-guard tests (the value-change test survives, as it should); skipping the pre-step guard fails T052 by name; skipping the creation check fails all fifteen T050 cases. Recorded in PROJECT-LOG rather than left implied.*

*Pulled forward into `execution.py`, untested until their phases: the `unresolvable` → Failed branch and transient-error retry scheduling (T066's code), and completing a Cancelling scan at the take and at the next lease tick (part of T062). The step needed an answer for every preflight result; their tests remain T065 and T060.*

---

## Phase 5: User Story 3: Stop a scan (P2)

**Goal**: A Queued scan is cancelled at once. A Running scan goes Cancelling → Cancelled at its next
check. Deleting a target or project stops its active scans first.

**Independent Test**: Cancel a Queued scan and it never runs. Cancel a held Running scan and it
reaches Cancelled within 10 s with no further step.

- [X] T059 [P] [US3] ⚠️ Contract tests for `POST /scans/{scan_id}/cancellation` in `test_scans_api.py`: `200` from Queued, `202` from Running, `202` with no effect from Cancelling, `409` `scan_terminal` naming the actual state, and `404` cross-tenant *Done; `404` is asserted for an unknown id, and the generated matrix covers the route cross-tenant. A Running scan for these tests comes from `InlineEngine.take()`, which takes it as a named worker and stops.*
- [X] T060 [P] [US3] In `test_scan_execution.py`: a Queued scan cancelled after its instruction was already delivered does nothing when the worker receives it. A Running scan cancelled mid-step (fake step held open) records no step after the request and reaches Cancelled. Cancellation racing success leaves exactly one terminal state, and the losing request is answered with it. Cancelling then losing eligibility ends **Cancelled**, not Blocked (T008) *Done. The race is run truly concurrently (`gather` of the cancel request and the worker's outcome write); whichever commits first wins, and the test asserts both branches' consequences plus exactly one terminal audit entry. Cancel-then-ineligible holds a grant scan's step for 30 s, revokes the grant after the cancel, and ends Cancelled with no `scan.blocked`.*
- [X] T061 [US3] Implement cancel in `backend/src/services/scans/dispatch.py` and the route in `scans.py`. Record `cancelled_by_user_id` and `scan.cancelled`. A second request writes no second audit entry (US3 AS4) *Cancel locks the scan row, the same lock the worker takes before recording an outcome, so the race needs no retry loop. The worker's completion of Cancelling → Cancelled names `cancelled_by_user_id` as the audit actor.*
- [X] T062 [US3] Make the worker check for cancellation before every step, and during a held step at the lease-renewal tick, in `execution.py`. Meet SC-005's 10 s with the dev hold *The held step renews its lease every `min(renewal interval, 2 s)`, and a renewal only succeeds while Running, so it doubles as the cancellation check. Asserted: a Running scan with a 30 s held step reaches Cancelled in under 10 s (the elapsed time was not printed). Renewing every 15 s, the configured interval, would have missed SC-005's 10 s.*
- [X] T063 [US3] FR-034: target and project deletion in `backend/src/services/targets/lifecycle.py` and `backend/src/services/projects.py` first stops each active scan through allowed edges, each with reason `target_deleted`: Queued → Cancelled, Running → Cancelling → Cancelled, and Cancelling → Cancelled. The audit entry (basis in metadata) comes from `apply_transition` (T023). Then the delete cascades. Test in `backend/tests/integration/test_scan_deletion.py` that the audit entries alone answer which basis authorized each deleted scan. A worker holding a deleted scan finds it missing and does nothing (T030) *`stop_for_deletion` lives in `dispatch.py` beside cancel. Mutation-checked: removing it from target deletion fails the target test by name.*
- [X] T064 [US3] Extract `Dialog` from `ConfirmDelete` into `frontend/src/components/Dialog.tsx`, the extraction the project log's open item asks for when a second dialog arrives. `ConfirmDelete` becomes a caller, and its existing tests pass unchanged. Then add **Cancel** to the target and scan pages, with confirmation only when Running (§3) *`ConfirmDelete`'s existing tests pass unchanged (280 across a11y, projects, primitives, targets). Cancel is a `CancelScan` component on both the target panel and the scan page.*

---

## Phase 6: User Story 4: Survive failure (P2)

**Goal**: Transient failures retry with growing waits up to a ceiling. A lost worker's scan is taken
over. A scan past its deadline fails. A Failed or Blocked scan can be retried by the user as a new
linked scan.

**Independent Test**: Two transient failures, then success, show three attempts. A permanent failure
ends Failed `retries_exhausted` with a dead-lettered instruction, and **Retry** creates a linked scan.

- [X] T065 [P] [US4] In `test_scan_execution.py`: a transient failure goes Running → Queued `retry_scheduled` with a deferred instruction whose delay grows each attempt and is capped. After the ceiling, the scan is Failed `retries_exhausted` with the last attempt's reason, and the instruction is `dead` (FR-024, FR-025). Blocked and Cancelled are never retried automatically *Done against code that shipped with the MVP. Measured from the outbox rows themselves: with a base of 20 ms the three deferred `scan.run` rows wait 0.02, 0.06 and 0.18 s, then the fourth attempt ends Failed `retries_exhausted` and its instruction is `dead` with `last_error = servfail`. The cap is asserted on `retry_delay` directly: 5, 15, 45, 135, 300, 300.*
- [X] T066 [US4] Implement retry scheduling and dead-lettering in `execution.py`, plus `unresolvable` (Failed, never retried) in `preflight.py` *Landed with the MVP's step outcome (see the Phase 4 note); T065 is its test.*
- [X] T067 [P] [US4] In `test_scan_execution.py`: a worker that stops renewing loses its lease. The `scan.lease_check` instruction (T041a), not broker redelivery, returns the scan to Queued as `worker_lost`, and another worker takes it. Attempt 1 is `lease_lost`. Assert that the recorded transitions are Running → Queued → Running, all FR-010 edges, and that recovery begins within a minute of the last renewal. The first worker's late result is discarded (FR-016, FR-012, SC-006) *The silent worker's late result is a `denied_by_denylist` that would have Blocked the scan; it is discarded and the scan stays Succeeded. The lease check is due 50 s after the last renewal (45 s lease + 5 s grace), under SC-006's minute.*
- [X] T068 [US4] Implement the `scan.deadline` instruction, enqueued at take for `deadline_at` in `backend/src/services/scans/execution.py`, and its task in `backend/src/workers/tasks.py`: a scan still Running or Cancelling past its deadline becomes Failed `timed_out`, and one that is Queued is untouched (FR-022, SC-007) *Test-first: the four deadline tests were run and seen failing (no instruction armed) before the handler existed. Armed only on attempt 1, since `deadline_at` is kept across retries and takeovers. Not lease-guarded on purpose: it exists to stop a worker that has not stopped itself.*
- [X] T069 [P] [US4] ⚠️ Contract tests for `POST /scans/{scan_id}/retry` in `test_scans_api.py`: `202` from Failed and Blocked; `409` `scan_not_retryable` from Succeeded and Cancelled; `422` when the target is now ineligible; `409` when the target has an active scan *Test-first: six of the seven were run and seen failing with `404` before the route existed (the unknown-id `404` passed vacuously). The "now ineligible" case retires the target and expects `eligibility_reason: target_retired`.*
- [X] T070 [US4] Implement user retry in `dispatch.py` through `create_scan`, with a fresh eligibility check and `retry_of_scan_id`, plus `scan.retried`. The retried scan is unchanged. Expose `retried_by_scan_id` on the detail *`scan.retried` is written only when a new scan is created, not on an idempotent replay. Asserted in `test_scan_dispatch.py`, alongside the ordinary `scan.created`.*
- [X] T071 [US4] Add **Retry** on Failed and Blocked scans in `frontend/src/pages/scans/ScanDetail.tsx`, the retry links in `frontend/src/components/ScanTimeline.tsx`, and attempt sub-lines ("Attempt 2 of 4") *Retry is a `RetryScan` component that moves the page to the new scan. The timeline links and "Attempt n of 4" lines already shipped with T048.*

---

## Phase 7: User Story 5: History per target and per project (P3)

**Goal**: Each target and each project lists its scans, newest first, filterable by state, with
stable pagination. The dashboard's scan panel is live.

**Independent Test**: Scans across two targets in mixed states. Each list shows only its own scans,
and paging under concurrent creation repeats and skips nothing.

- [X] T072 [P] [US5] Contract tests for both list operations in `test_scans_api.py`, including the repeatable `state` filter and `404` cross-tenant
- [X] T073 [P] [US5] Extend `backend/tests/integration/test_pagination_stability.py` for both scan lists. Create scans while paging; nothing repeats and nothing is skipped
- [X] T074 [P] [US5] Extend the dashboard tests (`backend/tests/contract/test_dashboard.py`, `backend/tests/integration/test_dashboard_counts.py`): the `scans` panel reports the active count, the five most recent, and 30-day Blocked and Failed counts **separately**. With no scans it says so
- [X] T075 [US5] Implement the two listings in `backend/src/repositories/scan.py` over `ix_scans_target_listing` and `ix_scans_project_listing`, reusing `api/pagination.py`'s cursor. Include scans of retired targets in the project list (US5 AS2)
- [X] T076 [US5] Add the list routes to `scans.py`, and make the `scans` panel live in `backend/src/services/dashboard.py` and `backend/src/schemas/dashboard.py`
- [X] T077 [US5] Assert with `EXPLAIN` in `backend/tests/integration/test_scan_list_plan.py` that both lists' first page and a cursor page read their index with no Sort node at 10,000 rows. This is the method `0012`'s pinned test used
- [X] T078 [US5] Create `frontend/src/pages/scans/ScanHistory.tsx` on `Table`, `ValueCard` and `Pager` (§4), with the state filter as a `ChoiceGroup` reflected in the URL. Mount it on the target page and the project page. A list with any live scan polls
- [X] T079 [US5] Build the dashboard scan panel in `frontend/src/pages/Dashboard.tsx` per §5, with tests in `frontend/tests/dashboard.test.tsx`

---

## Phase 8: User Story 6: Account emails only after commit (P3)

**Goal**: All five Spec 001 account emails are written to the outbox with the change they report,
delivered after commit with retries, and sealed at rest and scrubbed once used.

**Independent Test**: A registration whose transaction fails delivers nothing. A reset requested
while Mailpit is down arrives once when Mailpit is back, and its link works.

**This phase changes the authentication path.** Every test below is ⚠️, and the phase requires the
constitution's security review before merge.

- [X] T080 [US6] Create `backend/migrations/versions/0014_outbound_messages.py` and `backend/src/models/outbound_message.py` per data-model.md, with RLS forced, `TENANT_TABLES` extended, a round trip in `test_migration_downgrade.py`, and parity in `test_model_metadata.py` *Done. One addition to data-model.md: `ck_outbound_messages_scrubbed` refuses a delivered or undelivered row that still holds ciphertext, so scrubbing is a property of the table. `recon_app` gets no DELETE and `recon_relay` nothing. The auth-role and relay negative-privilege lists name the table too*
- [X] T081 [P] [US6] ⚠️ In `backend/tests/integration/test_email_outbox.py`: for **each of the five** sends (confirmation, resend, reset, duplicate-registration notice, password-changed notice), a transaction forced to fail delivers nothing, and a committed one delivers exactly once through the filesystem adapter (SC-010) *Done, and observed red first: with `enqueue_email` stubbed to send synchronously, as `_send` did, all five rolled-back sends arrived. Failure is injected by wrapping `enqueue_email` to record and then raise, the exact position `_send` held*
- [X] T082 [P] [US6] ⚠️ Same file: `sealed_body` is ciphertext, not the link; it is `NULL` after delivery; it is `NULL` after `expires_at` even when undelivered; no log line and no response contains the body or the token (FR-036)
- [X] T083 [P] [US6] ⚠️ Same file: a provider that fails twice and then recovers delivers once. One that keeps failing ends `undelivered` with a machine-readable `last_error`, counted in `messages_undelivered` and readable as its row (FR-036), and the user can still request a new link *Done. Retries need a due date to pass, so the test moves `available_at` to now; the schedule itself is asserted separately (first retry at the base)*
- [X] T084 [P] [US6] ⚠️ Extend Spec 001's anti-enumeration timing test (`backend/tests/contract/test_auth_registration.py` or its timing companion): the duplicate-address branch and the new-address branch stay indistinguishable now that neither waits on SMTP, and the bodies and codes of all five endpoints are unchanged (FR-037) *Done as mechanism in `tests/security/test_user_enumeration.py::TestOutboxParity`, for the reason `TestTimingParity` gives: both branches write one message and one instruction, and neither calls a provider in the request. Bodies and codes of all five endpoints are pinned as literals*
- [X] T085 [US6] Implement `backend/src/services/email/outbox.py`: render, seal with AES-GCM, enqueue `message.deliver`, and scrub. Implement the `message.deliver` task with bounded backoff *Done. Three steps, the provider never inside a transaction: claim the instruction by compare-and-set and schedule the retry **before** sending, so a worker that dies mid-send costs a delay and not the email; send; record and cancel the spare retry. Settings require the retry base to exceed the SMTP timeout, so a retry cannot overtake its own attempt (base raised to 15 s for that reason). `MESSAGE_SEALING_KEY` is now required in production and derived from `SECRET_KEY` elsewhere*
- [X] T086 [US6] Replace `_send` at all five call sites in `backend/src/api/v1/auth.py` with the enqueue. In the duplicate-registration branch, bind the found organization's context first, exactly as `request_password_reset` already does (research R7). Delete `_send` and its "until Spec 004 supplies a queue" docstring *Done. Thirty test call sites that read the recording sender now `await` it, because reading delivers first (`deliver_pending_messages` in conftest)*

---

## Phase 9: User Story 7: Operate the engine (P3)

**Goal**: Operators can see queue depth, wait and run times, outcomes by reason, retries, dead
letters, undelivered messages, and Running per organization. Readiness reports the broker.

**Independent Test**: With no worker, queue depth and wait time rise. With a worker, they fall. With
the broker stopped, `/ready` names it and `/health` stays 200.

- [X] T087 [P] [US7] Emit the FR-038 metrics through `backend/src/core/metrics.py`'s log-based registry: `scan_wait_ms` and `scan_run_ms` histograms, `scan_outcomes{state,reason}`, `scan_retries`, `outbox_dead`, `messages_undelivered`, and a `scans_running` gauge emitted with the organization in structlog context rather than as a label. `metrics.TENANT_REQUESTS` records why: a per-organization label grows the registry without bound, and the log stream carries the tenant at no cardinality cost Test in `backend/tests/integration/test_scan_metrics.py` *Done. Emitted from `lifecycle.apply_transition`, which every state change passes, so the API's cancel counts the same as a worker's outcome; `outbox_dead` from `OutboxRepository.finish`. Counters carry `_total` like the rest of the registry. `scan_wait_ms` measures creation to first take only: a retry's wait is its backoff, which is configuration, not load*
- [X] T088 [P] [US7] Add a broker check to `backend/src/services/readiness.py` and extend `backend/tests/integration/test_readiness_degraded.py` and `test_liveness_independent.py` so that `/ready` reports the broker and `/health` does not depend on it (FR-039) *Done. The check pings `BROKER_URL` itself (it defaults to the cache's Redis, but a split deployment would make the cache's answer meaningless), and the contract test names `broker`: the readiness schema keys dependencies with `additionalProperties`, so this is within Spec 001's contract*
- [X] T089 [US7] Write `backend/tests/integration/test_scan_correlation.py` (SC-008). Follow one request's ID onto the scan, its outbox rows, every log line the worker writes for it, and every audit entry, across a retry and a terminal outcome *Done. Mutation-checked: a fresh ID on the retry instruction fails it. Dropping the retry's ID does not, correctly, because inside the worker `enqueue` defaults to the bound ID*

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T090 Add `specs/004-scan-engine/contracts/openapi.yaml` as an authority in `backend/tests/contract/test_contract_coverage.py`. Extend the body-shape comparison Spec 003 added (`test_spec_003_success_bodies_have_the_documented_shape`) to Spec 004's success bodies *Done. The authority half was already in place since T039. The body comparison found real drift: both scan lists send `total_count` (null by design, as Spec 003's lists do) and the contract did not document it; the contract was corrected. Also added: every refusal rule Spec 004's contract names (four) must be asserted by some contract test, the T127 check Spec 004 had no single enum for*
- [X] T091 [P] Extend the a11y matrix (`frontend/tests/a11y.test.tsx`) and the live-DOM sweep (`frontend/scripts/sweep-live-dom.mjs` and `frontend/scripts/sweep-seed.mjs`) to the scan detail, both histories and the dashboard panel. Seed one scan in each terminal state so Blocked and Failed are swept side by side *Done. a11y: both histories settled on their own tables, and the scan detail in four states, against a list mock holding one scan per terminal state. Two traps: `useScan` calls `fetchScan` inside its own module, so the detail is stubbed at `fetch`; and the four-presentation loops never reset mocks, so a surface inherited the retired surface's target until it set its own. Sweep: the seed creates one scan per terminal state through the real API and a worker, with outcomes chosen by `DEV_RESOLVER_OVERRIDES` (a name mapped to no address is `unresolvable`), so no real DNS is queried; the sweep adds the dashboard, a populated target history and each scan's detail*
- [X] T092 [P] Add the `relay` and `worker` processes to CI's sweep job and to `scripts/dev.ps1`, which verifies each stage and fails non-zero on anything it cannot prove, as it does for the API *CI half done 2026-10-19, pulled forward by US6: the sweep's seed reads a confirmation email that only a worker now delivers. `scripts/dev.ps1` remains* *`scripts/dev.ps1` done 2026-10-19: relay and worker are a verified stage (the relay connects as its role and logs `relay_started`; the worker answers `celery inspect ping`), logging to `backend/.logs`, skippable with `-NoEngine`. Running it found a preflight hole: a Docker-published port is invisible to `Get-NetTCPConnection`, so another project's container on :8000 passed as free. Preflight now also tries a TCP connect*
- [X] T093 Run `quickstart.md` by hand against a database created empty. All nine scenarios must pass, and every Definition of Done item must be checked or recorded as an open item with its reason *Done 2026-10-19 against `recon_quickstart`, a database created for the run rather than dropping the developer's `recon`. All nine scenarios pass. Two deviations, recorded in PROJECT-LOG: scenario 1's and 4's basis is a grant, because TXT verification has no development override and needs a domain one controls; and scenario 8's filter survives a reload in the address, but the project section closes and must be reopened (US5's known limit). Every Definition of Done item is checked except CI, which T094 runs*
- [X] T093a Obtain the constitution's **security review** (Development Workflow gate 7) for the scan-dispatch path, before merge and separately from US6's. The reviewer checks tenant scoping of every route and of the worker's session binding, the `recon_relay` grants, audit coverage of every transition in data-model.md, and that the per-step eligibility guard (T056) runs before every step. Record the reviewer and outcome in `PROJECT-LOG.md`. Findings block the merge as constitution gate 5 requires *Done 2026-10-19 by Claude at the product owner's direction (Codex, asked for first, is not installed). No findings in dispatch. US6's review, required separately, found two, both fixed test-first: a crash on the last delivery attempt left a sealed link stored for good, and production allowed the body-logging console adapter. See PROJECT-LOG*
- [X] T094 Run all six local gates listed in `PROJECT-LOG.md` (*Running it*). Push, and confirm CI is green on every job, then read the skip count before trusting the integration numbers (PROJECT-LOG, *Running it*) *Done 2026-10-19: all six local gates green; CI run `39304502509` green on all four jobs, backend 1,929 passed with none skipped*
- [X] T095 In `PROJECT-LOG.md`, close the open item *"Emails are dispatched before the transaction that makes them true commits"*. Record the Spec 004 entry with the baseline delta from T005 and what was measured rather than assumed *Done 2026-10-19*

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies
- **Foundational (Phase 2)**: depends on Setup. It **blocks every user story**. Within it, T006–T009 (pure) come before T010–T024 (schema), which come before T025–T032 (queue and worker)
- **US1 (Phase 3)** and **US2 (Phase 4)**: US2 depends on US1's create path and task body. **They ship together** as the MVP
- **US3, US4 (Phases 5–6)**: depend on US1 + US2 and are independent of each other. They share `execution.py`, so they are sequential for one developer and need coordination for two
- **US5 (Phase 7)**: depends on US1 only. It can run in parallel with US3 and US4
- **US6 (Phase 8)**: depends on Foundational's outbox, relay and Celery app only. **It does not need any scan story**, and can be built in parallel with Phases 3–7 by a second developer
- **US7 (Phase 9)**: depends on US1. It is most meaningful after US4
- **Polish (Phase 10)**: depends on every story

### Within each story

- ⚠️ tests are written and **failing** before their implementation task (Principle IV)
- Migration and models, then repositories, services, endpoints, and finally the frontend
- **Component patterns before the screens that consume them**: T047 and T048 before T049, and T064's `Dialog` before **Cancel**

### The one shared file

`execution.py` is touched by US1 (take, lease, task body), US2 (the per-step guard), US3
(cancellation check), and US4 (retry, lease takeover, deadline). Each story adds one branch of the
step loop. The guard (T056) runs before every step from the moment it lands, and nothing added
later may run before it.

### Parallel opportunities

- T002, T003, T004 in Setup. T016 and T017 in Foundational
- Every ⚠️ test task marked [P] within a story
- After the MVP: US5 alongside US3/US4, and US6 alongside everything from Phase 3 on

---

## Parallel Example: the MVP's refusal tests

```bash
Task: "Refusal for every Spec 003 Reason in backend/tests/integration/test_scan_dispatch.py"
Task: "Per-step guard: expiry, revocation, retirement, archival, value change in test_scan_execution.py"
Task: "Denylist per resolved address in backend/tests/unit/test_preflight.py"
Task: "Second active scan refused, concurrent creates in test_scan_dispatch.py"
```

## Parallel Example: two developers after Foundational

```bash
Developer A: Phases 3 → 4 → 5 → 6 (the scan path, which shares execution.py)
Developer B: Phase 8 (US6, the email outbox), then Phase 7 (US5, history)
```

---

## Implementation Strategy

### MVP (US1 + US2)

Phase 1 → Phase 2 → Phase 3 → Phase 4, then **stop and validate** quickstart scenarios 1–4. The
result: a user can start a scan of an authorized target and watch it finish, cannot start one of an
unauthorized target, and a scan whose authority lapses stops before its next step. That is the whole
of Principle II's dispatch obligation, met before any scan can be cancelled or retried.

### Recommended increment order

1. **Setup + Foundational**: lifecycle table, schema, roles, relay, worker
2. **US1 + US2**: the MVP, together
3. **US3**: cancellation, before anything in Spec 005 can generate traffic
4. **US4**: retries, lease takeover, deadline, user retry
5. **US5** and **US6** in either order. US6 closes a long-carried defect and can start earlier on a
   second track
6. **US7**, then **Polish**

### What "done" means here

Not "all boxes ticked". The two claims this spec rests on are:

- **zero scans run a step against a target that was not eligible at that moment** (SC-002, SC-004);
- **zero scans are lost or duplicated under failure** (SC-006, SC-007).

Everything else supports those two.
