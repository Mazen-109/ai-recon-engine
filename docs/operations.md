# Operations runbook — Specs 001 and 003

What an operator needs at 3am. Written for someone who did not build this and is reading
it under pressure, so each section leads with the decision, not the background.

Scope is Spec 001 — identity, projects, the dashboard, account settings, and the
operational surface — plus Spec 003's target management (targets, ownership verification,
authorization grants and exclusions), the Spec 004 scan engine, and the Spec 006 HexStrike
execution backend (§10). For the scan lifecycle itself (queue, leases, retries) see Spec
004's runbook material; this file covers the HexStrike backend's deploy, isolation and config.

---

## 1. The two probes mean different things

| Endpoint | Question | Considers dependencies | Failure means |
|---|---|---|---|
| `GET /health` | Is this process alive? | **No** | The process is wedged. Restart it. |
| `GET /ready` | Should traffic come here? | **Yes** | Drain this replica. Do **not** restart it. |

Both are unauthenticated and deliberately uninformative — dependency **classes** only, no
hostname, port, driver error, or version string. If you need detail, it is in the logs.

**Never wire liveness to dependency checks.** During a database blip every replica would
fail liveness at once, the orchestrator would restart all of them, and nothing would be
left to serve when the database returns — plus you lose the processes you wanted to
inspect. `tests/integration/test_liveness_independent.py` exists to keep them apart.

A `/ready` body looks like this and never grows under failure:

```json
{"status":"not_ready","dependencies":{"database":{"status":"ok"},"cache":{"status":"ok"},"schema_version":{"status":"failing"}}}
```

### `database: failing`

PostgreSQL is unreachable or refusing connections from `recon_app`. The replica has already
removed itself from rotation. Check the database first, connection limits second, then
credentials. Sign-in and every tenant-scoped read will be failing.

### `cache: failing`

Redis is unreachable. **This is not cosmetic.** Redis holds the sign-in throttle and the
session-revocation cache, so while it is down:

- failed sign-in attempts are not counted, which removes the brute-force bound;
- revoked access tokens are not recognised until they expire (up to 15 minutes), so
  "sign out this device" and the session termination on password change both degrade from
  immediate to eventual.

Treat a prolonged Redis outage as a security event, not just an availability one.

### `schema_version: failing`

See §2 — it has its own procedure and its own historical footgun.

---

## 2. Schema mismatch

**Symptom**: `/ready` reports `schema_version: failing`, or the process refuses to start
with `Database schema revision does not match this build. Run 'alembic upgrade head'
before starting the service.`

**Meaning**: the migration head this build was compiled against is not the revision
recorded in `alembic_version`. The guard is deliberate — operating on a schema the code
does not understand is worse than not starting, because it accepts writes that land
against columns meaning something else and the damage surfaces later in data instead of
immediately in a log.

**Procedure**

1. Find both revisions in the log. The response body never contains them; the log line
   does:
   ```
   {"event":"schema_revision_mismatch","expected":"0006_alembic_version_grant","actual":"0005_projects"}
   ```
2. If `actual` is *behind* `expected`, the migration step was skipped. Run it:
   ```bash
   cd backend && uv run alembic upgrade head
   ```
3. If `actual` is *ahead* of `expected`, an older build is being rolled out over a newer
   schema. **Do not downgrade to fix a rollout.** Roll the application forward to the
   matching build; a downgrade discards whatever the newer migration added.
4. Restart the replicas. Migrations run before application rollout by policy, so a healthy
   deploy never reaches this state.

> **Known historical cause — fixed in `0006`.** Before that migration, `recon_app` had no
> `SELECT` grant on `alembic_version`. The check raised `InsufficientPrivilegeError` on
> every call, was swallowed, and returned `failing` — so `/ready` answered 503 on a
> perfectly healthy service and `uvicorn src.main:app` refused to boot. If you are running
> a build older than `0006` and this symptom appears against a database you know is
> migrated, that is the cause. Confirm with:
> ```bash
> psql -U recon_app -c "SELECT version_num FROM alembic_version"
> ```
> A permission error rather than a revision means you have this bug.

---

## 3. Log fields

One structured JSON record per completed request, plus records for notable events. Every
line carries `event`, `level`, `timestamp`, and `logger`.

