# Implementation Plan: Multi-Factor Authentication

**Branch**: `005-mfa` *(not yet created; planned on `chore/owner-decisions-2026-10-22`)* |
**Date**: 2026-10-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-mfa/spec.md`, clarified 2026-10-23.

## Summary

Accounts can add a second factor (an authenticator app, email codes, or SMS codes; email never
alone), and every sign-in of an enrolled account becomes a two-step exchange: the password yields a
**pending sign-in**, and only a valid second factor turns it into a session. Recovery codes cover a
lost device; a seven-day, announced, cancellable **delayed recovery** covers losing everything.

Almost nothing here is a new mechanism. Spec 001 shaped sign-in for this (FR-035): sessions already
record `auth_factors`, and access tokens already carry them as `amr`. The pending sign-in borrows the
refresh token's organization-prefixed shape so it can be read before any tenant context exists
(R2). Delayed work (the recovery reminder and completion) rides the outbox's `available_at`, which
Spec 004 built so that no timing lives in a worker's memory (R6). Secrets are sealed with AES-GCM
as Spec 004's outbound messages are, under a key of their own (R3). Codes, recovery notices and SMS
leave through the same outbox, gaining a second channel (R7). The throttle is Spec 001's, under new
keys (R5).

The one genuinely new external piece is an SMS provider (R8), which needs an account the owner has
to provision before SMS can be enabled in production.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript strict (frontend), per constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy 2 async + Alembic, Celery, React 18,
React Router 7. **One new backend dependency**: `segno` (pure Python, no transitive dependencies)
to render the enrollment QR code as SVG (R4). No new frontend dependency. The authenticator
algorithm is implemented on the standard library against RFC 6238's published vectors (R1).
AES-GCM uses `cryptography`, already a dependency.

**Storage**: PostgreSQL 16, four new tenant tables (`second_factors`, `recovery_codes`,
`pending_sign_ins`, `recovery_requests`), one column on `sessions`, a `channel` column on
`outbound_messages`; all RLS-forced. Redis for the throttle, as today.

**Testing**: pytest + pytest-asyncio, httpx in-process client, testcontainers; Vitest + Testing
Library on the frontend. The SMS provider and the authenticator clock are faked in every test
(constitution, Principle IV).

**Target Platform**: Linux containers, as today. No new process: the existing relay and worker
carry the new instructions.

**Project Type**: Multi-tenant web service + async workers + React dashboard (existing).

**Performance Goals**: A second factor adds no more than 20 seconds to sign-in for the user (SC-002),
which the server's part does not threaten: verification is one indexed read and one HMAC. Emailed
and texted codes reach 95% of users within 60 s (SC-009); the relay polls every 0.5 s, so the
budget is the provider's.

**Constraints**: Sign-in throttle terms are Spec 001's (5 failures / 15 minutes, per account and
per source). Code sending is capped separately (R5). Recovery waits exactly 7 days (FR-034).

**Scale/Scope**: One user per organization (Spec 001), so at most three active factors, ten
recovery codes, and one pending recovery per organization. Pending sign-ins live five minutes.

**Deviations from the mandated stack**: none. `segno` is a library, not a stack change; the SMS
provider is an external service behind a port, as the email provider already is.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces an authorization **basis**, plus the denylist and rate limits; every dispatch is attributable to a basis | **N/A** |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **PASS** |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **PASS** |
| VI | Structured logs carry request/org/user IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **PASS** |
| VII | AI output cites persisted evidence; AI never solely decides; budgets bounded; refusal handled | **N/A** |

### Design notes

- **I.** The `POST /auth/login` change is **additive**, not breaking: an account without a second
  factor gets exactly today's `TokenResponse`, and an account with one could not exist before this
  ships, so no client can have depended on the old answer for it. The new 200 body is a second
  member of a `oneOf`, distinguished by a required `second_factor_required: true` (contract). SMS
  depends on a provider account the owner provisions (R8); until it exists SMS enrollment is off by
  setting, and the increment is still whole: the other two kinds, recovery, and session behavior
  work without it.
- **II is N/A** because nothing here creates, dispatches or authorizes traffic to a target. D6 was
  confirmed: no scan or grant action requires a two-factor session in this specification.
- **III.** All four tables carry `organization_id` and are RLS-forced. The two values read before a
  session exists, the pending sign-in cookie and the recovery-cancel link, are shaped
  `<organization_id>.<secret>` exactly like the refresh token (R2), so the request binds the tenant
  before reading a row and never looks a secret up across organizations. Every new route enters the
  cross-tenant matrix by discovery from the OpenAPI schema.
- **IV.** Every enforcement point gets a failing test first: no session on the password alone for an
  enrolled account (FR-009) on sign-in **and** refresh; code replay (FR-010); the throttle reached
  with a correct code (FR-012); reset not removing a factor (FR-016); email never left alone
  (FR-032, FR-038); the recovery wait not shortened by a second start or a password change
  (FR-034); cancel without the password (FR-036). The authenticator algorithm is pinned by RFC 6238
  Appendix B's vectors before it is written (R1).
- **V.** No tooling. The three new worker instructions are idempotent: `recovery.remind` and
  `recovery.complete` by compare-and-set on the recovery row, the same way a scan is taken (Spec
  004 R3), and `message.scrub` because erasing an already-erased body changes nothing.
- **VI.** Fifteen new audit actions (data-model). The redaction processor gains the new credential
  keys (`code`, `otp`, `secret`, `otpauth_uri`, `phone`, `recovery_code`) with a test that fails on
  any of them in a log record. New counters: challenges issued, second-factor outcomes by method,
  throttle trips, codes sent by channel, recovery started / cancelled / completed.
- **Deployment gate.** Enrollment is behind `MFA_ENROLLMENT_ENABLED` (and SMS behind
  `MFA_SMS_ENABLED`). The flag gates **enrollment only**: an account that has a factor is always
  challenged, so turning the flag off can never silently remove someone's protection.

## Project Structure

### Documentation (this feature)

```text
specs/005-mfa/
├── spec.md              # clarified 2026-10-23
├── plan.md              # this file
├── research.md          # Phase 0: R1–R10
├── data-model.md        # Phase 1: four tables, two column changes, enums, audit actions
├── quickstart.md        # Phase 1: validation scenarios
├── contracts/
│   ├── openapi.yaml           # new routes, and the additive change to POST /auth/login
│   └── component-states.md    # the new screens' states
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks; not created here)
```

### Source Code (repository root)

```text
backend/
├── migrations/versions/
│   └── 0016_second_factors.py          # NEW: four tables, sessions.reauthenticated_at,
│                                       #      outbound_messages.channel, enums, RLS, grants
├── src/
│   ├── core/
│   │   ├── config.py                   # + FACTOR_SEALING_KEY, MFA_* flags, SMS settings
│   │   ├── otp.py                      # NEW: RFC 6238 on the standard library (R1)
│   │   ├── sealing.py                  # NEW: AES-GCM extracted from email/outbox.py (R3)
│   │   ├── rate_limit.py               # + second-factor and send-limit keys (R5)
│   │   └── logging.py                  # + redaction keys
│   ├── models/
│   │   ├── second_factor.py            # NEW
│   │   ├── recovery_code.py            # NEW
│   │   ├── pending_sign_in.py          # NEW
│   │   ├── recovery_request.py         # NEW
│   │   ├── session.py                  # + reauthenticated_at
│   │   ├── outbound_message.py         # + channel, new kinds
│   │   ├── outbox.py                   # + recovery.remind, recovery.complete, message.scrub
│   │   └── audit_entry.py              # + new actions
│   ├── services/
│   │   ├── factors/                    # NEW package
│   │   │   ├── enrollment.py           #   start, prove, replace, remove (FR-001–FR-004, FR-038)
│   │   │   ├── challenge.py            #   pending sign-in, verify, send (FR-006–FR-015, FR-029)
│   │   │   ├── recovery_codes.py       #   issue, redeem, regenerate (FR-004, FR-015, FR-017)
│   │   │   ├── delayed_recovery.py     #   start, cancel, remind, complete (FR-033–FR-037)
│   │   │   └── reauthentication.py     #   the 5-minute window (FR-003, D7)
│   │   ├── sms/                        # NEW: port + console, filesystem, provider adapters (R8)
│   │   ├── email/outbox.py             # channel-aware deliver; sealing moved to core
│   │   ├── authentication.py           # sign-in returns a challenge for enrolled accounts
│   │   ├── sessions.py                 # factor-change session handling (FR-020, FR-021)
│   │   └── maintenance.py              # + purge of expired pending sign-ins and enrollments
│   ├── api/v1/
│   │   ├── auth.py                     # login amended; second-factor and recovery routes
│   │   └── account.py                  # /me/second-factors, /me/recovery-codes,
│   │                                   # /me/reauthenticate, /me/recovery
│   └── workers/tasks.py                # + recovery.remind, recovery.complete, message.scrub
└── tests/
    ├── unit/                           # otp vectors, sealing, throttle keys, redaction
    ├── contract/                       # every new route + the amended login
    ├── integration/                    # enrollment, challenge, replay, recovery, sessions
    └── security/                       # cross-tenant matrix (by discovery), pre-session
                                        # tenant binding, factor isolation between users

