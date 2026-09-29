# Implementation Plan: Project Foundation

**Branch**: `001-project-foundation` | **Date**: 2026-07-29 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-project-foundation/spec.md`

## Summary

Build the platform substrate every later phase depends on: self-serve registration with email
confirmation, password authentication with revocable rotating sessions, per-user organizations
that establish the tenant boundary, project CRUD within that boundary, a dashboard that reports
only what actually exists, and the operational spine — structured logging, correlation IDs, an
append-only audit trail, and health endpoints.

Technical approach: a FastAPI backend over PostgreSQL with tenant isolation enforced in three
layers (repository contract, forced row-level security, transaction-scoped connection setting),
opaque database-backed refresh tokens paired with short-lived access tokens, and a React
dashboard. No reconnaissance tooling, no queue workers, and no model calls exist in this
increment — those arrive in Specs 002–006.

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript 5.x strict (frontend) — per constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2.x (async) + Alembic, `argon2-cffi`,
`structlog`, `redis-py`; React 18 + Vite, TanStack Query, React Router, React Hook Form + Zod

**Storage**: PostgreSQL 16 with forced RLS on every tenant table; Redis for throttling counters.
Celery is mandated by the constitution but is **not introduced here** — Spec 001 has no
background work (see Complexity Tracking).

**Testing**: pytest + pytest-asyncio, `httpx.AsyncClient` against the ASGI app, testcontainers
for real PostgreSQL and Redis; Vitest + Testing Library for the frontend. The constitution's ≥80%
coverage gate applies to **both** `backend/src` and `frontend/src` — the frontend holds
security-relevant code (in-memory token store, refresh interceptor), so narrowing the gate to the
backend alone would leave it ungated.

**Target Platform**: Linux containers; identical image across dev, CI, and production

**Project Type**: Multi-tenant SaaS web service + React dashboard (worker fleet deferred to Spec 004)

**Performance Goals**: API p95 < 200 ms for CRUD, excluding the deliberate ~100 ms Argon2id
verification cost and excluding email send; dashboard first paint < 1.5 s on broadband

**Constraints**: Access-token lifetime 15 min (bounds the session-revocation window); Argon2id at
64 MiB × concurrent verifications, bounded by a semaphore; synchronous email send on the request
path until Spec 004 supplies a queue

**Clarified policy constants** (session 2026-07-29 — authoritative; see spec Clarifications):

| Constant | Value | Requirement |
|---|---|---|
| Password strength | ≥ 8 chars with upper + lower + digit + symbol, ≤ 128, HIBP-screened | FR-002 |
| Session idle timeout | 30 min inactivity (30-day absolute cap) | FR-008 |
| Confirmation link expiry | 24 hours | FR-005 |
| Password-reset link expiry | 1 hour | FR-011 |
| Failed sign-in throttle | 5 failures / 15 min window → 15 min throttle, per account and per source | FR-010 |
| Project name length | 1–64 characters after trim | FR-017 |

All six are configuration values, not literals, so the two carrying operational risk (the
source-tier throttle, R6; the composition policy, R3) can be tuned without a code change.

**Accepted coupling — SC-003 vs SC-004**: because email is sent synchronously (research.md R7),
a slow provider degrades the *request* that triggered it. SC-004 (delivery within 60 s) and
SC-003 (no perceptible wait) therefore pull against each other on the registration and
password-reset paths. Mitigation: a short provider timeout, an actionable error, and a resend
endpoint; delivery latency is instrumented so the trade is visible rather than assumed. This
resolves when Spec 004 moves email to a queued task.

**Scale/Scope**: 1,000 organizations, 5,000 users, 50 projects/org, 100 concurrent authenticated
users at the close of Phase 1 — comfortably a single PostgreSQL instance

**Deviations from the mandated stack**: one — Celery and the worker fleet are deferred. Recorded
in Complexity Tracking below with its trigger.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

**Initial evaluation (pre-Phase 0)**: PASS with one deferral to record.
**Post-design re-evaluation (post-Phase 1)**: PASS. Results below are the post-design pass;
where the design changed the answer, the note says so.
**Re-check after clarification reconciliation (2026-07-29)**: PASS, no gate outcome changed. The
five clarified constants tighten policy values inside gates that already passed; none introduces a
new entity, endpoint, outbound path, or model call. Argon2id remains the hash (constitution
Technology & Security Constraints), and the constitution mandates no password length or
composition rule, so the revised policy raises no conflict.

**Re-check after US1 implementation and verification (2026-07-30)**: **PASS on every gate, now
evidenced rather than asserted.** This is the first re-check where the answers were tested against
real PostgreSQL and Redis rather than reasoned about.

| Gate | Evidence |
|---|---|
| I | 8 of 24 operations implemented, all belonging to US1. `tests/security/test_cross_tenant.py` and the contract reconciliation both confirm no target, scan, finding, or model-client code exists anywhere in `backend/src` |
| II | Still N/A by exclusion, and now verified by test rather than by inspection |
| III | RLS enabled *and forced* on all six tables, asserted at startup; pool-isolation test confirms no residual `app.current_org_id`; pre-auth exception recorded above and bounded to two tables, one role, six columns |
| IV | Every US1, 2R, 3R, and 3V change was test-first. 280 backend tests pass, 2 skip (both Phase 4+ gates), 17 frontend tests pass |
| V | Mostly N/A; all external input is parsed into validated Pydantic models at the boundary |
| VI | All 16 CR-Audit actions emitted and asserted **against the enumerated list, not a count**; redaction test proves the processor cannot be bypassed; correlation propagates through every record |
| VII | Still N/A by exclusion — no prompt, model client, or AI-derived content |

**Re-check after auditing Phases 2–4 (2026-07-30)**: **FAIL on gate IV, since remediated.** The
audit ran the two CI gates that had never actually been executed, and both were red:

| Gate | Finding | Resolution |
|---|---|---|
| IV — ≥80% coverage on **`frontend/src`** | **58.22%.** `ResetPassword.tsx` was at **0%** — the account-takeover primitive, shipped in Phase 3 with no tests at all. `App.tsx` and `routes.tsx` were also 0%. | Four new test files; now **93.58%**, 91 tests |
| Workflow gate 4 — lint must pass | **49 eslint errors**, 30 of them in Phase 3/4 source. Never run: only `tsc` and `vitest` were. | 0 errors |

**The coverage gate was hiding a production bug, which is the point of it.** `App.tsx` never
rendered `AuthProvider`, while `SignIn.tsx` calls `useAuth()` — so **`/sign-in` threw in the real
application**. Every page test mocked `useAuth`, and nothing rendered the real router, so the two
files that would have failed were exactly the two at 0% coverage. Both files now track auth state
in one place instead of two, and a test renders the real shell.

Gates I, II, III, V, VI and VII were re-verified and unchanged. Nothing in the audit touched
tenant isolation, the audit trail, or the excluded-by-design gates.

**One gate answer materially improved during implementation.** Gate VI's original text accepted
that "a revoked session dies within one access-token lifetime" (research R1). FR-009 and quickstart
Scenario 6 both require *immediate*. `core/revocation.py` closes that gap with a bounded Redis
cache, and Phase 3V made it exact by revoking sessions by id rather than comparing a one-second
`iat` against a cutoff. The constitution asked for revocable sessions; they are now revocable
immediately, not eventually.

**Re-check before entering Phase 5 / US3 (2026-07-30)**: **PASS on every gate. No new research and
no new design artifacts were required** — Phases 0 and 1 already specify US3 completely, and were
verified rather than regenerated:

| Artifact | US3 coverage — confirmed present |
|---|---|
| `spec.md` | US3 with five acceptance scenarios; FR-022, FR-023, FR-024 |
| `contracts/openapi.yaml` | `GET /dashboard/summary`, plus the `DashboardSummary` and `UnavailablePanel` schemas |
| `quickstart.md` | Scenario 5 — dashboard and honest empty states |
| `data-model.md` | **No dashboard entity, correctly.** The `(organization_id, status, updated_at DESC)` index is already documented as serving the dashboard listing |
| `frontend/src/lib/schemas.ts` | `dashboardSummarySchema` and `unavailablePanelSchema` already written, and they match the contract field-for-field including the optional `available_in` |

Three things this check surfaced that the task list does not yet say:

1. **US3 introduces no table and no migration.** The dashboard is a read model over
   `projects` and `audit_entries`. `data-model.md` having no dashboard section is the correct
   state, not an omission — worth recording so nobody "adds the missing entity".
2. **`SecurityActivityEntry` is shared between US3 and US4.** The dashboard's `recent_activity`
   and US4's `GET /me/security-activity` return the same schema, and `AuditService.list_for_user`
   already exists from Phase 2. The dependency note in `tasks.md` — "US4 can run in parallel with
   US2/US3" — is therefore imprecise: whichever story lands first owns that schema, and the second
   must reuse rather than redefine it.
3. **Acceptance scenario 3 is already satisfied by US2.** "Paginated, stable ordering across
   pages" is `GET /projects` with its row-value cursor, shipped in Phase 4. The dashboard's
   `recent` array is capped at five and is not a paginated surface. T102 therefore verifies
   existing behaviour rather than driving new work — legitimate, but it is a regression test, not
   a feature test, and should not be mistaken for the latter when it passes on the first run.

Gate-by-gate for the US3 increment specifically: **III** — the aggregate must be tenant-scoped, and
because the cross-tenant matrix is generated from the FastAPI route table, `/dashboard/summary`
enters it automatically the moment the router is mounted; T101 additionally asserts the counts
themselves are scoped, which the matrix alone would not catch (a leaked *count* is not a leaked
row). **IV** — a contract test per endpoint (T099) and an integration test per isolation boundary
(T101) are both present; US3 touches no credential path, so test-first is required for T101 but not
for the panel rendering. **VI** — no new metric is needed: after T167 and T171 the new route
inherits the HTTP counters and `TENANT_REQUESTS` from middleware and `current_principal`.
**II, V, VII** — remain N/A by exclusion; a dashboard that reports `unavailable` for scans and
findings is the opposite of a scan-adjacent capability.

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** — five stories, each independently testable; US1 alone ships. Spec 003–012 scope is explicitly excluded in the spec's Out of Scope section and enforced in design: no target, scan, or AI entity appears in `data-model.md`. API is versioned at `/api/v1` from the first commit. |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces authorization attestation, ownership verification, the reserved-range denylist, and rate limits; every dispatch is attributable | **N/A — PASS by exclusion.** This increment dispatches no traffic to any third-party target. No scan-adjacent capability may ship here. See the note below the table — this N/A is load-bearing. |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **PASS** — all six tables carry non-nullable `organization_id` with `FORCE ROW LEVEL SECURITY`; a single `TenantSession` dependency issues `SET LOCAL app.current_org_id`; cross-tenant access returns `404`, never `403`. **Pre-authentication access is a recorded exception, not an absence of one** — see the note below. |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | **PASS** — `tasks.md` will order the auth, session, and tenant-scoping test tasks before their implementations. Contract tests are generated per endpoint from `openapi.yaml`; the cross-tenant matrix in `tests/security` is generated from the route table so a new endpoint cannot silently escape it (R12). Tests run on real PostgreSQL because RLS cannot be exercised on SQLite. |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **PASS (mostly N/A)** — no scan tooling and no jobs exist here. The applicable clause is that all external input is parsed into validated Pydantic models at the boundary, which the contract enforces. The absence of a worker is the deferral in Complexity Tracking. |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **PASS** — `structlog` JSON with `contextvars`-bound correlation, organization, and user; a redaction processor placed last in the pipeline, with a test asserting it cannot be bypassed; 16 audited actions on a table where `UPDATE`/`DELETE` are revoked from the app role. Successful actions are audited in their own transaction; **failure-path entries commit independently** (research R5) — otherwise the 401 that follows rolls back the record the failure exists to produce. |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | **N/A — PASS by exclusion.** No model call, prompt, or AI client exists in this increment. The dashboard's `unavailable` panels (FR-023) are the same anti-fabrication instinct applied five specs before AI arrives. |

**On the pre-authentication exception (gate III).** Sign-in has to resolve an address to a user
before any tenant context can exist, and redeeming a confirmation or reset token has the same
shape — the organization is a *result* of resolving the credential, not an input. The original plan
claimed this was handled "rather than by weakening a policy". That was wrong, and it did not work:
`recon_auth` is `NOBYPASSRLS` and every tenant table is `FORCE ROW LEVEL SECURITY`, so the narrow
column grant restricted columns while RLS independently restricted rows — to none. Sign-in could
never have succeeded.

What actually ships is migration `0004_preauth_policies`: **role-scoped permissive policies**,
`SELECT` on `users` and `SELECT`/`UPDATE` on `one_time_tokens`, for `recon_auth` alone. Principle
III's requirements are unaffected — RLS remains enabled *and forced* on all six tables, the startup
assertion still refuses to serve otherwise, application access still goes through the tenant-scoped
repository, and every endpoint still authorizes on `(actor, organization, resource)`.

The exception is bounded on four axes and each one was a choice: two tables of six, one role, read
plus a single-token consume, and six columns. `BYPASSRLS` would have been one line and is rejected
for the same reason 0001 rejected it for `recon_app` — a permanent, table-wide, all-operations
privilege bought for a narrow read-only need, which would also lift RLS on `projects`, `sessions`,
and `audit_entries` the moment this role were granted anything there. Policies are enumerable in
`pg_policies`; a role attribute is not reviewable in the same way and cannot be scoped.

**On the two N/A gates.** Gates II and VII are N/A only because this increment deliberately
contains nothing they govern, and the design keeps it that way — there is no target entity, no
outbound scan path, and no model client anywhere in `data-model.md` or `openapi.yaml`. If
implementation introduces any of those, this gate result is void and the plan must be
re-evaluated. That is the intended meaning of Principle I's "avoid implementing future features".

**Consequence worth stating plainly**: because signup is open self-serve (spec Assumptions), the
Principle II controls arriving in Specs 002 and 003 are the platform's *only* defense against
abusive use. They are load-bearing, not hardening, and must not be traded away for velocity when
those specs are planned.

## Project Structure

### Documentation (this feature)

```text
specs/001-project-foundation/
├── plan.md              # This file (/speckit-plan command output)
├── spec.md              # Feature specification
├── research.md          # Phase 0 output — 13 decisions
├── data-model.md        # Phase 1 output — 6 entities, RLS, state transitions
├── quickstart.md        # Phase 1 output — 9 validation scenarios
├── contracts/
│   └── openapi.yaml     # Phase 1 output — 24 operations across 20 paths
├── checklists/
│   └── requirements.md  # Spec quality checklist (all items pass)
└── tasks.md             # Phase 2 output (/speckit-tasks — NOT created by /speckit-plan)
```

### Source Code (repository root)

Reflects the tree as built through Phase 8. **The ⧗ markers are gone as of 2026-08-01** —
every entry that carried one (US3's dashboard, US4's account and settings surfaces) has
shipped. They were left stale through Phases 5–7 and `/speckit-analyze` flagged them.

```text
backend/
├── src/
│   ├── api/
│   │   ├── v1/
│   │   │   ├── auth.py           # 8 operations: register, confirm, resend, login,
│   │   │   │                     #   refresh, logout, reset request + confirm
│   │   │   ├── account.py        # US4 — profile, password, sessions, activity
│   │   │   ├── projects.py       # US2 — project lifecycle
│   │   │   └── dashboard.py      # US3 — workspace summary (read-only aggregate)
│   │   ├── health.py             # /health, /ready (unversioned)
│   │   ├── dependencies.py       # Principal, TenantSession, UnscopedSession, client IP
│   │   ├── pagination.py         # cursor helper, stable ordering (FR-024)
│   │   └── errors.py             # RFC 9457 problem responses
│   ├── core/
│   │   ├── config.py             # Pydantic settings — all policy values live here
│   │   ├── db.py                 # engines, SET LOCAL wiring, RLS + schema assertions,
│   │   │                         #   durable_tenant_transaction (failure-path audits)
│   │   ├── security.py           # Argon2id, token material, expiry with skew leeway
│   │   ├── session_policy.py     # idle window + absolute cap arithmetic (FR-008)
│   │   ├── revocation.py         # Redis cache making FR-009 immediate, not eventual
│   │   ├── rate_limit.py         # two-tier auth throttle + fixed-window limiter
│   │   ├── logging.py            # structlog config + redaction processor (pinned last)
│   │   ├── correlation.py        # contextvars-based request correlation
│   │   ├── metrics.py            # request, error, audit-write, email-send latency,
│   │   │                         #   login attempts, throttle trips, token reuse,
│   │   │                         #   per-tenant usage — all emitted, guarded by test
│   │   └── ids.py                # UUIDv7
│   ├── models/                   # organization, user, session, one_time_token,
│   │                             #   audit_entry, project
│   ├── schemas/                  # auth.py, project.py, account.py (US4),
│   │                             #   dashboard.py (US3, incl. UnavailablePanel)
│   ├── repositories/
│   │   └── base.py               # tenant-scoped base — no unscoped path exists
│   ├── services/
│   │   ├── preauth.py            # organization lookup on the recon_auth role, so a
│   │   │                         #   context can be bound before RLS-guarded reads
│   │   ├── registration.py       # org + owner in one transaction (deferred FK)
│   │   ├── authentication.py     # credential verification, throttling, timing parity
│   │   ├── sessions.py           # issue, rotate, reuse detection, revocation
│   │   ├── tokens.py             # one-time token issue + atomic single-use redeem
│   │   ├── password_reset.py     # reset request and completion
│   │   ├── password_policy.py    # composition rules + HIBP breach screen
│   │   ├── audit.py              # audit writes, per-action metadata allowlist
│   │   ├── readiness.py          # dependency-class checks for /ready
│   │   ├── email/                # EmailSender port, adapters, templates
│   │   ├── projects.py           # US2
│   │   ├── dashboard.py          # US3 — aggregates only; owns no table
│   │   ├── profile.py            # US4 — display name, time zone, password change
│   │   └── maintenance.py        # T134 — retention purge; runs as recon_maint,
│   │                             #   as its own process, never in the API
│   └── main.py                   # app factory, middleware order, startup assertions
├── Dockerfile                    # T137 — non-root, read-only-rootfs compatible;
│                                 #   does not migrate on start (FR-033)
├── migrations/                   # 0001 roles · 0002 audit · 0003 identity ·
│                                 #   0004 pre-auth policies · 0005 projects ·
│                                 #   0006 alembic_version grant · 0007 maintenance role
│                                 #   (US3 added none — the dashboard is a read model)
└── tests/                        # 63 files
    ├── contract/                 # one per operation in openapi.yaml
    ├── integration/              # real PostgreSQL + Redis via testcontainers
    ├── security/                 # generated cross-tenant matrix (SC-005)
    └── unit/                     # policy arithmetic, redaction, throttle windows

