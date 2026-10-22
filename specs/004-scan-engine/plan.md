# Implementation Plan: Scan Engine

**Branch**: `004-scan-engine` | **Date**: 2026-10-17 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-scan-engine/spec.md`

## Summary

This spec builds the part of the platform that will send traffic, and the rules that hold it
back, before the traffic exists.

It has seven user stories and 40 functional requirements. The backend gains:

- a `scans` table with an append-only transition log and per-attempt records;
- a **transactional outbox** that a new relay process publishes to Celery;
- a Celery worker that runs a scan's one real step, **preflight**: resolve the target, then
  re-apply the denylist to every address;
- a new database role, `recon_relay`, which can read exactly one table.

The API gains six operations. The frontend gains a scan action on the target page, a scan page
with a live status and a timeline, two history lists, and the dashboard's scan panel, which has
been reserved since Spec 001.

**The load-bearing piece is the guard, not the queue.** Before a scan is created, and again before
every step a worker takes, the engine asks Spec 003's eligibility resolver and obeys the answer. A
*no* ends the scan **Blocked**, a terminal state the clarification separated from **Failed**, so
that "authorization stopped this" is never counted as "something broke". The same resolver call
supplies the basis snapshot that Principle II requires to travel with every scan.

**The second piece is the outbox.** Without it, FR-004 ("a scan exists if and only if its
transaction committed") cannot be met. It also closes the project log's open item about emails
sent before their token was stored, because all five Spec 001 account emails move onto it (US6).

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript strict (frontend), per the constitution.

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, Celery, React, per the
constitution. **New**:
- `celery[redis]`, the first use of the mandated queue layer;
- `cryptography` for AES-GCM sealing of outbound messages (research R7), declared directly
  although `pyjwt` already pulls it in.

`dnspython` is already present from Spec 003. TanStack Query, already present, carries polling
(R8).

**Storage**: PostgreSQL 16. RLS is forced on all five new tables through `migrations/helpers/rls.py`.
There are two migrations: `0013_scan_engine` and `0014_outbound_messages`, the latter separate so
US6's change to the authentication path rolls back on its own. Redis was a cache only; it now also
serves as the Celery broker. The `postgres` and `redis` services in `docker-compose.yml` are
unchanged, and two new services, `relay` and `worker`, are added.

**Testing**: pytest + pytest-asyncio, testcontainers, Vitest. Celery runs **eagerly in unit
tests**, and as a real worker against the test Redis in one integration module. The relay is
exercised directly through its `run_once()` function, so most tests need neither Celery nor a
background process. The resolver sits behind a port with a fake adapter, so no test performs a real
lookup (Principle IV).

**Target Platform**: Linux containers. The worker and relay share the API's image and differ only in
their command.

**Project Type**: Multi-tenant SaaS web service, plus an async worker fleet (its first appearance),
plus a React dashboard.

**Performance Goals**: An idle-system scan reaches a terminal state in under 30 s (SC-001), and is
dominated by one DNS lookup capped at 5 s. A state change is visible within 5 s (SC-003): 500 ms
relay poll plus 2 s client poll. A Running scan reaches Cancelled within 10 s of the request
(SC-005).

**Constraints**:
- At most one active scan per target, enforced by a partial unique index (R9).
- At most **5** Running per organization, enforced at take under a per-organization advisory lock.
- At most **3** automatic retries, with backoff 5 s × 3ⁿ capped at 5 min.
- A **15 min** scan deadline and a **45 s** lease.

All of these come from operator configuration and are never tenant preference.

**Dev-only switches** (quickstart scenarios 4–7) are `DEV_RESOLVER_OVERRIDES`,
`DEV_RESOLVER_FAIL` and `DEV_PREFLIGHT_HOLD_SECONDS`. Settings validation **refuses
to start** if any of them is set while `environment` is `production`. (This plan first called that
"the same guard Spec 001 put on the console email adapter". No such guard exists; T002 found
that, and the dev switches are the first settings this project refuses in production.)

**Scale/Scope**: Designed for a few hundred scans per organization per day and history in the tens
of thousands per project. The history indexes copy `0012`'s measured shape. Fleet sizing is
out of scope, since the work is one DNS lookup until Spec 006.

**Deviations from the mandated stack**: none. Celery, Redis and the non-root worker container are
exactly what the constitution names. The outbox sits in front of Celery rather than replacing it
(R1).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces an authorization **basis** (ownership verification **or** a scoped, evidenced, expiring grant; an attestation alone is never one), the reserved-range denylist regardless of basis, and rate limits; every dispatch is attributable to a basis | **PASS** |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **PASS** |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and the basis path; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **PASS** |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **PASS** |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; budgets bounded; prompts versioned; refusal handled | **N/A** |

### Design notes

- **I — PASS.** Every story can be exercised when it ships. The preflight step is real work, not a
  placeholder that only makes sense once Spec 006 lands: it closes Spec 003's deferred
  *"a name that resolves into reserved space is caught at scan dispatch"*, and Spec 006's tools will
  run after it. US6 is not scope creep. Spec 001's R7 assigned the email migration to "the queue
  Spec 004 supplies", and the clarification confirmed it. No published contract changes. `Target`
  and the dashboard panel gain fields additively (see the footer of `contracts/openapi.yaml`).

- **II — PASS. This is the dispatch layer the principle names, and each clause maps to one
  mechanism:**

  | Principle II clause | Mechanism | Where |
  |---|---|---|
  | Basis before dispatch; attestation never one | Spec 003's resolver at creation **and before every step**. FR-046 is enforced inside it | FR-002, FR-018, R6 |
  | Expiry and revocation revoke eligibility | Re-asked before each step, so a grant lapsing mid-scan stops the scan | US2 AS4–5, SC-004 |
  | Basis travels with scan and audit entry | `basis`, `basis_grant_id`, `basis_target_id` snapshotted on the scan, and copied into every scan audit entry's metadata | FR-003, FR-033, data-model §Audit |
  | Denylist at the dispatch layer, regardless of basis, not overridable | The worker imports `services/targets/denylist.py` and checks **every resolved address**. There is no tenant setting | FR-020, FR-021, R5 |
  | Rate limits enforced by the worker | One active scan per target (index) and N Running per organization (take-time count) | FR-008, FR-019, R9 |
  | Attributable to user, tenant, basis | `created_by_user_id`, `organization_id`, the basis snapshot and `correlation_id` on every row and audit entry | FR-032, FR-033 |

  Per-target *request-rate* limits on tool traffic belong to Spec 006, which introduces that
  traffic. Building them now would mean limiting nothing, which Gate I rules out.

- **III — PASS.** Five tables, all with non-nullable `organization_id`, RLS forced, reached through
  organization-scoped parents (`data-model.md`). Two decisions go beyond the template:
  - **The relay is the only cross-tenant reader, and it reads one table** through the new
    `recon_relay` role, a policy-scoped role following the `0007` precedent, with no `BYPASSRLS`
    (R4).
  - **The worker has no cross-tenant privilege at all.** It binds `app.current_org_id` from the
    instruction before its first tenant query. A test asserts that every worker session binds a
    context before running SQL against a tenant table, by running the step with a session that
    raises on unbound reads.

  Cross-tenant requests return `404`. Every new route joins the matrix automatically, because the
  matrix discovers routes from the OpenAPI schema.

- **IV — PASS.** Test-first: the eligibility gate at creation and at every step, tenant scoping of
  every route and of the worker's session binding, the `recon_relay` policy (proven by removing it),
  and US6's authentication-path change (it touches the auth path, as the clarification noted). State
  tests are generated from the transition table, one per allowed transition and one per disallowed
  pair (R10). That satisfies *"a state test per scan-lifecycle transition, including failure and
  cancellation paths"* by construction. Coverage gate unchanged at 80%.

- **V — PASS**, its first non-N/A verdict in this project:
  - No step runs in the API process (FR-015).
  - Steps are idempotent, and duplicates are harmless by compare-and-set (R3).
  - Retries are bounded and end in a dead letter (FR-024/025).
  - Every scan is cancellable with a machine-readable terminal reason.
  - The worker container runs as non-root with a read-only root filesystem, reusing the API image's
    hardening (`backend/Dockerfile`).
  - "Tool output is untrusted": the only outside input is DNS answers, parsed into `ipaddress`
    objects and bounded to 64 before storage. No resolver text reaches a log, a column, or a shell.
  - *Wall-clock timeout and CPU/memory limits* apply per scan (the deadline) and per container
    (compose limits). Per-tool sandboxing is Spec 006's, with the tools.

- **VI — PASS.**
  - The correlation ID is carried in the instruction and bound into structlog context by the worker
    before any log line (FR-032). An integration test follows one ID from request to every
    resulting record (SC-008).
  - Seven audit actions are added.
  - Message bodies, which contain single-use links, are never logged, are sealed at rest, and are
    scrubbed after delivery (R7).
  - Metrics go through the existing log-based registry, whose module docstring anticipated
    exactly this (*"Log-based metrics work identically once Spec 004 introduces workers"*). They
    cover queue depth (sampled by the relay, the one process that can count pending rows), wait
    time, run time, outcomes by reason, retries, dead letters, undelivered messages, and Running
    per organization.
  - `/ready` adds a broker check. `/health` does not depend on it (FR-039).

- **VII — N/A.** There is no model inference.

## Project Structure

### Documentation (this feature)

```text
specs/004-scan-engine/
├── plan.md                  # This file
├── spec.md                  # Seven stories, 40 FRs, four clarifications
├── research.md              # R1–R10
├── data-model.md            # Five tables, state machine, seven audit actions
├── quickstart.md            # Nine scenarios + Definition of Done
├── contracts/
│   ├── openapi.yaml         #   Six operations, five id-addressed
│   └── component-states.md  #   Live status, timeline, scan action, history, dashboard panel
└── checklists/
    └── requirements.md
