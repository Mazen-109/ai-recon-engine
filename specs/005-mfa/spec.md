# Feature Specification: Multi-Factor Authentication

**Feature Branch**: `005-mfa` *(not yet created; this draft was written on
`chore/owner-decisions-2026-10-22`)*

**Created**: 2026-10-23

**Status**: Clarified — every decision ruled or confirmed by the product owner on 2026-10-23
(D1–D3 and D11 ruled; D5–D10, D12 and D13 confirmed in `/speckit-clarify`); D4 withdrawn by D1

**Input**: User description: "Spec 005 — Multi-factor authentication. Give MFA its own specification
before customer data is introduced. Define MFA's scope and requirements clearly, including
enrollment, verification, recovery, and session behavior where applicable. Record unresolved
product or security decisions instead of inventing answers. Do not implement MFA or start the recon
pipeline; the recon pipeline is Spec 006."

## Overview

Today an account is protected by one thing: its password. Anyone who learns it (phished, reused
from a breached site, read over a shoulder) holds the account, and with it the account's targets,
authorization grants and their evidence, and scan history. Spec 006 starts sending reconnaissance
traffic and storing what it finds. After that, a stolen password exposes customers' attack-surface
data as well.

This specification lets a user require a **second factor**, something they have as well as
something they know, before a session is issued. It covers four things:

1. **Enrollment**: adding a second factor to an account, and proving it works before it counts.
2. **Verification**: being asked for the second factor at every sign-in, after the password.
3. **Recovery**: getting back in when the second factor is lost, without that path becoming the
   easy way around it.
4. **Session behavior**: what the sessions an account already holds do when its factors change,
   and what each session records about how it was established.

### What already exists, and what this specification builds on

Spec 001 kept the door open on purpose (its FR-035): sign-in must be expressible as a multi-step
exchange, and every session records which factors were satisfied when it was issued. Every session
issued so far records `password` alone. Sessions are short-lived access plus rotating, revocable
refresh (constitution, *Technology & Security Constraints*); password change and reset end other
sessions (Spec 001 FR-009, FR-026); failed sign-ins are throttled per account and per source
(FR-010); account emails leave only after the change they describe commits (Spec 004 US6); and the
user can see their active sessions and recent security activity (FR-027, FR-028). This
specification reuses all of these rather than adding parallel mechanisms.

### Decisions

Some choices are the product owner's, and the right answer is not derivable from the codebase or
from common practice. They are listed under **Decisions** below. **D1–D3 were decided on
2026-10-23**: three kinds of second factor (authenticator app, email code, SMS code), optional for
each user, and an account that has lost every factor and every recovery code can be recovered by
the user themself after an announced waiting period.
D1 raised a further question, **D11**, because an email code is delivered through the same mailbox
that can reset the password; it was decided the same day: an email code may back up another
second factor but never stand alone. **D5–D10, D12 and D13** were proposed as defaults and
confirmed unchanged in the clarification session below.

## Clarifications

### Session 2026-10-23

- Q: How long should a self-service recovery wait before it removes the second factor, given the
  owner may only hear about it by email? (D12) → A: 7 days, with a second announcement 24 hours
  before it takes effect; a password change or reset during the wait does not cancel it.
- Q: When a user turns on, replaces, or removes a second factor, what should happen to their other
  signed-in sessions? (D5) → A: Every other session ends; the session that made the change stays.
- Q: Should any action outside account security require a session that was signed in with a second
  factor? (D6) → A: None in this specification; revisit when Spec 006 brings customer data.
- Q: Before enrolling, replacing, removing a factor, or regenerating recovery codes, what must a
  signed-in user re-confirm? (D7) → A: The password, plus a current second factor if one is
  enrolled, within the last 5 minutes.
- Q: Accept the remaining defaults as proposed: one active factor of each kind (D8), a 5-minute
  pending sign-in (D9), 10 recovery codes with a warning at 3 left (D10), and removing email codes
  with the last authenticator or SMS factor after a confirmation (D13)? → A: Yes, all four.
