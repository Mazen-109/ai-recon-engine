# Feature Specification: Scan Engine

**Feature Branch**: `004-scan-engine`

**Created**: 2026-10-17

**Status**: Draft

**Input**: User description: "Spec 004 - Scan Engine (roadmap Phase 4, Recon Orchestration). Build the workflow and job-lifecycle foundation that coordinates authorized reconnaissance work. It consumes Spec 003's target eligibility decision (authorization grants, denylist/exclusions, retired targets, lapsed grants) and does not redefine it: a scan can only be created for, and can only keep running against, a target that Spec 003 deems eligible at the time of each check. Features: create a scan against an eligible target within a project; a durable scan queue; a worker system that executes jobs asynchronously outside the request; a scan lifecycle with explicit, observable state transitions (e.g. queued, running, succeeded, failed, cancelled); status tracking visible to users; retry of failed jobs; cancel a running or queued scan; scan history per target and project; correlation IDs and audit context carried across asynchronous jobs so every job action is attributable to the user, organization and request that caused it. Tenant isolation (RLS, cross-tenant suite) applies to every new table and route. This spec does not run real scanner tools (subfinder, httpx, nuclei etc. are Spec 005); the work a job performs here is a placeholder/no-op step sufficient to prove the lifecycle. The queue should be built as a transactional outbox, so a job (or a message, per research.md R7 from Spec 001, where email dispatch was deferred to "a queue Spec 004 supplies") exists if and only if the transaction that creates it commits. Deliverable: users can launch authorized reconnaissance jobs that execute asynchronously with observable state transitions."

## Overview

A **scan** is one request, by one user, to perform reconnaissance against one target, carried from
the moment it is asked for to a terminal outcome. This specification builds everything about a scan
*except the reconnaissance itself*: who may ask for one, what must be true before it is queued and
while it runs, how it moves between states, how it is stopped, retried, and remembered, and how
every step of it stays attributable to the person and organization that caused it.

The reconnaissance tools arrive in Spec 006. Until then a scan performs one deliberately small
**preflight step** (FR-020) — re-checking eligibility and the denylist against what the target
resolves to *now* — which is real work, sends no traffic to the target, and is the step Spec 006's
tools will run after. That keeps Principle I honest: what ships here is exercisable end to end, and
nothing in it exists only for a future specification's sake.

### What this specification consumes and does not redefine

Spec 003 owns the answer to *"may traffic-generating reconnaissance be sent to this host?"* (its
FR-027 to FR-029). This specification **asks that question** — at creation, at dispatch, and before
every step — and **obeys the answer**. It never computes eligibility itself, never caches a yes past
the step it was asked for, and never offers a way around a no. Where Spec 003 says the denylist
must be re-applied at dispatch (its CR-Scanning), this specification is where that happens.

### A scan exists if and only if the request that created it succeeded

