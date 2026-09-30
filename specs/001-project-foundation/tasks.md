---

description: "Task list for Spec 001 — Project Foundation"
---

# Tasks: Project Foundation

**Input**: Design documents from `/specs/001-project-foundation/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md),
[data-model.md](./data-model.md), [contracts/openapi.yaml](./contracts/openapi.yaml),
[quickstart.md](./quickstart.md)

**Revision**: 2026-07-29 — regenerated after `/speckit-analyze`. Health, readiness, and metrics
moved from Phase 7 into Phase 2 so the MVP is deployable under Constitution Principle VI; eight
coverage gaps closed. Task IDs renumbered to stay sequential in execution order.

**Revision 2**: 2026-07-29 — updated after the `/speckit-clarify` session. Phases 1 and 2 were
**already implemented** when the clarifications landed, and three of the five clarified values
contradict code that is already written and marked done. This revision:

- **Preserves every existing task ID.** Implementation code cites them in docstrings
  (`backend/src/services/password_policy.py` opens with "T024"), so renumbering would break
  live references. New tasks are appended as **T141–T152** and grouped in **Phase 2R**, which
  executes after Phase 2 and **before Phase 3** despite its numbering. This is a deliberate
  trade: non-sequential IDs cost a moment's confusion, renumbering costs correctness.
- Adds Phase 2R to remediate the drift in already-completed code.
- Makes the clarified constants explicit in the pending task descriptions that assumed them.

⚠️ **Phase 2R is not optional and is not polish.** Until it lands, the running code enforces a
12-character password with no composition rules, a 20-failure source throttle, exponential
backoff, and a 14-day idle window — none of which match the specification any more.

**Revision 3**: 2026-07-30 — `/speckit-tasks` run before entering Phase 5. **Not regenerated**,
for the reason Revision 2 gives and which has only got stronger: 132 of these tasks are marked
complete and implementation docstrings now cite IDs across Phases 2, 2R, 3, 3R, 3V, 4 and 9
(`rate_limit.py` cites T037/T149, `revocation.py` cites T168, `test_metrics_emission.py` cites
T167). Regenerating would discard the completion record and break every one of those references.

Instead Phase 5 was refined against the freshly-validated plan and contract: three missing tasks
appended (**T173–T175** — the dashboard had no API client, no route, and no check that US3
scenario 5 round-trips), four descriptions sharpened, and the US4 dependency note corrected to
name the `SecurityActivityEntry` schema the two stories share. Phases 1–4 and 9 were not touched.

**Tests**: REQUIRED and risk-tiered per Constitution Principle IV — not optional for this project.

- **Test-first (NON-NEGOTIABLE)**: authentication, authorization, tenant scoping, and the
  one-time-token paths. The failing test task comes before its implementation task and must be
  observed failing.
- **Required before merge**: a contract test per operation in `openapi.yaml`; an integration test
  per tenant-isolation boundary; a state test per session and project transition.
- CI enforces ≥80% line coverage on **both** `backend/src` and `frontend/src`. No test touches a
  real third-party host.

**Organization**: Tasks are grouped by user story so each can be implemented and tested
independently.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1–US5)
- File paths are exact and relative to the repository root

## Path Conventions

Web application layout per `plan.md`: `backend/src/`, `backend/tests/`, `frontend/src/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Repository skeleton, toolchain, and local infrastructure.

- [X] T001 Create the directory structure from plan.md (`backend/src/{api,core,models,schemas,repositories,services}`, `backend/tests/{contract,integration,security,unit}`, `frontend/src/{pages,components,services,lib}`, `docs/`)
- [X] T002 [P] Initialize the backend project in `backend/pyproject.toml` with FastAPI, Pydantic v2, SQLAlchemy 2.x async, Alembic, argon2-cffi, structlog, redis, httpx; pin via `backend/uv.lock`
- [X] T003 [P] Initialize the frontend project in `frontend/package.json` with Vite, React 18, TypeScript strict, TanStack Query, React Router, React Hook Form, Zod
- [X] T004 [P] Define local infrastructure in `docker-compose.yml`: PostgreSQL 16, Redis 7, Mailpit (dev mail sink per research.md R7)
- [X] T005 [P] Create `.env.example` covering database URLs for both roles, Redis URL, secret key, token lifetimes, Argon2id parameters, and SMTP settings
- [X] T006 [P] Configure Ruff and mypy (strict) in `backend/pyproject.toml`
- [X] T007 [P] Configure ESLint, Prettier, and `tsconfig.json` with `strict: true` in `frontend/`
- [X] T008 [P] Configure pytest, pytest-asyncio, and the 80% coverage gate for `backend/src` in `backend/pyproject.toml`
- [X] T009 [P] Configure Vitest and Testing Library in `frontend/vitest.config.ts`
- [X] T010 Create the CI workflow in `.github/workflows/ci.yml` running lint, typecheck, all four test suites, both coverage gates, dependency vulnerability scan, and secret scanning (Constitution: Development Workflow gate 4)
- [X] T011 [P] Add developer entry points in `./Makefile` at the repository root (`up`, `migrate`, `dev`, `test`, `lint`)
- [X] T012 [P] Write `README.md` pointing at `specs/001-project-foundation/quickstart.md` as the authoritative setup path

**Checkpoint**: `docker compose up -d` succeeds and both toolchains run clean.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tenant isolation, audit, observability, **and the operational surface** that every
user story depends on.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

**Why health and metrics live here, not in US5**: Constitution Principle VI requires `/health`
and `/ready` to exist from Spec 001 and states that every phase must ship with the metrics needed
to operate it. Since the MVP (through Phase 3) is intended to be deployable, the operational
surface must precede it. Phase 7 retains US5's *verification* — proving the surface behaves
correctly is the user-facing story; having it at all is a foundation.

### Configuration and database

- [X] T013 Implement typed settings in `backend/src/core/config.py` (Pydantic settings; fail fast on missing required values)
- [X] T014 Create the async engine and session factory in `backend/src/core/db.py`
- [X] T015 Initialize Alembic with an async `env.py` in `backend/migrations/`
- [X] T016 Write migration `backend/migrations/versions/0001_roles.py` creating the `recon_app` and `recon_auth` roles per research.md R2. *Corrected 2026-09-29:* `0001` creates the roles, their schema usage and `recon_app`'s default privileges only; `recon_auth`'s SELECT on six `users` columns and SELECT, UPDATE on `one_time_tokens` are granted in `0003_identity`, and the row visibility that makes those grants usable arrives in `0004_preauth_policies`
- [X] T017 Write a reusable RLS helper in `backend/migrations/helpers/rls.py` that enables **and forces** row-level security and installs the `organization_id` policy for a given table
- [X] T018 Implement the `TenantSession` dependency in `backend/src/api/dependencies.py` issuing `SET LOCAL app.current_org_id` — `SET LOCAL`, never `SET` (research.md R2; a plain `SET` leaks across pooled connections)
- [X] T019 Implement the startup assertion in `backend/src/core/db.py` that every tenant table reports `relrowsecurity` **and** `relforcerowsecurity`, refusing to start otherwise
- [X] T020 Implement the schema-revision guard in `backend/src/main.py` that compares the database Alembic revision to the expected revision and reports not-ready on mismatch (FR-033, research.md R9)

### Security primitives

