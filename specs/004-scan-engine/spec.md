# Feature Specification: Scan Engine

**Feature Branch**: `004-scan-engine`

**Created**: 2026-10-01

**Status**: Draft

**Input**: User description: "Scan Engine — roadmap Phase 4 / Spec 004 (per plan.md). Build the workflow and job-lifecycle foundation that coordinates authorized reconnaissance work. Features: Create Scan, Scan Queue, Worker System, Scan Lifecycle, Status Tracking, Retry Failed Jobs, Cancel Running Scan, Scan History, Correlation IDs and audit context across asynchronous jobs. Deliverable: users can launch authorized reconnaissance jobs that execute asynchronously with observable state transitions. Context to respect: this spec consumes Spec 003's eligibility answer (specs/003-target-management/contracts/eligibility.md, backend/src/services/targets/eligibility.py) and MUST re-apply the denylist at dispatch — it does not redefine Spec 003. The app is multi-tenant with Postgres RLS and an audit log; constitution Principle II v1.1.0 governs authorization to test and mandates scan rate limits. The queue research.md R7 planned (Spec 001) must also carry transactional email, built as an outbox so a message exists if and only if what it refers to does (PROJECT-LOG.md open item, 2026-09-30). Recon tool integrations themselves (subdomain/port discovery etc.) are Spec 005+; this spec delivers the engine they run on."

## Overview

This is the first specification in which the platform **sends traffic to someone else's
infrastructure**. Everything Spec 003 built — attestation, ownership verification, grants,
exclusions, the denylist, the eligibility answer — was a gate with nothing behind it. This
specification puts something behind it, and is therefore the first place those controls are
enforced rather than merely recorded.

The deliverable is an engine: a scan is requested, queued, broken into jobs, executed by workers
outside the request path, and driven through an explicit lifecycle to a terminal state the user can
see and the audit log can explain. Real reconnaissance tools are Spec 005's work. So that this
specification still ships something a user can run end to end (Principle I), it carries exactly
**one built-in scan type, the reachability probe** (ruling D1 below): resolve a host, and make one
bounded connection attempt to each of a fixed, small set of ports. That is real traffic, so it
really passes through every control the engine exists to enforce — and it is small enough that
the engine, not the probe, is what this specification is about. Spec 005 adds tools as further scan
types on the same engine.

**Two checks, deliberately kept separate throughout:**

| Check | When | What it answers | What it decides |
|---|---|---|---|
| **Launch check** | When the user requests the scan | "Is anything here authorized, and what will be skipped?" | Whether the scan is accepted, and what the user is shown before confirming |
| **Dispatch check** | Immediately before each job sends traffic | "Is *this host, right now*, authorized — and is each address it resolves to permitted?" | Whether *that* job's traffic is sent. **This is the enforcement point.** |

The launch check is a courtesy. The dispatch check is the control. Between the two, a grant can
expire, a target can be retired, an exclusion can be added, and a name can start resolving into
reserved space — each of which the dispatch check catches and the launch check cannot. A scan that
was eligible at launch is **never** treated as authorized at dispatch on that basis alone.

The second thing this specification delivers is the queue Spec 001 deferred to it. Spec 001's
research R7 sends confirmation and password-reset email synchronously inside the request, and the
2026-09-30 log entry found that this sends a link before the token it points to is committed. Email
moves onto the same queue here, built as an **outbox**: the message is recorded in the same
transaction as the thing it refers to, and delivered only after that transaction commits.

## Clarifications

### Session 2026-10-01

- Q: Which ports should the reachability probe try on each address by default? → A: 80 and 443 only. The set stays operator configuration, never tenant preference; port discovery is Spec 005's.
- Q: When a hostname covered by an authorized target resolves to a public address, which checks must that resolved address pass before the probe connects to it? → A: The denylist **and** the organization's exclusions, always. Beyond that it depends on the hostname's basis: under **ownership verification** the name's basis covers its resolved addresses; under a **grant** alone, each resolved address must itself be covered by a live grant, or it is skipped as `no_authorization_basis`. (Ownership proves control of where a name points; a program naming a domain does not prove it owns the infrastructure behind it.)
- Q: Should every transactional email go through the outbox, not only the three that carry a token? → A: Yes. The duplicate-registration and password-changed notices use the outbox too, so no request sends email inline and response timing cannot reveal whether an account exists.
- Q: What is the largest number of hosts one scan may cover before it is refused at launch? → A: 4,096 hosts (operator-configurable default). A larger scope is refused at launch with its host count, before anything is queued.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Launch a scan against an authorized target and watch it finish (Priority: P1)

A penetration tester has a target whose authorization basis is in place — a verified domain, or an
address covered by a live grant. They start a reachability scan from the target, are shown which
hosts will be probed and on what authority before confirming, and then watch the scan move from
queued to running to finished without reloading the page. When it finishes they see, per host,
what resolved, which ports answered, and what authorized the traffic.

