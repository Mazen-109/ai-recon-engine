# Tasks: Scan Engine

**Input**: Design documents from `/specs/004-scan-engine/`

**Prerequisites**: [plan.md](./plan.md) (required), [spec.md](./spec.md) (7 user stories, FR-001–FR-044
plus FR-007a), [research.md](./research.md) (R1–R16), [data-model.md](./data-model.md) (6 tables),
[contracts/](./contracts/) (openapi.yaml · dispatch.md · queue.md), [quickstart.md](./quickstart.md)

**Tests**: Required and risk-tiered per Constitution Principle IV.

- **Test-first (NON-NEGOTIABLE)**: the **authorization-basis path at dispatch**
  (`contracts/dispatch.md`), tenant scoping of every new route **and of every queue handler**, and
  the `recon_dispatch` boundary. Every such task below is marked ⚠️ and **MUST be written and
  observed failing before** its implementation task.
- **Required before merge**: a contract test per operation (8 in `openapi.yaml`, all
  id-addressed); an integration test per tenant-isolation boundary; a **state test per scan and job
  transition**, including failure, lease loss, cancellation, and cancellation racing completion.
- **Required where logic is non-trivial**: expansion, FR-019's derivation, the backoff schedule,
  address ordering. These are pure, and they are the cheapest place in this feature to be
  exhaustive.
- **No test touches a real host.** The probe's network is the `ProbeTransport` seam (R6), and
  tests use `FakeTransport`. CI enforces ≥80% line coverage on `src/`.

**Execution order differs from priority order in one place.** US1 and US2 are both P1, and the spec
says US2 "ships with Story 1 or Story 1 does not ship". US2 is the dispatch check, the enforcement
point, so it is built **first** (Phase 3) and US1's worker composes it (Phase 4). This is plan Phase
C before Phase D: the check is reviewed as a 32-row table before any concurrency exists to hide a
mistake behind.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to
- ⚠️: Test-first and NON-NEGOTIABLE. It must fail before its implementation task

## Path Conventions