- [X] T021 [P] Implement the Argon2id hasher with transparent rehash-on-login in `backend/src/core/security.py` (64 MiB, t=3, p=4 per research.md R3)
- [X] T022 [P] Implement secure token generation, SHA-256 digesting, constant-time comparison, and a bounded clock-skew leeway for expiry checks in `backend/src/core/security.py` (spec Edge Cases — clock skew must not make a valid token appear expired or not-yet-valid)
- [X] T023 [P] Implement dummy-hash timing equalization for unknown-user sign-in in `backend/src/core/security.py` (research.md R4)
- [X] T024 [P] Implement the compromised-password check (HIBP k-anonymity, fail-open with a logged event) in `backend/src/services/password_policy.py`

### Observability and audit

- [X] T025 [P] Configure structlog JSON output in `backend/src/core/logging.py`
- [X] T026 [P] Implement contextvars-based correlation and the request middleware in `backend/src/core/correlation.py`, accepting a well-formed inbound `X-Request-ID` and echoing it on the response
- [X] T027 [P] Implement the redaction processor in `backend/src/core/logging.py`, positioned **last** in the processor chain
- [X] T028 Write a failing test in `backend/tests/unit/test_log_redaction.py` asserting the redaction processor cannot be bypassed by an earlier processor and drops every known credential key (FR-032)
- [X] T029 Create the `AuditEntry` model in `backend/src/models/audit_entry.py` per data-model.md
- [X] T030 Write migration `backend/migrations/versions/0002_audit.py` creating `audit_entries` with RLS forced, `UPDATE`/`DELETE` revoked from `recon_app`, and a `BEFORE UPDATE OR DELETE` trigger that raises
- [X] T031 Write a failing test in `backend/tests/security/test_audit_immutable.py` asserting `recon_app` cannot `UPDATE` or `DELETE` `audit_entries` (research.md R5)
- [X] T032 Implement the audit service in `backend/src/services/audit.py` writing in the same transaction as the audited action, with a per-action metadata allowlist
- [X] T033 [P] Write a test in `backend/tests/unit/test_audit_metadata.py` asserting no credential-shaped key can reach `audit_entries.metadata` (SC-008)
- [X] T034 Write a negative privilege test in `backend/tests/security/test_auth_role_scope.py` asserting `recon_auth` receives permission-denied on `projects`, `audit_entries`, `sessions`, and `organizations`, and can read only its six permitted `users` columns (research.md R2 — this narrow grant is the entire reason the role exists, and nothing else verifies it)

### API scaffolding

- [X] T035 [P] Implement RFC 9457 problem responses and exception handlers in `backend/src/api/errors.py`, guaranteeing no stack trace, SQL, or dependency identity reaches a response body (FR-034)
- [X] T036 [P] Implement the cursor pagination helper in `backend/src/api/pagination.py` with stable ordering (FR-024)
- [X] T037 [P] Implement the Redis client and the two-tier rate limiter in `backend/src/core/rate_limit.py` (per-account exponential backoff, per-source sliding window; research.md R6). ⚠️ **Superseded by T149**: the clarification session flattened both tiers to 5 failures / 15 min → a fixed 15-minute lockout. The exponential backoff described here is no longer what the code does
- [X] T038 Create the FastAPI application factory in `backend/src/main.py` wiring middleware, exception handlers, routers, and startup assertions

### Operational surface (Principle VI — must precede any deployable increment)

- [X] T039 Implement the health router in `backend/src/api/health.py` with liveness independent of dependency state (FR-029; a liveness probe that fails on a dependency outage causes restarts that turn degradation into outage)
- [X] T040 Implement dependency-class readiness checks (database, cache, schema version) in `backend/src/services/readiness.py`, exposing no hostname, port, credential, or driver error (FR-030)
- [X] T041 [P] Emit operating metrics in `backend/src/core/metrics.py`: request latency, error rate, audit-write latency, throttle trips, and **email delivery latency** (the last instruments the SC-003/SC-004 trade recorded in plan.md)

### Email

- [X] T042 [P] Define the `EmailSender` port in `backend/src/services/email/base.py`
- [X] T043 [P] Implement the SMTP adapter and the dev filesystem/console sink in `backend/src/services/email/adapters.py` (research.md R7)

### Data access

- [X] T044 Implement the tenant-scoped repository base in `backend/src/repositories/base.py` requiring an `OrganizationContext` — there must be no code path to a tenant table without one (Principle III)

### Test infrastructure

- [X] T045 [P] Implement testcontainers fixtures for real PostgreSQL and Redis in `backend/tests/conftest.py` (never SQLite — RLS cannot be exercised on it; research.md R12)
- [X] T046 [P] Implement the contract-test harness in `backend/tests/contract/conftest.py` that reads `contracts/openapi.yaml` and asserts every documented operation has a test
- [X] T047 Implement the cross-tenant matrix generator in `backend/tests/security/test_cross_tenant.py` that enumerates the FastAPI route table and, for every tenant-scoped route, asserts an actor from organization A receives `404` for a resource in organization B (SC-005)
- [X] T048 Write a test in `backend/tests/integration/test_connection_isolation.py` asserting a connection returned to the pool carries no residual `app.current_org_id` (research.md R2 risk register)
- [X] T049 [P] Add the 80% coverage threshold for `frontend/src` to `frontend/vitest.config.ts` and wire it into `.github/workflows/ci.yml` (the frontend holds the in-memory token store and refresh interceptor — security-relevant code that must not be ungated)

### Frontend foundation

- [X] T050 [P] Create the app shell and router in `frontend/src/App.tsx` and `frontend/src/routes.tsx`
- [X] T051 [P] Implement the API client in `frontend/src/services/api.ts` with an in-memory access-token store and a refresh interceptor (research.md R11 — never `localStorage`)
- [X] T052 [P] Generate Zod schemas mirroring `contracts/openapi.yaml` in `frontend/src/lib/schemas.ts`

### Phase gate

- [X] T053 Record the Phase 2 exit state in `docs/phase2-gate.md`: T028, T031, T033, T034, and T048 must be **green**; T047 is expected to report zero routes until Phase 3 adds them. Any other red test blocks the phase — this gate exists so "correctly pending" is never confused with "broken"

**Checkpoint**: Foundation ready, and the service is operable — it can be deployed, probed, and
observed even before the first user story lands.

---

## Phase 2R: Clarification Remediation (Blocking — run before Phase 3)

**Purpose**: Bring already-implemented Phase 2 code into line with the five values clarified on
2026-07-29. Task IDs are T141+ because renumbering would break the task references already written
into implementation docstrings — see Revision 2 at the top of this file.

**⚠️ BLOCKING**: Phase 3 builds directly on the password policy and throttle these tasks correct.
Doing US1 first means writing auth tests against superseded thresholds and reworking them.

**What drifted** (verified against the working tree, not assumed):

| Clarified value | Current code | Site |
|---|---|---|
| Password ≥ 8 with upper + lower + digit + symbol | `password_min_length = 12`, **no composition check at all** | `backend/src/core/config.py:68`, `backend/src/services/password_policy.py` |
| Throttle 5 failures / 15 min, flat | `login_max_failures_per_source = 20`; exponential backoff `30 * (2**over)` | `backend/src/core/config.py:76`, `backend/src/core/rate_limit.py:85-87` |
| Session idle 30 min | `refresh_token_ttl_seconds = 1_209_600` (14 days), commented "14 days idle" | `backend/src/core/config.py:55`, `.env.example:30` |
| Confirmation 24 h / reset 1 h | Already correct — 86 400 / 3 600 | `backend/src/core/config.py:57-58` |
| Project name ≤ 64 | Not yet implemented (Phase 4) — no drift, just build it right | — |

### Tests first — ⚠️ TEST-FIRST (this is authentication policy; Principle IV applies)