**Why this priority**: This is the deliverable named in the roadmap — an authorized job that runs
asynchronously with observable state transitions — and the first time any Spec 003 control is
enforced against real traffic. Every other story extends it.

**Independent Test**: With one verified domain target and a faked network, launch a scan, confirm,
and observe it reach `succeeded` with a per-host result that names its authorization basis — with
no reconnaissance work done inside the web request.

**Acceptance Scenarios**:

1. **Given** a verified domain target, **When** the user opens "Start scan", **Then** they are shown
   the scan type, the hosts it will cover, and for each host the authorization basis that applies
   (ownership or a named grant) **before** anything is queued.
2. **Given** the user confirms, **When** the request completes, **Then** the scan exists in state
   `queued`, the response returns without waiting for any probe, and the scan has a correlation ID.
3. **Given** a queued scan, **When** a worker takes it up, **Then** its state moves to `running` and
   the user sees that change within the status-freshness bound (SC-003) without reloading.
4. **Given** a running scan, **When** every job reaches a terminal state, **Then** the scan records
   a terminal state, a finish time, and per-host results: resolved addresses, the outcome per probed
   port, and the eligibility decision that authorized the traffic.
5. **Given** a target whose only authorization is an attestation, **When** the user tries to start a
   scan, **Then** it is refused with the reason `no_authorization_basis` and nothing is queued.
6. **Given** a target in denylisted space, an excluded host, a retired target, or an archived
   project, **When** the user tries to start a scan, **Then** it is refused with the specific
   eligibility reason, not a generic error.

---

### User Story 2 - Authorization is re-checked at the moment traffic is sent (Priority: P1)

Between launch and dispatch, the facts can change. A tester's bug bounty grant expires overnight
while a scan sits in the queue; someone adds an exclusion for a host the scan was about to touch; a
hostname that was harmless yesterday now resolves to a reserved address. The scan engine catches
each of these at the moment of dispatch, skips the affected host, and records exactly why.

**Why this priority**: This is the constitution's named enforcement point (Principle II: the
denylist "MUST be enforced at the scan-dispatch layer"). A scan engine without it is a liability,
not an MVP; it ships with Story 1 or Story 1 does not ship.

**Independent Test**: Queue a scan, then — before a worker takes it up — revoke the grant, add an
exclusion, or change the faked DNS answer to a reserved address. Run the worker and confirm no
traffic is sent to the affected host and the job records the matching refusal reason.

**Acceptance Scenarios**:

1. **Given** a queued scan whose authorizing grant is then revoked, **When** the job is dispatched,
   **Then** no traffic is sent, the job ends `refused` with reason `grant_revoked`, and the refusal is
   audited.
2. **Given** a queued scan, **When** an exclusion covering one of its hosts is added before
   dispatch, **Then** that host's job ends `refused` with reason `excluded` and the other hosts
   proceed.
3. **Given** a hostname that resolves to an address in reserved or critical-infrastructure space,
   **When** its job is dispatched, **Then** no connection is made to that address, regardless of the
   authorization basis, and the job ends `refused` with reason `denylisted`.
4. **Given** a hostname resolving to several addresses of which one is denylisted, **When** its job
   runs, **Then** only the permitted addresses are probed and the skipped address is recorded with
   its reason.
5. **Given** an address was checked against the denylist, **When** the connection is made, **Then**
   it is made to that same checked address and not to a fresh resolution of the name.
6. **Given** the eligibility answer cannot be computed (it returns `resolution_failed`), **When** a
   job is dispatched, **Then** it is treated as ineligible: no traffic, and the job is retried under
   the retry policy rather than recorded as a tenant authorization failure.
7. **Given** an authorized hostname resolving to an address the organization has excluded, **When**
   its job runs, **Then** no connection is made to that address, it is recorded as skipped with
   reason `excluded`, and any other permitted addresses are probed.
8. **Given** a domain authorized only by a grant, resolving to one address inside the grant's scope
   and one outside it (for example, a CDN), **When** its job runs, **Then** only the in-scope address
   is probed, and the other is recorded as skipped with reason `no_authorization_basis`.
9. **Given** an ownership-verified domain resolving to addresses no target or grant covers, **When**
   its job runs, **Then** those addresses are probed, subject to the denylist and exclusions.

---

### User Story 3 - Scan a whole project in one action (Priority: P2)

A bug bounty hunter keeps a program's assets in one project: a few verified domains, some
grant-covered addresses, a small range, and a couple of targets still awaiting verification. They
start one scan for the project. The engine probes everything authorized, skips what is not, and
the scan's summary says how many hosts were probed, how many were skipped, and why.

**Why this priority**: The roadmap names project-level organization as the reason targets live in
projects, and ruling D2 includes project scans in this specification. It is P2 because it is a
fan-out over Story 1's per-target machinery, not new machinery.