The queue is a **transactional outbox**: the scan record and the instruction to run it are written
in the same transaction, and nothing is handed to a worker until that transaction commits. A
request that fails leaves neither behind; a request that succeeds cannot lose its job. The same
mechanism carries the account emails that Spec 001 sends inline today (Spec 001 research R7, and the
project log's open item *"Emails are dispatched before the transaction that makes them true
commits"*), so a confirmation or reset link is sent if and only if the token it names was stored.

## Clarifications

### Session 2026-10-17

- Q: When a target or project with scan history is permanently deleted, what happens to its scans? → A: Active scans are stopped and the scan records are deleted; their audit entries, which carry the authorization basis and correlation ID, remain.
- Q: Does a scan stopped for lost eligibility, the denylist, or a changed target end Failed, or in a state of its own? → A: A separate terminal state, **Blocked**, never retried automatically and counted apart from failures.
- Q: Does moving the three account emails onto the outbox belong in this specification? → A: Yes; US6 stays, with test-first and security review because it touches the authentication path.
- Q: What happens to a queued or running scan when its target's value is edited? → A: It ends Blocked as *target changed* before its next step; the edit is not refused, and labels or notes edits do not count.
- Q: How many active scans may one target have? → A: One; a second request is refused and names the active scan, and the user interface does not offer to start one while it is active.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Launch a scan against an eligible target and watch it finish (Priority: P1)

From a target's page, a user starts a scan. The scan appears at once as **Queued**, moves to
**Running** when a worker picks it up, and ends as **Succeeded** — each change visible on the page
without the user reloading it. The scan's page shows when each transition happened, which
authorization basis allowed it, and who started it.

**Why this priority**: This is the deliverable. Every other story — refusal, cancellation, retry,
history — is about a scan that this story has already created. Without it nothing else in the
specification can be exercised.

**Independent Test**: With one target made eligible through Spec 003 (a verified domain or a grant
covering an address), start a scan and observe it pass through Queued and Running to Succeeded,
with the transitions recorded in order and the basis named on the scan.

**Acceptance Scenarios**:

1. **Given** an eligible target, **When** the user starts a scan, **Then** a scan is created in the
   **Queued** state, the response returns before any work is performed, and the scan names the
   target, the project, the user who started it, and the authorization basis that made it eligible.
2. **Given** a queued scan and an available worker, **When** the worker takes the scan, **Then** it
   becomes **Running**, and the time it was taken is recorded.
3. **Given** a running scan whose preflight step completes, **When** the step reports success,
   **Then** the scan becomes **Succeeded** with a completion time, and no further transitions occur.
4. **Given** a user viewing a scan's page, **When** the scan changes state, **Then** the page shows
   the new state within the bound in SC-003 without a manual reload.
5. **Given** a scan in any state, **When** the user opens it, **Then** they see its full ordered list
   of transitions, each with a time and, where one applies, a reason.
6. **Given** the request that creates a scan fails after the scan was written but before it
   committed, **When** the system recovers, **Then** no scan exists and no worker ever runs one.

---

### User Story 2 - Be refused, with a reason, when a target may not be scanned (Priority: P1)

A user tries to scan a target that has no authorization basis, whose grant has lapsed, that sits
in an archived project, or that the denylist covers. The scan is refused before it is created, and
the refusal names the reason Spec 003's eligibility answer gave. If a target loses eligibility
while its scan is queued or running — a grant expires, the user retires the target, the domain now
resolves into reserved space — the scan stops before its next step and records why.

**Why this priority**: Equal to US1, and inseparable from it. Principle II is non-negotiable: a scan
engine that launches before it refuses is a scan engine that has already sent traffic it should
not have. US1 and US2 ship together or not at all.

**Independent Test**: Attempt a scan against a target carrying only an attestation and confirm the
refusal names the missing basis. Then start a scan on an eligible target, revoke its grant while
the scan is queued, and confirm the scan ends without running its step, with the revocation named.

**Acceptance Scenarios**:

1. **Given** a target with no authorization basis, **When** the user starts a scan, **Then** no scan
   is created, and the refusal states the reason from the eligibility answer.
2. **Given** a target whose grant has expired or been revoked, **When** the user starts a scan,
   **Then** it is refused and the refusal names the grant and whether it expired or was revoked.
3. **Given** a target that is retired, or in an archived project, **When** the user starts a scan,
   **Then** it is refused with that reason.
4. **Given** a queued scan, **When** its target loses eligibility before a worker takes it, **Then**
   the scan ends **Blocked** with the reason *target no longer eligible* and the eligibility answer's
   own reason attached, and its preflight step never runs.
5. **Given** a running scan, **When** its target loses eligibility, **Then** the scan performs no
   further step and ends **Blocked** with that reason.
6. **Given** a domain target that is eligible but now resolves to an address on the reserved or
   critical-infrastructure denylist, **When** the scan's preflight step runs, **Then** the scan ends
   **Blocked** with the denylist named, regardless of the target's authorization basis.
7. **Given** a refused or ineligibility-failed scan, **When** an operator inspects the audit log,
   **Then** the refusal is recorded with the actor, organization, target, and the reason.

---

### User Story 3 - Stop a scan (Priority: P2)

A user who started a scan by mistake, or against the wrong target, cancels it. A queued scan is
cancelled immediately. A running scan is asked to stop, shows **Cancelling** while it does, and ends
**Cancelled** at the next point the worker can stop safely.

**Why this priority**: Principle V requires every scan to be cancellable, and a user who can launch
traffic must be able to stop it. P2 rather than P1 only because the P1 stories are demonstrable
without it; it ships before anything in Spec 006 can generate traffic.

**Independent Test**: Cancel a queued scan and confirm it never runs. Start a scan whose preflight
step is held open by a test control, cancel it, and confirm it passes through Cancelling to
Cancelled and performs no step after the request.

**Acceptance Scenarios**:

1. **Given** a queued scan, **When** the user cancels it, **Then** it becomes **Cancelled**
   immediately and no worker runs it, including a worker that had already received it.
2. **Given** a running scan, **When** the user cancels it, **Then** it becomes **Cancelling** at once
   and **Cancelled** within the bound in SC-005, and no step begins after the request was accepted.
3. **Given** a scan in a terminal state, **When** the user tries to cancel it, **Then** the request
   is refused as a conflict and the scan is unchanged.
4. **Given** two cancellation requests for one scan, **When** both arrive, **Then** the scan is
   cancelled once and the second request is answered without error or a second audit entry.
5. **Given** a cancelled scan, **When** the user opens it, **Then** it names who cancelled it and when.

---

### User Story 4 - Survive failure: automatic retries, a final failure, and a user retry (Priority: P2)

A worker crashes mid-scan, or the preflight step hits a transient failure such as a resolver
timeout. The engine retries on its own, a bounded number of times with growing waits, and either
succeeds or ends the scan **Failed** with a machine-readable reason. A user looking at a failed scan
can retry it, which starts a new scan linked to the one that failed.

**Why this priority**: Principle V makes bounded retries and a terminal failure state mandatory, and
at-least-once delivery means a lost worker is the normal case, not the exceptional one. P2 because
US1's happy path is demonstrable without it.

**Independent Test**: Force the preflight step to fail transiently twice and then succeed; confirm
two retries are recorded and the scan succeeds. Force it to fail permanently; confirm the scan ends
Failed after the retry ceiling, then retry it from the page and confirm a linked new scan.

**Acceptance Scenarios**:

1. **Given** a preflight step that fails with a transient error, **When** retries remain, **Then**
   the attempt is recorded and the scan is attempted again after a wait longer than the last.
2. **Given** a scan that has exhausted its automatic retries, **When** the last attempt fails,
   **Then** the scan ends **Failed** with the last failure's reason, and is never attempted again
   automatically.
3. **Given** a scan that is Blocked or Cancelled, **When** that happens, **Then** no automatic
   retry is made.
4. **Given** a worker that stops responding while a scan is running, **When** its hold on the scan
   lapses, **Then** another worker takes the scan, and the preflight step's effect is the same as if
   it had run once.
5. **Given** a scan that ran longer than the maximum scan duration, **When** that limit passes,
   **Then** it ends **Failed** with the reason *timed out*.
6. **Given** a **Failed** or **Blocked** scan, **When** the user retries it, **Then** a new scan is created through
   the same eligibility check as US1, linked to the failed one, and the failed scan is unchanged.
7. **Given** a **Succeeded** or **Cancelled** scan, **When** the user asks to retry it, **Then**
   retry is not offered; the user may start a new scan instead.

---

### User Story 5 - See what has been scanned: history per target and per project (Priority: P3)

A user opens a target and sees every scan ever run against it, newest first, with each one's state,
who started it, and how long it took. A project's page shows the same across all of its targets, and
the dashboard's reserved scan area, empty since Spec 001, now shows the organization's recent scans
and how many are active.

**Why this priority**: History is what makes the engine trustworthy — *what ran, when, on whose
authority* — but the lifecycle stories are demonstrable without a list.

**Independent Test**: Run several scans across two targets of one project, in different end states,
and confirm each target's history shows only its own, the project shows all of them, the filters
narrow correctly, and pagination neither repeats nor skips a scan while new scans are created.

**Acceptance Scenarios**:

1. **Given** a target with scans, **When** the user opens its history, **Then** every scan against
   it is listed newest first with state, start and end times, and who started it.
2. **Given** a project, **When** the user opens its scans, **Then** scans of every target in the
   project are listed, including scans of targets that have since been retired.
3. **Given** a history list, **When** the user filters by state, **Then** only scans in that state
   are shown, and the filter is reflected in the address so it survives reload.
4. **Given** a history longer than one page, **When** scans are created while the user pages,
   **Then** no scan is shown twice and none is skipped.
5. **Given** the dashboard, **When** the organization has scans, **Then** the scan area shows the
   count of active scans and the most recent scans; **when** it has none, the area says so plainly.

---

### User Story 6 - Account emails are sent only when what they name exists (Priority: P3)

A user registers, asks for a new confirmation link, or asks to reset a password. The email is no
longer sent from inside the request: it is recorded in the same transaction as the token it carries
and delivered after that transaction commits, with retries if the mail provider is briefly
unavailable. A request that fails sends nothing.

**Why this priority**: It closes a known defect (the project log's open item) using the outbox this
specification builds, and Spec 001 research R7 recorded this migration as Spec 004's to make. P3
because it changes no visible behavior on the happy path.

**Independent Test**: Make the transaction that stores a confirmation token fail after the email
would previously have been sent; confirm no email arrives. Make the mail provider fail once and then
recover; confirm exactly one email arrives and its link works.

**Acceptance Scenarios**:

1. **Given** a registration whose transaction fails to commit, **When** the request ends, **Then**
   no confirmation email is delivered.
2. **Given** a registration that commits, **When** the mail provider is unavailable for less than
   the retry window, **Then** the email is delivered once the provider recovers, and its link works.
3. **Given** a delivery that has exhausted its retries, **When** an operator inspects the system,
   **Then** the undelivered message is visible as such, and the user can still request a new link.
4. **Given** the existing registration, resend, and reset endpoints, **When** they respond, **Then**
   their response bodies, status codes, and the timing guarantees of Spec 001 FR-006 are unchanged.

---

### User Story 7 - Operate the engine (Priority: P3)

An operator can see how deep the queue is, how long scans wait and run, how often they fail and
why, how many each organization is running, and whether workers are alive — and the readiness check
reports when the queue or the workers are unavailable.

**Why this priority**: Principle VI: every phase ships with the metrics needed to operate it. P3
because no user-facing story depends on it, but the specification is not complete without it.

**Independent Test**: Queue several scans with no worker running and confirm queue depth and wait
time rise; start a worker and confirm they fall; stop the queue and confirm readiness reports it.

**Acceptance Scenarios**:

1. **Given** the running service, **When** an operator reads its metrics, **Then** queue depth, wait
   time, run time, outcomes by reason, and active scans per organization are present.
2. **Given** the queue is unreachable, **When** readiness is checked, **Then** it reports not ready
   and names the queue.
3. **Given** any log line written while handling a scan, **When** it is inspected, **Then** it
   carries the correlation ID of the request that created the scan, the organization, the user, and
   the scan.

---

### Edge Cases

- **Two scans of one target at once**: a second scan of a target that already has a queued or
  running scan is refused, naming the active one (FR-008). Scans of different targets run in
  parallel up to the organization's limit.
- **The organization's concurrency limit is reached**: new scans are accepted and wait as Queued;
  they are not refused. The limit governs running, not asking.
- **Eligibility changes between the check at creation and the commit**: the check at dispatch
  (FR-018) catches it; creation-time eligibility is never trusted past the step it was asked for.
- **A grant expires while a scan is running**: the scan stops before its next step (US2 #5). This
  is the case Spec 003's edge case *"A grant expires mid-scan-window"* anticipated.
- **The target is edited while a scan is queued or running**: an edit to the target's value makes
  its active scan end **Blocked** as *target changed* before its next step, rather than scanning
  something the user did not ask about or a value they have withdrawn. The edit itself is not
  refused; the user starts a new scan of the new value. Edits to labels or notes do not affect it.
- **The target is retired or its project archived while a scan is queued or running**: it loses
  eligibility, so US2 #4 and #5 apply.
- **The target or project is permanently deleted**: its scans are deleted with it, after active
  ones are stopped; the audit entries for their creation, refusal, and outcome remain.
- **The domain does not resolve at all**: the scan ends **Failed** as *unresolvable* at once,
  without automatic retry, because a name with no records will not gain them between attempts. A
  resolver timeout is different: it is transient and is retried. Neither is a denylist outcome.
- **A domain resolves to several addresses, one on the denylist**: the scan is Blocked — one reserved
  address is enough, because Spec 006's tools cannot be trusted to avoid it.
- **Cancellation arrives as the scan succeeds**: whichever transition is recorded first wins; the
  other request is answered with the scan's actual terminal state, never by changing it.
- **A worker delivers a result for a scan already cancelled or timed out**: the result is discarded
  and the terminal state stands.
- **The same queued instruction is delivered to two workers**: only one may hold the scan; the other
  finds it already taken and does nothing.
- **The queue is down when a scan is requested**: the scan is still created, because the outbox is
  in the database; it is dispatched when the queue returns. If the database is down, the request
  fails and nothing is created.
- **Retrying a scan whose target is no longer eligible**: refused exactly as in US2.
- **A user retries a failed scan twice quickly**: one new scan results; the second request is
  refused by FR-008 because the first is now active.

## Requirements *(mandatory)*

### Functional Requirements

**Creating a scan**

- **FR-001**: Users MUST be able to start a scan against one target in a project of their
  organization.
- **FR-002**: Before creating a scan, the system MUST ask Spec 003's eligibility answer about the
  target, and MUST refuse to create the scan when the answer is no, returning the answer's reason.
- **FR-003**: A scan MUST record, at creation: its target and the target's value at that moment,
  its project, the user who started it, the correlation ID of the request, and the authorization
  basis the eligibility answer named — its form, and the grant or ownership proof it refers to.
- **FR-004**: A scan and the instruction to run it MUST be created in one transaction, so that a
  scan exists if and only if that transaction committed, and no worker can receive an instruction
  for a scan that does not exist.
- **FR-005**: Creating a scan MUST respond without waiting for any of the scan's work to run.
- **FR-006**: A refused scan request MUST be written to the audit log with the actor, organization,
  target, and reason, even though no scan is created.
- **FR-007**: Creation MUST accept a client-supplied idempotency key, so that a repeated request
  with the same key returns the scan the first request created rather than creating another.
- **FR-008**: A target MUST NOT have more than one scan that is Queued, Running, or Cancelling at a
  time; a request for a second MUST be refused, naming the active scan, and the user interface MUST
  NOT offer to start a scan of a target while it has one active.

**The lifecycle**

- **FR-009**: A scan MUST be in exactly one of these states: **Queued**, **Running**,
  **Cancelling**, **Succeeded**, **Failed**, **Blocked**, **Cancelled**. The last four are terminal.
  **Blocked** means the scan was stopped because it was not, or was no longer, allowed to run;
  **Failed** means it was allowed and could not complete. The two MUST NOT be conflated.
- **FR-010**: Only these transitions MUST be possible: Queued → Running, Queued → Cancelled,
  Queued → Blocked, Queued → Failed, Running → Succeeded, Running → Failed, Running → Blocked,
  Running → Cancelling, Running → Queued (an automatic retry, FR-024), Cancelling → Cancelled,
  Cancelling → Failed. A scan that is Cancelling when it would be Blocked ends Cancelled. Any other transition
  MUST be refused and MUST NOT change the scan.
- **FR-011**: Every transition MUST be recorded with its time, the state before and after, and —
  for Failed, Blocked, Cancelled, and a retry — a machine-readable reason drawn from a closed set.
- **FR-012**: A scan in a terminal state MUST NOT change state again. A late result from a worker
  MUST be discarded rather than applied.
- **FR-013**: Concurrent attempts to change one scan's state MUST be resolved so that exactly one
  succeeds and the others observe its result.
- **FR-014**: The reasons a scan is **Blocked** MUST be exactly: *target no longer eligible* (with
  the eligibility answer's own reason), *denied by denylist*, and *target changed*. The reasons a
  scan **Failed** MUST include at least: *unresolvable*,
  *timed out*, *retries exhausted* (with the last attempt's reason), and *internal error*.

**Execution**

- **FR-015**: Scan work MUST be performed by workers outside the request that created the scan.
  No part of a scan's work may run in the API process.
- **FR-016**: Instructions MUST be delivered to workers at least once. A worker MUST take a scan
  by acquiring an exclusive, time-limited hold on it, so that a duplicate delivery does nothing and
  a hold left by a lost worker lapses and lets another worker take the scan.
- **FR-017**: Every step a worker performs MUST be safe to repeat: running it twice MUST leave the
  same recorded outcome as running it once.
- **FR-018**: Immediately before a worker begins any step of a scan, it MUST ask the eligibility
  answer again, and MUST end the scan **Blocked** as *target no longer eligible* if the answer is no. It MUST
  also confirm the target's value is unchanged since creation (FR-003), ending the scan as *target
  changed* (also **Blocked**) if not.
- **FR-019**: Workers MUST enforce a per-organization limit on concurrently Running scans and a
  per-target limit of one. A scan above the organization limit MUST remain Queued until capacity
  frees, and MUST NOT be refused or failed for waiting.
- **FR-020**: The scan's work in this specification MUST be one **preflight step**: resolve the
  target to the addresses it denotes at that moment, and check every one of them against the
  reserved and critical-infrastructure denylist. Any address on the denylist MUST end the scan **Blocked**
  as *denied by denylist*, regardless of authorization basis. The step MUST NOT send traffic to the
  target itself.
- **FR-021**: The denylist checked in FR-020 MUST be the same one Spec 003 applies at creation, MUST
  NOT be overridable by tenant configuration, and MUST be applied by the worker rather than only at
  the request.
- **FR-022**: A scan MUST end **Failed** with *timed out* once it has been Running for longer than
  the maximum scan duration, whether or not its worker is still alive.

**Cancellation and retry**

- **FR-023**: Users MUST be able to cancel a scan that is Queued (it becomes Cancelled at once) or
  Running (it becomes Cancelling, and Cancelled when the worker next checks). A worker MUST check for
  cancellation before beginning every step. Cancelling a terminal scan MUST be refused as a
  conflict; cancelling an already-Cancelling scan MUST succeed without effect.
- **FR-024**: A step that fails transiently MUST be retried automatically, up to a fixed ceiling,
  with waits that grow exponentially between attempts and are bounded above. Each attempt MUST be
  recorded. A Blocked or Cancelled scan MUST NOT be retried automatically.
- **FR-025**: When the ceiling is reached the scan MUST end **Failed** with *retries exhausted* and
  MUST NOT be attempted again automatically. The instruction MUST be retained in a dead-letter
  record that an operator can inspect: a row in the dead-letter state, counted in the operating
  metrics (FR-038). No operator screen is part of this specification.
- **FR-026**: Users MUST be able to retry a **Failed** or **Blocked** scan. A retry MUST create a new scan through
  FR-001 to FR-008 — including a fresh eligibility check — linked to the scan it retries. The retried
  scan MUST remain unchanged.

**Visibility and history**

- **FR-027**: Users MUST be able to view a scan: its state, its target and the value scanned, who
  started it, the authorization basis, its ordered transitions with reasons, its attempts, who
  cancelled it if anyone, and the scan it retries or was retried by.
- **FR-028**: A scan's page MUST reflect state changes without a manual reload, within SC-003.
- **FR-029**: Users MUST be able to list a target's scans and a project's scans, newest first,
  filtered by state, paginated so that scans created while paging are neither repeated nor skipped.
- **FR-030**: A target's list entry and page MUST show its active scan, if any, and the outcome of
  its last scan.
- **FR-031**: The dashboard's scan area MUST show the organization's count of active scans and its
  most recent scans, counting Blocked scans apart from Failed ones, and MUST state plainly when
  there are none.

**Attribution and audit**

- **FR-032**: Every scan action performed by a worker MUST be attributable to the user, the
  organization, and the correlation ID of the request that created the scan; the correlation ID
  MUST travel with the instruction and appear in every log line and audit entry the scan produces.
- **FR-033**: Scan creation, refusal, cancellation, user retry, and every terminal outcome MUST be
  written to the append-only audit log, each carrying the actor (the user, or the system for
  automatic outcomes, with the originating user named), organization, target, scan, authorization
  basis, and correlation ID.

**Permanence**

- **FR-034**: Retiring a target or archiving its project MUST leave its scans viewable. Deleting a
  target or project MUST first stop its active scans and then delete its scans; the audit entries
  for those scans MUST remain, and MUST by themselves be enough to answer which basis authorized
  each deleted scan (FR-033).

**Messages through the outbox**

- **FR-035**: Every account email Spec 001 sends — registration confirmation, confirmation resend,
  password reset, the duplicate-registration notice, and the password-changed notice — MUST be
  recorded in the same transaction as the change it reports or the token it carries, and delivered
  only after that transaction commits.
- **FR-036**: Email delivery MUST be retried with bounded exponential backoff; a message whose
  retries are exhausted MUST be recorded as undelivered and visible to an operator, in the same
  sense as FR-025. The message
  body, which carries a single-use link, MUST NOT be logged.
- **FR-037**: Moving email delivery to the outbox MUST NOT change the response body, status code, or
  timing behavior of any Spec 001 endpoint (Spec 001 FR-006 included).

**Operation**

- **FR-038**: The system MUST expose queue depth, time scans wait before running, time they run,
  outcomes by reason, retries, dead-lettered instructions, undelivered messages, and active scans
  per organization.
- **FR-039**: The readiness check MUST report the queue's availability. The liveness check MUST NOT
  depend on it.
- **FR-040**: Workers MUST run as a separate service from the API, in a container, as a non-root
  user.

### Constitution-Mandated Requirements

- **CR-Tenancy**: This feature creates scans, their transitions and attempts, outbox instructions,
  dead-letter records, and outbound messages. Every scan-related row carries a non-nullable
  `organization_id`, is reachable only through its project or target, which are themselves
  organization-scoped, and is read and written through the tenant-scoped session layer with
  Row-Level Security enabled and forced as the backstop. Queue payloads carry the organization and
  are re-scoped by the worker before it reads a row: **a worker establishes the tenant context from
  the scan it is handed, and never runs a tenant query without one.** Account-email outbox rows
  belong to the organization of the account they address. Any table that cannot carry an
  organization — a worker-wide hold or heartbeat, if one is needed — must be justified in the plan's
  Complexity Tracking. Cache keys and log records are tenant-namespaced.

- **CR-Authorization**: Spec 001 ships one user per organization and no role model, so starting,
  cancelling, retrying, and viewing scans is available to the organization's authenticated member
  and to nobody else. Authorization is evaluated on `(actor, organization, scan)` — never on scan ID
  alone. A cross-tenant request for any scan, or for a target or project the caller does not own,
  returns not-found rather than forbidden. Every id-addressed route added here joins the existing
  cross-tenant test matrix, and the matrix additionally covers a scan started against another
  organization's target named on an otherwise valid request. When roles arrive, starting a scan is
  the action expected to narrow first.

- **CR-Scanning**: **Yes — this is the dispatch layer the constitution names, though it sends no
  traffic to any target.** Its one outbound behavior is name resolution of the target in the
  preflight step (FR-020), which queries resolvers, not the target. What it enforces:
  - **Basis**: every scan is gated by Spec 003's eligibility answer, which is satisfied only by an
    ownership verification or a scoped, evidenced, expiring grant — an attestation alone is never
    one (Spec 003 FR-046). It is asked at creation (FR-002) and again before every step (FR-018),
    so expiry or revocation stops a scan that is already running.
  - **Basis travels with the scan**: its form and the grant or proof it refers to are recorded on
    the scan (FR-003) and in every audit entry it produces (FR-033).
  - **Denylist**: re-applied by the worker at dispatch, against every address the target resolves
    to at that moment, regardless of basis and not overridable by the tenant (FR-020, FR-021). This
    closes Spec 003's assumption that *a name that resolves into reserved space is caught at scan
    dispatch*.
  - **Rate limits**: enforced by the worker as concurrency limits — one active scan per target and
    a per-organization ceiling on running scans (FR-008, FR-019). Per-target request-rate limits on
    tool traffic belong to Spec 006, which introduces the traffic they would limit.

- **CR-Audit**: Scan creation, scan refusal (with the eligibility reason), cancellation, user retry,
  and every terminal outcome — including every Blocked outcome and time-out failures — each with
  actor, organization, target, scan, authorization basis, and correlation ID (FR-033). Scan dispatch
  is named in the constitution's own list of security-relevant events.

- **CR-AI**: N/A — this specification uses no model inference. Scan state is decided by
  deterministic rules. AI-assisted analysis begins at Spec 008.

### Key Entities

- **Scan**: one request to perform reconnaissance against one target. Belongs to a project and an
  organization; records the target and the value it was created against, the user who started it,
  the correlation ID, the authorization basis that allowed it, its current state, and the scan it
  retries, if any.
- **Scan transition**: one recorded change of a scan's state — from, to, when, and why. The ordered
  set is the scan's history; it is appended to, never edited.
- **Scan attempt**: one execution of a scan's work by a worker — which attempt it was, when it
  started and ended, and how it ended. Automatic retries add attempts; a user retry adds a new scan.
- **Authorization basis snapshot**: the basis Spec 003's eligibility answer named when the scan was
  created — ownership verification or a specific grant — kept on the scan so that *what authorized
  this* is answerable after the grant has expired or the proof lapsed.
- **Outbox instruction**: a unit of work written in the same transaction as the thing it concerns —
  run this scan, or deliver this message — and handed to the queue only after that transaction
  commits. Becomes a **dead-letter record** when its retries are exhausted.
- **Outbound message**: an account email waiting for, or past, delivery — its kind, its recipient,
  its delivery attempts, and whether it was delivered.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can start a scan against an eligible target and see it reach a terminal state
  in under 30 seconds on an idle system, without leaving the target's page.
- **SC-002**: 100% of scan requests against a target that Spec 003's eligibility answer reports
  ineligible are refused, and 100% of refusals carry the eligibility answer's reason — verified
  across every ineligibility reason Spec 003 defines.
- **SC-003**: A change in a scan's state is visible on its open page within 5 seconds.
- **SC-004**: 100% of scans whose target loses eligibility while Queued or Running perform no step
  after the loss is checked, and end Blocked with the reason — verified for expiry, revocation,
  retirement, project archival, and denylist resolution.
- **SC-005**: A running scan that is cancelled reaches Cancelled within 10 seconds of the request.
- **SC-006**: Zero scans are lost or duplicated when the request that creates them fails, when a
  worker is stopped mid-scan, or when an instruction is delivered twice — verified by forcing each.
- **SC-007**: 100% of scans reach a terminal state; none remains Queued, Running, or Cancelling
  indefinitely — verified by stopping workers mid-scan and confirming every affected scan finishes,
  is failed, or is timed out.
- **SC-008**: Every audit entry and log line a scan produces can be traced to the user, organization,
  and originating request — verified by following one correlation ID from the request through every
  record of its scan.
- **SC-009**: Zero scan records, transitions, or attempts of one organization are readable,
  listable, cancellable, or retryable by another — verified by the cross-tenant suite over every new
  route.
- **SC-010**: Zero account emails are delivered for a request whose transaction did not commit, and
  100% of committed requests deliver their email once the provider is available within the retry
  window.
- **SC-011**: With the organization's concurrency limit at N, starting 3×N scans across distinct
  targets results in at most N Running at any moment and all 3×N reaching a terminal state.
- **SC-012**: A user can tell, from a target's list entry alone, whether it has a scan running and
  how its last scan ended.

## Assumptions

- **Roles**: Spec 001 ships a single user per organization with no membership or role model, so
  every capability here is granted to the organization's authenticated user, as in Spec 003.
- **One target per scan**: A scan addresses exactly one stored target. Scanning a whole project, or
  hosts discovered under a target, is Spec 006's concern — it introduces the discovery that makes
  multi-host scans meaningful, and asks the eligibility answer per host when it does.
- **One kind of scan**: There are no scan profiles, intensities, or options in this specification;
  every scan runs the preflight step. Profiles arrive with the tools that would differ between them.
- **Preflight is the step Spec 006 builds on**: resolving the target and re-applying the denylist is
  kept as the first step of every scan once tools exist, so it is not throwaway work.
- **Defaults set by operator configuration, not tenant preference**: at most **3** automatic retries,
  with waits starting at a few seconds and capped at a few minutes; a maximum scan duration of
  **15 minutes** for the preflight step; a per-organization limit of **5** concurrently Running
  scans; a hold lapse of under a minute. Spec 006 is expected to raise the duration when tools run.
- **Live status**: Status may be delivered by the page polling at a short interval; a push channel is
  not required to meet SC-003.
- **Retention**: Scan records are kept for the life of their target. Automatic expiry of old scan
  history is out of scope.
- **Scheduling**: Scans start when a user asks. Scheduled and recurring scans are Spec 010's
  (roadmap Phase 11).
- **Results**: A scan in this specification produces a state and a history, not findings or assets.
  Storing tool output is Spec 006 and presenting it is Spec 007.
- **Design**: Scan screens follow Spec 002's design system. Spec 002's handoff has no pattern for a
  live status or a transition timeline; both must be added to the design artifacts before they are
  built, as Spec 003 did for sorting and pagination.
- **Stack**: The constitution mandates Redis and Celery for the queue and workers. The outbox sits in
  front of them; it does not replace them.
- **Email migration scope** *(ruled 2026-10-17)*: The migration belongs to this specification. Only
  the account emails Spec 001 already sends move — five, not the three the first draft named; the
  plan's code survey found the duplicate-registration and password-changed notices on the same
  inline path — and no new email is introduced. Because US6 changes code
  on the authentication path, its tests are written first and its change takes the constitution's
  security review, as Spec 001's own authentication work did.

## Out of Scope

- Running any reconnaissance tool (Spec 006).
- Storing or presenting scan results, assets, or findings (Specs 006 and 007).
- Scan profiles, intensity, or user-adjustable rate limits.
- Scheduled, recurring, or continuous scans (Spec 010).
- Multi-target or project-wide scans.
- Roles and per-role permissions for scanning.