- [X] T141 [P] **⚠️ TEST-FIRST** Write failing unit tests in `backend/tests/unit/test_password_policy.py` for the clarified composition rule: accept `Recon!Engine7`; reject `Ab1!efg` (7 characters), `Abcdefg1` (no symbol), `Abcdef!x` (no digit), `abcdef1!` (no uppercase), `ABCDEF1!` (no lowercase). Assert each rejection carries a code naming the **specific** unmet requirement, not a generic failure
- [X] T142 [P] **⚠️ TEST-FIRST** Write a failing unit test in `backend/tests/unit/test_password_breach_check.py` asserting `Password123!` — which satisfies every composition rule — is still rejected, with `code == "password_compromised"` distinct from any format code. This is the case composition rules let through and is why the HIBP check is load-bearing rather than optional (research R3)
- [X] T143 [P] **⚠️ TEST-FIRST** Write failing unit tests in `backend/tests/unit/test_login_throttle.py` asserting the flat policy: the 5th failure inside 15 minutes trips a throttle of exactly 15 minutes on **both** the account and source tiers, `Retry-After` of at most 900 seconds (the implementation asserts 880–900 on the wire and does not grow between failures) rather than a doubling value, a successful sign-in clears the account counter, and the throttle lapses without intervention
- [X] T144 [P] **⚠️ TEST-FIRST** Write a failing unit test in `backend/tests/unit/test_session_idle_window.py` asserting a session last active 31 minutes ago is expired while one at 29 minutes is live — assert **both** directions, since a one-sided test passes against a timeout that never fires

### Configuration

- [X] T145 Update `backend/src/core/config.py`: set `password_min_length = 8`; add `password_require_uppercase`, `password_require_lowercase`, `password_require_digit`, and `password_require_symbol` (all defaulting `True`); set `login_max_failures_per_source = 5`; add `login_throttle_duration_seconds = 900`; add `session_idle_timeout_seconds = 1800`; add `project_name_max_length = 64`
- [X] T146 Replace `refresh_token_ttl_seconds` in `backend/src/core/config.py` with the idle model from research R1 — `session_idle_timeout_seconds = 1800` drives expiry and `refresh_token_absolute_ttl_seconds = 2_592_000` stays as the 30-day hard cap. The 14-day value is not a tightening of the same rule, it is a different rule, and leaving it alongside the idle window would leave two expiry semantics in one codebase
- [X] T147 Update `.env.example` lines 30, 43, and 51 to match, and correct the misleading `# 14 days idle` comment — nothing in the current implementation makes that value an *idle* window

### Implementation

- [X] T148 Add composition enforcement to `PasswordPolicy.validate` in `backend/src/services/password_policy.py`, returning a distinct code per unmet class so T141 passes. **Rewrite the module docstring** — it currently argues for length-over-composition and cites `Password1!` as the failure mode of the very policy the project has now adopted; leaving it would tell the next reader the code is wrong
- [X] T149 Replace the exponential backoff in `backend/src/core/rate_limit.py:85-87` with the flat clarified throttle so T143 passes: 5 failures in the 15-minute window → a fixed 15-minute lockout on both tiers. Keep the lockout temporal — a permanent lock is a denial-of-service primitive against a known address (research R6)
- [X] T150 Add a short comment at the source-tier threshold in `backend/src/core/rate_limit.py` recording that 5 is aggressive for shared egress addresses and that 20 is the NAT-safe value to raise to, pointing at research R6. The threshold must read from configuration so this is a settings change, not a code change
- [X] T151 Update `frontend/src/lib/schemas.ts` so the client-side Zod password schema mirrors the clarified rule and surfaces the specific unmet requirement before a round trip
- [X] T152 Regenerate any fixture or seed password used in `backend/tests/` and `frontend/tests/` that no longer satisfies the policy — `correct-horse-battery-staple` and similar passphrases now **fail** composition, so tests carrying them will fail for the wrong reason and read as a policy bug

**Checkpoint**: The running code matches the specification again. `grep -rn "password_min_length\|per_source\|refresh_token_ttl" backend/src` shows no superseded value, and the six clarified constants are all configuration rather than literals.

---

## Phase 3: User Story 1 - Get an account and sign in (Priority: P1) 🎯 MVP

**Goal**: A visitor can register, confirm their email address, sign in, sign out, and reset a
forgotten password. Registration creates the organization that establishes the tenant boundary.

**Independent Test**: Register, confirm, sign out, sign back in, reset the password, and sign in
with the new password — with no other feature present.

### Tests for User Story 1 (REQUIRED — test-first, NON-NEGOTIABLE) ⚠️

> **Write these FIRST and observe them FAIL before implementing.** Principle IV admits no
> exception for authentication and session code.

- [X] T054 [P] [US1] Contract tests for `POST /auth/register`, `/auth/confirm-email`, `/auth/resend-confirmation` in `backend/tests/contract/test_auth_registration.py`
- [X] T055 [P] [US1] Contract tests for `POST /auth/login`, `/auth/refresh`, `/auth/logout` in `backend/tests/contract/test_auth_session.py`
- [X] T056 [P] [US1] Contract tests for `POST /auth/password-reset/request` and `/auth/password-reset/confirm` in `backend/tests/contract/test_auth_reset.py`
- [X] T057 [P] [US1] Integration test in `backend/tests/integration/test_registration.py`: registration creates exactly one organization and one owner user in a single transaction, with the deferred FK resolving (data-model.md)
- [X] T058 [P] [US1] Integration test in `backend/tests/security/test_user_enumeration.py`: registering an existing address returns an identical `202`, and login timing does not distinguish unknown user from wrong password (FR-006, research.md R4)
- [X] T059 [P] [US1] Integration test in `backend/tests/integration/test_email_normalization.py`: addresses colliding only by letter case are rejected as duplicates, while plus-suffixed and dotted variants are treated as **distinct** accounts (FR-003, spec Edge Cases, data-model.md — provider alias-collapsing is a deliberate non-goal and must be pinned by a test)
- [X] T060 [P] [US1] Integration test in `backend/tests/integration/test_one_time_tokens.py`: confirmation tokens expire at **24 hours** and reset tokens at **1 hour**, both are single-use, are superseded on reissue, and cannot both succeed under concurrent redemption; expired, consumed, and nonexistent tokens are indistinguishable in the response (research.md R8, FR-005, FR-011)
- [X] T061 [P] [US1] Integration test in `backend/tests/integration/test_token_clock_skew.py`: a token remains valid within the configured leeway when the client and server clocks disagree, and is rejected beyond it (spec Edge Cases)
- [X] T062 [P] [US1] Integration test in `backend/tests/integration/test_session_rotation.py`: refresh rotates the token, and replaying a rotated token revokes the whole family and writes a reuse-detected audit entry (research.md R1)
- [X] T062a [P] [US1] Integration test in `backend/tests/integration/test_session_idle_expiry.py`: a session idle for 31 minutes cannot refresh, one idle for 29 minutes still can, `last_active_at` advances on refresh rather than on every request, and the 30-day absolute cap holds even for a continuously active session (FR-008, clarified 2026-07-29 — depends on T146)
- [X] T063 [P] [US1] Integration test in `backend/tests/integration/test_password_reset_revokes.py`: completing a reset invalidates every existing session (FR-009). ⚠️ **Superseded by T165**: this originally said "by `issued_at` comparison", which is what shipped and what turned out to be wrong — the comparison resolves to one second, so a token issued in the same second as the password change survived it. Revocation is now by session id
- [X] T064 [P] [US1] Integration test in `backend/tests/integration/test_login_throttling.py`: the 5th failure within 15 minutes trips a 15-minute throttle on both the account and source tiers, returning `429` with `Retry-After` between 880 and 900 seconds and writing an `auth.throttled` audit entry (FR-010, clarified 2026-07-29 — depends on T149)
- [X] T065 [P] [US1] Integration test in `backend/tests/integration/test_unconfirmed_login.py`: an unconfirmed account cannot sign in and receives `email_not_confirmed`
- [X] T066 [P] [US1] Audit-coverage test in `backend/tests/integration/test_audit_auth.py` asserting entries for **each of the eleven** identity actions in the spec's CR-Audit table — items 1–11: registration, email confirmed, sign-in succeeded, sign-in failed, sign-out, authentication throttled, password changed, password reset requested, password reset completed, session revoked, refresh-token reuse detected. Assert against the enumerated list, not a count