- Q: May a sent email or SMS code sit encrypted in the outgoing message until it is delivered, given
  FR-005 says codes are stored only in an unrecoverable form? (FR-005, raised by plan research R7)
  → A: Yes, as reset links are. The code stops working after 5 minutes in all cases; its encrypted
  message is erased at expiry while workers run, or at the first worker pass after an outage.
  FR-005 reworded to say so (first as an unconditional 5-minute erase, then qualified the same day
  once research R7 showed erasure needs a running worker).

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Turn on a second factor and be asked for it at sign-in (Priority: P1)

A penetration tester signs in, opens their security settings, and adds a second factor: an
authenticator app, codes by email, or codes by SMS to a phone number they give (D1). For an
authenticator, the product shows what to register in the app; for email or SMS, it sends a code.
It asks for that code to prove the factor works, and only then turns the second factor on. It shows them a set of single-use
recovery codes, once, and asks them to store them. From then on, every sign-in asks for a current
code after the password, and no session exists until both have been given.

**Why this priority**: This is the protection itself. Without it nothing else in the specification
has anything to recover or manage. It is also the smallest slice that changes what a stolen
password is worth.

**Independent Test**: Enroll an account, sign out, and sign in: the password alone yields no
session, the password followed by a valid code does, and the session records both factors. Delivers
the full protection for that account with nothing else in this specification built.

**Acceptance Scenarios**:

1. **Given** a signed-in user with no second factor, **When** they start enrollment, **Then** they
   are shown what their authenticator needs, and the second factor is **not** yet active.
2. **Given** enrollment in progress, **When** the user enters a valid current code, **Then** the
   second factor becomes active, recovery codes are shown once, a security email is sent, and an
   audit entry is written.
3. **Given** enrollment in progress, **When** the user enters a wrong code or abandons the screen,
   **Then** the second factor stays inactive and sign-in is unchanged.
4. **Given** an account with an active second factor, **When** the correct password is given,
   **Then** no session is issued and the user is asked for their second factor.
5. **Given** that challenge, **When** a valid current code is given in time, **Then** a session is
   issued that records both the password and the second factor.
6. **Given** that challenge, **When** the code is wrong, expired, or already used, **Then** no
   session is issued and the failure is recorded.
7. **Given** an account with no second factor, **When** the user signs in, **Then** sign-in behaves
   exactly as it does today. A second factor is optional (D2).
8. **Given** an account whose second factor is email or SMS codes, **When** the correct password is
   given, **Then** a code is sent to the enrolled address or number and the user is asked for it;
   nothing is sent before the password has been accepted.
9. **Given** that challenge, **When** the user asks for the code again, **Then** a new code is sent
   and every earlier code for that pending sign-in stops working, up to the sending limit (FR-030).

---

### User Story 2 — Get back in after losing the second factor (Priority: P2)

A bug bounty hunter's phone is lost. At the second-factor step they choose to use a recovery code
instead, type one of the codes they saved at enrollment, and are signed in. That code never works
again. Settings tells them how many codes remain, and they can generate a fresh set, which voids
the old one. Someone who has lost every enrolled factor and every recovery code starts recovery from the
sign-in screen with their password. The product announces it and waits (D12); if nobody cancels it,
the second factor is removed and they sign in with the password, then enroll again (D3).

**Why this priority**: A second factor without recovery locks out its own users, and users who
fear lockout do not enroll. It follows P1 because it depends on enrollment existing.

**Independent Test**: Enroll, save the codes, sign in with one code instead of the authenticator,
confirm that the same code is then refused, and regenerate the set, confirming that every earlier
code is refused afterwards. Separately, start recovery on an enrolled account, confirm nothing
changes during the waiting period, that a signed-in session can cancel it, and that an uncancelled
recovery removes the factor when the period ends.

**Acceptance Scenarios**:

1. **Given** the second-factor challenge, **When** the user gives an unused recovery code, **Then**
   a session is issued recording a recovery code as the second factor, that code is spent, a
   security email is sent, and an audit entry is written.
2. **Given** a recovery code already used, **When** it is given again, **Then** it is refused as
   any wrong code is.
3. **Given** a signed-in user, **When** they regenerate recovery codes after confirming a current
   second factor within the last 5 minutes (D7), **Then** a new set is shown once and every code in
   the previous set stops working.