```

### Source Code (repository root)

```text
backend/
├── migrations/versions/
│   ├── 0013_scan_engine.py          # NEW — four tables, recon_relay, seven audit labels, terminal-state trigger
│   └── 0014_outbound_messages.py    # NEW — US6
├── src/
│   ├── models/
│   │   ├── scan.py                  # NEW — Scan, ScanTransition, ScanAttempt, ScanState, ScanReason
│   │   ├── outbox.py                # NEW — OutboxInstruction
│   │   ├── outbound_message.py      # NEW
│   │   └── audit_entry.py           #   + seven AuditAction members
│   ├── repositories/
│   │   ├── scan.py                  # NEW — org-scoped; history listing mirrors target.py
│   │   └── outbox.py                # NEW — enqueue (app role) / claim_due (relay role)
│   ├── services/scans/              # NEW package, following services/targets/
│   │   ├── lifecycle.py             #   the transition table and the one function that applies it (R10)
│   │   ├── dispatch.py              #   create/retry: eligibility → scan + instruction, one transaction
│   │   ├── execution.py             #   take, per-step guard (eligibility + value + cancel), lease
│   │   ├── preflight.py             #   resolve + denylist (R5). The step Spec 006 extends
│   │   └── resolver.py              #   DNS port + dnspython adapter + fake
│   ├── services/email/outbox.py     # NEW — seal, enqueue, deliver, scrub (R7)
│   ├── workers/                     # NEW
│   │   ├── app.py                   #   Celery app, per-process loop + engine (R2)
│   │   ├── tasks.py                 #   scan.run, scan.deadline, message.deliver
│   │   └── relay.py                 #   run_once() + loop; queue-depth gauge
│   ├── core/config.py               #   + engine limits, broker URL, sealing key, dev switches + prod guard
│   ├── services/readiness.py        #   + broker check
│   └── api/v1/
│       ├── scans.py                 # NEW — six operations
│       ├── auth.py                  #   _send → enqueue, all five call sites
│       ├── targets.py               #   + active_scan / last_scan; delete stops active scans first
│       └── dashboard.py             #   scans panel goes live
└── tests/
    ├── unit/test_scan_transitions.py        # NEW — generated from the transition table
    ├── unit/test_preflight.py               # NEW — fake resolver, denylist per address
    ├── contract/test_scans_api.py           # NEW
    ├── integration/test_scan_dispatch.py    # NEW — eligibility gate, FR-004 rollback, idempotency, FR-008 race
    ├── integration/test_scan_execution.py   # NEW — per-step guard, Blocked paths, lease lapse, deadline, org limit
    ├── integration/test_outbox_relay.py     # NEW — recon_relay sees one table; publish-then-mark
    ├── integration/test_worker_tenancy.py   # NEW — no tenant query before binding
    ├── integration/test_email_outbox.py     # NEW — no email without commit; sealed; scrubbed; timing parity
    ├── integration/test_scan_correlation.py # NEW — SC-008
    ├── integration/test_celery_roundtrip.py # NEW — the one real-worker test
    └── security/test_cross_tenant.py        #   + scan routes; + foreign target on a valid request