| Field | On | Meaning |
|---|---|---|
| `correlation_id` | every request | The trace key. Echoed to the client as `X-Request-ID`. |
| `organization_id` | authenticated requests | Tenant. Present once the principal resolves. |
| `user_id` | authenticated requests | Actor. |
| `method` · `path` · `status` · `duration_ms` | `request_completed` | `path` is the **route template**, not the URL — query strings are never logged. |
| `action` · `outcome` · `resource_type` · `resource_id` · `meta_*` | `audit_recorded` | One per audited action — every state change to a target, challenge, grant or exclusion, and every auth event. `resource_id` is the target or grant id. `meta_*` is the audit entry's **allowlisted** metadata only, so the verification token, the observed evidence and a grant's evidence reference cannot appear. |

**What changed a target**: grep its id. Every `audit_recorded` line for it carries the
request that did it, and that request's `correlation_id` leads to the rest.

**Tracing one request end to end**: take the `X-Request-ID` from the client's response
headers and grep it. If the caller supplied a well-formed UUID in `X-Request-ID`, it is
reused, so a trace can span an upstream hop. A malformed value is replaced rather than
propagated — accepting arbitrary caller text would be a log-injection vector.

**Secrets are never logged.** A redaction processor runs last in the chain, so it sees the
final event dict and cannot be bypassed by a call site. `tests/security/test_log_leakage.py`
exercises every auth flow and `tests/security/test_target_log_context.py` the verification
and grant flows, each asserting the actual secret values never appear. If you find a
credential in a log, that is a P1 and a test gap, not a configuration problem.

---

## 4. Metrics

In-process registry emitting a structured log record per observation; `snapshot()` exposes
the current values. There is no scrape endpoint in Spec 001 — that is a deployment
concern and can wrap `snapshot()` without changing this code.

| Metric | Read it as |
|---|---|
| `http_requests_total` | Traffic, labelled by method/path/status. |
| `http_request_duration_ms` | Latency. The Argon2id verification on sign-in is deliberately ~100ms — that is the hash cost, not a fault. |
| `http_errors_total` | 5xx only. Any sustained non-zero rate is actionable. |
| `auth_login_attempts_total` | Labelled by outcome: `success`, `invalid_credentials`, `email_not_confirmed`, `throttled`. A rising `invalid_credentials` with flat `success` is credential stuffing. |
| `auth_throttle_trips_total` | Labelled `account` or `source`. Counts **lockouts**, one per trip — not rejected attempts. See §5. |
| `session_reuse_detected_total` | **Any non-zero value deserves a look.** A rotated refresh token was replayed, which means either a stolen credential or a client bug. The whole session family is revoked automatically. |
| `tenant_authenticated_requests_total` | Per-tenant usage. Unlabelled in the registry on purpose — the tenant is on the log record, where cardinality is free. |
| `audit_write_duration_ms` | Audit writes are on the request's critical path by design. This is how that stays an observed cost rather than an assumed one. |
| `email_send_duration_ms` · `email_send_failures_total` | Email is synchronous until Spec 004 supplies a queue, so its latency is part of the request. |
| `verification_attempts_total` | Labelled by `method` and `outcome`. A rise in `unreachable` across many tenants is the resolver or the network, not the users; a rise in `record_mismatch` is users publishing the wrong value. `refused_rate_limit` means no lookup was made. |
| `eligibility_decisions_total` | Every answer the resolver gives, labelled `eligible` and `reason`. **`resolution_failed` is the one to alert on**: the resolver could not complete and refused by default, which is safe and is also an outage. |
| `targets_by_status` | **Gauge, log-only** — see below. One record per status after each change to an organization's inventory; the latest record per organization is its size. |
| `grant_expiry_horizon_seconds` | **Gauge, log-only.** Seconds until the organization's soonest live grant lapses (`state=live`), or `state=none_live`. Expiry is the only authorization change with no act behind it, so this is the warning before targets stop being scannable. It is emitted when grants change, not on a clock — compute the remaining time from the record's `timestamp`. |

**Why two of these are not in `snapshot()`.** A level is true of one organization. Held in
the registry it would need a key per tenant — unbounded — or would report whichever tenant
wrote last as though it were the service. They are `metric_gauge` log records instead,
carrying `organization_id`, which is the same argument as
`tenant_authenticated_requests_total` applied to a value rather than a label.

---

## 5. Throttle trips

**Symptom**: users report being locked out of sign-in; `auth_throttle_trips_total` rising.

Two independent tiers, both flat 15-minute lockouts, neither permanent:

| Tier | Trigger | Cleared by |
|---|---|---|
| `account` | 5 failures against one address in 15 minutes | A successful sign-in, or expiry |
| `source` | 5 failures from one IP in 15 minutes across all accounts | Expiry only |

Lockout is always temporal. A permanent lock triggered by failed logins would be a
denial-of-service primitive against any known email address.

**Deciding what you are looking at**

- Trips labelled `account`, one address, one source → that user is mistyping. Nothing to do;
  it clears in 15 minutes. `Retry-After` on the 429 tells them when.
- Trips labelled `source`, many addresses, one IP → credential stuffing. The throttle is
  working. Consider blocking upstream if it persists.
- Trips labelled `source`, **few addresses, one IP, several users complaining together** →
  ⚠️ **this is the known false positive.** An office or VPN behind one egress IP shares the
  source budget, so five colleagues each mistyping once lock out the whole building.

**Response to the false positive**: raise the source tier. It is configuration, not a code
change:

```bash
LOGIN_MAX_FAILURES_PER_SOURCE=20
```

20 is the NAT-safe value `research.md` R6 originally proposed and is the documented
destination for this setting. The account tier stays at 5 — it is the one that actually
bounds brute force against a single address.

Related limits, same shape: `EMAIL_DISPATCH_MAX_PER_ADDRESS_PER_HOUR` (default 3, shared
across registration, resend, and reset-request so an attacker cannot alternate between
them) and `REGISTRATION_MAX_PER_SOURCE_PER_MINUTE` (default 5).

---

## 6. Session revocation is immediate, and depends on Redis

A revoked session stops working within one Redis round trip, not within one access-token
lifetime. Both `sign out this device` and the automatic termination on password change
write to the revocation cache, and `current_principal` checks it on every authenticated
request.

If Redis is down this degrades to "within 15 minutes" — the access-token lifetime. That is
the failure mode to explain to a customer asking why a device they just signed out is
still working.

A password *change* spares the session performing it and ends every other one. A password
*reset* ends all of them, including the one completing the reset — whoever is resetting may
not be the person holding the live sessions.

---

## 7. The retention purge runs as its own role, with its own credential

`python -m src.services.maintenance` deletes expired sessions and spent one-time tokens.
It connects as `recon_maint` (migration `0007`), never as `recon_app` — the API role has
no privilege to delete those rows and should not acquire one to serve a nightly job.

**Export `MAINTENANCE_DATABASE_URL` before running `alembic upgrade head` in any
environment that matters.** Migration `0007` derives the role's password from that URL,
and falls back to a literal published in this repository when the variable is absent.
The fallback exists because `.env.example`, the test fixtures, and CI all rely on it;
in production it means a role that can delete every session row in every tenant is
created with a password anyone can read.

If the migration has already run without it, rotate rather than re-run:

```bash
psql "$MIGRATION_DATABASE_URL" -c "ALTER ROLE recon_maint PASSWORD '<new secret>'"
```

then set `MAINTENANCE_DATABASE_URL` to match. The purge is the only consumer, so
rotating it cannot interrupt request serving.

The job is safe to run repeatedly and reports what it removed:

```bash
cd backend && uv run python -m src.services.maintenance
```

A run that finds nothing logs `retention_purge_completed` with zeroes. A run that cannot
find its credential raises `MaintenanceNotConfiguredError` and exits non-zero rather than
succeeding silently — a purge that quietly does nothing is indistinguishable from a clean
database until the table is months too large.

---

## 8. Multi-factor authentication (Spec 005)

**Decision first: an operator cannot remove or bypass a user's second factor, by design
(FR-018).** A user who has lost every factor and every recovery code starts a delayed
recovery from the sign-in screen; it takes effect after 7 days unless cancelled. Point them
there. There is no support override, and adding one would be the hole the feature exists to
close.

### `FACTOR_SEALING_KEY`

- **Required in production; the API refuses to start without it.** 32 bytes as 64 hex
  characters, for example `python -c "import secrets; print(secrets.token_hex(32))"`.
- **Must differ from `MESSAGE_SEALING_KEY`**; the API refuses to start if they are equal
  (compared as bytes, so a change of case does not make a different key).
- It seals every authenticator secret and every SMS phone number, and keys the digest of
  sent codes and the recovery cancel links. **Do not rotate it casually:** rotating it
  without a re-sealing migration makes every enrolled authenticator and phone unreadable,
  and every affected user would need delayed recovery to get back in. Treat it like a
  database master key: back it up with the database, and plan any rotation as a migration.

