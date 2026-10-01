# Research: Scan Engine

**Feature**: 004-scan-engine | **Date**: 2026-10-01 | **Plan**: [plan.md](./plan.md)

Phase 0 output. Each entry records the decision, why it was made, and what else was considered.
Every one of them settles a question the spec deliberately left to the plan ("Stack", "Policy
defaults", CR-Tenancy's open case), or one that the spec's requirements raise only when you try
to build them.

---

## R1. Postgres is the record; Celery carries wake-up calls

**Decision**: Every scan, job and outbound message lives in PostgreSQL, and **its row is the only
source of truth about its state**. Celery (on Redis, as the constitution mandates) carries small
messages that say *"look at job X of organization Y"*. A task that receives one **claims** the row
with a single conditional `UPDATE … WHERE state IN (…) AND (lease lapsed) RETURNING`, which writes
a fresh `lease_token` and `lease_expires_at`. If the claim returns no row, the task does nothing.
Every later write by that execution is fenced on `lease_token = :mine`.

Celery settings that follow from this:

| Setting | Value | Why |
|---|---|---|
| `task_acks_late` | `True` | A worker that dies mid-task leaves the message unacknowledged, so it is redelivered |
| `task_reject_on_worker_lost` | `True` | Same, for a killed child process |
| `worker_prefetch_multiplier` | `1` | A worker does not hoard messages another worker could run |
| `broker_transport_options.visibility_timeout` | `300` s | Must exceed the job lease (R8). Redis's default of one hour would hide a lost message for an hour |
| result backend | none | Results go to Postgres; a second, unscoped store of them is a tenant-isolation liability |
| queues | `scans`, `email`, `control` | Email is never stuck behind a 4,096-host scan, and the scheduler tick is never stuck behind either |

**Rationale**: The spec needs leases (FR-025), at-least-once tolerance (FR-024), exactly one
terminal transition (FR-029) and a durable record of every attempt. A broker can provide none of
these, and Celery's own retry state lives in the message, which is lost exactly when it matters.
With fenced claims, a duplicate message, a redelivery after a crash, and the scheduler re-enqueueing
a job all reduce to the same harmless case: a claim that finds nothing to claim. That makes
idempotency a property of one SQL statement rather than of every handler's care.

**Alternatives considered**:
- *Celery as the state machine (task retries, `AsyncResult` for status)*: state disappears with
  the message, status needs a result backend, and nothing can enforce one terminal state.
- *Postgres-only queue (`SKIP LOCKED` polling) with no Celery*: technically sufficient at this
  scale, but it deviates from the mandated stack for no requirement that Celery fails.
- *One Celery task per scan, looping over hosts*: one stuck host stalls the whole scan, a lease
  would cover up to 4,096 hosts, and rate limits could not be shared fairly across scans.

---

## R2. Async code inside a Celery worker

**Decision**: Celery runs a **prefork** pool. Each child process creates **one event loop at
`worker_process_init`**, along with its own SQLAlchemy engines, and runs every task on that loop
through `loop.run_until_complete(handler(...))`. Engines are created after the fork and never
inherited from the parent.

**Rationale**: The whole data layer (`core/db.py`, the Spec 003 resolver, the repositories) is
async, and the resolver is the one piece Spec 004 must not reimplement (FR-008). Calling
`asyncio.run()` per task creates and discards a loop each time. That breaks `core/db.py`'s
module-level engines, which are bound to the loop that created them; the test suite already pins
this (`asyncio_default_fixture_loop_scope = "session"` in `pyproject.toml`). Forking after the
engines exist would share sockets between processes.

**Alternatives considered**:
- *`asyncio.run()` per task with a fresh engine each time*: works, but opens a connection pool
  per task. With 4,096 jobs that means 4,096 pool setups.
- *A sync data layer for the worker*: two implementations of tenant scoping and of the
  resolver's reads. The second copy is the one that drifts.
- *The `gevent`/`eventlet` pools*: monkey-patching under asyncpg and greenlet-based SQLAlchemy
  is a compatibility problem this project does not need.

---

## R3. The scheduler, and the one cross-tenant read it needs

**Decision**: A Celery **beat** schedule fires `control.tick` every **1 second**. The tick is
idempotent: running two of them at once is harmless, because every action it takes is a fenced
conditional update. Each tick:

1. **Promotes** queued scans to `running` for each organization below its concurrency cap
   (FR-014), oldest first.
2. **Enqueues** due `pending`/`retrying` jobs of running scans, within a per-organization
   **in-flight window** (R7).
3. **Reclaims** jobs and messages whose lease has lapsed (FR-025).
4. **Relays** due outbound messages to the `email` queue (R10).
5. **Emits** queue-depth and age gauges (FR-043).

Finding work is the one inherently cross-tenant read in this spec: "which organizations have
something due?" cannot be asked under one organization's context. It is answered by a new
**`recon_dispatch`** login role. That role holds `EXECUTE` on five `SECURITY DEFINER` functions
and **no privilege on any table**. The functions:

- return **identifiers only**: `(organization_id, id)`, plus counts for the gauges;
- are written in `LANGUAGE sql`, so they cannot execute dynamic SQL;
- are owned by a `NOLOGIN` role (`recon_dispatch_reader`) that holds `SELECT` on exactly the
  three tables they read (`scans`, `scan_jobs`, `outbound_messages`). Its only write is a
  column-level `UPDATE (enqueued_at)`, the publish stamp that stops a waiting job from being
  re-published on every tick (`contracts/queue.md`).

Everything after discovery — the claim, the resolver, the probe, the result, the audit entry —
runs as `recon_app` under `set_org_context(organization_id)`. That is the same tenant-scoped path
a request uses (FR-037).

**Rationale**: This is migration 0009's pattern (narrow `NOLOGIN` definer, fixed SQL functions)
and migration 0007's (a separate login role for cross-tenant housekeeping), combined. Unlike 0009's
functions, these do **not** compare against the bound tenant context, because crossing tenants
is their purpose. That is why they return IDs and nothing else, and why only `recon_dispatch` can
call them. A compromised scheduler learns which organizations have work due. It does not learn
what the work is, which host it targets, or anything a tenant wrote.

This is a deviation from Principle III's "all data access through a tenant-scoped layer", so it
is recorded in Complexity Tracking with the rejected alternatives. Principle III is not marked
NON-NEGOTIABLE, so a justification is permitted.

**Alternatives considered**:
- *`BYPASSRLS` on a scheduler role*: permanent, table-wide, and invisible in review. Rejected
  for the same reason 0001, 0004 and 0007 each rejected it.
- *Permissive `USING (true)` policies for `recon_dispatch`, as `recon_maint` has*: the scheduler
  could then read whole rows across tenants, hosts included, which is far more than "is anything
  due?".
- *Iterate over every organization and look under each context*: correct, but the cost scales
  with the number of tenants rather than with the work due, once a second.
- *A custom asyncio scheduler process instead of beat*: no less code, and a second scheduling
  mechanism next to the mandated one.

---

## R4. The launch check: preview, creation, and SC-002's one second

**Decision**: The launch check works **per target, not per host**. The per-host decision is the
dispatch check's job (FR-008).

- **Expansion** (FR-007) is arithmetic and in memory:
  - a domain target expands to itself plus its `derived_targets` rows;
  - an address expands to itself;
  - an IPv4 range expands to its addresses (each range is capped at 1,024 by Spec 003);
  - an IPv6 range is not enumerated and is recorded as skipped with
    `ipv6_range_not_enumerated`.

  Hosts are de-duplicated as a set. **Counting stops at cap + 1**, so a 500-target project of
  `/22`s costs at most 4,097 set insertions before refusing (FR-007a).
- **Preview** (FR-003) is `POST …/scan-previews` and writes nothing. It resolves each in-scope
  target once through the Spec 003 resolver to get its current basis, and applies the
  organization's exclusions to the expanded set in memory. That way a range with a carve-out
  shows its true host count. The result is a host count per target with its basis, and the
  skipped targets grouped by reason.
- **Creation** (FR-004/005) runs, in one transaction, under a per-organization advisory lock:
  1. rate and cap checks (R7);
  2. expansion and the FR-007a count;
  3. resolver calls **until the first eligible target**, to satisfy FR-004;
  4. bulk insertion of the scan, its `scan_targets` snapshot and **one `scan_jobs` row per
     host**, in `pending`.

  Every host gets a job, including hosts of targets that are ineligible at launch. Those jobs are
  refused at dispatch with their reason, which is how Story 3's "skipped, with reasons" is
  recorded: by the same mechanism and in the same place as every other refusal.

**Rationale**: SC-002 bounds creation at one second "independent of the size of the scope". About
500 resolver calls in the request (a project at Spec 003's SC-004 size) is roughly a second on its
own. Calling the resolver per host could mean up to 4,096 calls. Early exit makes creation cost
O(targets until one is eligible) resolver calls plus one bulk insert. Measured precedent: Spec
003's resolver answers in a single indexed round trip, and a multi-row insert of 4,096 narrow rows
takes tens of milliseconds. The preview is not bound by SC-002 and does the full per-target pass,
because it is what the user reads before confirming.

The preview is never reused as authorization. It is not even passed to creation: the confirm
request carries the scope again, not the preview's answer. So the preview cannot become a cached
authorization (spec Overview, "the launch check is a courtesy").

**Alternatives considered**:
- *Resolve every host at creation*: violates SC-002 for large scopes and adds nothing, since
  dispatch must ask again anyway.
- *Create the jobs lazily, at promotion*: keeps creation O(1). But the host count and
  de-duplication must already be computed for FR-007a, and the scan detail would have no hosts to
  show while it is queued.
- *Pass a preview token to creation*: makes the courtesy check load-bearing, which is exactly
  what the spec's Overview forbids.

---

## R5. The dispatch check, per resolved address

**Decision**: For each job, the worker:

1. calls `EligibilityResolver.resolve(host)` freshly (FR-008);
2. if the host is a name, resolves it **once**;
3. decides each resolved address by the table below;
4. connects **only** to the addresses kept by that table, using the address literal, never the
   name (FR-010).

Each resolved address gets its own `resolve(address)` call. That one call applies the denylist,
the organization-wide exclusions and grant containment together, because the resolver already
evaluates them in that order (`contracts/eligibility.md`, Evaluation order).

| Host's own decision | Resolved address's decision | Address is |
|---|---|---|
| ineligible (any reason except `resolution_failed`) | — (not resolved) | job `refused` with the host's reason, no DNS query |
| `resolution_failed` | — | job fails transiently and is retried (FR-011, FR-026) |
| eligible, basis **ownership** | `denylisted` | skipped, `denylisted` |
| eligible, basis **ownership** | `excluded` | skipped, `excluded` |
| eligible, basis **ownership** | `resolution_failed` | job fails transiently and is retried |
| eligible, basis **ownership** | anything else | **probed**: the name's basis covers where it points (Clarification Q2) |
| eligible, basis **grant** | eligible | **probed** |
| eligible, basis **grant** | `denylisted` / `excluded` | skipped with that reason |
| eligible, basis **grant** | `resolution_failed` | job fails transiently and is retried |
| eligible, basis **grant** | any other ineligible reason | skipped, `no_authorization_basis` |

An **address host** (not a name) goes through step 1 only. Its own decision already includes the
denylist and exclusions.

If every resolved address is skipped, the job ends `refused` with the skip reason. When skip
reasons differ, the most restrictive wins (`denylisted` > `excluded` > `no_authorization_basis`),
matching the spec's edge case for an all-denylisted name. A name that does not resolve
(`NXDOMAIN`, or no A/AAAA records) is a **successful** observation (FR-022). A resolver timeout or
`SERVFAIL` is a transient failure, because "the DNS server did not answer" is a fact about the
path, not about the target.

**Rationale**: The table is the whole of FR-009 and Clarification Q2, written so each row is one
test (SC-006's truth table, `contracts/dispatch.md`). Using the resolver for addresses instead of
calling `denylist.py` and the exclusion repository directly keeps a single implementation of
"denylist, then exclusions", in the order the contract fixes. A second copy in the worker is the
version that would drift.

**Alternatives considered**:
- *Check resolved addresses only against `denylist.py`*: misses exclusions, which is the defect
  Clarification Q2 was asked to close.
- *Require every resolved address to be eligible under ownership as well*: makes every
  ownership-verified domain on a CDN unprobeable. Rejected in clarification (Q2, option B1).

---

## R6. The reachability probe

**Decision**: A `ProbeTransport` protocol with two operations, `resolve(name)` and
`connect(address, port, timeout)`. There are three implementations:

- **`NetworkTransport`** (production):
  - `dnspython`'s async resolver (already a dependency since Spec 003) queries A and AAAA with a
    2-second lifetime;
  - `asyncio.open_connection(address_literal, port)` inside `asyncio.wait_for(…, 5 s)`, closed
    immediately after the handshake;
  - no bytes are written, no TLS handshake is made, and nothing is read (FR-020).
- **`FakeTransport`** (tests): scripted answers, call recording, and injectable delays and
  faults. Principle IV forbids touching a real host.
- **`SimulatedTransport`** (development and the CI sweep): deterministic answers derived from the
  host string. It is **refused at startup when `ENVIRONMENT=production`**, so a misconfiguration
  cannot silently turn scans into no-ops in production.

Further rules:
- **Address order** is stable: IPv4 before IPv6, each ascending by numeric value. Only the first
  **8** are probed (FR-021); the rest are recorded as `not_probed` with reason
  `address_limit`.
- **Connection outcomes** are `accepted`, `refused` (RST), `timed_out`, or `unreachable`
  (ICMP/`EHOSTUNREACH`/`ENETUNREACH`), each with the elapsed milliseconds.
- **The job wall-clock limit** (2 minutes) wraps the whole job in `asyncio.timeout`. Exceeding
  it is a transient failure, `job_timeout`.

The transport's output is parsed into the Pydantic `ProbeObservation` model before it touches the
database (Principle V: "tool output is untrusted input").

**Rationale**: The seam sits at the transport, not at the resolver or the job handler, for the
same reason Spec 003 R6 placed the verification seam at the transport. Every control above it
(the dispatch table, the rate limiter, cancellation checks) runs for real in tests, and only the
socket is fake. `SimulatedTransport` exists because the denylist forbids private and loopback
space. A local developer and the CI sweep therefore have no host they are *allowed* to probe, and
the alternative is a quickstart that cannot be run.

**Alternatives considered**:
- *Wrap `naabu` or `httpx` (the ProjectDiscovery CLIs)*: these are Spec 005 tools. Ruling D1
  chose a built-in probe precisely so this spec stays about the engine.
- *A TCP connect through a raw socket with `SO_LINGER 0`*: saves a FIN but needs privileges and
  sends a reset, which looks more hostile and gains nothing at 2 ports per address.
- *Re-resolve the name at connect time*: forbidden by FR-010, since DNS rebinding is the attack.

---

## R7. Rate limits, caps and fairness

**Decision**: Each limit is enforced at the layer that can see it, with operator settings in
`core/config.py` (spec "Policy defaults" adopted as the defaults):

| Limit | Default | Enforced by | Mechanism |
|---|---|---|---|
| Hosts per scan (FR-007a) | 4,096 | API, at creation | Counted during expansion; refused with `422 scan_too_large` |
| Scans created per org per hour (FR-016) | 30 | API, at creation | `COUNT(*)` over `scans(organization_id, created_at)` under the org's advisory lock; `429` with `Retry-After` |
| Active scans per target (FR-013) | 1 | **Database** | `scan_targets.active` + partial unique index on `(target_id) WHERE active`; violation → `409` naming the active scan |
| Running scans per org (FR-014) | 3 | Scheduler | Promotion counts `running`/`cancelling` under the org's advisory lock |
| Connection attempts per org | 10/s | **Worker** | Redis token bucket, one atomic Lua script, key `rl:conn:org:{org_id}` |
| Connection attempts per host | 1/s | **Worker** | Same script, key `rl:conn:host:{org_id}:{host}` |
| Jobs in flight per org | 4 | Scheduler | The enqueue window: a tick enqueues at most `4 − running` jobs per organization |

The worker takes **both** tokens before every connection attempt. While it waits for them, it
re-checks cancellation (R9). If Redis cannot be reached, the limiter **fails closed**: no
attempt is made, and the job fails transiently (`rate_limiter_unavailable`) and is retried.

**Rationale**: Principle II requires rate limits "enforced by the worker, not merely suggested by
tool flags" (FR-015). The token bucket sits immediately before `connect()`, so no code path
reaches a socket without it. Holding FR-013 in a unique index means two concurrent creations
cannot both win, which no application-level check can promise. The in-flight window is what makes
SC-009 hold: a 4,096-host scan never puts more than 4 messages per organization on the `scans`
queue, so another organization's first job is never behind 4,092 of someone else's.

Keys are tenant-namespaced (Principle III: "cache keys … MUST be tenant-namespaced"). The per-host
key includes the organization because two tenants may legitimately probe the same host. Each gets
its own budget, and neither budget reveals the other's activity.

**Alternatives considered**:
- *A per-host limit shared across tenants*: protects the target better, but one tenant's scan
  becomes visible to another as a slowdown, which leaks activity across the tenant boundary.
- *Celery's `rate_limit` task option*: per worker process, not global, and it limits tasks, not
  connection attempts. It is a tool flag in all but name.
- *Rate limits held in Postgres*: possible, but a row write per connection attempt adds
  contention for no gain over Redis, which is already a dependency.

---

## R8. Leases, retries, and what counts as a failure

**Decision**:
- **Lease**: the job wall-clock limit plus 30 s, so **150 s** by default. A worker that dies
  leaves a lease that the next tick after expiry reclaims.
- **Retry schedule**: 3 automatic retries (4 attempts in total). The delay before retry *n* is
  `15 s × 4^(n−1)`, so 15 s, 60 s, 240 s, each with ±20% jitter. After the last attempt the job
  ends `dead_lettered`, keeping the last failure reason (FR-026).
- **Classification**:

  | Outcome | Classified as |
  |---|---|
  | Port `accepted`/`refused`/`timed_out`/`unreachable`, name did not resolve, addresses beyond the limit | **observation**: the job `succeeded` |
  | Host or every resolved address refused by the dispatch table | **refusal**: `refused`, never retried |
  | `resolution_failed`, DNS timeout/`SERVFAIL`, `rate_limiter_unavailable`, `job_timeout`, `lease_expired`, unexpected exception (`internal_error`) | **transient failure**: `retrying`, then `dead_lettered` |
  | Probe output rejected by `ProbeObservation` (`observation_invalid`) | **non-retryable fault**: `failed`, since a retry would reproduce it |
  | Lease expired during cancellation | `cancelled` |

- **Exactly one terminal transition**: the result row, the job's terminal transition, its state
  transition record and its audit entry are written in one transaction, fenced on `lease_token`.
  `probe_results.job_id` is the primary key, so a second result for the same job is a constraint
  violation rather than a duplicate (SC-008).
- **Scan finalization**: in that same transaction, the job locks its scan row (`FOR UPDATE`). If
  no non-terminal jobs remain, it applies FR-019's rule and moves the scan to its terminal state,
  conditional on the scan still being `running` or `cancelling`.

**Rationale**: Every retry re-runs the full dispatch check (FR-026), because the retry is a new
claim of a `pending`/`retrying` job and the claim path is the only path to traffic. A refusal is
never retried, since retrying does not change an authorization fact. "Did not resolve" is never a
failure (FR-022). Locking the scan row is what makes Story 4 scenario 5 (cancellation racing
completion) produce exactly one terminal state: both paths take the same lock.

**Alternatives considered**:
- *Heartbeats instead of a fixed lease*: unnecessary while the job's wall-clock limit bounds
  its run. Spec 005's long-running tools will likely need heartbeats, and that belongs there.
- *Retry connection timeouts*: a port that times out is the observation, and retrying it would
  multiply traffic toward a host that is filtering us.

---

## R9. Cancellation

**Decision**: `PUT …/scans/{id}/cancellation`, in one transaction holding the scan's row lock:

- **`queued`** → every job `cancelled`, scan `cancelled` (FR-019's first rule), and
  `scan_targets.active` cleared.
- **`running`** → scan `cancelling`, `cancel_requested_at`/`_by` recorded, and every
  `pending`/`retrying` job moved to `cancelled` at once. Running jobs are left to stop
  themselves.
- **terminal** → `409 scan_not_cancellable`, and nothing changes (FR-029).

A running job reads its scan's state at three points: before resolving, before each connection
attempt, and every second while it waits for a rate-limit token. On seeing `cancelling`, it
records what it has collected so far and ends `cancelled`. The longest it can go without checking
is one connection timeout (5 s), well inside SC-005's 30 s. A job whose worker died during
cancellation is reclaimed by the lease sweep straight to `cancelled`, never re-dispatched.

**Rationale**: Moving pending jobs in the cancel transaction is what makes "no `pending` job MAY be
dispatched" (FR-028) a database fact rather than a race: a claim requires `pending`/`retrying`,
and after the cancel commits there are none. Polling the scan row is cheap (a primary-key read)
and needs no broker feature. Celery's `revoke` is best-effort and cannot interrupt a coroutine
mid-`connect`.

**Alternatives considered**:
- *Celery `revoke(terminate=True)`*: kills the worker child with a signal, losing the partial
  results FR-028 says to keep, and is not delivered to a message still queued in Redis.
- *A Redis cancellation flag*: faster to read, but it is a second copy of the scan's state, and
  the two can disagree.

---

## R10. The outbox: messages are recorded with their cause; tokens are minted at delivery

**Decision**: A request that sends email does not render it, does not mint the link's token, and
does not touch the broker. It **inserts an `outbound_messages` row** in the transaction that makes
the email true:
- the registration;
- the reset request;
- the resend;
- the duplicate-registration attempt;
- the password change.

That transaction commits before the response leaves (`Depends(scope="function")`, 2026-09-30). The
scheduler relays due rows to the `email` queue.

The delivery task runs under the message's organization context:

1. **Claims** the row with a fenced lease, like a job.
2. **Decides whether the message still applies**, and discards it with a recorded reason if not
   (FR-042):

   | Condition | `discard_reason` |
   |---|---|
   | User row gone, or `user_id` set null by deletion | `recipient_gone` |
   | A newer message of the same purpose exists for the same user | `superseded` |
   | Confirmation or resend, and the user is already confirmed | `already_confirmed` |
   | Older than the purpose's token lifetime (24 h confirmation, 1 h reset) | `expired` |

3. For a token-bearing purpose, **mints the token** with the existing
   `OneTimeTokenService.issue()` (which supersedes outstanding tokens of that purpose). It marks
   the row `sending` and **commits**.
4. Renders the template and **sends** through the existing `EmailSender` adapter.
5. Marks the row `sent`, fenced on the lease, in a new transaction.

Transient send failures retry on R8's schedule, and after the last attempt the message ends
`dead_lettered`. That is visible to operators through FR-043's metrics and never to the requester
(FR-040).

**Rationale**: The 2026-09-30 defect was a link to a token that did not yet exist. Minting at
delivery makes that impossible by construction, because the token is committed *before* the send
in step 3. It also removes the need to store a plaintext token anywhere. The alternative
(minting in the request, as today) forces the outbox row to carry the plaintext until delivery.
Spec 001 R8 hashes tokens at rest precisely so that "a database read does not yield a working
account-takeover link", and an outbox column would undo that. Encrypting it would need a key to
manage and a new dependency, only to protect a value that never needed to exist.

Two side effects, both improvements:
- A token's lifetime now starts when the email is sent, not when it was requested, so an email
  delayed by a provider outage arrives with its full validity.
- A crash between steps 3 and 5 redelivers with a *new* token that supersedes the unsent one.
  The worst case is two emails, of which only the newer link works. That is FR-039's "at most once
  under normal operation" with the abnormal case failing safe.

**Spec alignment**: FR-038's parenthetical said the message is recorded with "the token it
carries". Under this design the message is recorded with **the state that makes it true** (the
account, the reset request, the event), and the token is created by delivery. FR-038, FR-042 and
the Outbound message entity are amended in this same change to say so. The guarantee FR-038
exists for (no email for a transaction that did not commit) is unchanged.

**CR-Tenancy's open question is settled: no table without `organization_id`.** Registration
inserts the organization, its owner and the confirmation message in one transaction
(`services/registration.py` binds the new organization's context before the first insert). So
every message has an organization from the moment it exists. The duplicate-registration notice
belongs to the **existing** account's organization: the router binds that context for the insert,
using the account the pre-authentication lookup found.

**Alternatives considered**:
- *Store the plaintext token in the outbox, encrypted*: key management and a new dependency, to
  protect a secret that minting at delivery never creates.
- *`after_commit` hook that enqueues directly*: lower latency (no wait for the 1 s tick), but it
  touches the broker from the request. That adds a failure mode and a timing difference to the
  exact endpoints FR-041 needs uniform. The tick's relay latency is bounded by its 1 s interval.
- *Keep inline sending and wrap it in a background task (FastAPI `BackgroundTasks`)*: it runs in
  the API process after the response, so it dies with that process, with no retry and no record.

---

## R11. Making the reset and resend paths take the same time

**Decision**: The three account-email endpoints (`/register`, `/password-reset`,
`/resend-confirmation`) get a **response-time floor**: the handler's work runs, then the response
waits until at least `ACCOUNT_EMAIL_RESPONSE_FLOOR_MS` (default **400 ms**) has passed since the
request began. It is applied with `asyncio.sleep` on the remaining time, after the transaction
commits, so it holds no connection. A test measures both paths over repeated requests and asserts
their distributions overlap within a tolerance.

**Rationale**: Moving email to the outbox (R10) removes the dominant difference, the provider
round trip. A known-account reset still does one more indexed read and one more insert than an
unknown-account reset, a difference of about a millisecond. FR-041 says neither path's timing may
reveal which ran. A floor above both paths' 99th percentile makes that hold without trying to make
two different code paths do identical work, which is fragile and has to be re-verified after
every change to either path. 400 ms is well above both paths and well below the point where a
user notices.

**Alternatives considered**:
- *Dummy work on the unknown path (a fake insert, a dummy hash)*: has to track the real path's
  cost forever, and it leaves residue (rows, audit noise).
- *Random jitter*: averages out over repeated requests, which is exactly how timing oracles are
  exploited.

---

## R12. The worker sandbox

**Decision**: There is still **one image** (`backend/Dockerfile`, already non-root and built for
`--read-only`). It runs as three services with different commands:

| Service | Command | Runtime constraints |
|---|---|---|
| `api` | `uvicorn src.main:app` | as today |
| `worker` | `celery -A src.worker.app worker -Q scans,email --pool prefork` | `user: 10001`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `mem_limit: 512m`, `cpus: 1.0`, `pids_limit: 256` |
| `scheduler` | `celery -A src.worker.app beat` and a `control`-queue worker | same constraints; beat's schedule file lives in `/tmp` |

Celery's own `task_time_limit` is set to the job wall-clock limit plus 15 s, as a hard backstop
behind the in-task `asyncio.timeout`. The worker connects to Postgres as `recon_app` (and the
scheduler additionally as `recon_dispatch`), never as the owner. Its network reaches Postgres,
Redis and the internet. The denylist already forbids private, loopback and link-local destinations
at dispatch, which covers the worker's own network neighbours.

**Rationale**: FR-023 and Principle V: non-root, read-only root filesystem, a wall-clock timeout,
and CPU and memory limits. The image was built for this in Spec 001 (T137's note: "which
Principle V mandates for the worker image Spec 004 will add"). One image is what "every service
runs identically in dev, CI, and production" requires.

**Alternatives considered**:
- *A separate worker image*: a second dependency set to keep in step, for no isolation gain,
  since the constraints are runtime flags and not image contents.
- *Spawning a container per job*: the right shape for Spec 005's third-party binaries, and
  unnecessary for an in-process connect with no untrusted executable.

---

## R13. Live status

**Decision**: The scan detail and history screens **poll**: every 2 s while the scan is
non-terminal, and not at all once it is terminal. The scan resource carries `updated_at`. A
response is a small aggregate (state, counts by job state, the latest transitions), so a poll is
one indexed query.

**Rationale**: SC-003 allows 5 s, and the spec's Assumptions accept periodic refresh. A 2 s poll
plus the 1 s scheduler tick stays inside the budget with room for one slow request. Push (SSE,
WebSockets) would add a long-lived connection type the API has never had, plus its proxy and
authentication handling, to save at most 2 seconds.

**Alternatives considered**:
- *Server-Sent Events*: the natural upgrade if a later spec needs sub-second freshness. It is
  not needed here.

---

## R14. Observability: logs, metrics, audit

**Decision**:
- **Correlation** (FR-035): each scan stores the `X-Request-ID` of the request that created it.
  Every Celery message carries `organization_id`, `scan_id`, `job_id` and `correlation_id` as
  message fields. A task binds all four (plus `user_id`, from the scan's `created_by`) into
  structlog's context before doing anything. A retry scan stores its own correlation ID and
  `origin_correlation_id`.
- **Metrics** (FR-043), added to `core/metrics.py`'s registry and emitted as log records exactly
  as Spec 001 designed for this moment:
  - `scan_queue_depth{state}` and `email_queue_depth{state}` (gauges, from the tick);
  - `scan_job_wait_ms` (pending to running) and `scan_job_duration_ms` (histograms);
  - `scan_job_outcomes_total{state,reason}`;
  - `scan_jobs_dead_lettered_total`;
  - `email_deliveries_total{purpose,outcome}`;
  - `scans_created_total{organization_id}` and `scan_connection_attempts_total{organization_id}`
    (per-organization usage).
- **Audit actions**, seven new `AuditAction` members, which need an enum migration as T025a
  established:
  - `scan.created`;
  - `scan.job_dispatched` (with basis, grant and deciding target);
  - `scan.job_refused` (with reason);
  - `scan.cancel_requested`;
  - `scan.retry_requested`;
  - `scan.finished` (terminal state);
  - `scan.job_dead_lettered`.

  Each audit entry is written in the same transaction as the transition it records, so FR-024's
  "no duplicate audit entry" follows from the fenced transition.

  Email delivery outcomes are metrics and log records, **not** audit entries, and carry no body
  or token (CR-Audit).

**Rationale**: Spec 001 T041 chose log-emitted metrics specifically so that "the interesting
counters (queue depth, job latency) are emitted from a process that is not serving HTTP at all".
This is that process.

---

## R15. When the queue is down

**Decision**: `/ready` gains a `queue` dependency, a broker `PING` with a 1 s timeout. Scan
creation checks the broker before inserting, and if it cannot be reached returns
`503 queue_unavailable` with `Retry-After` (FR-044). Account-email endpoints do **not** check the
broker: their outbox row is durable in Postgres, and the relay delivers it once the broker
returns.

**Rationale**: FR-044 forbids "recording a scan that will never run". Because Postgres holds the
record (R1), a scan created during a broker outage *would* eventually run, so the refusal is about
the user's expectation, not about data loss. Email is different: FR-040 forbids a delivery failure
changing the requester's response, and checking the broker there would do exactly that.

---

## R16. A kill switch, which is also the deployment gate's feature flag

**Decision**: There is one operator setting, `SCANS_ENABLED` (default `true`). When it is
`false`:
- `POST …/scans` and `…/retries` return `503 scans_disabled`, and the preview says the same;
- the scheduler's **promote** and **enqueue** steps do nothing, so no new job reaches a worker;
- a worker that claims a job anyway (a message already in Redis) re-checks the setting **before
  the dispatch check** and returns the job to `pending` without an attempt being counted.

Reclaim, relay (email) and the gauges keep running. History stays readable.

**Rationale**: Workflow gate 6 requires that "every phase deploys as a working increment behind
a feature flag where user-visible behavior changes". This is the first phase whose behavior
reaches *someone else's* infrastructure, so the flag is also the control an operator needs when a
complaint arrives: stop all scan traffic now, without a deploy and without losing queued work.
The worker-side check is what makes the switch cover messages already in flight. Turning it off
stops traffic within one job's connection timeout.

**Alternatives considered**:
- *Stop the worker containers*: also stops email delivery, and on restart the backlog is
  dispatched with nobody having decided it should be.
- *A per-organization switch*: useful later for abuse handling, but it needs an operator surface
  this spec does not have.

---

## Resolved technical unknowns

| Unknown | Resolved by |
|---|---|
| Queue technology and its role | R1: Celery on Redis as transport, Postgres as record |
| Async data layer inside workers | R2 |
| How work is found across tenants | R3: `recon_dispatch`, ID-only definer functions |
| Meeting SC-002 with 4,096-host scopes | R4 |
| Per-address authorization under each basis | R5, `contracts/dispatch.md` |
| Probing without real hosts in tests and dev | R6 |
| Where each rate limit lives | R7 |
| Retry and lease timings | R8 |
| Cancellation within 30 s | R9 |
| CR-Tenancy's "message without an organization" case | R10: does not arise |
| Plaintext tokens in the outbox | R10: never stored; minted at delivery |
| FR-041's timing requirement | R11 |
| FR-023's isolation | R12 |
| Deployment gate 6's flag | R16: `SCANS_ENABLED`, which is also the operator's kill switch |
| Policy values | spec Assumptions adopted unchanged; additions: in-flight window 4, lease 150 s, backoff 15 s × 4ⁿ, tick 1 s, poll 2 s, response floor 400 ms |