4. **Given** a user with 3 or fewer unused codes left (D10), **When** they sign in, **Then** they are told
   how many remain and how to generate more.
5. **Given** an enrolled account, **When** someone gives the correct password and starts recovery,
   **Then** no session is issued, nothing about the account's factors changes yet, and the recovery
   is announced on every channel FR-035 names.
6. **Given** a recovery in its waiting period, **When** the user signs in with a second factor or
   cancels from an existing session or from the announcement, **Then** the recovery ends and the
   factors are unchanged.
7. **Given** a recovery whose waiting period has ended uncancelled, **When** the user signs in with
   the password, **Then** every second factor and recovery code on the account has been removed,
   every session was ended when it completed, and the user is offered enrollment.

---

### User Story 3 — Manage the second factor and see what it protects (Priority: P3)

A user replaces their authenticator when they change phones, or turns the second factor off. Either
change needs a current second factor first, not just the open session. Their active-sessions list
shows how each session was established, and their security activity shows every second-factor
event.

**Why this priority**: Users can be protected and recover without it, but replacing a device
should not require turning protection off, and a user cannot judge their sessions without seeing
which ones skipped the second factor.

**Independent Test**: With an enrolled account, replace the authenticator (the old one stops
working and the new one works), remove the second factor (sign-in returns to password-only), and
confirm that each change produced an audit entry, a security email, and a visible activity row.

**Acceptance Scenarios**:

1. **Given** an enrolled user, **When** they replace their authenticator, **Then** the new one is
   proved with a code before it replaces the old one, and the old one stops working at that moment.
2. **Given** an enrolled user, **When** they ask to remove the second factor, **Then** they must
   give a current second factor first; removal then takes effect, a security email is sent, other
   every other session ends (D5), and an audit entry is written. Removal is allowed because a second
   factor is optional (D2).
3. **Given** a session established with the password alone, **When** the user views active sessions,
   **Then** that session is visibly distinguishable from one established with both factors.
4. **Given** any second-factor event, **When** the user views security activity, **Then** the event
   is listed with its time and the device it came from.

---

### Edge Cases

- **Password accepted, second factor never given**: the half-completed sign-in grants nothing,
  expires on its own (FR-008), and cannot be resumed from another device or after it expires.
- **The same code twice**: a code accepted once is refused if given again, even inside the period
  in which it would otherwise be valid, so an observed code cannot be replayed (FR-010).
- **Clock drift**: a user whose authenticator is slightly out of step with the server is still
  accepted within a small tolerance, and refused beyond it (FR-011).
- **Guessing codes with a stolen password**: second-factor failures are throttled and the user is
  told (FR-012, FR-013). The throttle answers the same way whether or not the guess was right.
- **Password reset on an enrolled account**: completing a reset ends every session (Spec 001
  FR-009), **does not remove the second factor**, and does not sign anyone in. The next sign-in
  asks for the second factor (FR-016).
- **Password change on an enrolled account**: unchanged from Spec 001 FR-026. The second factor
  stays.
- **Enrollment started in two tabs**: only the enrollment that is proved first becomes active; the
  other cannot then replace it without the replace flow (US3).
- **Enrollment abandoned**: an unproved enrollment never protects the account and never blocks
  sign-in, and it expires.
- **A session refreshed after its account enrolls**: rotation preserves what the session recorded;
  a password-only session does not become a two-factor one by refreshing (FR-019).
- **Sessions that existed before enrollment**: they end when the second factor becomes active,
  except the one that enrolled it (D5).
- **Every enrolled factor lost and every recovery code spent**: the user starts delayed recovery
  (D3, FR-033 to FR-037). Nobody, including the product's operators, can shorten the wait or remove
  the factor for them.
- **Recovery started by an attacker who has the password**: the owner is told on every channel
  FR-035 names and has the whole waiting period to cancel. If the attacker also controls the
  mailbox, the email announcement alone does not protect the owner; see D3's consequences.
- **Recovery started twice**: a second request while one is pending does not restart or shorten
  the wait.
