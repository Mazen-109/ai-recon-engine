# Quickstart: Multi-Factor Authentication

**Feature**: [spec.md](spec.md) · **Contract**: [contracts/openapi.yaml](contracts/openapi.yaml) ·
**Screens**: [contracts/component-states.md](contracts/component-states.md)

A validation guide, run once the feature is built: each scenario says what to do and what must be
observed, and names the requirement or success criterion it proves. It is not a test suite; the
automated tests are planned in `tasks.md`.

## Prerequisites

- The development stack, started with `./scripts/dev.ps1` (`PROJECT-LOG.md`, *Running it*): PostgreSQL, Redis, Mailpit,
  the API, the relay, a worker, and the UI. Database migrated to `0016`.
- Settings for this feature, in `.env`:
  - `MFA_ENROLLMENT_ENABLED=true`, `MFA_SMS_ENABLED=true`
  - `FACTOR_SEALING_KEY`: 64 hex characters, generated locally, different from
    `MESSAGE_SEALING_KEY`
  - `SMS_PROVIDER=filesystem`: texts are written to the outbox directory instead of being sent, so
    no provider account is needed (research R8)
- An authenticator app on a phone, or any RFC 6238 tool, with the computer's clock correct.
- A confirmed account created through the UI and Mailpit, as in Spec 001's quickstart.

To move time for the recovery scenarios, set the two `recovery.*` instructions' `available_at` to
now through the owner connection, rather than waiting seven days. That changes **when** the worker
acts, never **whether** it checks the recovery row.

## Scenario 1: enroll an authenticator, and sign in with it (US1; SC-001, SC-003, SC-004)

1. Settings → Security → Add an authenticator. If you signed in more than 5 minutes ago, expect the
   confirmation dialog (password only, since no factor is active yet) before the QR code appears;
   signing in is itself a recent confirmation (research R9), so within 5 minutes there is none.
2. Scan, enter the current code, tick the acknowledgement, Activate. Time steps 1–2 against SC-001
   (under 3 minutes including saving the codes).
3. Expect ten recovery codes, shown once; save them; acknowledge.
4. Expect in Mailpit: one "second factor added" email with no code, secret or link that changes
   anything (FR-023).
5. Sign out. Sign in with the password: expect the second step, not the dashboard. In the browser's
   storage, expect a `pending_sign_in` cookie and **no** `refresh_token`.
6. Enter the current code: signed in. Settings → Sessions shows this session as "Password +
   authenticator".
7. Security activity lists `mfa.factor_activated` and `mfa.challenge_succeeded`.

## Scenario 2: the password alone never yields a session (FR-006, FR-009; SC-003)

1. With the enrolled account, `POST /auth/login` with the right password: expect `200` with
   `second_factor_required: true` and no access token.
2. Wait more than 5 minutes; `POST /auth/second-factor/verify` with a valid code: expect `401
   pending_sign_in_invalid` (FR-008).
3. Complete a reset through Mailpit's link. Expect: the factor is still listed afterwards (FR-016),
   every session ended, and the next sign-in asks for the second factor.
4. A session that existed before enrollment (from another browser, signed in before Scenario 1)
   was ended at activation (FR-020, D5), and refreshing it is refused.

## Scenario 3: codes are single-use, throttled and uniform (FR-010, FR-012 to FR-014; SC-005, SC-008)

1. Sign in, enter a code that succeeds. Sign out, sign in again within the same 30 seconds, and
   enter the **same** code: expect `401 second_factor_invalid`, the same body as for a wrong code.
2. Enter five wrong codes: the fifth answer is `429` with `Retry-After`; a **correct** code is then
   also refused until the wait passes; Mailpit receives one throttle notice (FR-013).
3. Expect `mfa.challenge_failed` five times and `mfa.throttled` once in security activity.

## Scenario 4: email and SMS codes (US1; FR-029 to FR-032, FR-038; SC-009)

1. On an account with no factor, Settings → Security: "Email codes" is disabled with the reason
   (FR-032).
2. Add SMS with a test number; read the code from the filesystem outbox; prove it. The factor row
   shows only `•• ` and two digits.
3. Add email codes; prove with the code from Mailpit.
4. Sign in choosing SMS: Send, then Send another twice, then try once more: the fourth send is
   refused (`429`), and only the newest code works (FR-029).
5. Remove the authenticator, then SMS: the second removal shows the "email can't be alone" dialog;
   confirm, and expect email removed too and sign-in back to the password alone (FR-038).
6. Time each send-to-arrival on the filesystem and Mailpit adapters: well inside 60 s (SC-009,
   provider latency excluded).

## Scenario 5: recovery codes (US2; FR-015, FR-017; SC-006)

1. Sign in choosing "Use a recovery code". Signed in; the session shows "Password + recovery code";
   Mailpit receives a "recovery code used" email; 9 remain.
2. The same code again is refused.
3. Generate new codes (expect the confirmation dialog): every earlier code is refused, the new ones
   work.
4. With codes only (pretend the phone is lost), sign in and replace the authenticator: under 5
   minutes, without contacting anyone (SC-006).

## Scenario 6: delayed recovery (US2; FR-033 to FR-037; SC-010, SC-011)

1. Keep one browser signed in. In another, sign in with the password and choose "I've lost my
   factor and my recovery codes", then start recovery. No session is issued.
2. Expect within a minute: an email and a text (if SMS is enrolled) with the date and a cancel
   link, and the signed-in browser showing the shell notice (FR-035). `recovery.started` is audited.
3. Start again: the date does not move (FR-034). Change the password from the signed-in browser:
   the recovery stays pending (D12).
4. Cancel from the email link: the page says the same thing it says for any link; the shell notice
   disappears; `recovery.cancelled` with `cancelled_by: link`.
5. Start again, then move the `recovery.remind` instruction to now: expect the 24-hour announcement.
   Move `recovery.complete` to now: every factor and code is gone, every session ended, a completion
   email sent, and the next sign-in is password-only and offers enrollment (FR-037).
6. Start once more and sign in with a factor before it completes: the sign-in cancels it
   (`cancelled_by: second_factor_sign_in`).

## Scenario 7: recent confirmation and isolation (FR-003, D7; CR-Tenancy, CR-Authorization)

1. Sign in, wait 6 minutes, try to remove a factor: expect the confirmation dialog, and the removal
   to happen only after it.
2. With two accounts in two organizations, replay account A's `pending_sign_in` cookie with its
   prefix changed to B's organization: expect `401 pending_sign_in_invalid`, never B's data.
3. Run the security suite: the cross-tenant matrix lists the new id-addressed routes without a test
   edit.

```powershell
cd backend
uv run pytest tests/security -q
```

## Scenario 8: nothing secret is logged (FR-005; constitution VI)

Search the API, relay and worker logs from Scenarios 1–7 for any secret, code, phone number,
`pending_sign_in` or cancel-token value used above: expect none. The redaction test covers the keys;
this checks the real run.

## Definition of done

Every scenario above passes on a database created empty; the full backend and frontend suites,
coverage, the live-DOM sweep (with the new screens as surfaces) and the cross-tenant matrix are
green in CI; the constitution's security review (Development Workflow, gate 7) has been done for
authentication; and `PROJECT-LOG.md` has the entry.