### Implementation for User Story 1

- [X] T067 [P] [US1] Create the `Organization` model in `backend/src/models/organization.py`
- [X] T068 [P] [US1] Create the `User` model in `backend/src/models/user.py` (citext email, `email_normalized`, `password_changed_at`)
- [X] T069 [P] [US1] Create the `Session` model in `backend/src/models/session.py` including `auth_factors` and `family_id` (FR-035)
- [X] T070 [P] [US1] Create the `OneTimeToken` model in `backend/src/models/one_time_token.py`
- [X] T071 [US1] Write migration `backend/migrations/versions/0003_identity.py` creating `organizations`, `users`, `sessions`, and `one_time_tokens` with forced RLS, the deferred owner FK, and all indexes from data-model.md (depends on T067–T070)
- [X] T072 [P] [US1] Implement Pydantic request/response schemas in `backend/src/schemas/auth.py` matching `openapi.yaml`
- [X] T073 [US1] Implement the registration service in `backend/src/services/registration.py` creating organization and user atomically and issuing a confirmation token
- [X] T074 [US1] Implement the authentication service in `backend/src/services/authentication.py` (credential verification, timing equalization, throttling, rehash-on-login)
- [X] T075 [US1] Implement the session service in `backend/src/services/sessions.py` (issue, rotate, reuse detection, revoke, `issued_at` invalidation)
- [X] T076 [US1] Implement the one-time-token service in `backend/src/services/tokens.py` using the conditional-update redemption from data-model.md
- [X] T077 [US1] Implement the auth router in `backend/src/api/v1/auth.py` for all eight operations, with the refresh token set as an `HttpOnly` `Secure` `SameSite=Strict` cookie
- [X] T078 [P] [US1] Implement the confirmation, reset, and "someone tried to register your address" email templates in `backend/src/services/email/templates/`
- [X] T079 [P] [US1] Build the registration, confirmation, login, and password-reset pages in `frontend/src/pages/auth/`
- [X] T080 [P] [US1] Implement the auth state hook and protected-route wrapper in `frontend/src/services/auth.tsx`
- [X] T081 [P] [US1] Frontend tests for the auth flows in `frontend/tests/auth.test.tsx`

**Checkpoint**: US1 is independently functional **and operable** — health, readiness, and metrics
came with Phase 2. Quickstart Scenarios 1, 2, and 7 pass. This is the shippable MVP.

---

## Phase 3R: Post-Analysis Remediation (US1)

**Purpose**: Close the findings `/speckit-analyze` raised against the Phase 3 implementation.
IDs continue from T152 for the same reason Phase 2R did — renumbering would break the task
references written into implementation docstrings.

- [X] T153 **⚠️ TEST-FIRST** Add `backend/tests/integration/test_email_dispatch_limits.py` and `backend/tests/unit/test_email_dispatch_guard.py` covering the per-address and per-source caps on the three mail-sending endpoints, including that the cap is shared across them, keyed on the *normalized* address, and throttles registered and unregistered addresses identically (finding N2; spec Edge Cases)
- [X] T154 Add `email_dispatch_max_per_address_per_hour` to `backend/src/core/config.py` and implement `_guard_email_dispatch` in `backend/src/api/v1/auth.py`, applied to `/auth/register`, `/auth/resend-confirmation`, and `/auth/password-reset/request` — wiring the `check_fixed_window` limiter built in T037, which had zero callers (finding N1)
- [X] T155 Add `rotated` to `RevokedReason` in `backend/src/models/session.py`, to `REVOKED_REASON` in `backend/migrations/versions/0003_identity.py`, and to the `revoked_reason` row in `data-model.md`; use it in `SessionService.rotate` so a refresh no longer records a sign-out the user never performed (finding N4)
- [X] T156 Remove dead code: the `find_user_id` stub in `backend/src/services/registration.py`, the `Annotated_` re-export in `backend/src/api/v1/auth.py`, and the unread `audit` parameter on `SessionService.revoke` (finding N5)
- [X] T157 Flush throttle state per test in the `api_client` fixture in `backend/tests/conftest.py` — every in-process request resolves to one client address, so the new per-source limit would otherwise accumulate across the session and fail unrelated tests
- [X] T158 Add a model-versus-migration enum drift check in `backend/tests/unit/test_session_idle_window.py`, so a reason added in one place and not the other fails in the fast tier instead of as a runtime constraint violation

**Checkpoint**: the three documented 429 responses are reachable, the mail-bomb vector is closed,
and `grep -rn "check_fixed_window" backend/src` shows callers.

✅ **All three carry-overs from the same analysis are now closed**: FR-021's assertions were folded
into `test_project_lifecycle.py` during Phase 4 (C2), and convergence turned the other two into
tasks — **T169** for SC-001 and SC-002 (C1) and **T172** for the quickstart coverage wording (I1).
They sat here as a warning for three phases, which is the lesson: `/speckit-implement` reads
checkboxes, so a note is a thing nobody is assigned to do.

---

## Phase 3V: Verification Repairs (US1)

**Purpose**: record the fixes made when the database-backed suite ran for the first time. None of
this was planned — Phases 1 through 3 were all marked complete while Docker was unavailable, so 124
tests and two migrations had never executed. Six real bugs surfaced on first contact, four of them
in code already marked done.

Logged after the fact so `tasks.md` does not understate what was built. The reasoning behind each
is in `PROJECT-LOG.md`; the summary here is what changed and why it had to.

- [X] T159 Add migration `backend/migrations/versions/0004_preauth_policies.py` — role-scoped permissive policies giving `recon_auth` `SELECT` on `users` and `SELECT`/`UPDATE` on `one_time_tokens`. research R2 assumed RLS did not apply to that role; it is `NOBYPASSRLS` and every tenant table is FORCE RLS, so pre-authentication lookups returned zero rows and **sign-in could never have worked**. Rejected `BYPASSRLS` as permanent, table-wide, and unscopeable
- [X] T160 Add `backend/src/services/preauth.py` and bind the tenant context before the first insert in every write path in `backend/src/api/v1/auth.py`. `WITH CHECK` on a FORCE-RLS table applies to `INSERT`, so an unscoped session cannot write the very row that would give it a context — registration failed outright rather than merely scoping to zero rows
- [X] T161 Shape refresh tokens as `<organization_id>.<secret>` in `backend/src/services/sessions.py`. Refresh must work with an expired access token, and `sessions` is unreadable by the pre-authentication role, so nothing else could supply a tenant context (research R1)
- [X] T162 Add `durable_tenant_transaction` in `backend/src/core/db.py` and use it for `auth.login_failed`, `auth.throttled`, and `session.reuse_detected`, plus the reuse family revocation. The 401 that follows each of these rolled the request back and discarded the evidence — and left a known-stolen refresh token live (research R5)
- [X] T163 Replace `structlog.stdlib.add_logger_name` with a factory-tolerant processor in `backend/src/core/logging.py`. It reads `logger.name`, which `PrintLoggerFactory` has not, so `log.exception` raised **inside the unhandled-exception handler** — discarding every real cause and masking the bugs above for a whole test run
- [X] T164 Consume `error_code` as a first-class field in `backend/src/api/errors.py`; passed as an extra it reached `problem_response` twice and raised `TypeError` inside the handler, turning every deliberate 400 into an opaque 500
- [X] T165 Return revoked session ids from `revoke_all_for_user` and revoke each by id in `backend/src/services/password_reset.py`. The `iat`-versus-cutoff comparison is accurate only to one second, so an access token issued in the same second as a password change survived the change meant to end it
- [X] T166 Correct seven tests that were wrong rather than the code — `SameSite` casing, a `family_id` query that saw every test's rows because superusers ignore RLS, an email-case assertion that ignored RFC-1035 domain normalization, a credential scan flagging the allowlisted `auth_factors: ["password"]`, `min()` over an async generator, a throttle test blaming the account tier for a source-tier trip, and `audit_immutable` inserting against fabricated organization ids that the new FK correctly refuses

