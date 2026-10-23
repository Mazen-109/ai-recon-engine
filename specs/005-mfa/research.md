# Research: Multi-Factor Authentication

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Date**: 2026-10-23

Every decision below was checked against the code it has to fit, not only against the spec. No
`NEEDS CLARIFICATION` remains. One item, R8's production SMS provider, needs the owner to
provision an account before SMS can be switched on; it does not block anything else.

---

## R1. The authenticator algorithm is RFC 6238 on the standard library

**Decision**: TOTP per RFC 6238 (HMAC-SHA-1, 6 digits, 30-second steps), written on `hmac`,
`hashlib` and `struct`, about twenty lines. Accept the current step and one step either side
(FR-011). Store, per factor, the **last step accepted** and refuse any step at or below it, which
is what makes a code single-use across its whole validity window (FR-010) without storing codes.
Secrets are 20 random bytes (160 bits, RFC 4226's recommendation), shown base32-encoded.

**Rationale**: SHA-1, 6 digits and 30 seconds are the parameters every common authenticator app
accepts without asking; anything else breaks some of them. The algorithm is small and fully
specified, and RFC 6238 Appendix B publishes test vectors, so the first test pins it before any
code exists. Writing it removes a dependency from the authentication path, which the constitution
asks to keep scanned and pinned.

**Alternatives considered**:
- *`pyotp`*: correct and widely used, but a dependency for twenty lines, on the one path where
  supply-chain risk matters most.
- *Storing used codes instead of the last step*: needs a table and a purge, and still has to reason
  about steps; the counter is one column and cannot be wrong in a way the vectors would not catch.
- *A wider window (±2 steps)*: doubles a guesser's odds for little benefit; drifted phones are
  rare and the user sees "try the next code" (FR-025).

---

## R2. A pending sign-in is a row, reached through a tenant-prefixed cookie

**Decision**: `pending_sign_ins` in PostgreSQL. The password step creates one and sets an
`HttpOnly`, `Secure`, `SameSite=Strict` cookie, `pending_sign_in`, with `Path=/api/v1/auth` and a
5-minute lifetime, shaped `<organization_id>.<secret>` like the refresh token. Requests that carry
it bind the tenant from the prefix, then look the row up by the secret's digest under RLS.
Completion is `UPDATE … SET completed_at = now() WHERE id = … AND completed_at IS NULL AND
expires_at > now() RETURNING …`, so two concurrent completions cannot both succeed (FR-008).

**Rationale**: The cookie is what binds the pending sign-in to the client that started it: it is
never in a response body, so script on the page cannot read or forward it, and another browser does
not have it. The prefix is the same answer Spec 001 gave for refresh (`build_refresh_token`'s
docstring): before a session exists there is no tenant context, and `sessions`-like tables are
unreadable without one; the prefix is not secret, the secret half is the credential, and editing
the prefix invalidates rather than redirects. PostgreSQL, not Redis, because completion must be
atomic with issuing the session, and because the row is where failed attempts and the sent code's
digest live.

**Alternatives considered**:
- *Redis with a TTL*: expiry is free, but completion and session issue would span two stores, and a
  crash between them leaves either a used challenge with no session or a session with a reusable
  challenge.
- *Return the challenge in the body*: simpler for clients, and readable by any script on the page,
  which defeats "usable from the client that started it only".
- *A short-lived JWT*: cannot be made single-use without a server-side record, which is this table.

---

## R3. Secrets are sealed with AES-GCM under their own key

**Decision**: Extract the AES-GCM sealing in `services/email/outbox.py` into `core/sealing.py` and
use it for authenticator secrets and phone numbers, under a new `FACTOR_SEALING_KEY` (32 bytes,
hex), required in production exactly as `MESSAGE_SEALING_KEY` is. The associated data binds each
ciphertext to its row id and field name, so a sealed value copied to another row or column fails
to open. The phone's last two digits are kept in clear for display (FR-031).

Codes are hashed, never sealed, because nothing ever needs them back:
- **Recovery codes**: 10 characters of base32 (50 bits) each, stored as SHA-256 like
  `one_time_tokens`. Their entropy makes a slow hash unnecessary.
- **Sent codes** (email and SMS, 6 digits): stored as HMAC-SHA-256 under a key derived from
  `FACTOR_SEALING_KEY` (HKDF, label `sent-code`), so a database read alone cannot test guesses
  offline, and voided when used, superseded, or expired.

**Rationale**: An authenticator secret must be recoverable to verify codes, so it cannot be hashed;
the constitution requires credentials encrypted at rest. A separate key means rotating or
compromising the message key does not touch factor secrets, and `SECRET_KEY` (which signs access
tokens) protects neither. The extraction is the same code moving, with its tests.

**Alternatives considered**:
- *Reuse `MESSAGE_SEALING_KEY`*: one key fewer to provision, but messages are scrubbed within a day
  and factors live for years; mixing their keys ties two very different lifetimes together.
- *Database-side encryption (pgcrypto)*: puts the key in SQL statements and logs, and in reach of
  every role that can run a query.
- *Argon2 for recovery codes*: right for passwords, which are low-entropy; 50 random bits are not.

**Key rotation** is out of scope, as it is for the message key; the AAD includes a key version byte
so a later rotation can be added without re-sealing in place.

---

## R4. The enrollment QR code is rendered on the server as SVG

**Decision**: Build the `otpauth://totp/AI%20Recon%20Engine:<email>?secret=…&issuer=…` URI on the
server and render it to SVG with `segno`. The enrollment response carries the SVG and the base32
secret for manual entry, once, while the enrollment is pending; neither is retrievable afterwards.

**Rationale**: `segno` is pure Python with no transitive dependencies and produces SVG, which the
page can show without a canvas or an image request. The secret reaches the browser either way,
because the user has to type or scan it; rendering server-side only avoids adding a QR library to
the frontend bundle.

**Alternatives considered**:
- *A frontend QR library*: one more npm dependency in the production bundle, under the
  production-audit gate.
- *Manual entry only*: works, and is a poor experience on a phone; kept as the fallback beside the
  code.

---

## R5. The throttle is Spec 001's, keyed per user, plus a separate cap on sending

**Decision**:
- **Second-factor failures** reuse `AuthThrottle` (Redis) with new keys: per user id and per source,
  5 failures in 15 minutes, checked **before** the code is compared (FR-012), exactly as the
  password throttle is. The pending sign-in is also voided after 5 failures, so a fresh password
  step is needed to continue.
- **Sending** (FR-030): at most 3 codes per pending sign-in or enrollment, 10 per account per hour,
  and 30 per source per hour, across email and SMS together. Hitting a cap answers `429` and is
  audited.
- **Notification on trip** (FR-013) goes through the outbox, so a burst of trips sends one email per
  window, not one per attempt.

**Rationale**: Per user id, not per email, because the pending sign-in already identifies the user;
keying on the address would let an attacker reset the counter by changing the case of the email.
Sending caps are separate because a sent code is a cost and a nuisance even when nobody is guessing.

**Alternatives considered**:
- *One throttle for password and second factor*: an attacker who knows the password would then
  spend the account's password budget too, locking the owner out of signing in.
- *Per pending sign-in only*: restarting with the password would reset the count.

---

## R6. Delayed recovery runs on the outbox's `available_at`

**Decision**: Starting a recovery writes the `recovery_requests` row and two outbox instructions in
one transaction: `recovery.remind` with `available_at = effective_at − 24 h`, and
`recovery.complete` with `available_at = effective_at` (7 days after start). Each worker task takes
the row by compare-and-set (`WHERE cancelled_at IS NULL AND completed_at IS NULL …`) and does
nothing if it has been cancelled or already acted, so redelivery is harmless. Cancelling sets
`cancelled_at`; the instructions still fire and find nothing to do.

**Rationale**: This is exactly what Spec 004's R1 built the outbox for: delayed work that survives
a worker restart because its timing lives in a committed row, not in Celery's memory. A Celery ETA
of seven days on the Redis transport would be redelivered after `visibility_timeout`, and the
project has no scheduler process; adding one for a single job would be a new moving part.

**Alternatives considered**:
- *Complete lazily at the next sign-in*: needs no worker, but the completion notice and the session
  revocation (FR-037) would wait for the attacker or the owner to sign in, and the 24-hour reminder
  cannot be lazy at all.
- *A periodic sweep in the maintenance job*: works, but the maintenance job runs on an operator's
  schedule, which the specification cannot promise.

---

## R7. Codes and notices leave through the outbox, which gains a channel

**Decision**: `outbound_messages` gains `channel` (`email` | `sms`, default `email`, so every
existing row stays valid) and new kinds (data-model). `recipient_hash` hashes the phone number for
SMS as it hashes the address for email. A message carrying a code expires with the pending sign-in
or enrollment it serves, and is scrubbed then like a link-bearing email (Spec 004 R7). The
`message.deliver` worker picks the sender by channel.

**Rationale**: Every property already proven for account emails is wanted here: nothing is sent for
a change that did not commit, the body holding a usable code is sealed and scrubbed, and retries are
bounded. A second path for SMS would have to re-earn each of them.

**Alternatives considered**:
- *Send codes inline in the request*: the fastest path, and it reintroduces the bug Spec 004 US6
  closed: a code sent for a pending sign-in whose transaction then fails.
- *A separate `outbound_sms` table*: duplicates the sealing, scrubbing, retry and metrics code.

**A tension with FR-005, ruled by the owner on 2026-10-23: accepted.** FR-005 now says so
explicitly. The original note follows. FR-005 said sent codes are stored only in a
form from which they cannot be recovered. The *code's* record is (an HMAC, R3), but the outgoing
message that delivers it must contain it, so the outbox row holds the code **sealed** (AES-GCM,
recoverable with `MESSAGE_SEALING_KEY`) from commit until delivery, and scrubs it then or when the
pending sign-in expires, at most 5 minutes later. That is how reset links are already held. The
alternative, sending inside the request, avoids the row but reintroduces the uncommitted-send bug.
The plan keeps the outbox and reads FR-005 as covering the code's own record. The owner accepted
that reading, and FR-005's wording was changed to state the exception and its 5-minute bound.

**How the 5-minute bound is met, and its one dependency.** A code-bearing message gets
`expires_at` equal to its code's expiry (5 minutes), and today's outbox erases an expired body when
the delivery task next runs (`services/email/outbox.py`, the `expires_at <= now` branch). Spec
004's retry instruction is scheduled before every attempt, so a task does run at or after expiry
**while workers are running**. During a worker outage the sealed body outlives the bound until the
next pass. The code inside it is useless by then, because the record it is checked against expired
at 5 minutes, but the body itself is not yet erased. This plan adds one instruction,
`message.scrub`, at `available_at = expires_at` for every code-bearing message, which narrows the
gap to the relay's poll interval once workers are back, but it cannot close it during an outage:
no design that erases rows can act while nothing runs. Raised with the owner on 2026-10-23, who
qualified FR-005 to match: the code is unusable after 5 minutes in all cases, and its message is
erased at expiry while workers run, or at the first worker pass after an outage.

**Latency**: the relay polls every 0.5 s and the worker delivers on pickup, so SC-009's 60 s is the
provider's budget, not ours.

---

## R8. SMS sits behind a port; the production provider needs an account

**Decision**: An `SmsSender` port mirroring `EmailSender`, with `console` and `filesystem` adapters
for development and tests, and one production adapter. **Recommended production provider: Twilio's
Messaging REST API, called with `httpx`** (already a dependency), not its SDK. Credentials come from
settings (`SMS_PROVIDER`, `SMS_ACCOUNT_SID`, `SMS_AUTH_TOKEN`, `SMS_FROM`); errors map to retryable
or permanent without provider text, as email errors do. Message text is one line: the code, its
lifetime, and the product name, with no link.

**Owner action required**: a provider account, a sending number or sender ID, and a spending limit.
Until those exist, `MFA_SMS_ENABLED` stays off in production and SMS enrollment is not offered; the
rest of the feature ships regardless.

**Rationale**: The port keeps the choice of provider a deployment detail, as the email provider is,
and keeps every test off the network (Principle IV). Twilio is recommended because it is the
default most operators already know and its REST surface is two calls; any provider with an HTTPS
API fits the same port.

**Alternatives considered**:
- *A provider SDK*: a large dependency tree for one POST.
- *Email-to-SMS gateways*: carrier-specific, unreliable, and unobservable.

---

## R9. Recent confirmation is a timestamp on the session

**Decision**: `sessions.reauthenticated_at`. `POST /me/reauthenticate` takes the password and, if any
factor is active, a current second factor, and sets it to now. Every security-management route
(enroll, prove, replace, remove, regenerate) checks it is within 5
minutes and otherwise answers `403` with `error_code: reauthentication_required`, which the UI
answers by opening the confirmation dialog and retrying. Signing in also sets it (with both factors
for an enrolled account), so a user who has just signed in is not asked again.

**Rationale**: The check has to hold against a stolen access token, so it is server-side and per
session. A column on the session row expires with the session and needs no new table. Cancelling
a recovery is deliberately exempt (FR-036): it can only keep a factor, never remove one.

**Alternatives considered**:
- *A separate short-lived "elevated" token*: a second credential to store, rotate and revoke for
  the same five minutes.
- *Asking inside each request body*: every security form would carry the password and the code,
  and the user would type them repeatedly within one sitting.

---

## R10. Session handling on factor changes reuses the password-change path

**Decision**: Activating, replacing or removing a factor (D5) calls `revoke_all_for_user(…,
except_session_id=current)` and revokes each returned session's access tokens **by id** in the
revocation cache, exactly as `ProfileService.change_password` does, with a new revoked reason
`factor_change`. Pending sign-ins for the account are voided in the same transaction (FR-021).
Delayed recovery's completion revokes **every** session, like a password reset (FR-037). Refresh
copies `auth_factors` from the rotated row unchanged (FR-019), which `SessionService.rotate`
already does.

**Rationale**: Spec 001 already found the subtle part: revoking by cutoff would also kill the
caller's own token, so revocation must be by id. Reusing the method keeps that finding.

**Alternatives considered**:
- *Reuse `password_change` as the reason*: the reason column is what an incident responder reads,
  and "password change" would describe something that did not happen.

---

## Frontend notes (no decision needed, recorded for tasks)

- The second step is its own route, `/sign-in/second-factor`, reachable only with a pending cookie;
  without one it sends the user back to `/sign-in`.
- `/recovery/cancel` is reached from the email link only, and joins `/confirm-email` as a stated
  exemption in `tests/route-reachability.test.ts`.
- Recovery codes are shown once, on a screen that cannot be left without acknowledging them; copy
  and download are both offered, and the screen never re-fetches them.
- Every new dialog is built on the existing `Dialog` primitive.