**Independent Test**: In a project with a mix of eligible and ineligible targets, start a project
scan; confirm that the eligible targets are probed, the ineligible ones are recorded as skipped
with their reasons, and the scan finishes in a terminal state that reflects the mix.

**Acceptance Scenarios**:

1. **Given** a project with eligible and ineligible targets, **When** the user opens "Scan project",
   **Then** they see counts of hosts to be probed and targets to be skipped, with the skip reasons
   grouped, before confirming.
2. **Given** a project in which no target is eligible, **When** the user tries to start a project
   scan, **Then** it is refused and nothing is queued.
3. **Given** a project scan, **When** it finishes with some hosts refused at dispatch and the rest
   succeeded, **Then** its terminal state is `partially_succeeded`, not `succeeded`, and not `failed`.
4. **Given** a project scan, **When** a target is added to the project after the scan was created,
   **Then** that target is not added to the running scan; the scan covers what it was created over.
5. **Given** an archived project, **When** the user tries to start a project scan, **Then** it is
   refused with reason `project_archived`.

---

### User Story 4 - Cancel a scan that is queued or running (Priority: P2)

A tester realizes they launched against the wrong project, or that a client has asked them to stop.
They cancel the scan. Jobs not yet dispatched never send traffic, jobs in flight stop within a
bounded time, and the scan ends `cancelled` with whatever results it had already collected.

**Why this priority**: The constitution requires every scan to be cancellable, and "stop now" is a
real request in a client engagement. P2 because it needs Story 1's lifecycle to exist first.

**Independent Test**: Start a scan over many hosts with a slowed fake network; cancel it mid-run;
confirm no new traffic is sent after cancellation is recorded, in-flight work stops within the
bound, and partial results are kept.

**Acceptance Scenarios**:

1. **Given** a queued scan, **When** the user cancels it, **Then** it ends `cancelled` and no job of
   it ever sends traffic.
2. **Given** a running scan, **When** the user cancels it, **Then** it enters `cancelling`, no job
   that has not started is dispatched, in-flight jobs stop within the cancellation bound (SC-005),
   and the scan ends `cancelled`.
3. **Given** a cancelled scan, **When** the user opens it, **Then** results already collected are
   shown and marked as from an incomplete scan.
4. **Given** a scan already in a terminal state, **When** the user tries to cancel it, **Then** the
   request is refused as a conflict and nothing changes.
5. **Given** a cancel request and a job finishing at the same moment, **When** both are processed,
   **Then** the scan ends in exactly one terminal state and that state is recorded once.

---

### User Story 5 - Recover from failure: automatic retries, then retry what failed (Priority: P3)

A job fails because a worker was restarted, or a transient network fault interrupted it. The engine
retries it automatically a bounded number of times. If it still fails, the job ends dead-lettered,
the scan finishes reporting the failure, and the user can retry just the failed jobs — which are
authorized afresh, not on the strength of the original launch.

**Why this priority**: The constitution requires bounded retries ending in a dead-letter state, and
failures will happen. P3 because a scan that ends honestly in `failed` is already correct; manual
retry is the convenience on top.

**Independent Test**: Force a job's probe to fail transiently twice and then succeed — the scan
succeeds. Force it to fail every time — it is dead-lettered after the retry limit; a manual retry
then creates a new scan over only the failed hosts, re-checked at dispatch.

**Acceptance Scenarios**:

1. **Given** a job whose worker disappears mid-execution, **When** the job's lease lapses, **Then**
   the job is retried and does not produce a duplicate result.
2. **Given** a job failing transiently, **When** it is retried, **Then** retries are spaced by
   increasing delays and stop after the retry limit, ending `dead_lettered` with a machine-readable
   failure reason.
3. **Given** a terminal scan with failed or dead-lettered jobs, **When** the user chooses "Retry
   failed", **Then** a new scan is created, linked to the original, covering only those hosts, and the
   original scan's record is not modified.
4. **Given** a retry is requested for hosts that have since lost their authorization, **When** the
   retry scan is dispatched, **Then** those hosts are refused with their current reason.
5. **Given** a host that was refused for authorization reasons (not a failure), **When** the user
   chooses "Retry failed", **Then** it is not included — a refusal is not a failure to be retried.

---

### User Story 6 - Review scan history (Priority: P3)

A tester preparing a report needs to show what was scanned, when, by whom, and on what authority.
They open a project's scan history, filter by state and date, open a scan, and read its timeline of
state changes, its per-host outcomes, and the authorization basis each host was probed under.

**Why this priority**: Principle II requires that "what authorized this traffic" be answerable per
scan. The records exist from Story 1; this story makes them findable. P3 because the record is the
obligation and the screen is how it is read.

**Independent Test**: After several scans in different states, open the project's history, filter,
page through, and open one scan; confirm every state transition, host outcome and basis is shown
and nothing from another organization is visible.

**Acceptance Scenarios**:

1. **Given** several scans in a project, **When** the user opens scan history, **Then** scans are
   listed newest first with type, scope (target or project), state, who started it, start and finish
   times, and host counts.