Web app layout per plan.md: `backend/src/`, `backend/tests/`, `backend/migrations/versions/`,
`frontend/src/`, `frontend/tests/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: The dependency, the settings, the fixtures, and a measured baseline

- [ ] T001 Add `celery[redis]` to `backend/pyproject.toml` and refresh `backend/uv.lock`. Add `celery.*` to the existing scoped `ignore_missing_imports` mypy override (it ships no `py.typed`), with a comment naming `src/worker/` as its only importer. Confirm the CI `pip-audit` step stays clean
- [ ] T002 [P] Add the scan policy to `backend/src/core/config.py`:
  - every default in spec Assumptions plus research R7/R8: 4,096 hosts per scan; 3 running scans per org; 30 creations per org per hour; 10 attempts/s per org; 1 attempt/s per host; 8 addresses per host; 5 s connect timeout; 2 min job wall clock; 3 retries at `15 s × 4^(n−1)` with ±20% jitter; 30 s cancellation bound; in-flight window 4; republish interval 60 s; lease = wall clock + 30 s; probe ports `[80, 443]`;
  - `SCANS_ENABLED` (R16) and `ACCOUNT_EMAIL_RESPONSE_FLOOR_MS=400` (R11);
  - `CELERY_BROKER_URL` (a Redis database number distinct from the auth throttle's) and `DISPATCH_DATABASE_URL`;
  - `SCAN_PROBE_TRANSPORT` in `{network, simulated}`, whose validator **refuses `simulated` when `ENVIRONMENT=production`** (R6).

  Tenant settings never reach any of these.
- [ ] T003 [P] Add CI environment for the new settings to `.github/workflows/ci.yml` (`backend` and `sweep` jobs): `DISPATCH_DATABASE_URL`, `CELERY_BROKER_URL`, `SCAN_PROBE_TRANSPORT=simulated`
- [ ] T004 [P] Add scan fixtures to `backend/tests/conftest.py`:
  - a project holding a verified domain, a grant-covered address, a grant-covered domain, an attestation-only domain and a grant-covered IPv4 `/29`, all with **globally routable** values (Spec 003 R9);
  - a `fake_transport` fixture;
  - `run_tick()` and `run_job(job_id)` helpers that call the service functions the Celery tasks wrap, so tests drive the engine without a broker.
- [ ] T005 Record the pre-change baseline (backend test count and coverage, frontend test count and coverage) in `PROJECT-LOG.md`, so the delta is measured against a number

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The pure core, the schema, the dispatch-role boundary, and the worker plumbing. **No user story can begin until this phase completes.**

### Pure core: tests first (plan Phase A)

- [ ] T006 [P] Unit tests for scope expansion in `backend/tests/unit/test_scan_expansion.py`:
  - domain → itself plus derived hosts; address → itself; IPv4 range → each address;
  - IPv6 range → skipped with `ipv6_range_not_enumerated`;
  - de-duplication across overlapping ranges and across an explicit target that is also a derived host, with the result attributed to the first contributing target;
  - the cap at **exactly 4,096 (allowed) and 4,097 (refused)**, with counting proven to stop at cap + 1 for a scope of 500 `/22`s;
  - the first-contributing-target attribution is stable across runs.
- [ ] T007 [P] Unit tests for FR-019's derivation in `backend/tests/unit/test_scan_derivation.py`: one test per rule in its stated order, plus the precedence cases (a cancellation with all jobs succeeded → `cancelled`; all refused plus one cancelled without a recorded cancellation is impossible, so assert the function rejects it; mixed succeeded/refused → `partially_succeeded`; none succeeded, one dead-lettered and the rest refused → `failed`)
- [ ] T008 [P] Unit tests for `ProbeObservation` and address ordering in `backend/tests/unit/test_probe_observation.py`:
  - IPv4 before IPv6, each ascending numerically;
  - the 9th and later addresses become `not_probed`/`address_limit`;
  - `extra="forbid"`; port range; a `skip_reason` that is present iff the address is not probed;
  - a document that fails validation is rejected on read as well as on write.
- [ ] T009 [P] Unit tests for job and message rules in `backend/tests/unit/test_scan_rules.py`:
  - the backoff schedule (15 s, 60 s, 240 s ± 20%, and never beyond the retry limit);
  - the classification table of research R8: every `contracts/dispatch.md` reason maps to exactly one of observation, refusal, transient or non-retryable;
  - every legal job and scan transition accepted, and every illegal one (including leaving a terminal state) rejected.
- [ ] T010 Implement `backend/src/services/scans/expansion.py`: pure, no I/O, input = targets plus derived hosts plus the cap, output = ordered de-duplicated hosts with contributing target refs, skipped targets, and `exceeded_cap`. Makes T006 pass
- [ ] T011 Implement the pure half of `backend/src/services/scans/lifecycle.py`: the scan and job state enums' legal transitions, FR-019's `derive_terminal_state()`, `next_attempt_delay(attempt)` and `classify(reason)`. Makes T007 and T009 pass
- [ ] T012 Implement `backend/src/services/scans/probe.py`:
  - the `ProbeTransport` protocol (`resolve(name)`, `connect(address, port, timeout)`);
  - `ProbeObservation` (Pydantic, `v: 1`), `order_addresses()`;
  - `FakeTransport`: scripted DNS answers, per-connection outcomes and delays, injectable faults, and a recorded list of every `resolve` and `connect` call;
  - `connect` takes a `IPv4Address | IPv6Address` only, so a hostname is a type error and a runtime `TypeError`.

  Makes T008 pass.

### Schema and the dispatch boundary (plan Phase B)

- [ ] T013 ⚠️ Schema tests in `backend/tests/integration/test_scans_schema.py`:
  - all six new tables have RLS **enabled and forced**;
  - `ck_scan_jobs_basis` refuses a basis on an ineligible decision;
  - `ck_scan_jobs_grant` refuses a grant basis without a grant id;
  - `uq_scan_jobs_scan_host` refuses a duplicate host;
  - `uq_scan_targets_active_target` refuses a second active row for one target and allows it once the first is inactive;
  - `probe_results` refuses a second row per job;
  - `recon_app` cannot `UPDATE` or `DELETE` `scan_state_transitions`;
  - `outbound_messages` has **no column** that could hold a token or a body (asserted against `information_schema.columns`).
- [ ] T014 Create `backend/migrations/versions/0013_scans.py`:
  - the enums and `scans`, `scan_targets`, `scan_jobs`, `probe_results`, `scan_state_transitions` exactly as `data-model.md` specifies (constraints, indexes, `ON DELETE` rules);
  - RLS via `migrations/helpers/rls.py`;
  - grants to `recon_app` (`SELECT, INSERT` only on transitions).

  A working `downgrade()`.
- [ ] T015 Create `backend/migrations/versions/0014_scan_audit_actions.py` adding the seven `audit_action` labels, and add them with a written-out `SCAN_ACTIONS` group (joined to `ACTION_GROUPS`) in `backend/src/models/audit_entry.py`. The enum-label gate from Spec 003 T025a must pass
- [ ] T016 Create `backend/migrations/versions/0015_outbound_messages.py` with the `outbound_messages` table, its enums, constraints, indexes and forced RLS (data-model). It is created here because 0016's functions read it; its behavior is US7's
- [ ] T017 ⚠️ Boundary tests in `backend/tests/security/test_dispatch_boundary.py`, mirroring `test_resolver_boundary.py`:
  - `recon_dispatch` can `SELECT`/`UPDATE` **no** table;
  - `recon_dispatch_reader` is `NOLOGIN`, with `SELECT` on exactly three tables and column `UPDATE (enqueued_at)` on exactly two;
  - each of the five functions is `LANGUAGE sql`, `SECURITY DEFINER`, with a pinned `search_path`, and returns exactly the columns `data-model.md` lists;
  - `recon_app` cannot `EXECUTE` any of them;
  - no `CREATE` privilege survives the migration.
- [ ] T018 Create `backend/migrations/versions/0016_dispatch_role.py`: `recon_dispatch` (`LOGIN`, credentials from `DISPATCH_DATABASE_URL` as 0007 derives `recon_maint`'s), `recon_dispatch_reader`, its role-scoped policies, and the five functions in `data-model.md` §Roles and functions, with the republish interval and in-flight window semantics of `contracts/queue.md`. Makes T017 pass
- [ ] T019 Extend `backend/tests/integration/test_migration_downgrade.py` so that 0013–0016 round-trip through `downgrade base` with rows in every new table and both new roles present
- [ ] T020 [P] Add `backend/src/models/scan.py` (`Scan`, `ScanTarget`, `ScanJob`, `ProbeResult`, `ScanStateTransition`) and `backend/src/models/outbound_message.py`; register both in the model registry `migrations/env.py` reads (the parity test from Spec 003 T024a must pass); add the six tables to `TENANT_TABLES` in `backend/src/core/db.py`
- [ ] T021 Add `get_dispatch_engine()` to `backend/src/core/db.py` (role `recon_dispatch`, small pool), and `backend/src/repositories/dispatch.py`, the **only** caller of the five functions, each wrapped in a typed method returning `(organization_id, id)` tuples or counts
- [ ] T022 Implement `backend/src/repositories/scan.py`, org-scoped and bound to `OrganizationContext` like `repositories/target.py`, with:
  - bulk insert of a scan, its scope snapshot and its jobs;
  - `claim_job()` (the R1 conditional update, returning a lease token or nothing);
  - fenced `finish_job()` / `fail_job()` / `refuse_job()`;
  - `lock_scan()` (`FOR UPDATE`);
  - progress counts by job state;
  - transition inserts.
- [ ] T023 [P] Add the FR-043 metric names to `backend/src/core/metrics.py`: `scan_queue_depth`, `email_queue_depth`, `scan_job_wait_ms`, `scan_job_duration_ms`, `scan_job_outcomes_total`, `scan_jobs_dead_lettered_total`, `email_deliveries_total`, `scans_created_total`, `scan_connection_attempts_total`

### Worker plumbing

- [ ] T024 ⚠️ Tenant-binding tests in `backend/tests/security/test_queue_tenant_binding.py`:
  - a `scan.run_job` message naming organization A with a job id belonging to B claims nothing, writes nothing, and logs `queue_message_org_mismatch`;
  - the same holds for `email.deliver`;
  - a malformed body is dropped and not retried;
  - every handler binds `organization_id`, `scan_id`/`message_id`, `job_id` and `correlation_id` into the log context before its first query (captured log records).
- [ ] T025 Implement `backend/src/worker/messages.py`, the Pydantic `extra="forbid"` bodies of `contracts/queue.md`, and `backend/src/worker/app.py`:
  - the Celery app with R1's settings (`acks_late`, `reject_on_worker_lost`, prefetch 1, visibility timeout 300 s, no result backend);
  - the queues `scans`, `email`, `control`;
  - `task_time_limit` = wall clock + 15 s;
  - a per-child event loop and engines created at `worker_process_init` (R2).

  This is the only module importing `celery` types, behind typed wrappers.
- [ ] T026 Implement `backend/src/worker/tasks.py` with a shared `handle(message_model, service_fn)` adapter that validates, binds context, opens a `recon_app` session with `set_org_context`, calls the service, and drops malformed bodies. Register `scan.run_job`, `email.deliver` and `control.tick` as thin adapters (services land in their stories). Makes T024 pass for the parts that exist
- [ ] T027 Implement `backend/src/worker/tick.py`: the step runner that runs each step in its own transaction and isolates step failures (a failing step logs and the next still runs), plus the gauges step via `dispatch_queue_depth()`. Promote, enqueue, reclaim and relay are registered by US1, US5 and US7
- [ ] T028 Add `worker` and `scheduler` services to `docker-compose.yml`, built from `backend/Dockerfile`, with R12's constraints (`user: "10001:10001"`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `mem_limit: 512m`, `cpus: 1.0`, `pids_limit: 256`), `SCAN_PROBE_TRANSPORT=simulated`, and beat's schedule file under `/tmp`. Update the Dockerfile's T137 comment, which said Spec 004 would add this

**Checkpoint**: Foundation ready. Migrations round-trip, the boundary holds, and a message can reach a service function under the right tenant.

---

## Phase 3: User Story 2 — Authorization is re-checked at the moment traffic is sent (Priority: P1) 🎯 enforcement point

**Goal**: The dispatch check of `contracts/dispatch.md`: a fresh resolver answer for the host, one name resolution, a per-address decision by basis, and connections only to checked address literals.

**Independent Test**: Run `test_dispatch_truth_table.py`. Each of its 32 rows asserts the outcome, the reason, and the **exact list of connections** the fake transport received; every row that must not connect has an empty list (SC-006).

### Tests for User Story 2 ⚠️

- [ ] T029 ⚠️ [US2] Write `backend/tests/integration/test_dispatch_truth_table.py`: all 32 rows of `contracts/dispatch.md`'s truth table against the real Spec 003 resolver and `FakeTransport`, with the launch-to-dispatch changes made through the Spec 003 services (revoke, expire at the boundary instant, narrow scope, lapse verification, add an exclusion on *another* target, retire, archive). Each row asserts `outcome`, `reason`, per-address verdicts, **the transport's recorded `connect` calls**, and whether any DNS query was made. Must fail (module absent)
- [ ] T030 ⚠️ [US2] Write `backend/tests/integration/test_dispatch_recording.py`:
  - **proceed** commits `scan_jobs.decision_*` and a `scan.job_dispatched` audit entry (basis, grant, deciding target, address count) **before** the first `connect` call (the fake transport asserts it can read the committed audit row from a separate session at connect time);
  - **refuse** writes `scan.job_refused` in the same transaction as the `refused` transition;
  - **retry** (`resolution_failed`, `dns_unavailable`) writes **no** audit entry and is never recorded as an authorization refusal (FR-011).

### Implementation for User Story 2

- [ ] T031 [US2] Implement `backend/src/services/scans/dispatch.py`: `check(resolver, transport, job) -> Dispatch`, following the contract's nine-step order and address table exactly. No database writes, no cache, no reuse of any earlier answer (FR-008). Makes T029 pass
- [ ] T032 [US2] Implement `record_dispatch()` in `backend/src/services/scans/lifecycle.py`: it writes the decision columns and the outcome's audit entry with the scan's correlation id and `actor_user_id` = the scan's creator (data-model §Audit actions). For **proceed** it commits in its own transaction before returning. Makes T030 pass

**Checkpoint**: The enforcement point exists and is proven as a table. Nothing calls it yet.

---

## Phase 4: User Story 1 — Launch a scan against an authorized target and watch it finish (Priority: P1) 🎯 MVP

**Goal**: Preview, create and queue a target scan; a worker promotes it, runs each job through the dispatch check, enforces the rate limits, probes, and records results; the UI shows the scan move to a terminal state without a reload.

**Independent Test**: With one verified domain and `FakeTransport`, preview, confirm, run the tick and the jobs, and observe `succeeded` with per-host results naming their basis. No reconnaissance happens inside the request.

### Tests for User Story 1 ⚠️

- [ ] T033 ⚠️ [US1] Extend `backend/tests/security/test_cross_tenant.py`'s id fixtures with a `scan_id` from another organization, so the auto-discovered matrix covers every new `/projects/{project_id}/scans…` and `…/targets/{target_id}/scans` route with a `404`, never a `403`. Add a test that a foreign `target_id` in a `ScanRequest` body is `404` and writes nothing
- [ ] T034 ⚠️ [P] [US1] Register `specs/004-scan-engine/contracts/openapi.yaml` in `backend/tests/contract/conftest.py`'s contract list, with the operations landing in later stories (`listScans`, `listTargetScans`, `cancelScan`, `retryFailedHosts`) in `NOT_YET_IMPLEMENTED`. Write `backend/tests/contract/test_scans_api.py` for `previewScan`, `createScan`, `getScan` and `listScanHosts`, covering every documented status and `rule`, with these first-match-wins cases: archived project `409`, `queue_unavailable` `503`, `scans_disabled` `503`, `scan_rate_limited` `429` with `Retry-After`, `scan_too_large` `422` with `host_count`/`host_cap`, `nothing_eligible` `422` with grouped reasons, `scan_already_active` `409` naming the holder, `ipv6_range_not_enumerated` `422`
- [ ] T035 [P] [US1] Write `backend/tests/integration/test_scan_lifecycle.py`, the happy path and its state tests:
  - `queued` → (tick) `running` → (jobs) `succeeded`, with every transition in `scan_state_transitions`;
  - `started_at`/`finished_at` set by the constraints' rules;
  - `scan_targets.active` cleared in the terminal transaction;
  - a second `run_job` for a finished job is a no-op (claim finds nothing);
  - a stale lease token's write affects 0 rows and writes no result;
  - an attestation-only target's job (if forced into a scan) ends `refused` with `no_authorization_basis`.
- [ ] T036 [P] [US1] Write `backend/tests/integration/test_scan_rate_limits.py`:
  - the per-organization and per-host token buckets hold across concurrent jobs (attempt timestamps from `FakeTransport`);
  - Redis unreachable → no `connect`, and the job retries with `rate_limiter_unavailable`;
  - the 31st creation in an hour is `429`;
  - two concurrent creations for one target produce one `201` and one `409` (the unique index, not a pre-check);
  - a 4th scan stays `queued` with `waiting_for: organization_capacity`;
  - **SC-009**: with org A holding a 4,096-host scan, org B's first job is enqueued on the next tick (the in-flight window).
- [ ] T037 [P] [US1] Write `backend/tests/integration/test_scheduler_tick.py`:
  - promotion is FIFO per organization and respects the cap;
  - enqueue stamps `enqueued_at` and does not republish within 60 s;
  - a job published but lost is republished after 60 s;
  - two ticks run concurrently produce no double promotion and no double claim;
  - a failing step does not stop the others;
  - `SCANS_ENABLED=false` stops promote and enqueue but not gauges.
- [ ] T038 [P] [US1] Write `backend/tests/integration/test_audit_scans.py` (SC-007): for every dispatched job, the job row and its audit entry answer who started it, the organization, the basis (and grant), and the correlation id, which equals the creating request's `X-Request-ID`; `scan.created` and `scan.finished` exist once each
- [ ] T039 [P] [US1] Write a creation-time test in `backend/tests/integration/test_scan_create_timing.py`: creating a 4,096-host scope (four `/22`-capped ranges) completes under 1 s on the test database, with resolver calls counted and shown to stop at the first eligible target (SC-002, R4)

### Implementation for User Story 1

- [ ] T040 [P] [US1] Implement `backend/src/services/scans/ratelimit.py`: one atomic Lua token-bucket script, keys `rl:conn:org:{org}` and `rl:conn:host:{org}:{host}`, `acquire(org, host, *, should_stop)` waiting in ≤1 s slices and returning early when `should_stop()` is true, failing closed with `RateLimiterUnavailable`. Increments `scan_connection_attempts_total`
- [ ] T041 [P] [US1] Add `NetworkTransport` and `SimulatedTransport` to `backend/src/services/scans/probe.py` (R6):
  - `NetworkTransport`: `dnspython` A/AAAA with a 2 s lifetime; `asyncio.open_connection(literal, port)` within the connect timeout, closed immediately with no bytes written; `ECONNREFUSED` → `refused`; `EHOSTUNREACH`/`ENETUNREACH` → `unreachable`.
  - `SimulatedTransport`: the deterministic `nx-`/`flaky-`/`slow-` rules of `quickstart.md`, with other names mapped into a fixed public block; a unit test asserts that block never overlaps `denylist.py`.
  - `get_transport()` selects by `SCAN_PROBE_TRANSPORT`.
- [ ] T042 [P] [US1] Add `backend/src/schemas/scan.py`: `ScanRequest`, `ScanPreview`, `ScanSummary`, `Scan`, `ScanHost`, `Transition` and `ScanProblem` exactly as `contracts/openapi.yaml` names them
- [ ] T043 [US1] Implement `backend/src/services/scans/launch.py` for **target** scope (R4):
  - `preview()`: per-target resolve; exclusions applied to the expanded set; `can_create`/`blocking` reported in the body;
  - `create()`: the check order of `createScan` under `pg_advisory_xact_lock(org)`, the broker `PING`, the `SCANS_ENABLED` check, expansion with early exit, resolver calls until the first eligible target, bulk insert, the `scan.created` audit entry, and the `scans_created_total` metric;
  - an IPv6 range target → `422 ipv6_range_not_enumerated`;
  - the preview's answer is never accepted by `create()`.
- [ ] T044 [US1] Implement `backend/src/services/scans/runner.py`:
  1. claim;
  2. re-check `SCANS_ENABLED` (off → release to `pending` with the attempt un-counted, R16);
  3. `dispatch.check()` and `record_dispatch()`;
  4. for **proceed**, for each address and port, `ratelimit.acquire()` then `transport.connect()`, the whole job inside `asyncio.timeout(wall clock)`;
  5. validate the `ProbeObservation` (invalid → `failed`/`observation_invalid`);
  6. in one fenced transaction: the result row, the job's terminal transition, its transition row, and **scan finalization** under `lock_scan()` applying `derive_terminal_state()`, the `scan.finished` audit entry and `scan_targets.active = false` when the last job ends.

  Transient faults go to `lifecycle.fail_transient()` (retrying with backoff). Emits `scan_job_wait_ms`, `scan_job_duration_ms` and `scan_job_outcomes_total`.
- [ ] T045 [US1] Register the **promote** and **enqueue** steps in `backend/src/worker/tick.py` (per `contracts/queue.md`: advisory lock per org, FIFO, the cap, `dispatch_due_jobs(window)` publishing `scan.run_job`), both skipped when `SCANS_ENABLED` is false, and wire `scan.run_job` in `backend/src/worker/tasks.py` to `runner.run_job()`. Makes T035–T037 pass
- [ ] T046 [US1] Implement `backend/src/api/v1/scans.py` with `previewScan`, `createScan` (`201` + `Location`; `X-Request-ID` stored as `correlation_id`), `getScan` (aggregates, scan transitions, `waiting_for`, `updated_at`) and `listScanHosts` (cursor-paged by `host`, then job id, with the dispatch-time `authorization` and the `result`). Mount it in `backend/src/main.py`. Makes T033–T034 pass for these four operations
- [ ] T047 [US1] Add the `queue` dependency (broker `PING`, 1 s timeout) to `/ready` in `backend/src/services/readiness.py` and `backend/src/api/health.py`, with a degraded-readiness test in `backend/tests/integration/test_readiness_degraded.py` (R15)
- [ ] T048 [US1] Refuse deleting a target with an active scan (`409 target_has_active_scan`) in `backend/src/services/targets/lifecycle.py`, with a test in `backend/tests/integration/test_target_lifecycle.py`. Add the `409` to `DELETE /projects/{project_id}/targets/{target_id}` in `specs/003-target-management/contracts/openapi.yaml`, noted as added by Spec 004
- [ ] T049 [P] [US1] Add `frontend/src/services/scans.ts` (typed client for `previewScan`, `createScan`, `getScan`, `listScanHosts`, using the existing `services/api.ts`) and `frontend/src/lib/usePolling.ts` (every 2 s while a predicate holds, stopping on a terminal state or unmount, and pausing while the tab is hidden), with `frontend/tests/scans-service.test.ts` and `frontend/tests/polling.test.tsx` written first
- [ ] T050 [US1] Build `frontend/src/pages/scans/ScanPreview.tsx`, a dialog opened by a **Start scan** action on `frontend/src/pages/targets/TargetDetail.tsx`:
  - it lists hosts with their basis (Ownership, or Grant with the grant's name);
  - it shows `blocking` reasons in words, not codes (`nothing_eligible`, `scan_too_large` with both numbers, `scan_already_active` linking the holder);
  - Confirm sends the **scope** again, not the preview.

  Uses existing primitives (`Button`, `Notice`, `Table`, `StatusPill`).
- [ ] T051 [US1] Build `frontend/src/pages/scans/ScanDetail.tsx` at `/projects/:projectId/scans/:scanId`:
  - state via `StatusPill`, with a *waiting for capacity* note when `waiting_for` is set;
  - the progress counts and the scan's transitions with timestamps;
  - the correlation id;
  - the paged per-host table: outcome, reason in words, resolved addresses with per-port outcomes, and the basis that applied at dispatch.

  Polls via `usePolling` until terminal. Register the route in the projects router.
- [ ] T052 [US1] Write `frontend/tests/scans.test.tsx`:
  - the preview cannot be confirmed when `can_create` is false and says why;
  - confirm posts the scope;
  - detail transitions from Queued to Running to Succeeded across polls without a reload, then polling stops;
  - per-host basis is shown;
  - the *waiting for capacity* note.

  Extend `frontend/tests/a11y.test.tsx` with the preview dialog and the detail screen.

**Checkpoint**: MVP. A user can launch a target scan and watch it finish, and every dispatch passed the Phase 3 check under the worker's rate limits.

---

## Phase 5: User Story 3 — Scan a whole project in one action (Priority: P2)

**Goal**: One scan over every target in a project, fixed at creation, with skipped targets grouped by reason.

**Independent Test**: In the mixed fixture project, preview and create a project scan; eligible hosts are probed, ineligible ones end `refused` with their reasons, and the scan ends `partially_succeeded`.

### Tests for User Story 3

- [ ] T053 [P] [US3] Extend `backend/tests/contract/test_scans_api.py` with project-scope cases: an archived project is `409 project_archived` and its preview is `can_create: false`; a project with nothing eligible is `422 nothing_eligible`; a project over the cap is `422 scan_too_large` with both numbers; an IPv6 range target in a project is skipped in the preview under `ipv6_range_not_enumerated` and does not block creation
- [ ] T054 [P] [US3] Write `backend/tests/integration/test_project_scan.py`:
  - the preview groups skipped targets by reason, and its host count subtracts exclusions;
  - creation snapshots `scan_targets`, and a target added afterwards is **not** covered (FR-006);
  - a host covered by two targets is one job, attributed to the deciding target at dispatch;
  - the mixed project ends `partially_succeeded`;
  - an all-refused-at-dispatch project ends `refused`;
  - FR-013 holds for every covered target (a target scan of a covered target is `409`).

### Implementation for User Story 3

- [ ] T055 [US3] Extend `backend/src/services/scans/launch.py` for **project** scope: gather the project's non-retired targets and their derived hosts, skip IPv6 ranges with a reason instead of refusing, group the preview's skipped targets by reason, and set `scope_label` to the project name
- [ ] T056 [US3] Add a **Scan project** action to the project view in `frontend/src/pages/projects/Projects.tsx` that opens `ScanPreview` with project scope, showing grouped skip reasons and counts. Extend `frontend/tests/scans.test.tsx` with the project preview

**Checkpoint**: US1 and US3 work independently. A project scan is a fan-out over the same per-host machinery.

---

## Phase 6: User Story 4 — Cancel a scan that is queued or running (Priority: P2)

**Goal**: Cancellation that leaves no pending job dispatchable, stops in-flight jobs within the bound, keeps partial results, and produces exactly one terminal state.

**Independent Test**: With `FakeTransport` slowed to 4 s per connection, start a multi-host scan, cancel it mid-run, and confirm that no `connect` is recorded after the cancellation commit (beyond in-flight ones), the scan is `cancelled` within 30 s, and partial results are kept and marked incomplete.

### Tests for User Story 4

- [ ] T057 [P] [US4] Write `backend/tests/integration/test_scan_cancellation.py`:
  - `queued` → `cancelled` at once, all jobs `cancelled`, no `connect` ever;
  - `running` → `cancelling`, pending and retrying jobs `cancelled` in the same transaction, in-flight jobs observed stopping at their next check, scan `cancelled` within the configured bound (SC-005, measured);
  - partial results kept with `complete = false`;
  - a terminal scan is `409`, unchanged;
  - repeating the cancel of a `cancelling` scan returns `200`, unchanged;
  - **the race**: cancellation and the last job's completion forced concurrent, asserting exactly one terminal state and exactly one `scan.finished` audit entry (Story 4 scenario 5);
  - `scan.cancel_requested` audited with the cancelling user.
- [ ] T058 [P] [US4] Extend `backend/tests/contract/test_scans_api.py` with `cancelScan` (remove it from `NOT_YET_IMPLEMENTED`): `200` from `queued` and `running`, `200` repeated on `cancelling`, `409 scan_not_cancellable` on terminal

### Implementation for User Story 4

- [ ] T059 [US4] Implement `cancel()` in `backend/src/services/scans/lifecycle.py` per research R9, under `lock_scan()`: from `queued` → all jobs and the scan `cancelled`, and `active` cleared; from `running` → `cancelling`, `cancel_requested_*`, and pending/retrying jobs `cancelled`; terminal → conflict. Finalization (T044) already takes the same lock, which is what resolves the race
- [ ] T060 [US4] Add the cancellation checks to `backend/src/services/scans/runner.py`: before resolving, before each `connect`, and as `ratelimit.acquire()`'s `should_stop`. On `cancelling`, the job records what it has with `complete = false` and ends `cancelled`
- [ ] T061 [US4] Add `PUT /projects/{project_id}/scans/{scan_id}/cancellation` to `backend/src/api/v1/scans.py`
- [ ] T062 [US4] Add **Cancel scan** to `frontend/src/pages/scans/ScanDetail.tsx` (shown for `queued` and `running`, with a confirmation step naming the scan), show *Cancelling…* while it drains, and mark a cancelled scan's results as incomplete. Extend `frontend/tests/scans.test.tsx`

**Checkpoint**: Every scan is cancellable, as Principle V requires.

---

## Phase 7: User Story 5 — Recover from failure: automatic retries, then retry what failed (Priority: P3)

**Goal**: Leases that recover lost jobs, bounded backoff ending in dead-letter, and a user-requested retry scan over only the failed hosts.

**Independent Test**: Make a job fail transiently twice and then succeed, and the scan succeeds. Make it fail every time, and it is dead-lettered after the limit. Retry failed: a new linked scan covers only that host and is re-checked at dispatch.

### Tests for User Story 5

- [ ] T063 [P] [US5] Write `backend/tests/integration/test_scan_retries.py`:
  - fail-fail-succeed → `succeeded`, with `attempt_count = 3` and delays per the schedule (frozen clock);
  - always failing → `dead_lettered` after 4 attempts, with `last_failure` kept and a `scan.job_dead_lettered` audit entry;
  - each retry re-runs the dispatch check (a grant revoked between attempts → `refused` on the retry);
  - **SC-008**: a job whose worker "dies" (the claim is taken and the lease left to lapse) is reclaimed by the tick and finished by another claim with exactly one `probe_results` row, and the dead worker's late write affects 0 rows;
  - a lease lapsing while the scan is `cancelling` → `cancelled`, not retried.
- [ ] T064 [P] [US5] Write `backend/tests/integration/test_scan_retry_request.py` and extend `backend/tests/contract/test_scans_api.py` with `retryFailedHosts` (remove it from `NOT_YET_IMPLEMENTED`):
  - only `failed` and `dead_lettered` hosts are included, and `refused` hosts are never included;
  - `retry_of_scan_id` and `origin_correlation_id` are set, and the original scan's rows are byte-identical before and after;
  - `409` for `scan_not_terminal`, `nothing_to_retry` and `scan_already_active`;
  - `429`/`503` as for create;
  - `scan.retry_requested` audited.

### Implementation for User Story 5

- [ ] T065 [US5] Implement `fail_transient()` and `reclaim_expired()` in `backend/src/services/scans/lifecycle.py` (retrying with `next_attempt_at` from the schedule, or dead-lettered with its audit entry and metric), and register the **reclaim** step in `backend/src/worker/tick.py` via `dispatch_expired_leases()`, fenced on the observed lease token
- [ ] T066 [US5] Implement `retry()` in `backend/src/services/scans/launch.py`: select failed and dead-lettered hosts, apply create's checks (rate, queue, kill switch, eligibility early-exit over the original scope's targets, FR-013), insert a linked scan with its own correlation id and the origin's, and audit it. Add `POST /projects/{project_id}/scans/{scan_id}/retries` to `backend/src/api/v1/scans.py`
- [ ] T067 [US5] Add **Retry failed** to `frontend/src/pages/scans/ScanDetail.tsx` (shown on terminal scans with failed or dead-lettered hosts, navigating to the new scan) and a *Retry of …* link on a retry scan; show attempts and `last_failure` per host. Extend `frontend/tests/scans.test.tsx`

**Checkpoint**: Failures end honestly and boundedly, and can be retried without touching the original record.

---

## Phase 8: User Story 6 — Review scan history (Priority: P3)

**Goal**: A project's scans listed newest first, filterable in the address bar, each reachable from its targets.

**Independent Test**: After scans in several states, filter the project's history by state and date, reload (the filter survives), page through, open one, and see its full timeline and per-host basis. Nothing from another organization appears.

### Tests for User Story 6

- [ ] T068 [P] [US6] Extend `backend/tests/contract/test_scans_api.py` with `listScans` and `listTargetScans` (removing both from `NOT_YET_IMPLEMENTED`, which leaves it empty): filters by repeated `state`, `scope`, `created_from` (inclusive) and `created_to` (exclusive); `422` on a malformed date; cursor paging. Add both to `backend/tests/integration/test_pagination_stability.py` (no repeats or skips across pages with equal `created_at`)
- [ ] T069 [P] [US6] Write `backend/tests/integration/test_scan_history.py`:
  - newest first;
  - a target's history includes project scans that covered it, and still lists them after the target is retired;
  - `scope_label` survives target deletion;
  - `created_by` is null after the user is removed while the scan remains;
  - transitions are returned in insertion order.

### Implementation for User Story 6

- [ ] T070 [US6] Add `list_scans(filters, cursor)` and `list_target_scans(target_ref, cursor)` to `backend/src/repositories/scan.py`, on `ix_scans_org_project_created` and `ix_scan_targets_target`, and `GET /projects/{project_id}/scans` and `GET /projects/{project_id}/targets/{target_id}/scans` to `backend/src/api/v1/scans.py`
- [ ] T071 [US6] Build `frontend/src/pages/scans/ScanHistory.tsx` as a **Scans** tab of the project: `Table` plus `Pager`, with state, scope and date filters through the existing `Filter` component **mirrored in the URL search params** (FR-031), empty and unavailable states kept visibly distinct as the Spec 002 blueprint requires, and rows linking to `ScanDetail`. Add a **Scans** section to `frontend/src/pages/targets/TargetDetail.tsx` using `listTargetScans`
- [ ] T072 [US6] Write `frontend/tests/scan-history.test.tsx`: filters write to and restore from the URL, paging, the empty state versus the unavailable state, and the target page's scans section. Extend `frontend/tests/a11y.test.tsx` and `frontend/tests/route-reachability.test.ts` with the new routes

**Checkpoint**: "What authorized this traffic" is answerable per scan from the UI (SC-011).

---

## Phase 9: User Story 7 — Account email is sent only after what it refers to exists (Priority: P4)

**Goal**: Every transactional email goes through the outbox, is delivered by a worker after commit, carries a token minted at delivery, and leaves no timing difference between known and unknown accounts.

**Independent Test**: Make the request's transaction fail and confirm no email is ever delivered. Make the provider fail transiently and confirm one delivery on recovery. Confirm reset and resend timings are indistinguishable for known and unknown addresses.

### Tests for User Story 7 ⚠️

- [ ] T073 ⚠️ [US7] Write `backend/tests/integration/test_outbox.py` (SC-010):
  - the five purposes each record one `outbound_messages` row in the request's transaction, and a forced rollback leaves **no row and no delivery**;
  - delivery mints the token **after** reading the row and commits it before calling `EmailSender` (the recording sender asserts that the link's token hash is committed and visible from a separate session at send time);
  - a crash after send and before `sent` redelivers with a new token that supersedes the first;
  - the discard rules each produce a recorded `discard_reason`: `recipient_gone`, `superseded`, `already_confirmed`, `expired`;
  - transient provider failures follow the backoff and then `dead_lettered`, with `last_failure` holding a code and never provider text;
  - the duplicate-registration notice's row belongs to the **existing** account's organization.
- [ ] T074 ⚠️ [US7] Write `backend/tests/integration/test_no_inline_email.py`: with `EmailSender.send` patched to raise if called inside a request, drive every account endpoint (register new, register duplicate, resend known and unknown, reset known and unknown, password change). None may call it, and each must still return its documented response
- [ ] T075 ⚠️ [US7] Write `backend/tests/integration/test_email_timing.py` (FR-041): over repeated requests through the ASGI app, the response-time distributions for reset (known vs unknown) and resend (known vs unknown) overlap within a stated tolerance, and every response takes at least `ACCOUNT_EMAIL_RESPONSE_FLOOR_MS`. Before the change, this test must fail on the current inline send

### Implementation for User Story 7

- [ ] T076 [US7] Implement `backend/src/repositories/outbox.py` (org-scoped claim, fenced writes, the supersession query on `ix_outbound_user_purpose`) and `backend/src/services/outbox.py`:
  - `record(session, user_id, organization_id, purpose)`;
  - `deliver(message_id)`, following research R10: claim, then the discard rules, then mint via `OneTimeTokenService.issue()` and commit, then render and send via the existing adapter, then a fenced `sent`;
  - transient failures retry on the shared schedule, then dead-letter;
  - `email_deliveries_total` per purpose and outcome.
- [ ] T077 [US7] Register the **relay** step in `backend/src/worker/tick.py` (`dispatch_due_messages(100)` → `email.deliver`), extend **reclaim** to messages, and wire `email.deliver` in `backend/src/worker/tasks.py` to `outbox.deliver()`
- [ ] T078 [US7] Replace the five inline sends with `outbox.record()`. The files are `backend/src/services/registration.py` (confirmation; drop `RegistrationOutcome.confirmation_token`), `backend/src/api/v1/auth.py` (resend, reset, duplicate-registration notice bound to the existing account's organization, which removes `_send()`), and the password-change path in `backend/src/services/password_reset.py` / `backend/src/services/profile.py` (password-changed notice). Makes T074 pass
- [ ] T079 [US7] Add the response-time floor (R11) to the register, resend and reset handlers in `backend/src/api/v1/auth.py`: measured from request start, applied with `asyncio.sleep` after the commit so no connection is held. Makes T075 pass
- [ ] T080 [US7] Change the `outbox` fixture in `backend/tests/conftest.py` to drain pending messages through `outbox.deliver()` (the same function the worker runs) before returning what the `RecordingEmailSender` captured. Run the full backend suite: **no existing assertion may change**. Any test needing a changed assertion is a finding to record in `PROJECT-LOG.md`, not to edit away
- [ ] T081 [US7] Close both email open items in `PROJECT-LOG.md` ("Emails are dispatched before the transaction that makes them true commits" and "Reset and resend responses take longer when the account exists"), each naming the commit that closed it, and update Spec 001 research R7's follow-up note in `specs/001-project-foundation/research.md` to point at Spec 004 R10

**Checkpoint**: No request sends email, and a link always points at a committed token.

---

## Phase 10: Polish & Cross-Cutting Concerns

**Purpose**: The gates, the sweep, operations, and the handoff

- [ ] T082 Make the CI `sweep` job in `.github/workflows/ci.yml` start a Celery worker (`-Q scans,email`) and beat plus a `control` worker from the venv (not `uv run`, for the cache-lock reason the API step records), with the filesystem email adapter, so `frontend/scripts/sweep-seed.mjs` still confirms its account through the emailed link. Stop both in the `always()` step with `[x]`-bracketed `pkill` patterns
- [ ] T083 Extend `frontend/scripts/sweep-seed.mjs` to create one finished scan (via the simulated transport) and one queued scan, and `frontend/scripts/sweep-live-dom.mjs` to visit the preview dialog, the scan history and the scan detail at every width, appearance and density. The sweep must stay green (overflow, the 24px target floor, contrast)
- [ ] T084 [P] Document worker operations in `docs/operations.md`:
  - the three services and their sandbox flags;
  - `SCANS_ENABLED` as the kill switch and what it does to in-flight work;
  - the `recon_dispatch` credentials and what a leak exposes;
  - the queue metrics to alert on (dead-lettered counts, oldest `pending` age);
  - the republish interval.
- [ ] T085 [P] Update `README.md` with the new local services (`docker compose up` now starts `worker` and `scheduler`) and `SCAN_PROBE_TRANSPORT=simulated` for development
- [ ] T086 Run the security review that workflow gate 7 requires (scan dispatch, the authorization-basis path, tenant boundaries) over the full diff, and record the findings and their dispositions in `PROJECT-LOG.md`
- [ ] T087 Run all six local gates (ruff, ruff format, mypy strict, pytest with `--cov-fail-under=80`, `pytest tests/security -v`, and the frontend lint, typecheck and coverage) and record backend and frontend test counts and coverage against the T005 baseline in `PROJECT-LOG.md`
- [ ] T088 Run `specs/004-scan-engine/quickstart.md`'s ten scenarios by hand against a database created empty (`docker compose down -v`), recording any scenario whose text did not match what happened, and fix the document or the code, whichever was wrong
- [ ] T089 Write the Spec 004 close-out entry in `PROJECT-LOG.md` and update its **Last updated** header line

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on Setup and **blocks every story**. Within it: T006–T009 → T010–T012; T013 → T014–T016; T017 → T018; T014–T018 → T019–T022; T024 → T025–T026.
- **US2 (Phase 3)**: depends on Foundational. **Must precede US1**, because US1's runner composes it.
- **US1 (Phase 4)**: depends on US2. This is the MVP.
- **US3, US4, US5, US6 (Phases 5–8)**: each depends on US1 only, and they are mutually independent.
  US4 and US5 both edit `lifecycle.py` and `runner.py`, so run them sequentially or coordinate
  carefully.
- **US7 (Phase 9)**: depends on Foundational's worker plumbing (T024–T027) and table (T016), **not on any scan story**. It can run in parallel with Phases 3–8.
- **Polish (Phase 10)**: depends on every story. T082 depends on US7 specifically (that is when registration starts needing a worker).

### Within each story

- Tests marked ⚠️ are written and **observed failing** before the implementation task they name.
- Services before endpoints, and endpoints before UI.
- `NOT_YET_IMPLEMENTED` in `backend/tests/contract/conftest.py` shrinks by one or two operations
  per story (T034 seeds it; T058, T064 and T068 empty it). It is never added to after T034.

### Parallel Opportunities

- Phase 2: T006–T009 together; T020 and T023 alongside the migrations once T014 exists.
- Phase 4: T035–T039 together once T033–T034 are written; T040–T042 together; T049 alongside the backend.
- After US1: US3, US6 and US7 can proceed in parallel (different files); US4 and US5 in sequence.

### Parallel Example: User Story 1

```bash
# Tests together (after the test-first matrix and contract registration):
Task: "test_scan_lifecycle.py"      # T035
Task: "test_scan_rate_limits.py"    # T036
Task: "test_scheduler_tick.py"      # T037
Task: "test_audit_scans.py"         # T038
Task: "test_scan_create_timing.py"  # T039