frontend/
├── src/
│   ├── pages/auth/
│   │   ├── SignIn.tsx                  # hands off to the second step
│   │   ├── SecondFactor.tsx            # NEW: method choice, code entry, recovery code
│   │   ├── StartRecovery.tsx           # NEW
│   │   └── CancelRecovery.tsx          # NEW: reached from the email link
│   ├── pages/settings/
│   │   ├── Security.tsx                # NEW: factors, recovery codes, pending recovery
│   │   ├── EnrollFactor.tsx            # NEW: per-kind enrollment and proof
│   │   ├── RecoveryCodes.tsx           # NEW: shown once, copy/download, acknowledgement
│   │   ├── Reauthenticate.tsx          # NEW: the D7 confirmation dialog, on `Dialog`
│   │   └── Sessions.tsx                # factor label per session (FR-022)
│   ├── components/WorkspaceShell.tsx   # pending-recovery notice on every screen (FR-035)
│   └── services/factors.ts             # NEW
└── tests/                              # per screen, a11y surfaces, route reachability
```

**Structure Decision**: the existing web-application layout. MFA is an extension of Spec 001's
authentication, so it lives beside it (`services/factors/`, the existing `auth.py` and `account.py`
routers) rather than in a module of its own; the routes stay under `/api/v1/auth` and `/api/v1/me`,
where the refresh cookie's path already scopes the pre-session ones.

## Phase Breakdown

1. **Foundation**: migration 0016, models, sealing extracted, otp, redaction keys, throttle keys,
   settings. Test-first for otp vectors and sealing.
2. **US1, authenticator** (P1, MVP): reauthentication window, enrollment and proof, recovery codes
   issued, the amended login, the second step, session factors, FR-020 session handling.
3. **US1, email and SMS**: the SMS port, channel-aware outbox, sending limits, FR-032/FR-038.
4. **US2, recovery codes and delayed recovery**: redeem, regenerate, start/cancel/remind/complete,
   the cancel link, the shell notice.
5. **US3, management and visibility**: replace, remove, sessions view, security activity rows,
   notifications.
6. **Polish**: quickstart run end to end, sweep and a11y surfaces, contract reconciliation,
   constitution security review (Development Workflow, gate 7), docs.

## Complexity Tracking

None. No gate fails, and nothing deviates from the mandated stack.

## Constitution Re-Check (post-design)

| # | Before | After | What design changed |
|---|---|---|---|
| I | PASS | **PASS** | The login change was checked against the contract-coverage test: one path, one `oneOf`, no new version needed |
| II | N/A | **N/A** | — |
| III | PASS | **PASS** | R2 found two values read before a session (the pending cookie and the cancel link) and gave both the refresh token's tenant prefix |
| IV | PASS | **PASS** | R1 made the RFC vectors the first test, before any otp code exists |
| V | PASS | **PASS** | R6 put both delayed recovery steps in the outbox, so a restarted worker loses nothing |
| VI | PASS | **PASS** | R3 found that factor secrets and phone numbers would sit in plain columns; both are sealed, with the phone's last two digits kept in clear for display. R7 found that a sent code sits sealed in the outbox for up to 5 minutes before delivery; the owner accepted it on 2026-10-23 and FR-005 now states the exception |
| VII | N/A | **N/A** | — |