2. **Given** the history list, **When** the user filters by state, scope or date range, **Then** only
   matching scans are shown, and the filter survives a page reload.
3. **Given** a scan, **When** the user opens it, **Then** they see its state transitions in order with
   timestamps, its correlation ID, and per host: outcome, refusal or failure reason, and the
   authorization basis and grant that applied at dispatch.
4. **Given** a target, **When** the user opens it, **Then** its own scan history is reachable from it.
5. **Given** a scan belonging to another organization, **When** the user requests it by identifier,
   **Then** the response is not-found, never forbidden.

---

### User Story 7 - Account email is sent only after what it refers to exists (Priority: P4)

A new user registers. Their confirmation email arrives with a link that works the first time,
every time — because the email is sent only after the account and token it refers to have been
saved. If the email provider is briefly down, the email is delivered when it recovers instead of
being lost or shown as an error.

**Why this priority**: This closes an open defect recorded on 2026-09-30, and it uses the queue this
specification builds, which is why it belongs here rather than in a stopgap. P4 because the
2026-09-30 fix already makes a failed save visible to the user; what remains is a narrower window.

**Independent Test**: Make the save fail after the email would previously have been sent; confirm
no email is delivered. Make the provider fail transiently; confirm the email is delivered once on
recovery, and that the registration response is indistinguishable from the success case.

**Acceptance Scenarios**:

1. **Given** a registration, password-reset or resend request, **When** the transaction that stores
   its token fails, **Then** no email is ever delivered for it.
2. **Given** the transaction commits, **When** delivery runs, **Then** the email is delivered once,
   even if the delivery worker is restarted part-way through.
3. **Given** the email provider fails transiently, **When** delivery is retried, **Then** it backs off
   and ends dead-lettered after the retry limit, with the failure visible to operators, not to the
   requester.
4. **Given** any of these requests, **When** delivery is moved onto the queue, **Then** the response
   still does not reveal whether the account exists (Spec 001 FR-006).
5. **Given** a registration for an address that already has an account, **When** the request is
   handled, **Then** the duplicate-registration notice is recorded on the outbox exactly as a new
   account's confirmation would be, and nothing is sent inside the request.

---

### Edge Cases

- **A target is retired, its project archived, or its grant expires while the scan is queued**:
  every not-yet-dispatched job is refused at dispatch with the current reason; jobs already
  finished keep their results. The scan finishes `partially_succeeded` or `refused` accordingly.
- **An authorized hostname resolves to an address the tenant excluded**: that address is skipped
  with reason `excluded` (FR-009); the hostname's other permitted addresses are still probed. If
  every resolved address is skipped, no connection is made and the job ends `refused` with the
  skip reason (as for an all-denylisted name, Story 2 scenario 3).
- **Every host is refused at dispatch**: the scan ends `refused` — distinct from `failed`, because
  nothing went wrong with the engine; the authority to proceed was gone.
- **A domain with derived hosts recorded beneath it**: a target scan covers the domain and its
  derived hosts (Spec 003 D1), each checked individually at dispatch.
- **An IPv4 range target**: expands to each address in the range, up to Spec 003's range cap, each
  checked individually at dispatch, so an exclusion carving out part of the range is honored.
- **An IPv6 range target**: Spec 003 never enumerates IPv6 ranges, so a reachability scan of one is
  refused at launch with a reason naming the limitation; a project scan skips it with that reason.
- **The same host is covered twice in a project scan** (an explicit target and a derived host, or
  overlapping ranges): it is probed once, and its result is attributed to the deciding target the
  eligibility answer names.
- **A second scan is requested for a target that already has an active scan**: refused as a
  conflict naming the active scan — one active scan per target is a rate limit, not a preference.
- **The organization is at its concurrency limit**: the new scan is accepted and stays `queued`
  until capacity frees; the user is told it is waiting on capacity, not that it is stuck.
- **A grant-authorized domain served from shared infrastructure** (a CDN, shared hosting, a SaaS
  provider): only resolved addresses a live grant also covers are probed; the rest are skipped as
  `no_authorization_basis` (FR-009). A program naming a domain is not consent from its hosting
  provider. An ownership-verified domain on the same infrastructure *is* probed.
- **A project scan's scope exceeds the per-scan host cap**: refused at launch with the count and the
  cap (FR-007a); nothing is queued, and the user can scan targets individually or narrow ranges.
- **A hostname does not resolve**: the job succeeds with the result "did not resolve". That is an
  observation about the target, not a failure of the scan.
- **A hostname resolves to a very large number of addresses**: only the first N in a stable order
  are probed (FR-021); the rest are recorded as not probed, with the reason.
- **A worker dies holding a job**: the job's lease lapses and it is retried; a probe re-run produces
  the same result record, never two.
- **Cancellation races completion**: exactly one terminal state wins and is recorded once
  (Story 4, scenario 5).