- **Password changed or reset during a recovery's waiting period**: the recovery continues (D12).
  Only FR-036's three actions cancel it, so someone who has reset the password cannot pass for the
  owner.
- **Accounts that never enroll**: sign in with the password alone, as today (D2).
- **An email or SMS code that never arrives**: the user can ask for another, up to the sending
  limit (FR-030), or use a recovery code. A delivery failure never falls back to issuing a session.
- **A phone number that changes hands**: a number enrolled for SMS codes can be reassigned by the
  carrier. Codes then go to whoever holds the number. Mitigated only by the user replacing the
  factor (US3); this is one of the reasons SMS is the weakest of the three kinds.
- **Several kinds enrolled**: any one active factor satisfies the challenge; the user picks which
  (D8).
- **Email chosen first**: a user with no authenticator or SMS factor who tries to enroll email codes
  is told to enroll one of those first (FR-032).
- **The last non-email factor removed**: the email factor goes with it, after a confirmation that
  says so (FR-038, D13); the account returns to the password alone.

## Requirements *(mandatory)*

### Functional Requirements

**Enrollment**

- **FR-001**: Users MUST be able to add a second factor to their own account from their security
  settings while signed in. Three kinds are in scope (D1): codes from an authenticator app, codes
  sent to the registered email address, and codes sent by SMS to a phone number the user gives.
- **FR-002**: A second factor MUST NOT become active until the user has proved it works by
  presenting a valid code from it. An unproved enrollment MUST expire and MUST NOT affect sign-in.
- **FR-003**: Starting enrollment, and every change to an active second factor, MUST require that
  the user is signed in **and** has given their password, plus a current second factor if one is
  active, within the last 5 minutes (D7). An open session alone is not enough.
- **FR-004**: When a second factor becomes active, the system MUST issue a set of single-use
  ten recovery codes (D10), show them to the user **exactly once**, and offer a way to copy
  or save them. The system MUST NOT be able to show the same codes again afterwards.
- **FR-005**: The shared secret behind an authenticator MUST be stored encrypted (constitution,
  *Transport & storage*). Recovery codes, and the record against which a sent email or SMS code
  is checked, MUST be stored only in a form from which the codes cannot be recovered. A sent code
  MUST stop working 5 minutes after it is sent, in all cases. The one exception to unrecoverable
  storage is the outgoing message itself: until it is delivered, it MAY hold the code, encrypted,
  as password-reset links already are. It MUST be erased when it is delivered or when the code
  expires, whichever comes first, while background workers are running; after a worker outage, it
  MUST be erased at the first worker pass. None of these codes may appear in logs, error
  messages, or audit metadata (Spec 001 FR-032); an email or SMS carries only the one code it was
  sent to deliver.

**Verification at sign-in**

- **FR-006**: For an account with an active second factor, a correct password MUST NOT produce a
  session. It MUST produce only a short-lived pending sign-in that can be completed with a second
  factor and is good for nothing else.
- **FR-007**: A session MUST be issued only after both the password and a valid second factor have
  been given for the same pending sign-in, and that session MUST record every factor that was
  satisfied (Spec 001 FR-035).
- **FR-008**: A pending sign-in MUST expire 5 minutes after the password is accepted, or at once
  when it is completed or the throttle trips (D9). It MUST be usable from the client that started it only, MUST be
  completable at most once, and MUST grant access to nothing.
- **FR-009**: Every path that issues a session MUST enforce FR-006 and FR-007. Today those paths are
  sign-in and refresh; any path added later inherits the requirement. There MUST be no path that
  issues a session for an enrolled account on the password alone.
- **FR-010**: A code MUST be accepted at most once. A code that has been accepted MUST be refused if
  presented again, including within its validity period.
- **FR-011**: Code verification MUST tolerate a small, bounded clock difference between the user's
  authenticator and the server, and MUST refuse codes outside that tolerance.
- **FR-012**: Failed second-factor attempts MUST be throttled per account and per source on the same
  terms as failed passwords (Spec 001 FR-010: five failures in fifteen minutes), MUST be recorded,
  and the throttle MUST be checked before the code is, so that a correct code cannot get through a
  tripped throttle.
