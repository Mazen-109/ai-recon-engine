# Tasks: Multi-Factor Authentication

**Input**: Design documents from `/specs/005-mfa/`

**Prerequisites**: [plan.md](./plan.md) (required), [spec.md](./spec.md) (3 user stories, 38 FRs,
6 clarifications), [research.md](./research.md) (R1–R10), [data-model.md](./data-model.md)
(4 tables, 15 audit actions), [contracts/](./contracts/) (openapi.yaml · component-states.md),
[quickstart.md](./quickstart.md)

**Tests**: Required, and tiered by risk under Constitution Principle IV.

- **Test-first (NON-NEGOTIABLE)**: this whole feature is authentication, so every enforcement
  point is test-first: no session on the password alone (FR-006, FR-009), single completion
  (FR-008), code replay (FR-010), the throttle reached with a correct code (FR-012), reset keeping
  the factor (FR-016), email never alone (FR-032, FR-038), the recovery wait (FR-034), cancel
  without a password (FR-036), recent confirmation (FR-003), and pre-session tenant binding. Each
  such task is marked ⚠️ and **MUST be written and observed failing before** its implementation
  task.
- **Required before merge**: a contract test per operation (twelve in `openapi.yaml`, plus the
  amended `POST /auth/login`); an integration test per tenant-isolation boundary (the four new
  tables, the pending-sign-in cookie, the cancel link).
- **A security review is required before merge** (constitution gate 7): T066.
- **No test touches a real host.** SMS goes through the filesystem adapter or `httpx`'s mock
  transport, email through the existing filesystem adapter, and the authenticator clock is injected.
- CI enforces ≥80% line coverage on `src/`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: Which user story this task belongs to
- ⚠️: Test-first and NON-NEGOTIABLE. It must fail before its implementation task

## Path Conventions

Web app layout per plan.md: `backend/src/`, `backend/tests/`, `frontend/src/`, `frontend/tests/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: The one new dependency, the settings, and a measured baseline.

- [X] T001 Add `segno` (research R4) to `backend/pyproject.toml`, refresh `backend/uv.lock`, and confirm `pip-audit --strict` stays clean and no transitive dependency arrives with it
- [X] T002 [P] Add the feature's settings to `backend/src/core/config.py`: `factor_sealing_key` (32 bytes as hex, **required in production** and **refused if equal to `message_sealing_key`**), `mfa_enrollment_enabled`, `mfa_sms_enabled`, `sms_provider` (`console` | `filesystem` | `twilio`), and `sms_account_sid`, `sms_auth_token`, `sms_from` (required when `sms_provider = twilio`). Test every refusal in `backend/tests/unit/test_mfa_settings.py`
- [X] T003 [P] Document the new variables in `.env.example` with development-safe values (`SMS_PROVIDER=filesystem`, both flags on, a placeholder sealing key that settings refuse in production)
- [X] T004 Record the pre-change baseline (backend and frontend test counts and both coverage figures, measured locally and from the latest CI run on `master`) in `PROJECT-LOG.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The pure pieces, the schema, sealing, the SMS port and the channel-aware outbox.
**No user story can begin until this phase completes.**

### Pure pieces, written test-first

