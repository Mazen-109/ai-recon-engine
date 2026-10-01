# Contract: Queue Messages and the Scheduler

**FR-035 to FR-037, research R1 and R3.** Messages are **hints, not commands**. Each one names a
row, and the row's state decides whether anything happens (R1). A message that arrives twice, late,
or after the row has moved on does nothing. That is what makes at-least-once delivery safe.

## Queues

| Queue | Consumers | Carries |
|---|---|---|
| `scans` | `worker` | `scan.run_job` |
| `email` | `worker` | `email.deliver` |
| `control` | `scheduler` | `control.tick` (from beat, every 1 s) |

## Message bodies

Every message body is a JSON object validated by a Pydantic model on receipt, with
`extra="forbid"`. A body that fails validation is acknowledged and dropped with an error log. It
is never retried, because a malformed hint cannot become valid.

### `scan.run_job`

```json
{
  "v": 1,
  "organization_id": "uuid",
  "scan_id": "uuid",
  "job_id": "uuid",
  "correlation_id": "uuid"
}
```

### `email.deliver`

```json
{
  "v": 1,
  "organization_id": "uuid",
  "message_id": "uuid",
  "correlation_id": "uuid"
}
```

### `control.tick`

`{}`. The tick finds its own work through `recon_dispatch` (data-model, Roles and functions).

**What never goes in a message**: hosts, addresses, email addresses, tokens, template content,
or anything else a tenant wrote. A message identifies rows and the tenant they belong to,
nothing more. Redis is a shared store, so its contents are treated as visible to every tenant's
worker.

## Handling rules (all handlers)

1. **Bind context first.** Bind `organization_id`, `scan_id`/`message_id`, `job_id` and
   `correlation_id` into structlog's context before any other work (FR-036). `user_id` is added
   once the scan row is read.
2. **Scope every read.** Open a `recon_app` session and call
   `set_org_context(message.organization_id)` (FR-037). The claim's `WHERE` also includes
   `organization_id = :org`. Under RLS a mismatched message finds nothing, and the handler logs
   `queue_message_org_mismatch` and drops it.
3. **Claim or exit.** Use the conditional update from R1. If it returns no row, acknowledge and
   stop.
4. **Fence every write** on `lease_token`. If a write affects 0 rows, the lease was lost: stop
   without writing a result.
5. **Acknowledge late.** Celery acknowledges after the handler returns (`acks_late`). A crash
   before that redelivers the message, and step 3 makes the redelivery harmless.

## The tick

Each step runs in its own short transaction, so one failing step does not stall the others. Each
step is independently idempotent, which makes two concurrent ticks harmless (R3).

| Step | Discovery (as `recon_dispatch`) | Action (as `recon_app`, per organization) |
|---|---|---|
| Promote | `dispatch_orgs_with_queued_scans()` | Under `pg_advisory_xact_lock(org)`: count `running`+`cancelling`; promote the oldest `queued` scans up to the cap (FR-014); write the transitions |
| Enqueue | `dispatch_due_jobs(window)` (stamps `enqueued_at`) | Publish `scan.run_job` for each. The job stays `pending`/`retrying` until a worker claims it |
| Reclaim | `dispatch_expired_leases()` | Fenced on the observed `lease_token`: a job whose scan is `cancelling` moves to `cancelled`; any other job to `retrying` (`lease_expired`), or to `dead_lettered` if its attempts are exhausted. Messages are handled the same way |
| Relay | `dispatch_due_messages(100)` (stamps `enqueued_at`) | Publish `email.deliver` for each |
| Gauges | `dispatch_queue_depth()` | `metrics.gauge(...)` (FR-043) |

**Publishing is stamped, so the queue cannot grow without bound.** The tick sets
`enqueued_at = now()` on each job and message it publishes, in the same statement that selects it.
`dispatch_due_jobs` and `dispatch_due_messages` return only rows whose `enqueued_at` is null or
older than the **republish interval** (60 s). The in-flight window counts rows that are `running`
**or** were published less than 60 s ago.

A message lost in Redis (a broker restart without persistence, as `docker-compose.yml` runs it) is
therefore published again within a minute. A message that is merely waiting is never duplicated
by the tick, and a duplicate that does occur is harmless by step 3. `enqueued_at` is a timestamp,
not a state: no rule reads it except these two functions, so it cannot disagree with the job's
state.