- **FR-013**: When the second-factor throttle trips, the user MUST be notified at their registered
  address. A correct password followed by repeated wrong codes means someone has the password.
- **FR-014**: The response to a wrong, expired, or replayed code MUST be the same, so that it does
  not reveal which of the three occurred.
- **FR-015**: The second-factor step MUST offer a recovery code as an alternative to the
  authenticator. A recovery code MUST be single-use, and using one MUST notify the user and be
  audited.

**Recovery**

- **FR-016**: Completing a password reset MUST NOT remove, bypass, or weaken the second factor. A
  reset ends every session (Spec 001 FR-009) and issues none; the next sign-in MUST ask for the
  second factor.
- **FR-017**: Users MUST be able to see how many unused recovery codes remain and to generate a new
  set, which MUST void every code in the previous set at the moment the new set is issued.
- **FR-018**: An account whose holder has lost every enrolled factor and every recovery code MUST be
  recoverable by the user themself through delayed recovery (D3, FR-033 to FR-037), and through no
  other path. No operator may remove or bypass a second factor.
- **FR-028**: Before a second factor becomes active, the user MUST be told that recovery codes are
  the immediate way back in, and that without them recovery takes 7 days (D12).
- **FR-033**: Delayed recovery MUST be started only from the sign-in flow, only after the correct
  password has been given, and MUST NOT issue a session or change the account's factors when it
  starts.
- **FR-034**: A recovery MUST wait 7 days before taking effect (D12). Nothing may shorten it,
  starting a second recovery while one is pending MUST NOT restart or shorten it, and a password
  change or reset during the wait MUST NOT cancel it.
- **FR-035**: Starting a recovery MUST be announced at once, and again 24 hours before it takes
  effect, to the registered email address, to every enrolled phone number, and as a notice on every
  active session. Each announcement MUST say how to cancel it.
- **FR-036**: The recovery MUST be cancelled by any successful sign-in that uses a second factor, by
  an explicit cancel from any active session, or by the cancel link in an announcement. Cancelling
  MUST NOT require the password, so that the owner can stop a recovery started by someone who has
  it.
- **FR-037**: When a recovery takes effect, every second factor and every recovery code on the
  account MUST be removed and every session MUST be ended. The next sign-in uses the password alone
  and offers enrollment. Each step MUST be audited, and the user MUST be notified when it completes.

**Session behavior**

- **FR-019**: Refreshing a session MUST preserve the factors it records and MUST NOT add any. A
  session established with the password alone stays a password-only session until it ends.
- **FR-020**: When a second factor becomes active, every other session for the account MUST end
  (D5). The session that performed the enrollment MUST stay signed in (consistent with Spec 001
  FR-026).
- **FR-021**: When a second factor is removed or replaced, every other session for the account MUST
  end, the session that made the change MUST stay signed in (D5), and any pending sign-ins that were
  waiting on the old factor MUST end.
- **FR-022**: The active-sessions view (Spec 001 FR-027) MUST show, for each session, whether it was
  established with a second factor and which kind.

**Notification and visibility**

- **FR-023**: The system MUST send a security email to the registered address when a second factor
  is added, replaced, or removed, when a recovery code is used, when recovery codes are
  regenerated, and when the second-factor throttle trips. Each email MUST be sent only once the
  change it describes has committed (Spec 004 US6) and MUST contain no code, secret, or link that
  completes any of these actions.
- **FR-024**: The security-activity view (Spec 001 FR-028) MUST list every event in FR-023 and every
  failed second-factor attempt.
- **FR-025**: User-facing messages on the second-factor screens MUST say what to do next (Spec 001
  FR-034), including how to use a recovery code and where to find more.

**Scope gates that depend on decisions**

- **FR-026**: A second factor MUST be optional for each user (D2). An account without one MUST
  keep signing in with the password alone, and no prompt to enroll may block sign-in.
- **FR-027**: No action beyond managing account security MAY require a session established with a
  second factor in this specification (D6). Requiring one for grants, evidence, or scans is left
  for when Spec 006 introduces customer data.

**Email and SMS codes**

- **FR-029**: An emailed or texted code MUST be sent only after the password has been accepted for a
  pending sign-in, or during enrollment, and MUST stop working when that pending sign-in or
  enrollment ends, or when a newer code is sent for it.