# Then independent implementation files together:
Task: "services/scans/ratelimit.py" # T040
Task: "NetworkTransport + SimulatedTransport in probe.py"  # T041
Task: "schemas/scan.py"             # T042
Task: "frontend services/scans.ts + lib/usePolling.ts"     # T049
```

## Implementation Strategy

### MVP first (US2, then US1)

1. Phase 1 Setup, then Phase 2 Foundational.
2. Phase 3 (US2): the dispatch check, proven as its 32-row table. **Stop and review the table as a table.**
3. Phase 4 (US1): the worker, the API and the screens. **Stop and validate**: quickstart scenarios 1–3 and 5.
4. That is the deployable MVP. It sends traffic only through the enforcement point, under the worker's rate limits, behind `SCANS_ENABLED`.

### Incremental delivery

- Add US3 (project scans) → quickstart 4.
- Add US4 (cancel) → quickstart 6.
- Add US5 (retries) → quickstarts 7–8.
- Add US6 (history) → quickstart 9.
- Add US7 (outbox) → quickstart 10, which closes two open items.

Each story is shippable on its own after US1.

### Notes

- [P] = different files, no dependency on an incomplete task.
- Commit after each task or logical group; log each phase in `PROJECT-LOG.md` with its reasoning.
- A test that has to be weakened to pass is a finding, not a fix.