### The two flags

| Variable | Default | What it gates |
|---|---|---|
| `MFA_ENROLLMENT_ENABLED` | `true` | **Enrolling only.** Turning it off stops new enrollments; an account that already has a factor is still challenged at every sign-in. It is never a way to switch protection off. |
| `MFA_SMS_ENABLED` | `false` | Offering text-message codes. Off until an SMS provider account exists (below). Turning it off later stops new SMS enrollments; existing SMS factors keep working only while a provider is configured, so do not remove the provider while any user has one. |

### SMS provider setup (Twilio)

1. Create the provider account and buy a sender number able to reach your users' countries.
2. **Set a spending limit in the provider's console before enabling SMS.** Sending is capped
   in the application (3 codes per sign-in, 10 per account and 30 per source per hour), but
   the provider's limit is the backstop against cost if those caps are ever misconfigured.
3. Set `SMS_PROVIDER=twilio`, `SMS_ACCOUNT_SID`, `SMS_AUTH_TOKEN`, `SMS_FROM` (the sender, in
   E.164 form), and optionally `SMS_TIMEOUT_SECONDS` (default 5). Production refuses the
   `console` and `filesystem` adapters while SMS is on, and refuses Twilio without all three
   credentials.
4. Then set `MFA_SMS_ENABLED=true`.

A failed send is retried by the outbox like an email, and a code's message is erased when
the code expires (5 minutes), whether or not it was sent. The provider's error text is never
shown to users or logged; look for `message_delivery_failed` with `kind=second_factor_code`.

### Delayed recovery depends on the relay and the worker

Starting a recovery writes two instructions, `recovery.remind` (24 hours before it takes
effect) and `recovery.complete` (at 7 days). **If the relay or worker is down at those
moments, the reminder and the completion are late, not lost**: they run at the first worker
pass afterwards. A cancelled recovery's instructions still run and do nothing.

### Throttles

Wrong second-factor codes have their own throttle (5 per account and 5 per source in 15
minutes), separate from the password's, so guessing codes cannot lock the owner out of the
password step. The account owner is emailed once per trip. Section 5's guidance on telling
an attack from a misconfigured proxy applies unchanged.

---

## 9. The CI runner

CI runs on one persistent self-hosted runner on the project's VPS, not on GitHub's
machines: GitHub-hosted jobs stopped starting on 2026-10-28 when the account's Actions
billing was blocked. Every job in `.github/workflows/ci.yml` targets
`[self-hosted, linux, ci-private]`.

**Installing it** with `scripts/setup-ci-runner.sh`, as a sudo-capable admin, one phase
at a time. Each phase that changes something says what it will change and asks first.

| Phase | Does |
|---|---|
| `inspect` | Read-only: OS, arch, disk, memory, Docker, SSH, an earlier runner, the ports CI binds |
| `docker` | Docker Engine + Compose plugin from Docker's apt repo if absent; enabled on boot; `json-file` rotation (10 MB x 3) merged into `/etc/docker/daemon.json`, keeping every existing key and a timestamped backup |
| `user` | System account `actions`: home `/opt/actions-runner` (750), `nologin`, locked password, no sudo, in the `docker` group |
| `chrome` | Optional: Google Chrome, which only the live-DOM sweep job needs |
| `runner` | Official runner (SHA-256 checked) into `/opt/actions-runner`; asks for the URL, a fresh registration token (not echoed, never in argv or a file) and a name; label `ci-private`; systemd service as `actions` |
| `verify` | Read-only: the checks above, plus one runner only and Listening for Jobs |

The registration token: repository Settings -> Actions -> Runners -> New self-hosted
runner, the value after `--token`. Single use, valid for one hour.

**Watching it:**

```bash
systemctl status 'actions.runner.*'
journalctl -u 'actions.runner.*' -f
docker system df
df -h / /opt
```

**What to know:**

- **Trusted private repositories only.** `actions` is in the `docker` group, and the Docker
  socket is root-equivalent on the host. Restrict the runner (or its runner group) to this
  repository; never use it for a public repository, a fork's pull request, or a job that
  holds production secrets.