- **FR-030**: Sending codes MUST be limited per account and per source, so that the challenge cannot
  be used to flood a mailbox or phone, or to run up SMS cost. Hitting the limit MUST be recorded.
- **FR-031**: SMS enrollment MUST prove the phone number by a code sent to it (FR-002). The phone
  number is personal data: it MUST be shown to the user only in part (for example, its last
  digits), and MUST NOT appear in logs or audit metadata.
- **FR-032**: An email code MUST NOT be an account's only active second factor (D11). It MAY be
  enrolled only while an authenticator or an SMS factor is active on the account, and the
  enrollment screen MUST say why.
- **FR-038**: An account MUST never be left with an email code as its only active factor. Removing
  the last authenticator or SMS factor while an email factor is active MUST remove the email factor
  in the same step, after the user has been told and has confirmed (D13). Replacing the last one
  (US3) MUST NOT, because the account is never without it.

### Constitution-Mandated Requirements

- **CR-Tenancy**: Second-factor enrollments, enrolled phone numbers, recovery codes, sent codes,
  and pending sign-ins belong to one user
  in one organization and carry that organization. Every table holding them is row-level-security
  forced like every other tenant table (Principle III), and the cross-tenant suite covers every new
  route. A pending sign-in is necessarily read before a tenant context exists from a session, so it
  needs the same treatment refresh already has: a tenant hint carried with it, never a lookup by
  value across organizations (Spec 001 research R2). How that is done is a plan decision; that it
  must hold is not.
- **CR-Authorization**: Only the user may enroll, replace, remove, regenerate, or view the status of
  their own second factor; there is one role in this specification (Spec 001), and no
  administrator path exists to do any of these on another user's behalf. Recovery (D3) is
  self-service, so it needs no operator role either. Cancelling a recovery is the one action that
  does not require the password (FR-036); it can only preserve the second factor, never remove it.
  A request naming another user's factor answers exactly as one naming a factor that does not
  exist (Spec 001 FR-012).
- **CR-Scanning**: N/A, because this specification sends no traffic to any target. D6 confirmed
  that scan dispatch does not require a two-factor session here; requiring one later would gate
  scanning without changing how it is authorized.
- **CR-Audit**: Append-only entries for: second factor enrollment started, activated, replaced,
  and removed (with its kind); second-factor success and failure at sign-in; second-factor throttle
  tripped; code-sending limit reached; recovery code used; recovery codes regenerated; sessions
  ended because of a factor change; and delayed recovery started, announced, cancelled (and by
  what), and completed. No entry carries a code, a secret, or a phone number.
- **CR-AI**: N/A, because this specification makes no model calls.

### Key Entities

- **Second factor**: one active factor belonging to one user: its kind (authenticator app, email
  code, or SMS code), when it was proved, and when it was last used. An authenticator holds its
  secret, encrypted; an SMS factor holds its phone number. At most one per kind per user is active
  (D8).
- **Sent code**: a code delivered by email or SMS for one enrollment or one pending sign-in.
  Short-lived, single-use, and replaced by any newer code for the same purpose.
- **Recovery request**: a delayed recovery for one account: when it was started and from where,
  when it takes effect, and whether it was cancelled, and by what. At most one is pending per
  account.
- **Pending enrollment**: a second factor that has been started but not yet proved. Expires;
  never protects the account.
- **Recovery code set**: the single-use codes issued at activation or regeneration. Each code is
  either unused or spent, and the set as a whole is replaced, never edited.
- **Pending sign-in**: the state between a correct password and a valid second factor. Short-lived,
  single-use, bound to the client that started it, and good for nothing except completing sign-in.
- **Session** *(existing, Spec 001)*: already records the factors satisfied when it was issued. This
  specification is the first to record more than `password`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can enroll a second factor, from opening security settings to having saved their
  recovery codes, in under 3 minutes.
- **SC-002**: Signing in with a second factor takes an enrolled user no more than 20 seconds longer
  than signing in with a password alone.
- **SC-003**: For an enrolled account, **zero** sessions can be obtained with the password alone,
  checked against every session-issuing path, including after a password reset and after refresh.