- **A user who started a scan is removed or their session revoked**: the scan continues to its
  terminal state; it was authorized by the organization's basis, not by the session.
- **The dispatcher's eligibility read fails**: `resolution_failed` — no traffic, retried as an
  engine failure, never recorded as "the organization authorized nothing".
- **Clock or expiry boundary**: a grant expiring at the instant of dispatch is treated as expired;
  boundaries resolve ineligible.
- **An email message's subject account is deleted before delivery**: the message is discarded,
  not delivered; the discard is recorded.

## Requirements *(mandatory)*

### Functional Requirements

**Creating a scan**

- **FR-001**: Users MUST be able to request a scan of one target, or of all targets in one project.
- **FR-002**: This specification defines exactly one scan type, the **reachability probe** (FR-020).
  The scan type MUST be recorded on every scan, so later specifications add types without changing
  the meaning of existing records.
- **FR-003**: Before a scan is queued, the system MUST show the user what the scan will cover: the
  hosts to be probed with the authorization basis that currently applies to each, and the targets or
  hosts that will be skipped with their reasons. This preview MUST be built from the Spec 003
  eligibility answer and MUST NOT be treated as authorization for dispatch.
- **FR-004**: The system MUST refuse to create a scan when nothing in its scope is currently
  eligible, returning the eligibility reasons, and MUST NOT queue anything in that case.
- **FR-005**: Creating a scan MUST return without performing any reconnaissance work in the
  request; the scan is persisted in state `queued` and handed to the queue.
- **FR-006**: A scan's scope MUST be fixed at creation: the set of targets it covers does not grow
  when targets are later added to the project.
- **FR-007**: The system MUST expand a scan's scope into hosts before dispatch: a domain target
  covers itself and its derived hosts; an address target covers itself; an IPv4 range covers each of
  its addresses within the Spec 003 range cap. An IPv6 range is not enumerated and MUST be refused or
  skipped with a reason that names the limitation. A host covered more than once in one scan is
  probed once.
- **FR-007a**: A scan whose expanded scope exceeds the per-scan host cap (4,096 by default, operator
  configuration) MUST be refused at launch, before anything is queued, with a message stating the
  scope's host count and the cap, so the user can narrow or split it. The cap counts hosts after
  de-duplication (FR-007) and before dispatch-time refusals.

**Enforcement at dispatch**

- **FR-008**: Immediately before a job sends any traffic, the system MUST obtain a fresh eligibility
  answer for that host from the Spec 003 resolver, and MUST send no traffic unless it is eligible.
  An answer obtained at launch, or for an earlier job, MUST NOT be reused.
- **FR-009**: The system MUST apply the reserved and critical-infrastructure denylist at dispatch,
  regardless of authorization basis, both to the host as entered and to **every address a hostname
  resolves to**. A resolved address in denylisted space MUST NOT be contacted. Every resolved
  address MUST also be checked against the organization's exclusions (organization-wide, as in Spec
  003); an excluded resolved address MUST NOT be contacted and is recorded as skipped with reason
  `excluded`. Whether a resolved address also needs an authorization basis of its own depends on the
  hostname's deciding basis: under **ownership**, the hostname's basis covers the addresses it
  resolves to unless the denylist or an exclusion removes them; under a **grant** alone, a resolved
  address MAY be contacted only if a fresh eligibility answer for **that address** is eligible (a
  live grant covering it), and is otherwise recorded as skipped with reason `no_authorization_basis`
  while the hostname's other permitted addresses proceed.
- **FR-010**: Traffic for a host MUST be sent only to addresses that passed FR-009 in that same job.
  The job MUST NOT re-resolve the name between the check and the connection.
- **FR-011**: A host refused at dispatch MUST end in state `refused` with the eligibility reason,
  and the refusal MUST be audited. `resolution_failed` is the exception: it is an engine failure, is
  retried under FR-026, and MUST NOT be recorded as an authorization refusal.
- **FR-012**: The eligibility decision that authorized each dispatched job — basis, grant
  identifier where applicable, and the target that decided it — MUST be recorded on the job and on
  its audit entry.

**Rate limits and capacity** *(policy set by operator configuration, never by the tenant)*

- **FR-013**: At most one scan per target MUST be active (`queued`, `running` or `cancelling`) at a
  time. A second request MUST be refused as a conflict naming the active scan. A project scan is
  active against every target it covers.
- **FR-014**: The system MUST cap the number of concurrently running scans per organization. Scans
  beyond the cap MUST remain `queued`, and the user MUST be told the scan is waiting for capacity.
- **FR-015**: The worker MUST enforce a per-organization ceiling on connection attempts per second
  and a per-host ceiling on connection attempts per second. These limits MUST be enforced by the
  worker itself, not expressed only as tool options.
- **FR-016**: The system MUST cap the number of scans an organization can create per hour, refusing
  further creation with a message stating when it may try again.

**Lifecycle and state**

