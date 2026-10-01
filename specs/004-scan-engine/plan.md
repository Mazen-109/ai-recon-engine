# Implementation Plan: Scan Engine

**Branch**: `003-target-management-qtlxop` (the session's working branch; the feature directory is
`specs/004-scan-engine`) | **Date**: 2026-10-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-scan-engine/spec.md`

## Summary

Build the engine that sends authorized traffic, and the queue that Spec 001 deferred to it.

There are seven user stories and 45 functional requirements (FR-001 to FR-044, plus FR-007a). The
backend gains:
- six tenant-owned tables (`scans`, `scan_targets`, `scan_jobs`, `probe_results`,
  `scan_state_transitions`, `outbound_messages`);
- a Celery worker and scheduler, running from the existing image under the constitution's
  sandbox flags;
- one built-in scan type, the reachability probe (ruling D1);
- an outbox that every transactional email now goes through.

The API gains eight scan operations under `/projects/{id}`. The frontend gains the scan preview,
history and detail screens that Spec 002 left as a blueprint.

The load-bearing piece is **the dispatch check** (`contracts/dispatch.md`). It runs on every
claim, immediately before any socket opens. It asks Spec 003's resolver about the host, resolves
the name **once**, asks the resolver again about **each resolved address**, and decides per address
by the hostname's basis (Clarification Q2). The probe then connects only to the address literals
that passed. Its truth table has 32 rows, and each row asserts the exact list of connections the
fake transport was asked to make. That list is SC-006's "zero connections" made executable.

Three design decisions shape everything else:

1. **Postgres is the record, and Celery carries wake-up calls (R1).** Every state change is a
   fenced conditional update on a row. A duplicate, late or redelivered message reduces to a claim
   that finds nothing. Idempotency becomes a property of one SQL statement, not of every handler's
   care.
2. **Email tokens are minted at delivery, not in the request (R10).** That makes "a link to a
   token that does not exist yet" (the 2026-09-30 defect) impossible by construction, and means no
   plaintext token is ever stored, not even in the outbox. It refines FR-038's wording, and the
   spec is amended in this change to match.
3. **One cross-tenant read, and it returns identifiers only (R3).** Finding work across
   organizations cannot be asked under one organization's context. A login role with no table
   privileges calls five `SECURITY DEFINER` functions. Four return `(organization_id, id)`, and the
   fifth returns queue-depth counts with no organization in them.
   Everything after discovery runs as `recon_app` under the tenant's context. This is the plan's
   one Complexity Tracking entry.

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript strict (frontend), per the constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, React, per the
constitution. **New**: `celery[redis]` (the constitution's mandated queue; first use).
`dnspython` (Spec 003) is reused for probe resolution. `redis` (Spec 001) is reused for the
rate-limit buckets. `celery` ships no `py.typed`, so it joins the existing scoped
`ignore_missing_imports` override in `pyproject.toml`, behind a typed boundary module, as was done
for `publicsuffixlist`.

**Storage**: PostgreSQL 16, with RLS forced on all six new tables via `migrations/helpers/rls.py`.
New migrations start at **0013** (0001–0012 exist):
- the scan tables and enums;
- the seven audit actions;
- the outbox;
- the `recon_dispatch` role and its functions.

Redis gains two roles: the Celery broker (a separate database number from the auth throttle's) and
the connection-attempt token buckets.

**Testing**: pytest + pytest-asyncio, the httpx test client, testcontainers; Vitest + Testing
Library on the frontend. Test-first is mandatory for:
- the dispatch check (the authorization-basis path);
- tenant scoping of the worker and of every new route;
- the dispatch role's boundary.

The probe's network is a `ProbeTransport` seam (R6). Tests use `FakeTransport`, and no test opens
a socket to anything but the test's own Postgres and Redis.

**Target Platform**: Linux containers. One image runs as `api`, `worker` and `scheduler` (R12).

**Project Type**: A multi-tenant SaaS web service, an async worker fleet and a React dashboard.
This is the first spec with the worker fleet.

**Performance Goals**:
- SC-002: scan creation < 1 s p95, independent of scope size. Met by per-target eligibility with
  early exit plus one bulk insert (R4).
- SC-003: state visible within 5 s. A 2 s poll plus the 1 s tick (R13).
- SC-004: queued → running < 10 s p95 with idle capacity. One tick (R3).
- SC-005: cancellation stops traffic < 30 s. Each job checks at least every 5 s (R9).

**Constraints**:
- No reconnaissance in the request path (FR-005).
- The dispatch check is never skipped, cached or carried over from launch (FR-008).
- Rate limits are enforced by the worker immediately before `connect()`, and fail closed (R7).
- Every account-email response takes at least 400 ms, whichever path ran (R11).

**Scale/Scope**:
- Up to 4,096 hosts per scan (FR-007a) and 3 running scans per organization;
- 10 connection attempts per second per organization;
- 4 jobs in flight per organization (R7's fairness window).

A full 4,096-host scan at 2 ports and up to 8 addresses per host is therefore bounded by the
organization's 10 attempts per second. That is deliberate: Principle II caps intensity "by policy,
not by user preference".

**Deviations from the mandated stack**: none. Celery on Redis *is* the mandated queue. The
reachability probe is in-process Python inside the worker, not a ProjectDiscovery CLI. Ruling D1
chose that, and the CLIs arrive in Spec 005 as further scan types on this engine.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Mark each gate PASS / FAIL / N/A. Any FAIL must be resolved, or — where the principle permits —
justified in Complexity Tracking. Principles marked NON-NEGOTIABLE admit no justification.

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces an authorization **basis** — ownership verification **or** a scoped, evidenced, expiring grant (attestation alone is never one) — plus the reserved-range denylist regardless of basis, and rate limits; every dispatch is attributable to a basis | **PASS** |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **PASS, with one justified deviation** (Complexity Tracking) |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed (non-root, read-only rootfs, timeout, resource caps); tool output is parsed into validated models | **PASS** |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **PASS** |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | **N/A** |

### Gate II: the first time it is enforced rather than recorded

Specs 001 to 003 carried Principle II as records: an attestation, a proof, a grant, an eligibility
answer with nothing behind it. This plan is where every one of its clauses becomes code that runs
before a socket opens. Here is where each clause lands:

| Principle II clause | Enforcement point in this plan |
|---|---|
| A recorded basis before traffic; attestation is never one | `contracts/dispatch.md` steps 1–3: the Spec 003 resolver, fresh on every claim; `Decision.deny` cannot carry a basis, and `ck_scan_jobs_basis` echoes that in the schema |
| A grant authorizes only inside its scope | The address table: under a grant, **every resolved address** needs its own eligible answer. Spec 003 checked names; this checks where they point (Clarification Q2) |
| Expiry and revocation remove eligibility | Truth table rows 14–17: a change between launch and dispatch is caught because launch is never reused (FR-008) |
| Denylist at the dispatch layer, regardless of basis, not overridable | The resolver's step 1 runs on the host **and** on each resolved address; no tenant setting reaches it; row 21 is a name that moved into `10.0.0.0/8` |
| Rate limits enforced by the worker | R7: a token bucket immediately before `connect()`, per organization and per host, failing closed |
| Basis travels with the scan record and audit entry | `scan_jobs.decision_*` and `scan.job_dispatched`, written and committed **before** the first connection (dispatch.md, Recording) |
| Every dispatch attributable to user, tenant, basis | SC-007, asserted per job by `test_audit_scans.py` |

One clause needed a decision the spec did not force: **when does the audit entry for a dispatch
get written?** If it is written after the probe, a worker that dies mid-probe leaves traffic that
was sent but never attributed. It is therefore written and committed before the first connection,
and a crash leaves a record of authorized intent rather than unrecorded traffic.

### Design notes for the other gates

- **I: PASS.** Every story is exercisable on delivery with no later spec present. Ruling D1's
  probe exists so that it can be. The outbox is not borrowed from a later spec: Spec 001's R7
  recorded that email moves to the queue "when Spec 004 introduces Celery", and the open defect
  it fixes is this spec's Story 7. Nothing is built ahead of need. Heartbeats, per-port tables
  and push status are each named in research as a later spec's call, not built now.
  **Backward compatibility**: one existing operation changes. Deleting a target with an active
  scan returns a new `409`. That is additive to the contract, and the alternative (silently
  releasing a running scan's scope) is a correctness defect.

- **III: PASS with one deviation.** Six new tables, each with non-nullable `organization_id`,
  RLS forced, and listed in `TENANT_TABLES`. `test_cross_tenant.py` derives the expected set from
  `pg_attribute`, so a missed table fails a test rather than passing silently. All 8 new
  operations are id-addressed under a project and join the cross-tenant matrix, returning `404`
  across tenants.
  - **The worker is not an exception.** Each message names its organization, and every handler
    binds that context before its first read (FR-037, `contracts/queue.md`).
  - **The scheduler is the one exception**, and it is narrowed to identifiers (Complexity
    Tracking).
  - **CR-Tenancy's open case does not arise.** Every outbound message has an organization from the
    moment it exists (R10), so no table needs a Complexity Tracking row for a missing
    `organization_id`.
  - Redis keys and queue payloads are tenant-namespaced or tenant-free: payloads carry IDs only,
    and rate-limit keys include the organization (R7).

- **IV: PASS.** Test-first set:
  - the dispatch check and its truth table (the authorization-basis path);
  - the dispatch role's boundary;
  - tenant binding in every queue handler (a message naming organization A whose row belongs to B
    does nothing);
  - the cross-tenant matrix for the 8 new routes.

  Required before merge:
  - a contract test per operation;
  - a state test per scan and job transition, **including** failure, lease loss, cancellation, and
    cancellation racing completion (Principle IV names these);
  - the timing test for FR-041.

  `FakeTransport` keeps every test off the network. The coverage gate stays at 80%.

- **V: PASS.** This is the gate that was N/A for three specs, and it is now fully in scope:
  - **No tooling in the API process.** Creation inserts rows and returns (FR-005); the probe runs
    only in `worker`.
  - **Idempotent jobs, at-least-once tolerant.** Fenced claims (R1); one result per job by
    primary key; terminal transitions conditional on source state (R8).
  - **Sandboxed.** One image, run with `read_only`, a non-root user, `cap_drop: ALL`,
    `no-new-privileges`, memory, CPU and PID limits, a wall-clock timeout inside the task, and
    Celery's hard time limit behind it (R12).
  - **Output parsed into validated models.** `ProbeObservation` is validated on write and on read;
    a probe that produces something else fails the job as `observation_invalid`, which a retry
    would not fix.
  - **State machine, cancellable, terminal reason, bounded retries ending in dead-letter.**
    data-model state machines; R8; R9.

- **VI: PASS.**
  - Correlation flows from the creating request into `scans.correlation_id`, every message, every
    worker log line and every audit entry (R14).
  - Seven audit actions are written in the same transaction as the transition each records, so
    FR-024's "no duplicate audit entry" holds by construction.
  - Metrics cover FR-043's list for both queues, emitted as log records exactly as Spec 001's
    T041 anticipated for "a process that is not serving HTTP at all".
  - Nothing secret is logged. Messages carry IDs; the outbox carries no body and no token; probe
    results never enter a log line.

- **VII: N/A.** No model inference.

**Post-Phase-1 re-check**: see [Constitution Re-Check](#constitution-re-check-post-design).

## Project Structure

### Documentation (this feature)

```text
specs/004-scan-engine/
├── plan.md               # This file
├── spec.md               # Seven stories, FR-001–FR-044 (+ FR-007a), rulings D1–D2, four clarifications
├── research.md           # Phase 0: R1–R16
├── data-model.md         # Phase 1: six tables, two state machines, the dispatch role, seven audit actions
├── quickstart.md         # Phase 1: ten scenarios + Definition of Done
├── contracts/
│   ├── openapi.yaml      #   HTTP contract: 8 operations, all id-addressed under a project
│   ├── dispatch.md       #   the enforcement point, its address table, reasons, and SC-006's 32-row truth table
│   └── queue.md          #   message bodies, handler rules, and the scheduler tick
└── checklists/
    └── requirements.md