- **SC-004**: **100%** of sessions issued after this specification ships record every factor
  satisfied when they were issued, and none records a factor that was not.
- **SC-005**: A code or recovery code that has been accepted once is refused on every later attempt,
  in 100% of tests.
- **SC-006**: A user who has kept their recovery codes and lost their authenticator can sign in and
  enroll a replacement in under 5 minutes, without contacting anyone.
- **SC-007**: Every event listed in FR-023 produces exactly one audit entry and exactly one security
  email, and none of them contains a code, a secret, or a usable link.
- **SC-008**: A correct password followed by wrong codes trips the throttle and notifies the user
  by the fifth consecutive failure.
- **SC-009**: 95% of emailed or texted codes reach the user within 60 seconds of being requested.
- **SC-010**: In 100% of tests, a recovery takes effect no earlier than its waiting period, and a
  cancelled recovery never takes effect.
- **SC-011**: Every recovery start reaches the owner on every channel FR-035 names, and each
  announcement carries a working cancel, in 100% of tests.

## Decisions

### Decided by the product owner, 2026-10-23

- **D1. Which kinds of second factor ship: an authenticator app, email codes, and SMS codes.**
  Security keys and passkeys are out of scope. Consequences recorded rather than resolved:
  - Email is also the channel that resets the password (Spec 001 FR-011), which raises D11.
  - SMS needs a paid delivery provider, a new external dependency, and is exposed to SIM swap
    and to number reassignment. The specification does not rank SMS below the other kinds, but
    the edge cases name the risk.
  - Codes that are sent, unlike an authenticator's, cost money and can be used to flood someone,
    so sending is limited (FR-030).
- **D2. Optional per user.** An account without a second factor keeps signing in with the password
  alone (FR-026). D6, confirmed, keeps that true: no action beyond account security requires a
  two-factor session.
- **D3. Lost every factor and every recovery code: recoverable, by delayed self-service.**
  First answered "unrecoverable" and changed the same day. The user starts recovery with their
  password; it is announced and takes effect only after a waiting period nobody can shorten, and
  any sign-in with a second factor, or a cancel from a session or an announcement, stops it
  (FR-033 to FR-037). There is no support process and no operator path. Consequences recorded
  rather than resolved:
  - **The mailbox is again the weak point.** Someone who controls the mailbox can reset the
    password (Spec 001 FR-011), start recovery, and delete the announcement. What still protects
    the owner is the announcement on enrolled phones and on active sessions (FR-035), and the
    length of the wait. An owner with no active session and no enrolled phone hears only through
    the mailbox. D11 narrows this, since every enrolled account now has an authenticator or a
    phone, but an authenticator receives nothing, so an owner protected by an authenticator alone
    is still reached only by email and by their sessions. The owner accepted that exposure in
    confirming D12's 7-day wait.
  - With email or SMS codes enrolled, a lost authenticator is not a lost account while those are
    reachable; delayed recovery is for when every enrolled kind is gone.
- **D11. An email code is never the only second factor.** It may be enrolled only alongside an
  authenticator or an SMS factor (FR-032), which keeps email codes useful as a backup without
  letting the mailbox that resets the password be the whole protection. The other options were to
  allow email alone with a warning, or to require a non-email factor for a password reset on an
  account with an email factor. FR-038 follows from it, and D13 settles how it behaves.

### Proposed as defaults, confirmed 2026-10-23 in `/speckit-clarify`

- ~~**D4. The registered email is never a second factor.**~~ **Withdrawn by D1**, which puts email
  codes in scope. The concern it was answering was settled by D11.
- **D5. Other sessions when factors change.** **Confirmed:** When a second factor is activated, replaced,
  or removed, every **other** session for the account is ended and the session that made the change
  survives, mirroring a password change (Spec 001 FR-026). Rejected alternative: leave existing sessions to
  expire on their own (at most 30 days, the absolute cap), which keeps password-only sessions alive
  after the user has asked for stronger protection.
