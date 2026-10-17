# Quickstart: Scan Engine

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Data model**: [data-model.md](./data-model.md) · **Contract**: [contracts/openapi.yaml](./contracts/openapi.yaml)

This guide runs and validates Spec 004 by hand: nine scenarios, then the Definition of Done. The
quickstarts for Spec 001 and Spec 003 are prerequisites. These scenarios assume a confirmed account,
an active project, one **verified** domain target, and one address target covered by a **live
grant**. Spec 003's Scenarios 4 and 6 produce both.

No scenario here sends traffic to a target. The preflight step queries DNS resolvers only (FR-020).

## Prerequisites

```bash
docker compose up -d
```

```bash
cd backend && .venv/Scripts/python.exe -m alembic upgrade head
```

Confirm `0013_scan_engine` and `0014_outbound_messages` applied, and that RLS is **forced** on all
five new tables:

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace AND relname IN ('scans','scan_transitions','scan_attempts','outbox_instructions','outbound_messages');"
```

Both boolean columns must be `t` on all five rows.

Start the API and UI the usual way (`scripts/dev.ps1`). Then start the two new processes, each in
its own terminal. The relay publishes committed outbox rows, and the worker executes them:

```bash
cd backend && .venv/Scripts/python.exe -m src.workers.relay
```

```bash
cd backend && .venv/Scripts/celery.exe -A src.workers.app worker --pool=solo --loglevel=info
```

`--pool=solo` is for Windows only. CI and the container image use prefork (research R2).

---

## Scenario 1: Start a scan and watch it finish (US1)

Open the verified domain target and choose **Start scan**.

- The scan appears at once as **Queued**, becomes **Running**, then **Succeeded**, with no reload.
  Each change shows within 5 s (SC-003), and the whole run takes under 30 s (SC-001).
- The scan page names the user, the basis (*ownership*), and the transitions in order, and shows
  one attempt listing the addresses preflight resolved.
- The target's list entry shows the last scan as Succeeded (SC-012).

## Scenario 2: Refusal, with Spec 003's reason (US2)

Add a new domain with the attestation only, then try to scan it.

- No scan is created. The page states the reason from Spec 003's eligibility answer:
  *no_authorization_basis*.
- Confirm that the refusal was audited and that no scan exists:

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT action, audit_metadata->>'eligibility_reason' FROM audit_entries WHERE action = 'scan.refused' ORDER BY occurred_at DESC LIMIT 1;"
```

Repeat with a retired target and a target in an archived project. Each refusal names its own reason
(SC-002).

## Scenario 3: Eligibility lost while queued is Blocked, not Failed (US2)

Stop the worker. Start a scan of the grant-covered address, which stays **Queued**. Revoke the grant.
Start the worker again.

- The scan ends **Blocked**, reason *target no longer eligible*, with `grant_revoked` attached. Its
  attempt list is empty, because the preflight step never ran (SC-004).
- On the dashboard, the Blocked count went up and the Failed count did not.

## Scenario 4: The denylist at dispatch (US2 AS6)

Point the development resolver override at a reserved address for the verified domain:
`RECON_DEV_RESOLVER_OVERRIDES='example.com=192.0.2.10'`. Restart the worker, then scan the domain.

- The scan ends **Blocked**, *denied by denylist*, even though its basis is a current ownership proof.

## Scenario 5: Cancel queued and cancel running (US3)

With the worker stopped, start a scan and cancel it. It becomes **Cancelled** at once. Start the
worker; the scan never runs.

Then set `RECON_DEV_PREFLIGHT_HOLD_SECONDS=20`, restart the worker, start a scan, wait for
**Running**, and cancel.

- The scan shows **Cancelling** at once and **Cancelled** within 10 s (SC-005).
- Cancelling again returns the scan unchanged, and no second audit entry is written.

## Scenario 6: A worker dies mid-scan (US4, SC-006, SC-007)

With the 20 s hold still set, start a scan. When it is **Running**, kill the worker process outright
(not with Ctrl-C). Start a new worker.

- Within a minute the scan returns to Queued with reason *worker lost*, then runs again and succeeds.
- It has two attempts. The first is `lease_lost`. There is exactly one scan and one Succeeded
  transition.

## Scenario 7: Retries, exhaustion and a user retry (US4)

Set `RECON_DEV_RESOLVER_FAIL=servfail` and restart the worker. Start a scan.

- Four attempts are recorded, with waits that grow between them. The scan ends **Failed**,
  *retries exhausted*, and the instruction appears as `dead`:

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT kind, status, attempts, last_error FROM outbox_instructions WHERE status = 'dead';"
```

Unset the variable, restart the worker, and choose **Retry** on the failed scan. A new scan runs
and succeeds, both scans link to each other, and the failed scan is unchanged.

## Scenario 8: History (US5)

Run scans across two targets of one project. Each target's history shows only its own scans, and
the project's history shows all of them. Filter the project history to `blocked`, reload, and the
filter survives.

## Scenario 9: Emails only after commit (US6)

Register a new account. The confirmation arrives in Mailpit (`http://localhost:8025`) and its link
confirms. Stop Mailpit, request a password reset, and start Mailpit again within a minute. Exactly
one reset email arrives, and its link works.

```bash
docker compose exec postgres psql -U postgres -d recon -c "SELECT kind, state, attempts, sealed_body IS NULL AS scrubbed FROM outbound_messages ORDER BY created_at DESC LIMIT 3;"
```

Every delivered row reads `scrubbed = t` (research R7).

---

## Definition of Done

- [ ] All nine scenarios pass against a database created empty (`DROP DATABASE`, then `alembic upgrade head`).
- [ ] The six local gates are green, and CI is green on all of its jobs, including the live-DOM sweep with the scan screens added to it.
- [ ] Every allowed transition and every disallowed pair has a state test, generated from the transition table (research R10).
- [ ] The cross-tenant matrix covers every new id-addressed route, plus a scan started against another organization's target on an otherwise valid request.
- [ ] A query confirms zero scans exist without a basis: `SELECT count(*) FROM scans WHERE basis IS NULL` returns `0`.
- [ ] One correlation ID, followed from the creating request, appears on the scan, its transitions' log lines, its outbox rows, and every audit entry (SC-008).
- [ ] The project log's open item *"Emails are dispatched before the transaction that makes them true commits"* is closed.