**Checkpoint**: 280 backend tests pass, 2 skip (both Phase 4+ gates), 17 frontend tests pass;
`ruff` and `mypy --strict` clean. Migrations `0001`–`0004` applied and exercised. **The MVP is
verified end to end, not merely written.**

---

## Phase 4: User Story 2 - Organize work into projects (Priority: P2)

**Goal**: A signed-in user can create, list, rename, archive, restore, and delete projects, all
strictly scoped to their organization.

**Independent Test**: Create, rename, archive, restore, and delete a project; confirm from a
second account that it is invisible.

### Tests for User Story 2 (REQUIRED — tenant-scoping tests are test-first) ⚠️

- [X] T082 [P] [US2] Contract tests for all seven project operations in `backend/tests/contract/test_projects.py`
- [X] T083 [P] [US2] Tenant-isolation test in `backend/tests/security/test_project_isolation.py`: an actor from organization B receives `404` — never `403` — for every project route (FR-012, US2 scenario 6) **[test-first]**
- [X] T084 [P] [US2] Integration test in `backend/tests/integration/test_project_name_uniqueness.py`: names collide case- and whitespace-insensitively within an organization, do not collide across organizations, and are freed by archiving (FR-017)
- [X] T084a [P] [US2] Unit test in `backend/tests/unit/test_project_name_length.py`: the clarified **64-character** maximum — 64 accepted, 65 rejected, and length counted **after** trimming so a 64-character name padded with spaces is valid (FR-017, clarified 2026-07-29)
- [X] T085 [P] [US2] Concurrency test in `backend/tests/integration/test_project_concurrent_create.py`: two simultaneous creations of the same name yield exactly one `201` and one `409`, and two simultaneous deletions of the same project yield one `204` and one `404` (spec Edge Cases — two browser tabs)
- [X] T086 [P] [US2] State test in `backend/tests/integration/test_project_lifecycle.py` covering every transition in data-model.md, including archive → delete without restore
- [X] T087 [P] [US2] Integration test in `backend/tests/integration/test_project_restore_conflict.py`: restoring returns `409` when the name was taken while archived
- [X] T088 [P] [US2] Integration test in `backend/tests/integration/test_project_delete_confirmation.py`: a mismatched `confirm_name` returns `400` and deletes nothing
- [X] T089 [P] [US2] Audit-coverage test in `backend/tests/integration/test_audit_projects.py` for CR-Audit items 12–16 (created, renamed, archived, restored, deleted)

### Implementation for User Story 2

- [X] T090 [P] [US2] Create the `Project` model in `backend/src/models/project.py`
- [X] T091 [US2] Write migration `backend/migrations/versions/0005_projects.py` with forced RLS, `CHECK (length(btrim(name)) BETWEEN 1 AND 64)`, the partial unique index on `(organization_id, lower(btrim(name))) WHERE status = 'active'`, and the listing index. **Numbered 0005, not 0004** — `0004_preauth_policies` was added during Phase 3 verification, and two revisions sharing a number leaves Alembic with two heads it cannot resolve
- [X] T092 [P] [US2] Implement project schemas in `backend/src/schemas/project.py`
- [X] T093 [US2] Implement the project repository in `backend/src/repositories/project.py`, extending the tenant-scoped base
- [X] T094 [US2] Implement the project service in `backend/src/services/projects.py` (create, rename, archive, restore, delete with name confirmation)
- [X] T095 [US2] Implement the project router in `backend/src/api/v1/projects.py`
- [X] T096 [P] [US2] Build the project list, create, and edit views in `frontend/src/pages/projects/`
- [X] T097 [P] [US2] Build the delete-confirmation dialog requiring the typed project name in `frontend/src/components/ConfirmDelete.tsx`
- [X] T098 [P] [US2] Frontend tests for the project flows in `frontend/tests/projects.test.tsx`

**Checkpoint**: US1 and US2 both work independently. Quickstart Scenarios 3 and 4 pass.

---

## Phase 5: User Story 3 - See the state of the workspace at a glance (Priority: P3)

**Goal**: A dashboard summarizing projects and recent activity, with honest empty states wherever
a later specification owns the data.

**Independent Test**: Sign in with no projects and see a first-run empty state; create three and
see accurate counts and timestamps.

> **US3 owns no table and no migration.** The dashboard is a read model over `projects` and
> `audit_entries`. `data-model.md` having no dashboard entity is the correct state, not a gap —
> confirmed at the Phase 5 plan gate (2026-07-30). If a task here starts wanting a table, the
> design has drifted.
>
> **The response shape is already pinned.** `dashboardSummarySchema` and `unavailablePanelSchema`
> in `frontend/src/lib/schemas.ts` were written ahead of the backend and match
> `contracts/openapi.yaml` field-for-field including the optional `available_in`. The backend
> conforms to them, not the reverse.
>
> **T173–T175 are appended below** from the same plan gate, which found the page had no route, no
> API client, and no verification of US3 scenario 5. They keep the phase's non-sequential-ID
> convention (see Phase 2R) rather than renumbering T099–T108.

### Tests for User Story 3 (REQUIRED)

- [X] T099 [P] [US3] Contract test for `GET /dashboard/summary` in `backend/tests/contract/test_dashboard.py`
- [X] T100 [P] [US3] Integration test in `backend/tests/integration/test_dashboard_empty_state.py` asserting the `scans` and `findings` panels carry `state: unavailable` and **no count field of any kind** (FR-023, US3 scenario 4)
- [X] T101 [P] [US3] Integration test in `backend/tests/integration/test_dashboard_counts.py`: counts and recent-project ordering are accurate and scoped to the caller's organization — the generated cross-tenant matrix covers the *route* automatically once mounted, but a leaked **count** is not a leaked row and only this test catches it
- [X] T102 [P] [US3] Integration test in `backend/tests/integration/test_pagination_stability.py`: project listing ordering is stable across pages under concurrent writes (FR-024). ⚠️ **This is a regression test over US2's shipped surface, not new work** — `GET /projects` already paginates with a row-value cursor, and the dashboard's `recent` is capped at 5 and is not paginated. Expect it to pass on the first run; that means nothing broke, not that something was built
- [X] T175 [P] [US3] Frontend test in `frontend/tests/dashboard-route.test.tsx`: a signed-out visitor requesting the dashboard is sent to `/sign-in` and returned to it after signing in (US3 scenario 5). The `RequireAuth` → `location.state.from` → `SignIn` round trip already exists from T050; this asserts the **dashboard route specifically** participates in it