- **FR-017**: A scan MUST have exactly these states: `queued`, `running`, `cancelling`, and the
  terminal states `succeeded`, `partially_succeeded`, `failed`, `refused`, `cancelled`. Every
  transition MUST be recorded with its time; terminal states MUST NOT be left.
- **FR-018**: A job (one host within a scan) MUST have exactly these states: `pending`, `running`,
  `retrying`, and the terminal states `succeeded`, `refused`, `failed`, `dead_lettered`,
  `cancelled`. A terminal job state MUST carry a machine-readable reason.
- **FR-019**: A scan's terminal state MUST be derived from its jobs' terminal states by a fixed rule,
  applied in this order, first match wins: cancellation recorded before every job was terminal →
  `cancelled`; all succeeded → `succeeded`; all refused → `refused`; no job succeeded and at least
  one failed or dead-lettered → `failed`; otherwise → `partially_succeeded`.

**The reachability probe**

- **FR-020**: For each host, the reachability probe MUST resolve the name (when it is a name) and
  make one connection attempt to each port of a fixed port set — **80 and 443 by default**,
  changeable only by operator configuration, never by the tenant — on each permitted address,
  recording per address and port whether it accepted, refused, or timed out, with the time taken. It
  MUST NOT send application payloads, follow redirects, or fetch content.
- **FR-021**: The probe MUST bound its work: a maximum number of addresses probed per host, a
  per-connection timeout, and a per-job wall-clock limit. Addresses beyond the maximum MUST be
  recorded as not probed, with that reason.
- **FR-022**: A name that does not resolve MUST be recorded as a successful observation ("did not
  resolve"), not as a job failure.
- **FR-023**: Probe execution MUST run in the isolated worker environment the constitution requires
  for scan tooling — outside the API process, as a non-root user, with a read-only filesystem, a
  wall-clock timeout, and CPU and memory limits.

**Reliability, retries and cancellation**

- **FR-024**: Every job MUST be safe to execute more than once: a re-executed job MUST NOT produce a
  duplicate result, a duplicate audit entry for the same outcome, or a second terminal transition.
- **FR-025**: A job held by a worker that stops responding MUST become available for retry once its
  lease lapses, without manual intervention.
- **FR-026**: A job that fails for a transient reason MUST be retried automatically with
  increasing delays, up to a fixed limit, after which it MUST end `dead_lettered` with the last
  failure reason. Retries MUST NOT loop indefinitely. Each automatic retry MUST repeat the dispatch
  checks (FR-008 to FR-010).
- **FR-027**: Users MUST be able to request "retry failed" on a terminal scan. This MUST create a new
  scan, linked to the original, covering only the original's `failed` and `dead_lettered` hosts.
  `refused` hosts MUST NOT be included. The original scan MUST NOT be modified.
- **FR-028**: Users MUST be able to cancel a `queued` or `running` scan. After the cancellation is
  recorded, no `pending` job MAY be dispatched, and in-flight jobs MUST stop within the cancellation
  bound (SC-005). Results collected before cancellation MUST be kept and shown as partial.
- **FR-029**: Cancelling a scan in a terminal state MUST be refused as a conflict. Concurrent
  cancellation and completion MUST resolve to exactly one recorded terminal state.

**Status and history**

- **FR-030**: Users MUST be able to see a scan's current state, its progress (hosts total, finished,
  refused, failed), and its state transitions, with changes visible without a manual reload within
  the status-freshness bound (SC-003).
- **FR-031**: Users MUST be able to list a project's scans newest first, paged, and filter by state,
  scope (target or project) and date range; filters MUST be reflected in the address so the view
  survives a reload and can be shared within the organization.
- **FR-032**: Each target MUST link to the scans that covered it.
- **FR-033**: A scan's detail MUST show who started it, when, its correlation ID, the link to the
  scan it retried (if any), and per host: outcome, reason, result, and the authorization basis that
  applied at dispatch.
- **FR-034**: Scan, job and result records MUST be retained for the life of the organization. This
  specification provides no deletion of scan history.

**Correlation and audit context**

- **FR-035**: Every scan MUST carry the correlation ID of the request that created it, and that ID
  MUST propagate onto every job, every queue message, every worker log entry and every audit entry
  the scan produces. A retry scan MUST record both its own correlation ID and its origin's.
- **FR-036**: Every log entry a worker writes for a scan MUST carry the organization, the user who
  started the scan, the scan and the job; it MUST NOT carry secrets, tokens, or raw tool output.
- **FR-037**: Queue messages MUST identify the organization they belong to, and a worker MUST
  perform all of a job's data access under that organization's tenant scope.

**Transactional email via the outbox**