- The VPS also hosts another repository's runner in `/opt/actions-runner`. This
  repository's runner lives beside it in `/opt/actions-runner-recon`, under the same
  `actions` account, installed with
  `RUNNER_DIR=/opt/actions-runner-recon ./scripts/setup-ci-runner.sh runner`.
  Each runner runs one job at a time, so a push's four jobs queue on this one; but a job
  from each repository can run at once and they share 2 vCPU / 8 GB and the host's ports.
- Pushes run CI only on `master`; a feature branch runs through its pull request, so one
  push starts one run of four jobs. A branch with no PR can be run from the Actions tab
  (Run workflow).
- The jobs publish postgres on 5432 and redis on 6379 and start servers on 8000 and 5173.
  Nothing else on the host may hold those ports.
- If the VPS is down, jobs wait in the queue rather than fail. To run on GitHub's machines
  instead without a commit, set the repository variable `CI_RUNS_ON` to `"ubuntu-latest"`
  (Settings -> Secrets and variables -> Actions -> Variables).

## 10. HexStrike execution backend (Spec 006)

The recon and offensive-tooling execution backend. The worker runs named tools on it only
after the gate (DNS resolve + denylist) clears a target for an engagement with a valid
authorization basis. **Nothing else may reach it.**

### Deploy and isolation

Run the backend with the overlay in `deploy/hexstrike/`:

```bash
docker compose -f docker-compose.yml -f deploy/hexstrike/docker-compose.yml \
  --profile engine up -d
```

The overlay puts the backend on an `internal: true` network with no published port, joined
only by the worker. The API and relay are not members — a request that reaches the platform
can never be proxied through to the backend. The container runs non-root, read-only, caps
dropped, with a pids cap and CPU/memory limits. Full operator isolation check:
`deploy/hexstrike/README.md`.

### Config keys (operator configuration; never a tenant preference, never logged)

| Key | Meaning |
|---|---|
| `HEXSTRIKE_BASE_URL` | The backend's internal URL (e.g. `http://hexstrike:8888`). Empty **disables** the backend — the recon step then fails closed rather than running. |
| `HEXSTRIKE_TOKEN` | Optional bearer token the backend may require. Sent as a header, **never logged**. |
| `HEXSTRIKE_TOOL_TIMEOUT_SECONDS` | Per-tool call timeout (default 120). |
| `HEXSTRIKE_HEALTH_TIMEOUT_SECONDS` | `/health` probe timeout before a dispatch (default 5). |
| `HEXSTRIKE_EVIDENCE_MAX_BYTES` | Hard cap on one stored evidence blob; larger output is truncated and flagged (default 1 MiB). |
| `HEXSTRIKE_MAX_TOOLS_PER_SCAN` | Per-scan intensity cap, enforced by the worker before dispatch (default 25). |
| `HEXSTRIKE_PAYLOAD_MAX_BYTES` | Hard cap on one generated payload artifact; a larger result is rejected, not truncated (default 5 MiB). |

### `/api/command` is excluded, permanently, and why

HexStrike exposes a free-form `POST /api/command`. The platform **never** calls it: it is in
no scan profile, and the typed client has no method that can construct the path — a
build-failing contract test (`test_hexstrike_client_no_command.py`) asserts this. Free-form
command execution would be an un-gated capability behind the authorization layer, which is
exactly what Principle II forbids. If you see any evidence the platform reached `/api/command`,
treat it as a security incident, not a feature gap.

### What to watch

- `hexstrike_tool_outcomes_total{tool,outcome}` — a tool suddenly all `failed` is a backend
  regression the scan lifecycle would otherwise only surface as retries.
- `hexstrike_tool_duration_ms{tool}` — rising latency means the isolated host is under load.
- `hexstrike_payload_outcomes_total{outcome}` — `refused` rising is authorization-shaped
  (engagements with no live basis); `unavailable` is backend health.
- Audit `scan.dispatched`, `bridge.configured`, `payload.requested|generated|failed`.

## 11. Quick reference

```bash
docker compose up -d
```
```bash
cd backend && uv run alembic upgrade head
```
```bash
curl -sS localhost:8000/health
```
```bash
curl -sS -o /dev/null -w '%{http_code}\n' localhost:8000/ready
```

Full verification gates are listed in `PROJECT-LOG.md` under "Running it" — all six, not
just the test run. Setup and the nine end-to-end scenarios are in
`specs/001-project-foundation/quickstart.md`; Spec 003's are in
`specs/003-target-management/quickstart.md`.