- [X] T005 [P] ⚠️ Write `backend/tests/unit/test_otp.py` from RFC 6238 Appendix B's SHA-1 vectors (truncated to 6 digits), plus: a code one step early or late is accepted, two steps is refused, and a step at or below `last_accepted_step` is refused (research R1, FR-010, FR-011). It fails because `otp.py` does not exist
- [X] T006 Implement TOTP generation and verification on the standard library in `backend/src/core/otp.py`, with the clock injected and verification returning the accepted step, so callers can store it. T005 passes
- [X] T007 [P] ⚠️ Write `backend/tests/unit/test_sealing.py`: a sealed value round-trips; opening it under another row id or another field name fails; a wrong key fails; the key-version byte is present (research R3)
- [X] T008 Extract AES-GCM sealing from `backend/src/services/email/outbox.py` into `backend/src/core/sealing.py` with the row-id + field AAD and version byte, and make the outbox use it. T007 passes and every existing outbox test passes **unchanged**
- [X] T009 [P] ⚠️ Extend `backend/tests/unit/test_log_redaction.py` so a log record carrying `code`, `otp`, `secret`, `otpauth_uri`, `phone`, `recovery_code`, `pending_sign_in` or `cancel_token` fails it; then add those keys to the redaction processor in `backend/src/core/logging.py`
- [X] T010 [P] Add second-factor throttle keys (per user id and per source, 5 / 15 min, checked before comparison) and send caps (3 per pending sign-in or enrollment, 10 per account per hour, 30 per source per hour) to `backend/src/core/rate_limit.py`, tested in `backend/tests/unit/test_mfa_throttle.py` (research R5)
- [X] T011 [P] Generalize `build_refresh_token` / `organization_from_refresh_token` in `backend/src/services/sessions.py` into a tenant-prefixed token helper in `backend/src/core/security.py`, used by refresh, the pending sign-in and the cancel link (research R2). Every existing refresh test passes unchanged

### Schema and models

- [X] T012 ⚠️ Write `backend/tests/integration/test_mfa_schema.py`: the four tables exist with `organization_id NOT NULL` and RLS **forced**; the partial unique indexes (one active and one pending per user and kind; one pending recovery per user); the kind/secret and kind/phone checks; `outbound_messages.channel` defaults to `email` and existing rows stay valid; `sessions.reauthenticated_at` exists; and each role's grants match data-model.md §Row-level security and roles
- [X] T013 Write migration `backend/migrations/versions/0016_second_factors.py` (enums, four tables, policies through `migrations/helpers/rls.py`, grants, the three column changes, new enum values for revoked reasons, message kinds and instruction kinds) with a working `downgrade()`. T012 passes, and `backend/tests/integration/test_migration_downgrade.py` round-trips through `0016` with data present
- [X] T014 [P] Create `backend/src/models/second_factor.py`, `recovery_code.py`, `pending_sign_in.py` and `recovery_request.py` per data-model.md, and register them where `backend/tests/integration/test_model_metadata.py` reads models
- [X] T015 [P] Extend existing models: `reauthenticated_at` and the `factor_change` / `recovery_completed` reasons in `backend/src/models/session.py`; `channel` and the eleven kinds in `backend/src/models/outbound_message.py`; `recovery.remind`, `recovery.complete`, `message.scrub` in `backend/src/models/outbox.py`; the fifteen actions in `backend/src/models/audit_entry.py`. The model-vs-migration enum tests (e.g. `backend/tests/unit/test_session_idle_window.py::TestRevocationReasons`) pass
- [X] T016 Add the four tables to `assert_row_level_security` in `backend/src/core/db.py`, and extend `backend/tests/integration/test_schema_guard.py` so the API refuses to start without any one of them

### Delivery