- **FR-038**: **Every** transactional email — confirmation, resend, password reset, the
  duplicate-registration notice and the password-changed notice — MUST be recorded in the same
  transaction as the state that makes it true (the account or request it concerns, or for a notice
  the event it reports), and MUST be delivered only after that transaction commits. A message MUST
  NOT be delivered for a transaction that did not commit, and no request MAY send email inline. A
  link's token MUST exist, committed, before the email carrying it is sent, and MUST NOT be stored
  in plaintext anywhere, the outbox included (plan research R10: the token is minted at delivery).
- **FR-039**: Email delivery MUST happen outside the request, MUST be delivered at most once per
  recorded message under normal operation, and MUST tolerate a delivery worker being restarted
  mid-delivery without losing the message.
- **FR-040**: Transient delivery failures MUST be retried with increasing delays up to a limit, then
  dead-lettered and visible to operators. A delivery failure MUST NOT change the response the
  requester received.
- **FR-041**: Moving email onto the queue MUST NOT change Spec 001 FR-006: responses to
  registration, resend and reset requests MUST remain indistinguishable whether or not the account
  exists. No path of these requests MAY send email inside the request: a path with a message to send
  records it through the outbox, and a path with nothing to send (a reset or resend for an unknown
  address) records nothing. Neither path's work MAY make response timing reveal which one ran —
  today's synchronous send does exactly that, since a reset for an existing account waits on the
  provider and one for an unknown address does not.
- **FR-042**: A message that no longer applies at delivery MUST be discarded rather than delivered,
  and the discard recorded: its recipient is gone, a newer message of the same purpose supersedes
  it, the confirmation it asks for has already happened, or it is older than its link's lifetime.

**Operations**

- **FR-043**: The system MUST expose, for operators: queue depth, time from queued to running, job
  duration, job outcome counts by reason, dead-lettered counts, and per-organization usage, for both
  scan jobs and email delivery.
- **FR-044**: The readiness check MUST report the queue as a dependency. Scan creation MUST be
  refused with a clear "temporarily unavailable" error when the queue cannot accept work, rather
  than recording a scan that will never run.

### Constitution-Mandated Requirements

- **CR-Tenancy**: This feature creates scans, jobs, per-host results, state transitions, and
  outbound email messages. Every one carries a non-nullable organization identifier and is reachable
  only through the organization's tenant-scoped data layer, with row-level security enabled on each
  new table. **Queue messages are tenant-namespaced** (FR-037), and a worker acts under the scope of
  the organization named in the message — the worker is not an exception to tenant isolation because
  it runs outside a request. Email messages belong to the organization of the account they are
  addressed to; a registration that has not yet created an organization is the one case to settle at
  the plan gate, and any table without an organization identifier is recorded in Complexity
  Tracking.

- **CR-Authorization**: Spec 001 ships one user per organization and no role model, so every scan
  action — preview, create, cancel, retry, read — is available to the organization's authenticated
  member and to nobody else. Every action authorizes on `(actor, organization, scan)` or
  `(actor, organization, target/project)`, never on an identifier alone. A cross-tenant request
  returns not-found, never forbidden, and every new identifier-addressed route joins the existing
  cross-tenant test matrix. When roles arrive, scan creation and cancellation are expected to narrow
  first.

- **CR-Scanning**: **Yes — this is the first feature that dispatches traffic to third-party
  infrastructure.** Every traffic-generating job is gated at dispatch by a fresh Spec 003
  eligibility answer (FR-008), which admits only an ownership verification or a live, in-scope
  authorization grant; an attestation alone is refused as `no_authorization_basis`. The denylist is
  re-applied at dispatch to the host and to every resolved address, regardless of basis, and is not
  overridable by tenant configuration; the organization's exclusions are applied to every resolved
  address too, and a name authorized only by a grant reaches only those resolved addresses a live
  grant also covers (FR-009, FR-010). Rate limits are enforced by the worker per
  organization, per target and per host (FR-013 to FR-016). The basis, its form, and its grant
  travel with each job and its audit entry (FR-012). The probe itself is bounded to name resolution
  and single connection attempts on a small fixed port set (FR-020, FR-021).

- **CR-Audit**: Scan creation (with scope and the preview counts), every dispatch with its
  authorization basis, every dispatch refusal with its reason, cancellation requests, retry
  requests, each scan's terminal state, and each dead-lettered job are written to the append-only
  audit log with actor, organization, scan, and correlation ID. Scan dispatch is named in the
  constitution's own list of security-relevant events. Email delivery outcomes are recorded for
  operators but carry no message body or token.

- **CR-AI**: N/A — this specification uses no model inference. Probe results are recorded as
  observed; nothing is classified or summarized.

### Key Entities

- **Scan**: A request to perform one scan type over a fixed scope (one target, or one project's
  targets at creation time). Carries organization, project, scope, scan type, state, who started
  it, timestamps, correlation ID, optional link to the scan it retries, and summary counts.
- **Scan job**: The unit of work for one host within a scan. Carries its host, state, attempt count,
  terminal reason, the eligibility decision recorded at dispatch (basis, grant, deciding target),
  and its lease.