### Implementation for User Story 3

- [X] T103 [P] [US3] Implement dashboard schemas in `backend/src/schemas/dashboard.py` including `UnavailablePanel` **and `SecurityActivityEntry`** — the latter is shared with US4's `GET /me/security-activity` (T109), so define it here and have US4 import it rather than declaring a second copy
- [X] T104 [US3] Implement the dashboard service in `backend/src/services/dashboard.py` aggregating project counts and recent audit activity — reuse the existing `AuditService.list_for_user` for `recent_activity` rather than writing a second audit query, and serve the counts and the `recent` list from the `(organization_id, status, updated_at DESC)` index
- [X] T105 [US3] Implement the dashboard router in `backend/src/api/v1/dashboard.py`
- [X] T173 [P] [US3] Implement the dashboard API client in `frontend/src/services/dashboard.ts`, parsing the response through `dashboardSummarySchema` — matches the `services/projects.ts` shape so the page does no fetching of its own
- [X] T106 [P] [US3] Build the dashboard page in `frontend/src/pages/Dashboard.tsx`, consuming `services/dashboard.ts` (T173)
- [X] T107 [P] [US3] Build the first-run and unavailable-panel components in `frontend/src/components/EmptyState.tsx` — an unavailable panel must never render a zero, which would read as "no vulnerabilities found"
- [X] T174 [US3] Mount the dashboard at `/` in `frontend/src/routes.tsx`, **replacing the `<Placeholder title="Dashboard" />` that route still renders**, and extend `frontend/tests/shell.test.tsx` to assert the real page renders there. Without this the page is built and never reached — the same defect class as the Phase 3 `AuthProvider` bug, in the same two files (`App.tsx`, `routes.tsx`) that were at 0% coverage when it shipped
- [X] T108 [P] [US3] Frontend test in `frontend/tests/dashboard.test.tsx` asserting no numeral is rendered inside an unavailable panel

**Checkpoint**: Quickstart Scenario 5 passes, and `/` serves the real dashboard rather than a placeholder.

---

## Phase 6: User Story 4 - Manage profile and account settings (Priority: P4)

**Goal**: The user maintains their profile, changes their password, manages active sessions, and
reviews their own security activity.

**Independent Test**: Update the display name and time zone, change the password, and confirm
other sessions ended while the current one survived.

### Tests for User Story 4 (REQUIRED — session revocation is test-first) ⚠️

- [X] T109 [P] [US4] Contract tests for `GET`/`PATCH /me`, `POST /me/password`, `GET`/`DELETE /me/sessions`, `GET /me/security-activity` in `backend/tests/contract/test_account.py`
- [X] T110 [P] [US4] Integration test in `backend/tests/integration/test_password_change.py`: other sessions are revoked and the calling session survives (FR-026) **[test-first]**
- [X] T111 [P] [US4] Tenant-isolation test in `backend/tests/security/test_session_isolation.py`: revoking another user's session returns `404` **[test-first]**
- [X] T112 [P] [US4] Integration test in `backend/tests/security/test_activity_scoping.py`: security activity returns only the calling user's entries, never another organization's (US4 scenario 5)
- [X] T113 [P] [US4] Integration test in `backend/tests/integration/test_timezone_validation.py`: invalid IANA identifiers are rejected

### Implementation for User Story 4

- [X] T114 [P] [US4] Implement account schemas in `backend/src/schemas/account.py`
- [X] T115 [US4] Implement the profile service in `backend/src/services/profile.py` (display name, time zone, password change)
- [X] T116 [US4] Extend `backend/src/services/sessions.py` with per-session listing, device description derivation, and individual revocation
- [X] T117 [US4] Implement the security-activity query in `backend/src/services/audit.py`, scoped to the calling user
- [X] T118 [US4] Implement the account router in `backend/src/api/v1/account.py`
- [X] T119 [P] [US4] Build the profile and settings pages in `frontend/src/pages/settings/`
- [X] T120 [P] [US4] Build the active-sessions and security-activity views in `frontend/src/pages/settings/Sessions.tsx`
- [X] T121 [US4] Implement revoked-session handling in `frontend/src/services/api.ts`: when a refresh fails because the session was revoked elsewhere, preserve in-progress form state, redirect to sign-in, and return the user to where they were (spec Edge Cases — session ended by a password change while mid-action in another tab)
- [X] T122 [P] [US4] Frontend tests for the settings flows and revoked-session recovery in `frontend/tests/settings.test.tsx`

**Checkpoint**: Quickstart Scenario 6 passes.

---

## Phase 7: User Story 5 - Operate and monitor the service (Priority: P5)

**Goal**: Prove the operational surface built in Phase 2 behaves correctly under failure, and
give operators the runbook to act on it.

**Independent Test**: Query both health endpoints, break a dependency and confirm readiness
reports not-ready without leaking internals, and trace one request by its correlation ID.

> The surface itself (T039–T041) shipped in Phase 2 because Principle VI requires it before any
> deployable increment. This phase is its verification and documentation.

### Tests for User Story 5 (REQUIRED)

- [X] T123 [P] [US5] Contract tests for `GET /health` and `GET /ready` in `backend/tests/contract/test_health.py`
- [X] T124 [P] [US5] Integration test in `backend/tests/integration/test_readiness_degraded.py`: with a dependency down, `/ready` returns `503` and names dependency classes only — no hostname, port, credential, or driver error (US5 scenario 2)
- [X] T125 [P] [US5] Integration test in `backend/tests/integration/test_liveness_independent.py`: `/health` still returns `200` when a dependency is down
- [X] T126 [P] [US5] Integration test in `backend/tests/integration/test_correlation_propagation.py`: a well-formed inbound `X-Request-ID` is reused and echoed; a malformed one is replaced; every log line for the request carries it (SC-007)
- [X] T127 [P] [US5] Integration test in `backend/tests/security/test_log_leakage.py` exercising every auth flow, then scanning captured log output for passwords, tokens, `authorization` headers, and reset links (SC-008)
- [X] T128 [P] [US5] Integration test in `backend/tests/integration/test_schema_guard.py`: with a mismatched Alembic revision, the service reports not-ready and refuses to serve (FR-033)

### Implementation for User Story 5

- [X] T129 [P] [US5] Document the operational runbook in `docs/operations.md` (health semantics, schema-mismatch recovery, log fields, metric meanings, throttle-trip response)