```

### Source Code (repository root)

```text
backend/
├── migrations/versions/
│   ├── 0013_scans.py                     # NEW: five scan tables, enums, RLS, the active-target index
│   ├── 0014_scan_audit_actions.py        # NEW: seven audit_action labels (an enum change, T025a's lesson)
│   ├── 0015_outbound_messages.py         # NEW: the outbox
│   └── 0016_dispatch_role.py             # NEW: recon_dispatch, recon_dispatch_reader, five functions
├── src/
│   ├── core/
│   │   ├── config.py                     #   + scan policy settings, SCANS_ENABLED, SCAN_PROBE_TRANSPORT
│   │   ├── db.py                         #   + six TENANT_TABLES, + dispatch engine (recon_dispatch)
│   │   └── metrics.py                    #   + the FR-043 names
│   ├── models/
│   │   ├── scan.py                       # NEW: Scan, ScanTarget, ScanJob, ProbeResult, ScanStateTransition
│   │   ├── outbound_message.py           # NEW
│   │   └── audit_entry.py                #   + SCAN_ACTIONS (seven)
│   ├── repositories/
│   │   ├── scan.py                       # NEW: org-scoped; claims, fenced writes, history queries
│   │   ├── outbox.py                     # NEW: org-scoped
│   │   └── dispatch.py                   # NEW: the only caller of the recon_dispatch functions
│   ├── schemas/scan.py                   # NEW: request/response models, ProbeObservation
│   ├── services/
│   │   ├── scans/                        # NEW package
│   │   │   ├── expansion.py              #   scope → hosts; dedup; cap with early exit. Pure
│   │   │   ├── launch.py                 #   preview + create + retry (the launch check, R4)
│   │   │   ├── dispatch.py               #   the dispatch check (contracts/dispatch.md). What tests target first
│   │   │   ├── probe.py                  #   ProbeTransport, Network/Fake/Simulated transports, ProbeObservation
│   │   │   ├── ratelimit.py              #   Redis token buckets, fail-closed (R7)
│   │   │   ├── lifecycle.py              #   transitions, FR-019 derivation, cancellation, finalization
│   │   │   └── runner.py                 #   one job: claim → dispatch check → audit → probe → record
│   │   ├── outbox.py                     # NEW: record(), deliver(): mint at delivery, discard rules (R10)
│   │   ├── registration.py, password_reset.py, …  #   inline sends → outbox.record()
│   │   └── targets/lifecycle.py          #   + refuse delete while a scan is active
│   ├── worker/                           # NEW package: the only code that imports celery
│   │   ├── app.py                        #   Celery app, queues, settings from R1; per-child loop + engines (R2)
│   │   ├── tasks.py                      #   scan.run_job, email.deliver, control.tick: thin adapters onto services
│   │   └── tick.py                       #   promote, enqueue, reclaim, relay, gauges (contracts/queue.md)
│   └── api/
│       ├── v1/scans.py                   # NEW: the 8 operations
│       ├── v1/auth.py                    #   response-time floor on the three account-email endpoints (R11)
│       └── health.py                     #   + queue dependency on /ready (R15)
└── tests/
    ├── unit/test_scan_expansion.py               # NEW: dedup, cap early exit, IPv6 skip
    ├── unit/test_scan_derivation.py              # NEW: FR-019's rule, exhaustively
    ├── unit/test_probe_observation.py            # NEW: model validation, address ordering
    ├── contract/test_scans_api.py                # NEW: per operation, every status code
    ├── integration/test_dispatch_truth_table.py  # NEW: 32 rows, connections asserted (SC-006)
    ├── integration/test_scan_lifecycle.py        # NEW: every transition, races, lease loss (SC-008)
    ├── integration/test_scan_cancellation.py     # NEW: SC-005 against a slowed FakeTransport
    ├── integration/test_scan_rate_limits.py      # NEW: per org, per host, fail-closed, fairness (SC-009)
    ├── integration/test_scheduler_tick.py        # NEW: promote/enqueue/reclaim/relay, concurrent ticks
    ├── integration/test_audit_scans.py           # NEW: SC-007 per job
    ├── integration/test_outbox.py                # NEW: commit/rollback, discard rules, at-most-once (SC-010)
    ├── integration/test_email_timing.py          # NEW: FR-041
    ├── security/test_dispatch_boundary.py        # NEW: recon_dispatch can read no table; functions return ids only
    ├── security/test_queue_tenant_binding.py     # NEW: a message for org A never touches org B's rows
    └── security/test_cross_tenant.py             #   + the 8 operations

