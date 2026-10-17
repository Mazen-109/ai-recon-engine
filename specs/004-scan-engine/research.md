# Research: Scan Engine

**Phase 0 output for** [plan.md](./plan.md). Every decision below names what it rejected and why.
Ten decisions, R1–R10. Decisions that read existing code cite the file. They describe the code as
it stood at `32f6b3a`, the merge of PR #4.

---

## R1. The outbox lives in PostgreSQL; Celery carries only what has committed

**Decision**: An `outbox_instructions` table is written in the same transaction as the scan (or
message) it concerns. A separate **relay** process reads committed, due rows with
`FOR UPDATE SKIP LOCKED`, publishes each to Celery over Redis, and marks it `dispatched`. Celery
workers execute. The relay is the only component that reads across organizations, and it reads
one table.

**Rationale**: FR-004 requires that a scan exists if and only if its transaction committed. Only
the database can say that. Publishing to Redis from inside the request can lose the job (a crash
between commit and publish) or deliver a phantom (publish, then rollback). Spec 001 already met
this problem in a smaller form: the 2026-09-30 commit-ordering fix, *"The API answered before it
committed"*. The outbox solves it by construction. Publish-then-mark gives at-least-once delivery:
a relay crash between the two republishes the row. FR-016 already requires workers to tolerate
duplicates, so that costs nothing.

**Delayed work goes through the outbox too.** That covers retry backoff (FR-024), waiting for
organization capacity (FR-019), lease checks (R3) and the scan deadline (FR-022). Each is an outbox row with a future
`available_at`. Celery's `countdown`/`eta` was rejected for these: on the Redis transport, ETA
tasks sit in worker memory until due and are redelivered when the visibility timeout elapses. A
15-minute deadline would be exposed to that window, and the timing would live in a place no
query can inspect.

**Alternatives considered**:
- *Publish from the request after commit*: loses the job when the process dies between commit
  and publish. The 2026-09-30 bug was the same failure.
- *Postgres as the only queue, workers polling `scans`*: meets FR-004 with no relay, but replaces
  the constitution's mandated Celery rather than fronting it. The spec's *Stack* assumption rules
  that out.
- *`LISTEN/NOTIFY` instead of polling*: a later optimization only. A notification is lost if no
  listener is connected, so polling would remain as the guarantee anyway. The relay polls at 500 ms,
  which leaves SC-001 and SC-003 a wide margin.

## R2. Celery runs async services on one event loop per worker process

**Decision**: Celery 5 with the Redis broker and the prefork pool. At `worker_process_init`, each
child process creates one event loop and its own SQLAlchemy async engine. Each task is a thin
synchronous function that runs one coroutine on that loop with `loop.run_until_complete`. Tasks
set `acks_late=True` and `task_reject_on_worker_lost=True`. A worker that dies mid-scan therefore
leaves the message to be redelivered, and the scan hold (R3) decides whether the redelivery acts.

**Rationale**: Every service in `src/services` is async, and the eligibility resolver
(`services/targets/eligibility.py`) is an async database call. Running a fresh `asyncio.run` per
task would build and dispose an engine and pool every time, and asyncpg connections are bound to
the loop that created them. One loop per process keeps the pool alive across tasks.

**Alternatives considered**: *`asyncio.run` per task*. It is simpler, but each task would pay a
new connection pool, and the 2026-10-17 entry measured that path at up to 21 s on Windows.
*A non-Celery async worker (arq, SAQ)*: idiomatic for async, but it deviates from the mandated
stack, which is a Complexity Tracking entry this plan does not need to make.

## R3. A scan is taken by compare-and-set on its own row, with a lease

**Decision**: A worker takes a scan with one conditional `UPDATE`. It sets `state='running'`,
`lease_owner` and `lease_expires_at = now() + lease`, under the condition that the scan is
`queued`. Zero rows updated means another worker holds the
scan, or it is terminal, and the task returns without acting. Every later state change of that
attempt is conditional on `lease_owner` still matching. Every transition is the same kind of
conditional update, guarded on the expected current state.