**Checkpoint**: Quickstart Scenarios 8 and 9 pass. All five stories independently functional.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T130 [P] Verify the generated matrix in `backend/tests/security/test_cross_tenant.py` now covers every tenant-scoped route and reports zero failures (SC-005 — no exceptions permitted) — **6 of 6** id-addressed tenant routes (`/me/sessions/{id}`, and the five `/projects/{id}...` operations), zero failures. `test_route_discovery_is_wired` ties the generator to the served surface, so an inert matrix can no longer report success
- [X] T131 [P] Confirm both coverage gates pass at ≥80% (`backend/src` and `frontend/src`); add unit tests for any uncovered branch in `backend/tests/unit/` — **backend 94.4%, frontend 94.5%**, both well clear. No uncovered branch needed a new unit test
- [X] T132 [P] Verify every one of the **16** CR-Audit actions produces an entry, via `backend/tests/integration/test_audit_completeness.py`, asserting against the spec's enumerated table rather than a count (SC-006). **Extended beyond the brief**: the existing audit tests compare the code against itself (`IDENTITY_ACTIONS`/`PROJECT_ACTIONS` are derived from the enum), so a row added to CR-Audit with no enum member would leave every test green. This file parses `spec.md`'s table and `data-model.md`'s action list and asserts the enum matches both
- [X] T133 [P] Add a migration round-trip test in `backend/tests/integration/test_migration_downgrade.py` running `alembic downgrade base` then `upgrade head` against a seeded database (research.md R9 requires a working `downgrade()` per migration; an untested rollback is how a bad deploy becomes an outage). Runs against its **own** container: `0001.downgrade()` drops `recon_app`/`recon_auth`, which are cluster-wide, so sharing the suite's database would delete the roles every other test connects as. Asserts RLS comes back **forced**, not merely that the tables return
- [X] T134 [P] Implement the retention purge job for expired sessions and consumed tokens in `backend/src/services/maintenance.py`, running under a role distinct from `recon_app` — `recon_maint`, added in migration `0007_maintenance_role` with `SELECT`/`DELETE` on two tables, a **column-scoped** `UPDATE` on `sessions.previous_session_id` only, and no privilege at all on `audit_entries`
- [X] T135 [P] Add accessibility checks (keyboard navigation, labels, contrast) to `frontend/tests/a11y.test.tsx` — axe-core over all nine surfaces plus the delete dialog, zero WCAG 2.1 AA violations. ⚠️ **Contrast is not asserted and cannot be**: `frontend/src` ships no stylesheet, and jsdom has no layout for axe's `color-contrast` rule to evaluate. The rule is disabled explicitly and a test asserts *why*, so the question reopens the day a stylesheet lands
- [X] T136 [P] Load-test the Argon2id semaphore under 100 concurrent sign-ins and tune in `backend/src/core/security.py` (research.md risk register) — `backend/tests/integration/test_argon2_load.py`. Measured at the default: 512 MiB peak ceiling, ~11.6 s to drain, ~116 ms amortised. Kept at 8, with the trade recorded in `security.py`
- [X] T137 [P] Add `backend/Dockerfile` (non-root user) and the production build config in `frontend/vite.config.ts` — verified end to end: the image runs as uid 10001 under `--read-only` and serves all 24 operations against real PostgreSQL and Redis
- [X] T138 Run every scenario in `specs/001-project-foundation/quickstart.md` end to end against a clean environment and fix each undocumented step (SC-010) — run against a database created empty by `docker compose down -v`. **Four defects found, all fixed**: (1) `docker compose logs api` names a service that does not exist — the guide's own First Run starts the API on the host; (2) the Scenario 8 leak grep false-positives on `api.pwnedpasswords.com`, the "Reset your password" subject, and the `/password-reset/request` path, so it reports a leak on a clean system; (3) Scenario 2 trips the *source* throttle and blocks Scenarios 3–8, making the printed order unrunnable; (4) **a code bug** — see T176
- [X] T139 Verify the Definition of Done checklist in `specs/001-project-foundation/quickstart.md` — all nine items — **all nine checked by execution**, not by inspection; each now records the evidence beside it
- [X] T140 [P] Review error responses from `backend/src/api/errors.py` across all 24 operations in `specs/001-project-foundation/contracts/openapi.yaml` for internal-detail leakage (FR-034) — pinned by `backend/tests/security/test_error_leakage.py` as a **sweep over the contract**, not a fixed list, so a new endpoint is covered the day it is added. The seam it guards is `problem_response(**extra)`, which merges keyword arguments into the body verbatim: one careless raise site ships a driver message to the caller without touching `errors.py`

---

## Phase 8V: Verification Repairs (Polish)

**Purpose**: record the code defect that running the quickstart by hand (T138) surfaced.
IDs continue from T175 for the same reason every earlier phase did — implementation
docstrings cite task IDs, so renumbering would break live references.

- [X] T176 **Audit the source-tier throttle trip.** `AuthenticationService._record_failure` in `backend/src/services/authentication.py` consulted only `check_account` when deciding whether to write `AuditAction.AUTH_THROTTLED`, so a **source**-tier lockout produced no audit entry at all. Now checks both tiers and records which one fired in `metadata.scope`. Regression test: `TestSourceTierAuditing` in `backend/tests/integration/test_login_throttling.py`

**Why this survived two audit-coverage tests**, which is the part worth keeping:

| Test | Attack shape it uses | Why it could not catch this |
|---|---|---|
| T066 / T132 (`test_audit_auth.py`, `test_audit_completeness.py`) | Many failures against **one** account | Trips the *account* tier — the tier that was always audited correctly |
| `TestUnknownAddresses` (`test_login_throttling.py`) | Few failures against **many** addresses — the right shape | Uses *unregistered* addresses, which resolve to no user and therefore no organization, so nothing is audited on that path by design |

Each test covered one half of the real case and neither covered both: the
credential-stuffing *shape* against *known* accounts. The gap mattered because spec.md
bolds CR-Audit item 6 precisely on the grounds that "a throttle trip is the signature of a
credential-stuffing attempt" — and credential stuffing is the attack that trips the source
tier rather than the account tier. **SC-006 was reported as met by a test that measured
the other tier.**

The general lesson is not "add more tests". It is that two tests can each be correct,
pass, and jointly assert nothing about the case that matters, and that a suite cannot
report this about itself — only running the system did.

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies — ✅ complete
- **Foundational (Phase 2)**: depends on Setup — **blocks every user story**; now also delivers the operational surface, so the first deployable increment is genuinely operable — ✅ complete
- **Remediation (Phase 2R)**: depends on Foundational — **blocks US1 and US2**. T145–T150 correct the password policy and throttle that US1's tests assert against, and T145 adds the `project_name_max_length` setting US2 needs. Running US1 before 2R means writing auth tests against superseded thresholds and reworking them after
- **US1 (Phase 3)**: depends on Foundational **and Phase 2R**. Blocks US2, US3, and US4 in practice — all require an authenticated actor and the organization created at registration
- **US2 (Phase 4)**: depends on US1
- **US3 (Phase 5)**: depends on US2 for meaningful content, though the empty-state path is testable after US1
- **US4 (Phase 6)**: depends on US1 only — can run in parallel with US2/US3, with **one shared
  artifact**: `SecurityActivityEntry` is returned by both the dashboard's `recent_activity` (US3)
  and `GET /me/security-activity` (US4). Whichever story lands first defines it in
  `backend/src/schemas/dashboard.py` (T103) and the other imports it. `AuditService.list_for_user`
  already exists from Phase 2, so neither has to build the query
- **US5 (Phase 7)**: depends on Foundational for the surface and on US1 for the auth flows its log-leakage test exercises
- **Polish (Phase 8)**: depends on all stories

### The real critical path

```text
Setup → Foundational → 2R → US1 ─┬→ US2 → US3 ─┐
  ✅        ✅          ✅    ✅   ├→ US4 ────────┼→ Polish
                                 └→ US5 ────────┘   ↑
                                              you are here
```

US1 is the bottleneck, not because of arbitrary sequencing but because every other story needs an
authenticated actor and a tenant boundary to exist. US5 now trails US1 rather than paralleling it,
because its verification tests need real auth traffic to inspect.

### Within each user story

- Test tasks precede implementation tasks and must be observed failing first
- Models → migration → schemas → repository → service → router → frontend
- Migrations depend on all models in the same migration being defined

---

## Parallel Opportunities

**Phase 1**: T002–T009, T011, T012 all parallel (10 of 12 tasks).

**Phase 2**: five independent tracks — security primitives (T021–T024), observability
(T025–T027), API scaffolding (T035–T037), email (T042–T043), and frontend foundation
(T050–T052). The database track (T013–T020) is sequential and is the phase's critical path;
the operational surface (T039–T041) depends only on T038.