frontend/
├── src/
│   ├── pages/scans/                     # NEW: ScanPreview (dialog), ScanHistory, ScanDetail
│   ├── lib/usePolling.ts                # NEW: 2 s while non-terminal, stops when terminal (R13)
│   ├── services/scans.ts                # NEW: API client
│   └── pages/targets/, pages/projects/  #   + Start scan / Scan project / Scans tab entry points
└── tests/
    ├── scans.test.tsx                   # NEW
    ├── polling.test.tsx                 # NEW
    └── a11y.test.tsx                    #   + the three new screens

docker-compose.yml                       #   + worker and scheduler services with R12's constraints
.github/workflows/ci.yml                 #   sweep job: + worker + scheduler (registration email now needs a worker)
```

**Structure decision: `services/scans/` is a package, and `worker/` is the only place Celery
appears.**

- **`dispatch.py` is separate from `runner.py`** because it is the enforcement point and must be
  testable with nothing around it: no queue, no lease, no transport, only a resolver and a DNS
  answer in, and a decision out. `runner.py` composes it with the claim, the rate limiter and the
  probe. The truth table targets `dispatch.py` directly, and `test_scan_lifecycle.py` targets
  `runner.py`.
- **`worker/` holds adapters only.** Each Celery task parses its message, binds context, and calls
  a service function that has no idea Celery exists. The services are therefore exercised by
  ordinary async tests, and the one module that needs the untyped `celery` package is the one
  module behind a typed boundary. This is the same move as Spec 003's `_public_suffix_list()`.
- **`expansion.py` is pure**, for the reason `validation.py` was in Spec 003: it holds the
  arithmetic most likely to be wrong (overlapping ranges, the cap's off-by-one, IPv6), and it is
  the cheapest place to be exhaustive.

## Phase Breakdown

Sequenced so that each phase is reviewable before the next depends on it. A phase's gate is what
makes it real.

| Phase | Output | Gate to proceed |
|---|---|---|
| **A — Pure core** | `expansion.py`, FR-019 derivation, `ProbeObservation`, address ordering; unit tables first | Every expansion case (dedup across overlapping ranges and derived hosts, the cap at exactly N and N+1, IPv6 skipped with its reason) and every derivation row has a named test; a weakened rule fails one |
| **B — Schema and boundary** | Migrations 0013–0016, models, org-scoped repositories, `dispatch` repository | Applies from empty **and** round-trips through `downgrade base`; RLS forced on all six tables; `test_dispatch_boundary.py` written **first** and green (`recon_dispatch` reads no table; functions return IDs only; `recon_app` cannot execute them) |
| **C — The dispatch check** | `dispatch.py` against `FakeTransport` | **The 32-row truth table is written failing first and then passes**, with each row asserting the exact connections attempted; row 27 proves `resolution_failed` never becomes an authorization refusal |
| **D — Worker, scheduler, lifecycle** | `runner.py`, `ratelimit.py`, `lifecycle.py`, `worker/`, compose services | Every transition has a state test; killing a worker mid-job loses nothing and duplicates nothing (SC-008); two concurrent ticks are harmless; cancellation stops a slowed job within the bound (SC-005); the rate limiter fails closed |
| **E — API and launch check** | `launch.py`, `api/v1/scans.py`, the target-delete `409`, `/ready` queue | Cross-tenant tests for all 8 operations written **first**; contract test per operation and status code; creation of a 4,096-host scope under 1 s on CI hardware (SC-002) |
| **F — The outbox** | `outbox.py`, the five call sites, response floor, test helper `drain_outbox()` | No request path calls `EmailSender` (asserted by a test that fails if one does); SC-010's fault injection; FR-041's timing test; every existing Spec 001 email test passes through `drain_outbox()` unchanged in what it asserts |
| **G — Frontend** | Preview dialog, history, detail, polling, entry points | Built on the existing `Table`, `Pager`, `StatusPill`, `Filter` and `Notice`, with no new primitive unless the Spec 002 blueprint names one; a11y matrix extended; live-DOM sweep green on the new screens |
| **H — Verification and handoff** | Quickstart by hand, CI sweep with a worker, PROJECT-LOG | All ten quickstart scenarios pass on an empty database; all gates green; the timing open item closed |

**Phase C comes before Phase D on purpose.** The dispatch check is the one component whose bug is
an incident and not a defect. Writing it against a fake transport, with no queue, means its truth
table is reviewed as a table: 32 rows that each read as a sentence, before any concurrency exists
to hide a mistake behind.

**Phase F is last on the backend on purpose too.** It changes Spec 001 code paths that about 40
test files reach through the existing `outbox` fixture (`tests/conftest.py`, a
`RecordingEmailSender`). Landing it after the engine has a working worker lets that fixture drain
the outbox through the same delivery function the real worker runs, before it returns what was
sent. The existing tests then change in *how they get the email*, not in what they assert. A diff
that changed an assertion there would be a review flag.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| **Principle III: one cross-tenant read path.** `recon_dispatch` discovers due work across all organizations (R3) | "Which organizations have a queued scan, a due job, an expired lease or an undelivered message?" has no answer under a single tenant's context, and a scheduler that cannot ask it cannot schedule. The read is narrowed to five `LANGUAGE sql` `SECURITY DEFINER` functions that return **identifiers only** (or, for the queue-depth gauge, counts with no organization), owned by a `NOLOGIN` role and callable only by a login role with **no table privileges**. Every action after discovery runs as `recon_app` under the organization's own context | **`BYPASSRLS`**: permanent, table-wide, and invisible in review; rejected for the fourth time in this codebase. **`USING (true)` policies for a scheduler role** (the `recon_maint` shape): the scheduler could read whole rows, hosts included, across tenants. **Looping over every organization under its own context**: correct, but every second it costs O(tenants) round trips, not O(work due), and it still needs a cross-tenant list of organizations to loop over |

**What this deviation does not include.** It does not let any request handler, worker task or
service read another tenant's row: those all run as `recon_app` under RLS. It does not expose a
host, an address, an email address or a result: the functions' return types are asserted by
`test_dispatch_boundary.py`. If `recon_dispatch`'s credentials leak, the attacker learns which
organizations have work due. That exposure is stated, and it is the smallest one that still lets a
scheduler work.

**Six new tables is not a deviation.** Each is a distinct entity with its own lifetime: a
scope snapshot outlives its target, a result is written once, transitions are append-only, and a
message is consumed. The alternative of folding results and transitions into `scan_jobs` as JSON
was rejected for transitions, because the timeline must be readable in order across a scan's
jobs. It was accepted for results (`probe_results.observation`), because Spec 006 is the spec
that needs ports to be queryable (data-model, "Why `jsonb`").

## Constitution Re-Check (post-design)

Re-evaluated after `research.md`, `data-model.md` and the contracts were written.

| # | Pre-design | Post-design | What changed |
|---|---|---|---|
| I | PASS | **PASS** | The kill switch (R16) also satisfies workflow gate 6's feature flag; nothing leaked forward. The target-delete `409` is the only change to an existing operation, and it is additive |
| II | PASS | **PASS** | Design added one decision the gate did not anticipate: the dispatch audit entry is committed **before** the first connection, so a crash cannot leave unattributed traffic. The address table makes Clarification Q2 a table, not a paragraph |
| III | PASS (one deviation) | **PASS (one deviation)** | The deviation got narrower during design: the functions gained a column-level stamp (`enqueued_at`), and the boundary test asserts it is their only write. CR-Tenancy's open case was settled by R10 with no table lacking `organization_id` |
| IV | PASS | **PASS** | The truth table grew from "every Spec 003 reason" to 32 rows once per-address decisions were written down; each asserts connections, not only outcomes |
| V | PASS | **PASS** | `observation_invalid` gave the `failed` job state a meaning (data-model), so the FR-018 state set has no unreachable member |
| VI | PASS | **PASS** | Seven audit actions enumerated with their metadata; email outcomes deliberately kept out of the audit log (CR-Audit) and in metrics |
| VII | N/A | **N/A** | Unchanged |

**One design decision changed a contract rather than a gate.** Writing R10 showed that FR-038, as
worded ("recorded in the same transaction as … the token it carries"), required storing a
plaintext token until delivery. That undoes Spec 001 R8's hashing at rest. Minting the token at
delivery keeps FR-038's guarantee (no email for an uncommitted transaction) and drops the stored
secret. FR-038, FR-042 and the Outbound message entity are amended in this change to describe
that design, and nothing they require is weakened.

**And one consequence outside this spec's directories.** Registration email is now delivered by a
worker, so CI's live-DOM sweep job, whose seed confirms an account through the emailed link, must
start a worker and scheduler. It is listed in the source tree above so that it is a task, not a
red build.