- **D6. Actions that require a two-factor session.** **Confirmed:** None beyond account security
  management in this specification. Recording an authorization grant, attaching evidence, and
  dispatching a scan are the obvious candidates for requiring one later, especially once Spec 006
  produces customer data, and this would make D2 matter less. Rejected alternative: require a two-factor
  session for those actions now.
- **D7. Recent confirmation for security changes.** **Confirmed:** Enrolling, replacing, removing, and
  regenerating require the user to have given their password **and**, if enrolled, a current
  second factor within the last 5 minutes, even inside an existing session.
- **D8. How many second factors per account.** **Confirmed:** At most one active factor of each kind
  (one authenticator, one email, one phone number), with replacement (US3) instead of a second of
  the same kind. A user may enroll more than one kind, and any active one satisfies the challenge.
  Revised after D1, which made more than one kind possible.
- **D9. Pending sign-in lifetime.** **Confirmed:** 5 minutes, and it ends at its first completion or at
  the throttle.
- **D10. Recovery codes.** **Confirmed:** 10 codes per set; warn at sign-in when 3 or fewer remain.
- **D12. The recovery waiting period, and a password change during it.** **Confirmed:** 7 days, with
  the second announcement 24 hours before it takes effect. A password change or reset during the
  wait does **not** cancel it (otherwise an attacker who reset the password could not be told
  apart from the owner); only FR-036's three actions do. Shorter waits get users back sooner and
  give an owner who is travelling less time to notice.
- **D13. Removing the last non-email factor.** **Confirmed:** The email factor is removed with it, after
  a confirmation that says so (FR-038), because D11 forbids leaving email alone. Rejected alternative: refuse
  the removal until the user removes the email factor themself, which is the same outcome in two
  steps.

## Assumptions

- **Personas**: the two in `PRODUCT.md`, a consultant and a bug bounty hunter, both technical and
  both expected to own an authenticator app. Email and SMS codes are there for users who will not
  install one, or as a backup to one.
- **Single-member organizations**: every organization has exactly one user until Spec 011, so there
  is no organization-wide MFA policy, administrator reset, or enforcement report in this
  specification.
- **Remembered devices are out of scope**: no "trust this browser for 30 days". Every sign-in asks
  for the second factor. Revisit only with evidence that it is needed.
- **Sign-in without a second factor stays possible for accounts that never enrolled** (D2).
- **The throttle reuses Spec 001's terms** (five failures in fifteen minutes, per account and per
  source) instead of inventing new ones, so that a stolen password buys the same few guesses at the
  second factor that it would at the password.
- **Revealing that a password was correct is accepted**: an attacker who reaches the second-factor
  step learns the password is right. This is inherent to multi-step sign-in. It is mitigated by the
  throttle and by notifying the user (FR-013), and does not reveal whether an *account* exists,
  which Spec 001 FR-006 protects.
- **Encryption key management** for second-factor secrets is a plan decision. The requirement here
  is only that the secrets are encrypted at rest and never logged.
- **Single sign-on and SCIM** remain Spec 013 and are out of scope. Nothing here may preclude them.

## Dependencies

- Spec 001: the session model (FR-008, FR-035, `auth_factors`), the sign-in throttle (FR-010),
  password change and reset (FR-009, FR-011, FR-026), active sessions and security activity
  (FR-027, FR-028), and the log-redaction rule (FR-032).
- Spec 004 US6: the outbox that sends account emails only after their change commits. The emails in
  FR-023 are new kinds of the same message.
- Spec 002: the design system and its primitives for the new screens.
- **An SMS delivery provider** (new, external, paid). Choosing it is a plan decision; it must be
  observable and retryable like email delivery (Spec 001 Assumptions), and faked in tests
  (constitution, Principle IV).
- Must ship before Spec 006 introduces customer data (`plan.md`, Phase 5).

## Out of Scope

- The recon pipeline and anything that produces customer data — Spec 006.
- Organization-wide MFA policy, administrator-initiated resets, and enforcement reporting — need
  multi-member organizations, Spec 011.
- Single sign-on, SCIM, and delegating the second factor to an identity provider — Spec 013.
- Remembered or trusted devices.
- Security keys and passkeys (D1).
- Operator-assisted recovery, and any recovery faster than the waiting period (D3).