**Phase 2R**: the four test tasks T141–T144 run in parallel and must all fail first; T145–T147
(configuration) are sequential on the same two files; T148–T152 then parallelize across
`password_policy.py`, `rate_limit.py`, the frontend schema, and the fixtures.

**Phase 3 (US1)**: all fourteen test tasks T054–T066 plus T062a in parallel; then the four model
tasks T067–T070 in parallel; T078–T081 in parallel with the router work.

**Phase 4 (US2)**: all eight test tasks T082–T089 in parallel.

**Phase 8**: T130–T137 and T140 all parallel; T138–T139 are sequential and last.

**Across stories with multiple developers**: after US1, three lines split — US2→US3, US4, and
US5 — and can proceed concurrently.

### Parallel example — User Story 1 tests

```bash
# Launch all US1 test tasks together; every one must fail before implementation starts
Task: "Contract tests for registration endpoints in backend/tests/contract/test_auth_registration.py"
Task: "Contract tests for session endpoints in backend/tests/contract/test_auth_session.py"
Task: "Contract tests for reset endpoints in backend/tests/contract/test_auth_reset.py"
Task: "Integration test for atomic org+user creation in backend/tests/integration/test_registration.py"
Task: "Enumeration-resistance test in backend/tests/security/test_user_enumeration.py"
Task: "Email normalization test in backend/tests/integration/test_email_normalization.py"
Task: "One-time-token semantics test in backend/tests/integration/test_one_time_tokens.py"
Task: "Clock-skew leeway test in backend/tests/integration/test_token_clock_skew.py"
Task: "Session rotation and reuse detection in backend/tests/integration/test_session_rotation.py"
```

---

## Implementation Strategy

### MVP scope — User Story 1 only

1. Phase 1 (Setup) — T001–T012 — ✅ complete
2. Phase 2 (Foundational) — T013–T053 — ✅ complete — **critical, blocks everything, and makes the result operable**
3. Phase 2R (Remediation) — T141–T152 — ✅ complete
4. Phase 3 (US1) — T054–T081, plus T062a — ✅ complete
5. **STOP and validate**: Quickstart Scenarios 1, 2, and 7 pass; `/health` and `/ready` respond; metrics emit — ✅ done in Phase 3V, against a real database
6. Deploy — a working account system on a proven tenant boundary, with liveness, readiness, and observability in place

MVP was **94 tasks** (81 original + 12 remediation + T062a). ✅ **Shipped.** Phase 2 is large
relative to the story because tenant isolation, audit immutability, the observability spine,
and the operational surface are built once and paid for by every later specification in the
roadmap.

**Current position (2026-08-01): all five user stories are complete.** The remaining work is
Phase 8 — see the checkboxes there for what is still open.

### Incremental delivery

| Increment | Tasks | Delivers |
|---|---|---|
| Setup + Foundational | T001–T053 | Nothing user-visible; the isolation, audit, and operational substrate |
| + Remediation | T141–T152 (Phase 2R) | Clarified password, throttle, and session constants |
| + US1 | T054–T081, T062a | Accounts and sign-in — **MVP, deployable** |
| + US1 repairs | T153–T166 (Phases 3R, 3V) | Mail-bomb cap; the six bugs the first real database run surfaced |
| + US2 | T082–T098, T084a | Projects |
| + US3 | T099–T108, T173–T175 | Dashboard |
| + US4 | T109–T122 | Profile and settings |
| + US5 | T123–T129 | Verified operability and runbook |
| + Convergence | T167–T172 (Phase 9) | Dead metrics, cache namespacing, SC-001/SC-002 coverage |
| + Polish | T130–T140 | Spec 001 complete; ready for **Spec 003** (targets) |

**178 tasks across 12 phases.** The non-sequential numbering is deliberate throughout — see
Revision 2 at the top of this file for why renumbering was rejected each time. The count
includes the letter-suffixed additions (`T062a`, `T084a`) that the earlier figure of 177
missed — suffixing avoids renumbering, but it also means the total has to be recounted
rather than incremented.

### Constitution gates to re-check before merge

- **Principle III**: T130 reports zero failures; T019 asserts RLS forced on every tenant table; T034 proves `recon_auth` cannot reach tenant data
- **Principle IV**: every test-first task was observed failing before its implementation; both coverage gates ≥80%
- **Principle VI**: T132 confirms all 16 audit actions against the spec's enumerated table; T127 confirms zero credential leakage; health, readiness, and metrics shipped in Phase 2 with the first deployable increment
- **Principles II and VII**: still N/A — if any task introduces a target entity, an outbound scan
  path, or a model client, the plan's Constitution Check is void and must be re-run

---

## Notes

- `[P]` tasks touch different files and have no incomplete dependencies
- Verify each test fails before implementing against it — a test that passes immediately is
  testing nothing
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently
- Avoid: cross-story dependencies that break independence, and shared-file edits marked `[P]`

---

## Phase 9: Convergence

Appended by `/speckit-converge` on 2026-07-30, assessing the code as it stands against
`spec.md`, `plan.md`, `tasks.md`, and the constitution. These are gaps inside phases already
marked complete, plus obligations no existing task covers. Phases 5–8 are unbuilt but already
tracked by T099–T140 and are deliberately not restated here.

- [X] T167 **CRITICAL** Emit the four metrics that are defined but never recorded — `AUTH_LOGIN_ATTEMPTS` and `AUTH_THROTTLE_TRIPS` in `backend/src/core/rate_limit.py`, `SESSION_REUSE_DETECTED` in `backend/src/api/v1/auth.py` at the reuse branch, and `AUDIT_WRITE_DURATION` in `backend/src/services/audit.py` — then add `backend/tests/unit/test_metrics_emission.py` asserting every constant in `metrics.py` has at least one emission site, so a defined-but-dead metric fails the build rather than silently reporting nothing per Constitution VI and T041 (partial)
- [X] T168 **CRITICAL** Tenant-namespace the revocation cache keys in `backend/src/core/revocation.py` (`revoked:session:` and `revoked:user-before:`) to include the organization id, which is known at both write and read, per Constitution III (contradicts)
- [X] T169 Add a verifying task for SC-001 and SC-002 in `backend/tests/integration/test_onboarding_timings.py` and `frontend/tests/first-project-interactions.test.tsx` — registration to signed-in dashboard under 3 minutes, first project in under 30 seconds and fewer than 4 interactions — and delete the ⚠️ prose note at the end of Phase 3R that stands in for them today per SC-001 and SC-002 (missing)
- [X] T170 Record the pre-authentication cache-key exception in the `plan.md` Complexity Tracking table: `throttle:account:`, `throttle:source:`, `throttle:fixed:`, `email-dispatch:` and `email-source:` cannot carry an organization id because no tenant is resolved before authentication; name the four bounds that keep it safe per Constitution III (partial)
- [X] T171 Add a per-tenant usage counter incremented from the authenticated dependency in `backend/src/api/dependencies.py` rather than as a label on the HTTP middleware in `backend/src/main.py`, keeping label cardinality bounded, per Constitution VI (partial)
- [X] T172 [P] Correct the Definition of Done in `specs/001-project-foundation/quickstart.md` to require ≥80% coverage on **both** `backend/src` and `frontend/src`, matching plan.md, T049, T131 and `.github/workflows/ci.yml` per Constitution IV and T049 (partial)

**Checkpoint**: the two CRITICAL items clear before Phase 5 begins — T167 restores the
throttle-trip and token-reuse signals an operator needs during a credential-stuffing attack,
and T168 closes a tenant-namespacing MUST while the cache has only two key families in it.
