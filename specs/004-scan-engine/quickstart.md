# Quickstart: Scan Engine

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Data model**: [data-model.md](./data-model.md)
· **Contracts**: [openapi.yaml](./contracts/openapi.yaml), [dispatch.md](./contracts/dispatch.md), [queue.md](./contracts/queue.md)

How to run and validate Spec 004 by hand: ten scenarios, then the Definition of Done. Spec 003's
quickstart is the prerequisite. These scenarios assume a confirmed account with one active
project holding:
- a **verified domain**;
- an **address covered by a live grant**;
- a **domain carrying only an attestation**;
- an **IPv4 /29 range** covered by a grant.

## Prerequisites

```bash
docker compose up -d                 # postgres, redis, mailpit, and now worker + scheduler
cd backend && uv run alembic upgrade head
```

Locally, the worker runs with `SCAN_PROBE_TRANSPORT=simulated` (research R6). The denylist
forbids every private and loopback address, so a developer machine has no host it may legitimately
probe. The simulated transport answers deterministically and opens no socket. It refuses to start
when `ENVIRONMENT=production`. Its rules:

| Host begins with | Simulated answer |
|---|---|
| `nx-` | NXDOMAIN |
| `flaky-` | DNS `SERVFAIL` (a transient failure, so it retries) |
| `slow-` | Every connection takes 4 s (for the cancellation scenarios) |
| anything else | 1–3 public addresses derived from the name; port 443 accepts, port 80 refuses |

Check that the new tables have RLS **forced**, and that the dispatch role can read no table:

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relname IN ('scans','scan_targets','scan_jobs','probe_results','scan_state_transitions','outbound_messages');"
docker compose exec postgres psql -U postgres -d recon -c "SELECT has_table_privilege('recon_dispatch','scan_jobs','SELECT');"
```

Every boolean in the first query must be `t`. The second query must return `f`.

---

## Scenario 1: Launch a target scan and watch it finish (Story 1)

Open the verified domain and choose **Start scan**.

- The preview lists the hosts, each with **Ownership** as its basis, before anything is queued.
- Confirm. The page shows **Queued**, then **Running**, then **Succeeded** without a reload, each
  change appearing within 5 s (SC-003).
- Each host shows its resolved addresses, 443 *accepted* and 80 *refused*, and the basis that
  authorized it.

Then check that the scan's correlation ID reached every audit entry it produced (SC-007):

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT action, count(*) FROM audit_entries WHERE correlation_id = (SELECT correlation_id FROM scans ORDER BY created_at DESC LIMIT 1) GROUP BY action;"
```

The result should show `scan.created` once, `scan.job_dispatched` once per host, and
`scan.finished` once.

## Scenario 2: Nothing authorized, nothing queued (Story 1, scenarios 5–6)

Choose **Start scan** on the attestation-only domain. The preview cannot be confirmed and says
**No authorization basis**. A direct `POST …/scans` returns `422 nothing_eligible`, and the
`scans` table gains no row.

## Scenario 3: The dispatch check catches what changed (Story 2)

```bash
docker compose stop worker
```

Start a scan of the grant-covered address. It stays **Queued**. Revoke the grant, then:

```bash
docker compose start worker
```

The job ends **Refused, grant revoked**, and the scan ends **Refused**. In the worker log, the job
has a `scan.job_refused` line and **no** connection line. Repeat with an exclusion added instead
of a revocation: the result is **Refused, excluded**.

The other dispatch rows, which need DNS answers this scenario cannot arrange (a name moving into
reserved space, a CDN outside the grant), are covered by `test_dispatch_truth_table.py`'s 32 rows.
Run that suite and read its names.

## Scenario 4: A project scan, and the host cap (Story 3, FR-007a)

Choose **Scan project**. The preview counts the hosts to probe, and groups the skipped targets
by reason (the attestation-only domain appears under *No authorization basis*). Confirm. The scan
ends **Partially succeeded**: probed hosts succeed, and the attestation-only domain's job is
refused.

Then set `SCAN_MAX_HOSTS_PER_SCAN=4` and restart the API. The preview now says the scope is too
large and gives both numbers, and `POST …/scans` returns `422 scan_too_large` with `host_count` and
`host_cap`.

## Scenario 5: One active scan per target (FR-013)

While a scan of the verified domain is queued, start another one. The response is
`409 scan_already_active`, naming the first scan.

## Scenario 6: Cancel (Story 4)

Add a target named `slow-a.<your verified domain>` and scan it. While it is **Running**, cancel it.
The state shows **Cancelling** and then **Cancelled** within 30 s (SC-005). Hosts probed before the
cancellation keep their results and are marked as from an incomplete scan. Cancelling again returns
`409 scan_not_cancellable`.

## Scenario 7: Kill a worker mid-scan (SC-008)

Scan the /29 range. While it is running:

```bash
docker compose kill worker && docker compose start worker
```

Every job still reaches a terminal state. Then confirm that no host has two results:

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT count(*) FROM scan_jobs j JOIN probe_results r ON r.job_id = j.id GROUP BY j.scan_id, j.host HAVING count(*) > 1;"
```

This must return no rows. (It cannot, because the primary key is the job. The query is here to
show that.)

## Scenario 8: Automatic retries, then retry what failed (Story 5)

Scan `flaky-x.<your verified domain>`. The host page shows its attempts climbing with growing
gaps (15 s, then 60 s, then 240 s), and it ends **Dead-lettered, DNS unavailable**. The scan ends
**Failed**. Choose **Retry failed**: a new scan is created and linked to the original, covering
that one host only. The original scan is unchanged.

## Scenario 9: Scan history (Story 6)

Open the project's **Scans** tab and filter by **Refused**. The address bar now carries the filter,
and reloading keeps it. Open a scan: its timeline is in order with timestamps, and each host
shows the basis that applied *at dispatch*. Open the verified domain target: its scans are
reachable from it.

From a second organization's session, request the first organization's scan by ID. The response
is `404`, never `403`.

## Scenario 10: Email is sent after it is true (Story 7)

```bash
docker compose stop worker scheduler
```

Register a new account. The response is the usual acceptance, Mailpit (`http://localhost:8025`)
receives **nothing**, and `outbound_messages` holds one `pending` row with no token in any column.

```bash
docker compose start worker scheduler
```

The confirmation email arrives once, and its link works on the first click. Request a password
reset for that address and for an address that has no account: both responses take about the
same time (the floor is 400 ms, R11), and only one email arrives.

---

## Definition of Done

- [ ] All ten scenarios above pass against a database created empty.
- [ ] `uv run pytest`: all green. Coverage ≥ 80% on `src/` (CI's `--cov-fail-under=80`).
- [ ] `uv run pytest tests/security -v`: cross-tenant matrix extended to all 8 new operations;
      `test_dispatch_boundary.py` green.
- [ ] `test_dispatch_truth_table.py`: all 32 rows. Zero connections to anything ineligible
      (SC-006).
- [ ] `test_email_timing.py`: known- and unknown-account reset and resend timings overlap within
      tolerance (FR-041).
- [ ] Frontend: `npm run lint`, `typecheck`, `test:coverage` green; the live-DOM sweep covers the
      scan preview, history and detail screens.
- [ ] `PROJECT-LOG.md`: the phase entry is written, and the open item "Reset and resend responses
      take longer when the account exists" is closed with the commit that closes it.