- [X] T017 [P] Create the SMS port and adapters in `backend/src/services/sms/base.py` and `backend/src/services/sms/adapters.py` (console, filesystem, and Twilio's REST API through `httpx`, mapping errors to retryable or permanent without provider text; research R8). Test every adapter in `backend/tests/unit/test_sms_adapters.py`, the Twilio one only through `httpx.MockTransport`
- [X] T018 Make `message.deliver` channel-aware in `backend/src/services/email/outbox.py`, and add the `message.scrub` instruction handler to `backend/src/workers/tasks.py` (erases the sealed body of an expired, still-pending message; erasing twice changes nothing). Test in `backend/tests/integration/test_outbox_channels.py`: an SMS message is delivered through the filesystem adapter, and a code-bearing message is scrubbed at expiry by `message.scrub` whether or not it was delivered (FR-005 as qualified)

**Checkpoint**: schema, models, sealing, otp, throttle keys, SMS port and outbox channels in place;
all existing tests green.

---

## Phase 3: User Story 1, authenticator (Priority: P1) 🎯 MVP

**Goal**: A user adds an authenticator, and every sign-in then asks for it after the password.

**Independent Test**: Enroll, sign out, and sign in: the password alone yields no session, the
password plus a valid code does, and the session records both factors (spec, US1).

### Tests for User Story 1 ⚠️

- [X] T019 [P] [US1] ⚠️ Contract tests in `backend/tests/contract/test_second_factors_api.py` for `POST /auth/second-factor/verify`, `POST /me/reauthenticate`, `GET /me/second-factors`, `POST /me/second-factors` (`totp`) and `POST /me/second-factors/{kind}/proof`, and extend `backend/tests/contract/test_auth_session.py` for the amended `POST /auth/login` (`TokenResponse` for an account without a factor, `SecondFactorChallenge` with a `pending_sign_in` cookie and **no** `refresh_token` for one with a factor)
- [X] T020 [P] [US1] ⚠️ `backend/tests/integration/test_factor_enrollment.py`: a signed-in user can enroll an authenticator from their own session (FR-001); a pending enrollment protects nothing (FR-002); a wrong code leaves it pending; the right code activates it; the first activation returns ten recovery codes once and never again (FR-004); an unacknowledged proof is refused (FR-028); starting again replaces the pending row; an expired enrollment cannot be proved; activation ends every other session and spares the caller's, by id in the revocation cache (FR-020, D5); a `factor_added` email is committed with no code or secret in it (FR-023)
- [X] T021 [P] [US1] ⚠️ `backend/tests/integration/test_second_factor_sign_in.py`: the correct password for an enrolled account issues no session (FR-006); a valid code issues one recording `password` and `totp` (FR-007); a pending sign-in older than 5 minutes is refused (FR-008, D9); two concurrent verifications of one pending sign-in yield exactly one session (FR-008); the same code twice is refused with **the same body** as a wrong code (FR-010, FR-014); one step of clock drift is accepted, two are not (FR-011); an account without a factor signs in exactly as before (FR-026)
- [X] T022 [P] [US1] ⚠️ `backend/tests/integration/test_no_password_only_session.py`: after activation, refreshing a session issued before it is refused (D5); a completed password reset leaves the factor active and the next sign-in is challenged (FR-016); refresh copies `auth_factors` unchanged and never adds one (FR-019); no route issues a session for an enrolled account on the password alone (FR-009)
- [X] T023 [P] [US1] ⚠️ `backend/tests/integration/test_second_factor_throttle.py`: the fifth wrong code answers `429` with `Retry-After`, and a **correct** code is then also refused (FR-012); the source limit applies across accounts; one `second_factor_throttled` email per window (FR-013); `mfa.challenge_failed` and `mfa.throttled` survive the `401` rolling the request back
- [X] T024 [P] [US1] ⚠️ `backend/tests/integration/test_reauthentication.py`: every security-management route answers `403 reauthentication_required` without a confirmation in the last 5 minutes (FR-003, D7); the confirmation needs a factor once one is active; it lapses after 5 minutes; signing in sets it; and no route outside security management asks for a second factor or a recent confirmation, so a password-only session can still use the rest of the product (FR-027, D6)
- [X] T025 [P] [US1] ⚠️ `backend/tests/security/test_pending_sign_in_isolation.py`: a `pending_sign_in` cookie with its prefix changed to another organization answers `401 pending_sign_in_invalid` and reads nothing of that organization; one user's factors are invisible to another user's session; and `backend/tests/security/test_cross_tenant.py` discovers the new id-addressed routes without an edit

### Implementation for User Story 1

- [X] T026 [US1] Implement the 5-minute window in `backend/src/services/factors/reauthentication.py` and `POST /me/reauthenticate` in `backend/src/api/v1/account.py`; sign-in sets `reauthenticated_at` (research R9). T024 passes
- [X] T027 [US1] Implement recovery-code issuance (ten codes, base32, SHA-256 at rest, returned once) in `backend/src/services/factors/recovery_codes.py`
- [X] T028 [US1] Implement authenticator enrollment and proof in `backend/src/services/factors/enrollment.py`: sealed secret, `segno` SVG of the `otpauth://` URI, activation replacing an active factor of the same kind, D5 session handling through `SessionService.revoke_all_for_user` with reason `factor_change`, and the first-activation recovery codes from T027; expose `GET` / `POST /me/second-factors` and `POST /me/second-factors/{kind}/proof` in `backend/src/api/v1/account.py`, all behind `mfa_enrollment_enabled`. T020 passes
- [X] T029 [US1] Implement the pending sign-in and TOTP verification in `backend/src/services/factors/challenge.py`: create on a correct password, throttle before comparison, compare-and-set on `last_accepted_step`, atomic completion that issues the session with both factors, void after 5 failures (research R2, R5)
- [X] T030 [US1] Amend `POST /auth/login` in `backend/src/api/v1/auth.py` to return the challenge and set the `pending_sign_in` cookie for an enrolled account **regardless of `mfa_enrollment_enabled`**, and add `POST /auth/second-factor/verify`. Amend the login operation's `200` in `specs/001-project-foundation/contracts/openapi.yaml` to `oneOf` and add `specs/005-mfa/contracts/openapi.yaml` to `CONTRACT_PATHS` in `backend/tests/contract/conftest.py`. T019, T021, T022, T023 and T025 pass
- [X] T031 [US1] Emit the US1 audit actions, the `factor_added` and `second_factor_throttled` emails (`backend/src/services/email/templates.py`), and the counters in `backend/src/core/metrics.py` (challenges issued, outcomes by method, throttle trips)
- [X] T032 [P] [US1] Add `frontend/src/services/factors.ts` and the response schemas in `frontend/src/lib/schemas.ts` (including the login `oneOf`, distinguished by `second_factor_required`), tested in `frontend/tests/factors-service.test.ts`
- [X] T033 [US1] Build `frontend/src/pages/auth/SecondFactor.tsx` (authenticator state, wrong-code, throttled, voided and missing-cookie states per component-states.md) and hand off to it from `frontend/src/pages/auth/SignIn.tsx`; add `/sign-in/second-factor` to `frontend/src/routes.tsx`; test in `frontend/tests/second-factor.test.tsx`, including that every error state says what to do next (FR-025)
- [X] T034 [US1] Build `frontend/src/pages/settings/Security.tsx`, `EnrollFactor.tsx` (authenticator), `RecoveryCodes.tsx` (shown once, copy, download, leave-blocking acknowledgement) and `Reauthenticate.tsx` (on `Dialog`, retrying the original action once); route them and link Security from `frontend/src/pages/settings/Settings.tsx`; test in `frontend/tests/security-settings.test.tsx`

**Checkpoint**: US1 with an authenticator works end to end: quickstart Scenarios 1–3 and 7.

---

## Phase 4: User Story 1, email and SMS codes (Priority: P1)

**Goal**: The same protection through a code sent by email or SMS, with email never the only
factor.

**Independent Test**: Enroll SMS, then email; sign in choosing each; confirm that only the newest
sent code works and that sending is capped (quickstart Scenario 4).

### Tests ⚠️

- [X] T035 [P] [US1] ⚠️ Extend `backend/tests/contract/test_second_factors_api.py` for `POST /auth/second-factor/send`, `POST /me/reauthenticate/send`, and `POST /me/second-factors` with `email_code` and `sms_code`
- [X] T036 [P] [US1] ⚠️ `backend/tests/integration/test_sent_codes.py`: nothing is sent before the password is accepted (FR-029); a newer code voids the older; the fourth send for one pending sign-in, the eleventh per account per hour and the thirty-first per source per hour answer `429` and are audited (FR-030); a sent code stops working 5 minutes after sending; the code's record is an HMAC, and its message is sealed and scrubbed by `message.scrub` at expiry (FR-005)
- [X] T037 [P] [US1] ⚠️ `backend/tests/integration/test_email_and_sms_factors.py`: email enrollment without an active authenticator or SMS factor answers `409 email_needs_another_factor` (FR-032); a phone number outside E.164 is refused; the phone is sealed, only two digits are returned, and it appears in no log record or audit metadata (FR-031); SMS enrollment is not offered while `mfa_sms_enabled` is off

### Implementation

- [X] T038 [US1] Add email and SMS enrollment and proof to `backend/src/services/factors/enrollment.py`, with the FR-032 check under `SELECT … FOR UPDATE` of the user's active factors.; check the phone's E.164 form in the service and answer `422 invalid_phone_number`, removing the `pattern` from `EnrollmentRequest` in `backend/src/schemas/factors.py` (owner's ruling, 2026-10-25: not a schema `400`). T037 passes
- [X] T039 [US1] Add sending and verification of email and SMS codes to `backend/src/services/factors/challenge.py`, writing each code-bearing message with `expires_at` at the code's expiry and a `message.scrub` instruction beside it (research R7); expose `POST /auth/second-factor/send` and `POST /me/reauthenticate/send`. T035 and T036 pass
- [X] T040 [P] [US1] Add the `second_factor_code` email and SMS bodies (one line, the code, its lifetime, no link) to `backend/src/services/email/templates.py` and `backend/src/services/sms/templates.py`
- [X] T041 [US1] Extend `frontend/src/pages/auth/SecondFactor.tsx` (method choice, send, send another with sends remaining, masked phone) and `frontend/src/pages/settings/EnrollFactor.tsx` (phone entry, sent-code proof, email disabled with its reason); extend the tests from T033 and T034

**Checkpoint**: all three kinds work; quickstart Scenario 4 passes.

---

## Phase 5: User Story 2, recovery (Priority: P2)

**Goal**: Back in with a recovery code after losing a device; and, having lost everything, back in
after an announced, cancellable seven-day wait.

**Independent Test**: Sign in with a recovery code, confirm it is spent, regenerate the set; start a
delayed recovery and confirm nothing changes during the wait, that a session can cancel it, and that
an uncancelled one removes the factors when the wait ends (spec, US2).

### Tests ⚠️

- [X] T042 [P] [US2] ⚠️ Contract tests for `POST /auth/recovery`, `POST /auth/recovery/cancel`, `POST /me/recovery-codes` and `DELETE /me/recovery` in `backend/tests/contract/test_second_factors_api.py`
- [X] T043 [P] [US2] ⚠️ `backend/tests/integration/test_recovery_codes.py`: a recovery code signs in once and records `recovery_code` (FR-015); it is refused the second time; a `recovery_code_used` email is committed; the response carries the remaining count, and sign-in warns at 3 or fewer (D10); regenerating needs recent confirmation and voids every earlier code at the moment the new set exists (FR-017)
- [X] T044 [P] [US2] ⚠️ `backend/tests/integration/test_delayed_recovery.py`: starting needs a pending sign-in, issues no session and changes no factor (FR-033); `effective_at` is 7 days out and a second start does not move it (FR-034); a password change or reset during the wait does not cancel it (D12); announcements are committed by email, by SMS when a phone is enrolled, and surfaced on `GET /me/second-factors` (FR-035); cancel works by link **without a password**, by `DELETE /me/recovery`, and by a sign-in with a factor (FR-036); no other route removes or bypasses a factor on an account that has lost everything (FR-018); `recovery.remind` fires at `effective_at − 24 h`; `recovery.complete` removes every factor and code, revokes every session with reason `recovery_completed`, and notifies (FR-037); instructions for a cancelled recovery do nothing, and redelivery is harmless (research R6)
- [X] T045 [P] [US2] ⚠️ `backend/tests/security/test_recovery_cancel_link.py`: a cancel token with its prefix swapped reads nothing of the other organization, and an unknown, used, cancelled or completed token gets the same answer as a valid one

### Implementation

- [X] T046 [US2] Add redemption and regeneration to `backend/src/services/factors/recovery_codes.py`, accept `method: recovery_code` in `backend/src/services/factors/challenge.py`, and expose `POST /me/recovery-codes`. T043 passes
- [X] T047 [US2] Implement start, cancel, remind and complete in `backend/src/services/factors/delayed_recovery.py`, writing `recovery.remind` and `recovery.complete` instructions with their `available_at` in the start transaction; add both handlers, each a compare-and-set on the recovery row, to `backend/src/workers/tasks.py`; make a successful factor sign-in cancel a pending recovery
- [X] T048 [US2] Expose `POST /auth/recovery` and `POST /auth/recovery/cancel` in `backend/src/api/v1/auth.py` and `DELETE /me/recovery` in `backend/src/api/v1/account.py`. T042, T044 and T045 pass
- [X] T049 [P] [US2] Add the `recovery_started`, `recovery_reminder`, `recovery_cancelled`, `recovery_completed`, `recovery_code_used` and `recovery_codes_regenerated` email bodies to `backend/src/services/email/templates.py`, and SMS bodies for the two announcements to `backend/src/services/sms/templates.py`, each with the cancel link where the spec requires one and no code
- [X] T050 [US2] Build `frontend/src/pages/auth/StartRecovery.tsx` (`/sign-in/recover`) and `frontend/src/pages/auth/CancelRecovery.tsx` (`/recovery/cancel`, through `useOncePerKey`); add `/recovery/cancel` as a stated exemption in `frontend/tests/route-reachability.test.ts`, and assert the backend template links there; add recovery-code entry and the codes-remaining notice to `SecondFactor.tsx`; test in `frontend/tests/recovery.test.tsx`
- [X] T051 [US2] Show the pending-recovery notice with Cancel on every signed-in screen in `frontend/src/components/WorkspaceShell.tsx` and on `Security.tsx`; test in `frontend/tests/shell.test.tsx`

**Checkpoint**: quickstart Scenarios 5 and 6 pass.

---

## Phase 6: User Story 3, management and visibility (Priority: P3)

**Goal**: Replace or remove a factor without turning protection off by accident, and see how each
session was established.

**Independent Test**: Replace the authenticator (the old one stops at that moment), remove the
factors (sign-in returns to the password alone), and confirm each change produced an audit entry, an
email and a security-activity row (spec, US3).

### Tests ⚠️

- [X] T052 [P] [US3] ⚠️ Contract test for `DELETE /me/second-factors/{kind}` in `backend/tests/contract/test_second_factors_api.py`
- [X] T053 [P] [US3] ⚠️ `backend/tests/integration/test_factor_management.py`: a replacement's old code stops working at the moment the new one is proved; removal needs recent confirmation; replacing or removing ends every other session and voids pending sign-ins (FR-021); removing the last authenticator or SMS factor while email is active answers `409 email_would_be_alone`, and with `confirm_email_removal=true` removes both (FR-038, D13); replacing the last one does not touch email; `factor_replaced` and `factor_removed` emails are committed
- [X] T054 [P] [US3] ⚠️ Extend `backend/tests/integration/test_audit_completeness.py` so every one of the fifteen actions is produced by some flow, and `backend/tests/security/test_activity_scoping.py` so the security-activity view lists them for their own user only (FR-024)

### Implementation

- [X] T055 [US3] Add replace and remove, with the FR-038 cascade, to `backend/src/services/factors/enrollment.py`, and expose `DELETE /me/second-factors/{kind}`. T052 and T053 pass
- [X] T056 [US3] Map the new actions into the security-activity view in `backend/src/services/audit.py`, and add the `factor_replaced` and `factor_removed` email bodies
- [X] T057 [US3] Add replace and remove, with the email-would-be-alone dialog, to `frontend/src/pages/settings/Security.tsx`; label each session's factors in `frontend/src/pages/settings/Sessions.tsx` (FR-022); label the new security-activity rows; test in `frontend/tests/security-settings.test.tsx` and `frontend/tests/settings.test.tsx`

**Checkpoint**: every user story works on its own and together.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T058 Purge expired pending sign-ins and expired pending enrollments in `backend/src/services/maintenance.py`, with the `recon_maint` grants from T013, tested in `backend/tests/integration/test_retention_purge.py`
- [ ] T059 [P] Add the new screens' states as surfaces in `frontend/tests/a11y.test.tsx` and in `frontend/scripts/sweep-live-dom.mjs`, seeding an enrolled account in `frontend/scripts/sweep-seed.mjs`
- [ ] T060 [P] Extend `backend/tests/security/test_log_leakage.py` to drive every MFA flow and assert no code, secret, phone number, `pending_sign_in` or cancel-token value appears in any log record (FR-005, quickstart Scenario 8)
- [ ] T061 [P] Document `FACTOR_SEALING_KEY`, the two flags, and SMS provider setup (account, sender, spending limit) in `docs/operations.md`
- [ ] T062 Prove the enrollment flag gates enrollment only: with `mfa_enrollment_enabled` off, an enrolled account is still challenged, in `backend/tests/integration/test_second_factor_sign_in.py`
- [ ] T063 Reconcile `specs/005-mfa/contracts/openapi.yaml` against the served schema (`backend/tests/contract/test_contract_coverage.py` passes with `NOT_YET_IMPLEMENTED` empty)
- [ ] T064 Run `specs/005-mfa/quickstart.md` Scenarios 1–8 on a database created empty, and record each result in `PROJECT-LOG.md`
- [ ] T065 Measure SC-001, SC-002 and SC-006 (times) and SC-009 (delivery latency on the development adapters) during T064, and record them in `PROJECT-LOG.md`
- [ ] T066 Constitution security review of the authentication changes (Development Workflow, gate 7): every ⚠️ task's property re-checked against the merged code, findings fixed test-first, recorded in `PROJECT-LOG.md`
- [ ] T067 CI green on all jobs with coverage ≥80%; update the verification table at the top of `PROJECT-LOG.md` from that run

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: none.
- **Foundational (Phase 2)**: after Setup. **Blocks every user story.**
- **US1, authenticator (Phase 3)**: after Foundational. The MVP.
- **US1, email and SMS (Phase 4)**: after Phase 3 (it extends the same services and screens).
- **US2 (Phase 5)**: after Phase 4. Recovery codes need an active factor and delayed recovery the
  pending sign-in (Phase 3), and T044 asserts the SMS announcement, which needs Phase 4. Ordering
  the phases avoids a test that skips its SMS half, which would read as a pass.
- **US3 (Phase 6)**: after Phase 3; the FR-038 cascade test needs Phase 4.
- **Polish (Phase 7)**: after the stories it covers.

### Within each phase

- ⚠️ tests are written and observed failing before the implementation task that names them.
- Models before services, services before routes, routes before screens.

### Key task dependencies

- T006 after T005; T008 after T007; T013 after T012; T014–T016 after T013.
- T018 after T008 and T017.
- T028 after T026 and T027; T029 after T011 and T010; T030 after T029.
- T039 after T018 and T029; T047 after T018 and T029; T055 after T038.

## Parallel Execution Examples

**Phase 2, the pure pieces** (different files, no shared state):

```text
T005 test_otp.py        T007 test_sealing.py      T009 redaction keys
T010 throttle keys      T011 prefixed token        T017 SMS port and adapters
```

**US1 tests, all at once before any US1 implementation**:

```text
T019 contract    T020 enrollment    T021 sign-in    T022 no password-only session
T023 throttle    T024 reauthentication              T025 pending sign-in isolation
```

**US2 tests**: T042, T043, T044, T045 together. **US3 tests**: T052, T053, T054 together.

**Across stories, once Phase 4 is done**: Phase 5 (US2) and Phase 6 (US3) can proceed in
parallel. They share only `frontend/src/pages/settings/Security.tsx`; take Phase 5's change to it
first.

## Implementation Strategy

### MVP first

1. Phases 1 and 2.
2. Phase 3 (authenticator only). **Stop and validate**: quickstart Scenarios 1–3 and 7. This is
   already the protection the specification exists for, for every user willing to install an
   authenticator.

### Incremental delivery

3. Phase 4 (email and SMS; SMS stays off in production until the provider account exists).
4. Phase 5 (recovery codes, then delayed recovery).
5. Phase 6 (replace, remove, visibility).
6. Phase 7, then merge after T066's review and T067's CI.

### Owner prerequisites

- An SMS provider account, sender and spending limit before `MFA_SMS_ENABLED` is turned on in
  production (research R8). Nothing in these tasks waits for it.
- `FACTOR_SEALING_KEY` provisioned in production before deployment (T002 makes its absence a
  startup failure).