frontend/
├── src/
│   ├── pages/
│   │   ├── auth/                 # Register, SignIn, ConfirmEmail, ResetPassword
│   │   ├── projects/             # Projects (US2)
│   │   ├── settings/             # US4 — Settings.tsx, Sessions.tsx
│   │   └── Dashboard.tsx         # US3 (T106 places it directly under pages/)
│   ├── components/               # ConfirmDelete · EmptyState (US3)
│   ├── services/                 # api.ts (in-memory token store, refresh interceptor),
│   │                             #   auth.tsx (context + problem-detail helpers),
│   │                             #   projects.ts, dashboard.ts, account.ts, drafts.ts
│   └── lib/schemas.ts            # Zod schemas mirroring openapi.yaml
└── tests/                        # 16 files, incl. a11y.test.tsx (T135)

docker-compose.yml                # postgres, redis, mailpit
```

**Structure Decision**: Web application layout (`backend/` + `frontend/`), per the constitution's
mandated stack. The `services/` and `repositories/` split is what makes Principle III mechanically
enforceable: `repositories/base.py` requires an `OrganizationContext`, so there is no code path
from a service to a tenant table that skips tenant scoping. `backend/src/workers/` is
intentionally absent — it is created in Spec 004, when there is work to run.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Celery and the worker fleet, mandated by the constitution's technology table, are not introduced in this specification. Email is sent synchronously on the request path (R7). | Spec 001 has no background work. The only asynchronous candidate is transactional email, and there is no queue infrastructure yet — Spec 004 builds it. Standing up a broker, worker process, task registry, and result backend to send three kinds of email is infrastructure that would be rewritten the moment Spec 004 lands. | *Introducing Celery now* was rejected: it pulls Spec 004's scope into Spec 001, violating Principle I's "avoid implementing future features", and doubles the deployment surface for one use case. *Writing a bespoke retry queue* was rejected as throwaway work. The `EmailSender` port keeps the swap to a queued adapter a one-file change. **Trigger to revisit**: Spec 004, or earlier if email latency measurably breaches SC-001. **Accepted cost until then**: a transient provider failure surfaces to the user as a retry prompt rather than being retried in the background. |
| **T170** — Principle III requires cache keys to be tenant-namespaced without exception. Five keys are not: `throttle:account:{email}`, `throttle:source:{ip}`, `throttle:fixed:{key}` (`core/rate_limit.py`), and `email-dispatch:{email}` / `email-source:{ip}` (`api/v1/auth.py`). | Every one of them is written **before authentication resolves a tenant**, and three of them exist precisely to bound what an unauthenticated caller can do. There is no organization to namespace by: the sign-in throttle must count failures against an address that may not correspond to any user, and the per-address mail cap must work for an address that has never registered. Namespacing by a tenant discovered *after* the check would defeat the check. | *Keying on the organization resolved from the email* was rejected twice over: it leaks account existence through cache behaviour, which FR-006 and R4 exist to prevent, and it fails outright for addresses with no organization. *Deferring the throttle until after authentication* was rejected — the throttle's entire purpose is to bound pre-authentication work. **Four bounds keep this safe**: (1) the keys hold counters and timestamps only, never tenant data; (2) all five expire within one throttle window, so nothing accumulates; (3) each is derived from a value the caller supplied about themselves, not from stored records; (4) the two post-authentication caches — the revocation keys in `core/revocation.py` — **are** namespaced (T168), so the exception stops at the authentication boundary rather than becoming the house style. **Trigger to revisit**: the first cache added that is written after `current_principal` has run. |

## Phase Status

| Phase | Output | Status |
|---|---|---|
| 0 — Outline & Research | `research.md` | ✅ Complete — 13 decisions, all Technical Context unknowns resolved, 7 cross-cutting risks with mitigations |
| 1 — Design & Contracts | `data-model.md`, `contracts/openapi.yaml`, `quickstart.md` | ✅ Complete — 6 entities, 24 operations, 9 validation scenarios |
| 2 — Task generation | `tasks.md` | ✅ Complete — 177 tasks across 12 phases (Phase 9 appended by `/speckit-converge`; T173–T175 by the Phase 5 plan gate) |

**Implementation progress is not tracked here.** `tasks.md` is the per-task record and
`PROJECT-LOG.md` at the repository root carries the narrative — what was decided, what was
reversed, and what the first real test run found. This file stays a *plan*; duplicating status into
it produces two sources of truth that disagree within a week.

As of 2026-08-01: **all five user stories are complete** — Phases 1, 2, 2R, 3, 3R, 3V, 4, 5, 6, 7
and 9 (**166/177**). US1 and US2 are verified end to end against real PostgreSQL and Redis. The
only phase still open is **Phase 8 (Polish)**, T130–T140.

*(Superseded: this section previously read "132/174 … US3 is next", which was already stale when
`/speckit-analyze` caught it on 2026-07-31. US3, US4 and US5 had all landed. `tasks.md` is the
per-task record and was correct throughout; this file's summary of it was not.)*

**No unresolved NEEDS CLARIFICATION markers remain.** The two scope decisions that carried real
risk (registration model, MFA scope) were resolved during `/speckit-specify` and are recorded in
the spec's Assumptions with their date.

### Clarification reconciliation — 2026-07-29

Phases 0 and 1 were generated *before* the `/speckit-clarify` session, so three of the five
clarified values contradicted artifacts that already existed. This plan run reconciled them rather
than regenerating:

| Clarification | Prior artifact state | Action |
|---|---|---|
| Password ≥ 8 with composition rules | research R3, `data-model.md`, and `openapi.yaml` all specified **≥ 12, no composition rules** (NIST) | **Reversed** in all three; the superseded NIST option is retained in R3's alternatives with a revisit trigger |
| Session idle 30 min | R1 specified access 15 min / refresh 14 days, with **no idle rule**; the `sessions` table already had `expires_at` "idle expiry" but no value | Value supplied; the 14-day refresh figure was removed as contradictory, 30-day absolute cap kept |
| Throttle 5 / 15 min | R6 specified exponential backoff after 5 per account and **20 failures / 15 min per source** | Flattened to the clarified 5/15 on both tiers; ⚠️ the NAT lockout consequence is recorded in R6 and in Cross-cutting risks |
| Project name ≤ 64 | `data-model.md` and `openapi.yaml` specified **1–120** (4 sites) | Narrowed to 1–64; boundary tests added to `quickstart.md` |
| Link expiry 24 h / 1 h | R8 already specified exactly this | No change needed |

**Resolved.** `tasks.md` was stale against all three of these when this note was first written. It
was extended rather than regenerated — 53 tasks were already complete and the implementation cites
task IDs in docstrings, so renumbering would have broken live references. The corrections landed as
**Phase 2R (T141–T152)**, which is ordered before US1 precisely because US1's auth tests assert
against the values it fixes.

### Later reconciliations

The design artifacts have been corrected twice more since. Both are recorded here because in each
case the *documents* were wrong, not the code, and one of them had already caused a bug.

| When | What drifted | Resolution |
|---|---|---|
| Phase 3R (2026-07-30) | The contract documented `429` on six endpoints; only sign-in throttled. `check_fixed_window` had zero callers and two rate-limit settings were dead, leaving every mail-sending endpoint an unbounded way to email a stranger. | Wired per-address and per-source limits; **T153–T158** |
| Phase 3V (2026-07-30) | First run against a real database. `research.md` R2 asserted RLS did not apply to the pre-authentication role; it is `NOBYPASSRLS`, so sign-in could never have worked. `WITH CHECK` on a FORCE-RLS table also blocks `INSERT`, so registration could not write its first row. | Migration `0004`, `services/preauth.py`, context binding on every write path; **T159–T166** |
| Post-3V (2026-07-30) | `data-model.md` still asserted the false pre-auth mechanism, gate III claimed no policy was added, R1 described bare random refresh tokens, and R5 stated audits are always same-transaction. | All four corrected; gate III and gate VI above now record what shipped |