**Rationale**: This one mechanism provides FR-013 (concurrent transitions resolve so that exactly
one succeeds), FR-016 (a duplicate delivery does nothing; a lost worker's hold lapses), and
FR-012 (a late result from an attempt whose lease was taken over is discarded). Each of those is a
property of a single row, so each can be tested by racing two sessions.

**Taking over a lapsed lease is two transitions, not one.** Running → Queued `worker_lost`, then
Queued → Running, in one transaction. A direct Running → Running would be an edge FR-010 does not
list, and the transitions log would not show that a worker was lost.

**Lease length**: 45 s, renewed every 15 s while a step runs. The spec's assumption puts the
lapse under a minute.

**Who notices a lapse.** A `scan.lease_check` outbox instruction is due shortly after each lease
expiry and re-arms itself while the lease is renewed. Celery's own redelivery is not the recovery
path: on the Redis transport an unacknowledged message returns only after `visibility_timeout`,
which is set above the scan deadline precisely so that it never races a legitimate attempt. Found
by `/speckit-analyze`. Before that, nothing re-ran a scan whose whole worker had died until the
15-minute deadline failed it.

**Alternatives considered**: *A Redis lock*. It sits outside the transaction that records the
transition, so lock and state can disagree. *An advisory lock*: it is held only for the
duration of a session, which a crashed worker cannot release on purpose but a pooled connection
can keep alive by accident.

## R4. Which database role does which job

**Decision**:

| Process | Role | Reads/writes |
|---|---|---|
| API | `recon_app` (existing) | Scans, transitions, attempts, outbox inserts, under the request's organization context |
| Worker | `recon_app` (existing) | The same, after binding `app.current_org_id` from the instruction it was handed. **No tenant query runs before that binding** |
| Relay | `recon_relay` (**new**) | `SELECT`/`UPDATE` on `outbox_instructions` only, through a policy that admits every row of that table. It has no privilege on any other table |

**Rationale**: The relay is cross-tenant by definition, as the retention purge is. Migration
`0007_maintenance_role.py` settled how to handle that shape: a dedicated role with policies on
named tables, not `BYPASSRLS`. The same argument applies here. An instruction's payload is ids
only: organization, scan or message, and correlation ID. So the one table the relay can read holds
no tenant data beyond the fact that work exists. The worker gets no cross-tenant privilege at
all. It learns its organization from the instruction and from then on is an ordinary RLS-bound
session, so a bug in a step cannot read another organization's rows.

**Alternatives considered**: *Run the relay as `recon_maint`*. That role's narrow scope is its
documented virtue. Widening it to a second, unrelated job would end that. *Make
`outbox_instructions` a non-tenant system table*: it would need a Complexity Tracking entry,
and it would lose RLS on a table the API writes to on every scan.

## R5. The preflight step resolves, then applies the same denylist module

**Decision**: The preflight step (FR-020) works by target kind:
- **Domain**: resolve A and AAAA with `dnspython`'s async resolver, with a 5 s total timeout.
  Run every returned address through `services/targets/denylist.py`.
- **Address**: check the address itself.
- **Range**: check the network for overlap.

Then it records the resolved set on the attempt. If NXDOMAIN or NODATA comes back for both
families, the result is `unresolvable` (Failed). Timeouts and SERVFAIL are transient and are
retried. Any denylisted address makes the scan Blocked as `denied_by_denylist`.

**Rationale**: `denylist.py` is pure and imported, not called over HTTP. Spec 003's plan split it
out *"so that Spec 004's worker re-applies the denylist at dispatch… by importing the same
module"*. FR-021's "the same denylist" is met by literal reuse. The resolver sits behind a small
port with a fake adapter, as Spec 003's verification checkers do, so no test performs a real
lookup (Principle IV).

**Alternatives considered**: *Ask the eligibility resolver about each resolved address*. That
would refuse almost every domain scan: a verified `example.com` does not authorize the cloud
provider address it resolves to, and Spec 003 never intended a name's eligibility to depend on its
addresses' eligibility (Spec 003 edge case *"Grant-authorized address and a domain resolving into
it"*). What the addresses must clear is the **denylist**, which applies regardless of basis.

## R6. Eligibility is asked through the existing resolver, and its basis is snapshotted

**Decision**: Creation and every step call `eligibility.resolve(organization_id, target.value)`,
the function `contracts/eligibility.md` (Spec 003) defines. On creation the decision's `basis`,
`basis_grant_id` and `matched_target_id` are copied onto the scan. On every later check the
answer must still be eligible. If it is not, the scan becomes Blocked with
`target_no_longer_eligible`, and the decision's `reason` is stored verbatim as
`eligibility_reason`.

**Rationale**: The contract guarantees the resolver never raises, never caches, and fails closed
as `resolution_failed`. So the worker can call it before each step without its own error handling
around an authorization check. A `resolution_failed` during a step is treated like any other
*no*: the scan is Blocked, not retried. Retrying an authorization check that could not be read is
how a failure becomes permission.

The snapshot answers *what authorized this* after the grant has lapsed. Principle II requires that
per scan, and the clarified FR-034 requires the audit entries to carry it even after the scan row
is deleted. That holds because every scan audit entry copies the basis into its metadata.

## R7. Account emails: an encrypted, scrubbed message row

**Decision**: An `outbound_messages` row is written in the request's transaction, with an outbox
instruction pointing at it. All five Spec 001 sends move: confirmation, resend, reset,
duplicate-registration notice, and password-changed notice (the spec's FR-035 was corrected at
this gate). The rendered message is stored **encrypted** (AES-GCM, key from settings), because it
contains a usable single-use link. The ciphertext is **set to null on delivery**, and also when
the token it carries expires, whether or not it was delivered. The row keeps kind, recipient hash,
attempts and outcome for the operator (FR-036).

**Rationale**: `one_time_tokens` stores token *hashes*. Writing the plaintext link into an outbox
column would put a working credential into the database in a form the tokens table was designed
never to hold. Encrypting it, then deleting it once it has done its job, keeps the window as small
as delivery allows.

**Tenancy**: Every row belongs to the organization of the account it addresses. The two pre-auth
paths already bind that context. `request_password_reset` calls `set_org_context` with the
organization `find_organization_for_email` returns. The duplicate-registration branch will do the
same, which is the precedent, not a new privilege.

**Timing (FR-037, Spec 001 FR-006)**: the response no longer waits on SMTP on any branch, and that
removes a timing difference rather than adding one. The duplicate branch now performs the same kind
of write as the new-account branch. A test compares the two branches' response-time distributions,
as Spec 001's anti-enumeration test does.

**Alternatives considered**: *Store only the token id and re-render at delivery*. The raw token
cannot be recovered from its hash, so that would mean storing the raw token anyway. *A
`BackgroundTasks` stopgap*: rejected by the project log's open item. It runs before the response
is sent but after nothing in particular, and it gives no retry.

## R8. Live status is polling, two seconds while active

**Decision**: The scan detail page and any history list showing an active scan refetch every 2 s
with TanStack Query's `refetchInterval`, and stop once every scan shown is terminal. No server push.

**Rationale**: SC-003 allows 5 s. The relay's 500 ms poll plus a 2 s client poll fits with room to
spare. Push (SSE or WebSocket) would add a long-lived connection type that the API, the vite proxy
and the deployment have never carried, for a page that changes about four times in its life.
Polling stops on terminal states, so an idle tab costs nothing.

## R9. Concurrency: one per target by constraint, N per organization by the worker

**Decision**: FR-008 (one active scan per target) is a **partial unique index** on
`scans(target_id) WHERE state IN ('queued','running','cancelling')`. A second request fails at
the database, and the API maps that violation to `409` naming the active scan. FR-019 (at most N
Running per organization) is enforced when a scan is taken. The take runs under a transaction-scoped
advisory lock on the organization. It counts Running scans, and if the count is N or more it leaves
the scan Queued and writes a deferred instruction for 5 s later.

**Rationale**: A check-then-insert in application code races, and the race is exactly two scans of
one target. The partial index makes the rule impossible to break. It does not merely make it
unlikely. The organization limit cannot be a constraint, because it is a count. The advisory lock
serializes only takes within one organization, so tenants do not contend with each other.

## R10. The state machine is a table in code, and a test enumerates it

**Decision**: `services/scans/lifecycle.py` declares the transition set from FR-010 as one frozen
mapping. Every transition goes through one function that performs the conditional update (R3) and
appends the `scan_transitions` row in the same statement batch. A state test is generated per
allowed transition, and one per disallowed pair, which asserts refusal and no change. Principle IV
requires *"a state test per scan-lifecycle transition, including failure and cancellation paths"*.
Generating the tests from the mapping means a transition added without a test cannot exist.

The database backs it with a `CHECK` on the state's value set and a trigger that refuses an
`UPDATE` of a terminal row's `state` (FR-012). Application code cannot route around a rule it does
not own.

**Alternatives considered**: *A state-machine library*. It is one more dependency for about 30
lines, and it would hide the transition set behind a DSL a reviewer must learn to check it against
FR-010.