frontend/src/
├── components/ScanState.tsx, ScanTimeline.tsx, Dialog.tsx   # NEW — Dialog extracted from ConfirmDelete
├── pages/scans/ScanDetail.tsx, ScanHistory.tsx              # NEW
├── pages/targets/…                                          #   + scan action, active/last scan
├── pages/Dashboard.tsx                                      #   scans panel
└── services/scans.ts                                        # NEW — client + polling hooks

docker-compose.yml   # + relay, worker (same image, different command, non-root, read-only rootfs)
```

**Structure Decision**: `services/scans/` is a package split along the boundary that matters:
- `dispatch.py` runs in the API;
- `execution.py` and `preflight.py` run in the worker;
- `lifecycle.py` is the only module that changes a scan's state, wherever that happens.

`preflight.py` is deliberately named as a step rather than as "the job". Spec 006 adds steps after
it, and the per-step guard in `execution.py` already runs before each one.

## Phase Breakdown

| Phase | Output | Gate to proceed |
|---|---|---|
| **A — Lifecycle core** | `lifecycle.py` transition table and generated state tests. Pure, test-first | Every allowed transition passes and every disallowed pair is refused; a transition removed from the table fails a named test |
| **B — Schema + roles** | `0013`, models, repositories | Applies from empty and round-trips; RLS forced on all four tables, proven by removing `FORCE`; `recon_relay` reads `outbox_instructions` across organizations and **nothing else**, proven by a denied `SELECT` on `scans`; partial unique index refuses a second active scan in a race; terminal-state trigger refuses an update |
| **C — Dispatch (US1 + US2 creation)** | `dispatch.py`, `api/v1/scans.py` create/read, audit | Test-first: ineligible refused for **every** Spec 003 reason, audited, nothing created; forced rollback leaves no scan and no instruction (FR-004); idempotency; cross-tenant matrix extended |
| **D — Relay + worker + preflight** | `workers/`, `execution.py`, `preflight.py`, `resolver.py` | Per-step guard proven for expiry, revocation, retirement, archival, value change and denylist, each ending **Blocked**; duplicate delivery does nothing; killed worker recovers (lease); deadline fires; org limit holds at N (SC-011); no tenant query before binding |
| **E — Cancel, retry, history (US3–US5)** | Remaining operations, delete-stops-active | Cancel races resolve once; retry links and re-checks eligibility; pagination stable under concurrent creation |
| **F — Email outbox (US6)** | `0014`, `services/email/outbox.py`, the five call sites | Test-first: no email on rolled-back transaction; one email after provider recovery; body sealed and scrubbed; response bodies, codes and timing parity unchanged (FR-037) |
| **G — Frontend patterns, then screens** | `ScanState`, `ScanTimeline`, `Dialog` on `/_styleguide`, then pages | Patterns reviewed in every state before any page uses them; a11y matrix and live-DOM sweep cover the new screens; Blocked and Failed distinguishable without color |
| **H — Operate + handoff** | Metrics, readiness, compose services, quickstart, security review, PROJECT-LOG | Quickstart passes against an empty database; six local gates and CI green; SC-008 traced by test; **constitution gate 7 security review of the dispatch path passed** (US6 has its own in Phase F) |

**A before B** follows Spec 003's reasoning about putting validation first. The transition table is
the part most likely to be subtly wrong and cheapest to test exhaustively, and writing it after the
schema would let a `CHECK` constraint decide a rule the spec should.

**F after D, not first**, even though it closes an old defect: it needs the relay and the worker,
and it touches the authentication path. It should land on an engine already proven by scans, not be
the thing that proves the engine.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| *(empty)* | — | — |

Two things might look like complexity, and neither is a deviation:

- **A new process (the relay) and a new role (`recon_relay`).** Publishing from the request is the
  simpler alternative, and it violates FR-004 (R1). Reusing `recon_maint` is the simpler role, and
  it would widen a role whose narrowness `0007` documents as its purpose (R4).
- **A fifth terminal state.** It was ruled by the product owner in clarification and is not a design
  choice made here. It costs one enum value and one tone in the status pattern.

## Constitution Re-Check (post-design)

Re-evaluated after `research.md`, `data-model.md`, and the contracts were written.

| # | Pre-design | Post-design | What changed |
|---|---|---|---|
| I | PASS | **PASS** | The code survey corrected US6 from three emails to five (FR-035 amended). Same scope, counted correctly |
| II | PASS | **PASS** | R5 settled that resolved addresses must clear the **denylist**, not the eligibility resolver. Asking eligibility per address would have refused nearly every domain scan, and would have redefined Spec 003's answer, which this spec must not do |
| III | PASS | **PASS** | Design added `recon_relay` (R4) and the worker-binding test. `basis_grant_id` deliberately has no FK, so the snapshot survives grant deletion |
| IV | PASS | **PASS** | State tests are generated, not enumerated by hand (R10) |
| V | PASS | **PASS** | Delayed work moved from Celery ETA into the outbox (R1), so no timing lives in worker memory |
| VI | PASS | **PASS** | R7 found that the outbox would store working single-use links. Sealed and scrubbed |
| VII | N/A | **N/A** | — |

**One design decision changed what a gate was protecting.** The first sketch passed the spec's
"three emails" straight through. Reading `api/v1/auth.py` found five `_send` call sites. Two of the
emails carry no token, but they are sent on the same inline path, and one of them, the
duplicate-registration notice, is exactly the branch Spec 001's anti-enumeration timing guarantee
protects. Leaving it inline while the other branch went through the outbox would have created a
timing difference between "address exists" and "address is new", which FR-037 exists to prevent.