- **Probe result**: The observation for one host: resolved addresses, addresses skipped and why, and
  per address and port the outcome and time taken.
- **State transition**: An ordered, timestamped record of a scan's or job's change of state, with
  the reason; the source for the scan timeline.
- **Outbound message**: A transactional email recorded for later delivery: recipient, purpose
  (confirmation, resend, reset, duplicate-registration notice, password-changed notice), the user it
  is for, delivery state, attempt count and last failure. Carries no body and no token: a link's
  token is created when the message is delivered.
- **Scan policy**: Operator-set limits — hosts per scan, concurrent scans per organization, scans
  per hour, attempt rates per organization and per host, probe port set, timeouts, retry limit and
  backoff, and the cancellation bound.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can go from an eligible target to a confirmed, queued scan in under one minute
  and three interactions or fewer from the target's page.
- **SC-002**: Creating a scan returns to the user in under one second at the 95th percentile,
  independent of the size of the scope.
- **SC-003**: Every change of scan state is visible to a user watching the scan within 5 seconds.
- **SC-004**: With idle capacity, a queued scan begins running within 10 seconds at the 95th
  percentile.
- **SC-005**: After a cancellation is recorded, no new traffic is sent, and in-flight work stops
  within 30 seconds.
- **SC-006**: In a dispatch truth table covering every Spec 003 eligibility reason and every way
  eligibility can change between launch and dispatch, plus a grant-authorized name resolving outside
  its grant, **zero** connections are made to a host or
  address that is ineligible or denylisted at the moment of dispatch.
- **SC-007**: For 100% of dispatched jobs, the scan record and the audit log can answer who started
  it, for which organization, on which authorization basis, and under which correlation ID.
- **SC-008**: Killing a worker mid-scan loses no job: every job reaches a terminal state, and no host
  has more than one result record.
- **SC-009**: No organization's scans can exceed its rate limits, and one organization reaching its
  concurrency cap does not delay another organization's scans from starting.
- **SC-010**: In fault-injection tests, no confirmation or reset email is ever delivered for a token
  that was not committed, and every committed message is delivered once when the provider recovers.
- **SC-011**: A user can find any past scan in a project and see what authorized each host it
  touched in under 30 seconds.

## Assumptions

- **Scan types**: The reachability probe is the only scan type. Its port set (80 and 443, see
  Clarifications) sends no payload beyond what establishing a connection requires.
- **Passive enrichment**: The constitution allows passive-only enrichment without a basis. This
  specification defines none: name resolution is performed only as part of a probe that is already
  authorized, so every job in this specification is treated as traffic-generating.
- **Policy defaults** (operator configuration, assumed until the plan sets them): 3 concurrently
  running scans per organization; 4,096 hosts per scan; 30 scans created per organization per hour;
  10 connection attempts per second per organization; 1 per second per host; 8 addresses probed per
  host; 5-second connection timeout; 2-minute job wall-clock limit; 3 automatic retries with
  exponential backoff; 30-second cancellation bound.
- **Range expansion**: IPv4 ranges expand up to Spec 003's cap of 1,024 addresses; IPv6 ranges are
  not enumerated, consistent with Spec 003.
- **Live status**: "Without a manual reload" may be met by periodic refresh; push delivery is not
  required.
- **Scheduling**: Scans run on demand only. Recurring and scheduled scans are Spec 009 (Continuous
  Monitoring).
- **Results**: Probe results are stored and shown on the scan; normalized assets, open-port
  inventory and findings are Spec 006. Nothing here creates a finding.
- **Notifications**: The user is not emailed or otherwise notified when a scan finishes.
- **Design**: Spec 002's handoff includes a scan history/detail blueprint; this specification
  implements it and extends it only for the preview and cancel/retry actions.
- **Roles**: One user per organization, as in Specs 001–003.
- **Email timing**: Spec 001's R7 had transient provider failures surface to the user as a retry
  prompt. Under the outbox they are retried in the background instead; the requester always sees
  the same acceptance response (FR-040, FR-041).
- **Stack**: The constitution mandates the queue and worker technology; this specification states
  behavior only and leaves that to the plan.

## Resolved Decisions

### D1 — The one scan type is a reachability probe (2026-10-01)

Real tools are Spec 005's. Shipping no traffic at all would leave the dispatch gate, the denylist
re-check and the rate limits untested against the thing they exist to stop; shipping the first real
tools would pull tool-adapter work forward and make the engine a side effect of an integration
spec. The product owner chose a built-in reachability probe: name resolution plus single connection
attempts on a small fixed port set, inside the isolated worker. It is real traffic, so every control
is exercised for real, and it is small enough to leave the engine as the subject of this
specification.

### D2 — A scan covers one target or a whole project (2026-10-01)

The product owner chose to support both scopes in this specification. Project scans are a fan-out
over target scans, which is why they are Story 3 (P2) rather than a separate engine path: the unit
of dispatch, checking, rate limiting and retry is always the host.
