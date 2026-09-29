# Quickstart & Validation Guide: Project Foundation

**Feature**: `001-project-foundation` | **Date**: 2026-07-29

How to bring the stack up from nothing and prove Spec 001 actually works. Every scenario below
maps to an acceptance scenario or success criterion in [spec.md](./spec.md).

This is a run-and-verify guide. Implementation belongs in `tasks.md`; entity detail is in
[data-model.md](./data-model.md); the endpoint contract is
[contracts/openapi.yaml](./contracts/openapi.yaml).

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Docker + Compose | 24+ | Runs PostgreSQL, Redis, and the mail sink |
| Python | 3.12+ | Backend |
| Node.js | 20 LTS+ | Frontend |
| `uv` (or `pip`) | latest | Dependency management |

No cloud account and no email provider credentials are needed. The development mail adapter
writes messages to disk and to a local web inbox (R7), so confirmation and reset links are
readable without sending real mail.

---

## First run

```bash
# 1. Configuration — the committed example is complete for local development
cp .env.example .env

# 2. Infrastructure
docker compose up -d postgres redis mailpit

# 3. Backend dependencies
cd backend && uv sync

# 4. Database roles, schema, and RLS policies
#    Creates recon_app and recon_auth (R2), then runs the migration history.
uv run alembic upgrade head

# 5. Start the API
uv run uvicorn src.main:app --reload --port 8000

# 6. Frontend, in a second terminal
cd frontend && npm install && npm run dev
```

Expected: API on `http://localhost:8000`, UI on `http://localhost:5173`, local inbox on
`http://localhost:8025`.

**Migrations never run automatically at startup** (R9, FR-033). Step 4 is a deliberate,
separate step; the API refuses to serve traffic if the schema revision does not match what the
code expects.

---

## Smoke test — the service is up

```bash
curl -s localhost:8000/health   # {"status":"ok"}
curl -s localhost:8000/ready    # {"status":"ready","dependencies":{...}}
```

**Validates**: FR-029, FR-030, US5 scenarios 1–2.

Confirm `/health` exposes no version string and `/ready` names dependency *classes* only —
no hostname, port, or credential should appear in either body.

---

## Scenario 1 — Register, confirm, sign in (US1, P1 · SC-001)

```bash
API=localhost:8000/api/v1

# Register
curl -s -X POST $API/auth/register -H 'content-type: application/json' \
  -d '{"email":"alice@example.com","password":"Recon!Engine7"}'
# → 202 {"status":"accepted","message":"If that address is eligible, ..."}

# Sign-in before confirming must fail
curl -s -X POST $API/auth/login -H 'content-type: application/json' \
  -d '{"email":"alice@example.com","password":"Recon!Engine7"}'
# → 401, error_code: email_not_confirmed

# Retrieve the confirmation token from the local inbox at http://localhost:8025
curl -s -X POST $API/auth/confirm-email -H 'content-type: application/json' \
  -d '{"token":"<token-from-inbox>"}'
# → 200

# Sign in
curl -s -c cookies.txt -X POST $API/auth/login -H 'content-type: application/json' \
  -d '{"email":"alice@example.com","password":"Recon!Engine7"}'
# → 200 with access_token; refresh token lands in cookies.txt
```

**Validates**: US1 scenarios 1–4; FR-001 through FR-008.

Then verify the security properties that are easy to lose:

```bash
# Re-registering an existing address returns the SAME 202, not a conflict (FR-006)
curl -s -X POST $API/auth/register -H 'content-type: application/json' \
  -d '{"email":"alice@example.com","password":"Another!Pass9"}'
# → 202, identical body. Check the inbox: alice receives a "someone tried to
#   register your address" notice. The caller learns nothing.

# The confirmation token is single-use (R8)
curl -s -X POST $API/auth/confirm-email -H 'content-type: application/json' \
  -d '{"token":"<same-token-again>"}'
# → 400, indistinguishable from an expired or invalid token

# A password too short or missing a character class is rejected (FR-002)
curl -s -X POST $API/auth/register -H 'content-type: application/json' \
  -d '{"email":"bob@example.com","password":"recon123"}'
# → 400, validation error naming the missing requirement (no uppercase, no symbol)

# A password that SATISFIES the composition rules but is in the breach corpus is
# still rejected — this is the case the composition policy alone would let through,
# and the reason the HIBP check is load-bearing rather than optional (R3).
curl -s -X POST $API/auth/register -H 'content-type: application/json' \
  -d '{"email":"bob@example.com","password":"Password123!"}'
# → 400, and the message must say "known compromised password", NOT "invalid format"
#   — the two rejection reasons are distinguishable or users read it as a bug
```

---

## Scenario 2 — Throttling (US1 scenario 6 · FR-010)

```bash
for i in $(seq 1 8); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST $API/auth/login \
    -H 'content-type: application/json' \
    -d '{"email":"alice@example.com","password":"wrong"}'
done
# Expect 401 for the first 5, then 429 with Retry-After ≈ 900 (15 minutes)
```

**Validates**: FR-010, R6 — 5 failures in a 15-minute sliding window trip a 15-minute
throttle. Then confirm every failure produced an `auth.login_failed` audit entry and the
trip produced `auth.throttled`.

Also confirm the throttle **expires on its own** rather than requiring support contact,
and that a successful sign-in clears the account counter.

⚠️ **Run this scenario last, or flush Redis afterwards.** The source tier uses the same
5-failure threshold and counts *your machine*, so once this scenario trips it every
subsequent sign-in from the same host returns `429` — including the ones Scenarios 3–8
need. Walking the guide in printed order therefore fails from Scenario 3 onward, for a
reason that has nothing to do with what those scenarios test.

```bash
docker compose exec redis redis-cli FLUSHDB   # clears both throttle tiers
```

This is the same shared-office-IP risk recorded in R6, met early: if it bites a developer
following the guide, it will bite a customer behind a corporate proxy. It is intended
behaviour, not a defect — but it is worth meeting deliberately rather than as a puzzling
`429` three scenarios later.

Note also that a **source**-tier trip is audited with `scope: "source"` and an account-tier
trip with `scope: "account"`. Check the scope, not just the presence of the entry: the
source tier is the one that fires under credential stuffing, where an attacker spreads a
few guesses across many accounts and no single account counter ever reaches five.

---

## Scenario 3 — Project lifecycle (US2, P2 · SC-002)

```bash
TOKEN="<access_token from Scenario 1>"
AUTH="authorization: Bearer $TOKEN"

# Create
curl -s -X POST $API/projects -H "$AUTH" -H 'content-type: application/json' \
  -d '{"name":"Acme Corp Engagement","description":"Q3 external assessment"}'
# → 201

# Duplicate name in the same org, differing only by case and whitespace
curl -s -X POST $API/projects -H "$AUTH" -H 'content-type: application/json' \
  -d '{"name":"  acme corp engagement  "}'
# → 409 (FR-017 — comparison is case- and whitespace-insensitive)

# Name length boundary — 64 is the maximum, 65 is refused (FR-017)
curl -s -o /dev/null -w "%{http_code}\n" -X POST $API/projects -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"name\":\"$(printf 'a%.0s' $(seq 1 64))\"}"                              # 201
curl -s -o /dev/null -w "%{http_code}\n" -X POST $API/projects -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"name\":\"$(printf 'a%.0s' $(seq 1 65))\"}"                              # 400

# Length is counted AFTER trimming, so 64 characters plus surrounding spaces is valid
curl -s -o /dev/null -w "%{http_code}\n" -X POST $API/projects -H "$AUTH" \
  -H 'content-type: application/json' \
  -d "{\"name\":\"  $(printf 'b%.0s' $(seq 1 64))  \"}"                          # 201

PROJECT_ID="<id from the 201>"

curl -s -X PATCH $API/projects/$PROJECT_ID -H "$AUTH" \
  -H 'content-type: application/json' -d '{"name":"Acme Corp — Q3"}'          # 200
curl -s -X POST  $API/projects/$PROJECT_ID/archive -H "$AUTH"                  # 200
curl -s "$API/projects" -H "$AUTH"                                             # archived one absent
curl -s "$API/projects?status=archived" -H "$AUTH"                             # present
curl -s -X POST  $API/projects/$PROJECT_ID/restore -H "$AUTH"                  # 200

# Delete requires the exact current name
curl -s -X DELETE $API/projects/$PROJECT_ID -H "$AUTH" \
  -H 'content-type: application/json' -d '{"confirm_name":"wrong name"}'       # 400
curl -s -X DELETE $API/projects/$PROJECT_ID -H "$AUTH" \
  -H 'content-type: application/json' -d '{"confirm_name":"Acme Corp — Q3"}'   # 204
```

**Validates**: US2 scenarios 1–5; FR-016 through FR-021.

---

## Scenario 4 — Cross-tenant isolation (US2 scenario 6 · SC-005 · Principle III)

**The single most important scenario in this specification.** Run it manually once; the
generated suite (below) then runs it on every endpoint forever.

```bash
# Register and confirm a second, unrelated account: mallory@example.com
# Sign in as Mallory, then attempt to reach Alice's project by its identifier.

curl -s -o /dev/null -w "%{http_code}\n" \
  "$API/projects/$ALICE_PROJECT_ID" -H "authorization: Bearer $MALLORY_TOKEN"
# → 404, NOT 403 (FR-012, R4)

curl -s "$API/projects" -H "authorization: Bearer $MALLORY_TOKEN"
# → empty list; Alice's projects are invisible

curl -s "$API/me/security-activity" -H "authorization: Bearer $MALLORY_TOKEN"
# → only Mallory's own activity (US4 scenario 5)
```

A `403` here is a **failure**, not a nitpick: it confirms the resource exists and leaks Alice's
project identifiers to Mallory.

Then verify the database-level backstop is genuinely armed, not merely configured:

```bash
# Every tenant table must have RLS enabled AND forced
docker compose exec postgres psql -U postgres -d recon -c \
  "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class
   WHERE relname IN ('organizations','users','projects','sessions',
                     'one_time_tokens','audit_entries');"
# Every row must read t | t

# The application role must not be able to mutate the audit trail (R5)
docker compose exec postgres psql -U recon_app -d recon -c \
  "DELETE FROM audit_entries;"
# → permission denied
```

---

## Scenario 5 — Dashboard and honest empty states (US3, P3 · FR-023)

```bash
curl -s $API/dashboard/summary -H "$AUTH"
```

Expected shape:

```json
{
  "projects": { "state": "available", "total": 2, "active": 1, "archived": 1, "recent": [...] },
  "recent_activity": [...],
  "scans":    { "state": "unavailable", "reason": "not_yet_implemented", "available_in": "spec-004" },
  "findings": { "state": "unavailable", "reason": "not_yet_implemented", "available_in": "spec-006" }
}
```

**Validates**: US3 scenarios 1–4; FR-022 to FR-024.

`scans` and `findings` must carry **no count field at all**. A `"count": 0` would render as
"0 vulnerabilities found" — a claim the platform has not earned and cannot support. Check the
rendered UI as well as the payload, since the empty state can be reintroduced in the frontend.

---

## Scenario 6 — Profile, password change, session revocation (US4, P4)

```bash
curl -s -X PATCH $API/me -H "$AUTH" -H 'content-type: application/json' \
  -d '{"display_name":"Alice A.","timezone":"Europe/London"}'                  # 200

curl -s $API/me/sessions -H "$AUTH"     # sign in from a second browser first; expect 2 entries

# Change password — other sessions die, the calling one survives (FR-026)
curl -s -X POST $API/me/password -H "$AUTH" -H 'content-type: application/json' \
  -d '{"current_password":"Recon!Engine7","new_password":"Different!Pass8"}'
# → 200

# The second browser's access token must now be rejected
curl -s -o /dev/null -w "%{http_code}\n" $API/me -H "authorization: Bearer $SECOND_TOKEN"
# → 401 (FR-009)
```

**Validates**: US4 scenarios 1–5; FR-025 to FR-028.

Then verify the idle timeout (FR-008). Rather than waiting 30 minutes, age the session
directly and confirm the refresh is refused:

```bash
# Push last_active_at back 31 minutes for the signed-in session
docker compose exec -T postgres psql -U postgres -d recon -c \
  "UPDATE sessions SET last_active_at = now() - interval '31 minutes',
                       expires_at     = now() - interval '1 minute'
   WHERE revoked_at IS NULL;"

curl -s -o /dev/null -w "%{http_code}\n" -X POST $API/auth/refresh -b cookies.txt
# → 401 — the session is idle-expired and cannot be refreshed (FR-008)
```

Repeat with a 29-minute offset to confirm the refresh still **succeeds** — a timeout that
is never satisfied and a timeout that fires too early both pass a one-sided test.

---

## Scenario 7 — Refresh rotation and reuse detection (R1)

```bash
curl -s -b cookies.txt -c cookies.txt -X POST $API/auth/refresh   # 200, new token issued

# Replay the OLD refresh token
curl -s -b old-cookies.txt -X POST $API/auth/refresh
# → 401, and the entire session family is revoked

curl -s -o /dev/null -w "%{http_code}\n" $API/me -H "authorization: Bearer $TOKEN"
# → 401 — the successor session was revoked too
```

Confirm a `session.reuse_detected` audit entry was written. This is the control that turns a
stolen refresh token from a silent, indefinite compromise into a detected, contained event.

---

## Scenario 8 — Observability (US5 · SC-007, SC-008)

```bash
curl -s -D - -o /dev/null $API/me -H "$AUTH" | grep -i x-request-id
# Take that value and confirm it appears on every log line for the request,
# and on the correlation_id of any audit entry the request produced.

# Correlation IDs must pass through, not be regenerated
curl -s -D - -o /dev/null $API/me -H "$AUTH" -H 'x-request-id: 11111111-1111-4111-8111-111111111111' \
  | grep -i x-request-id
# → the same value comes back
```

Then the leak check.

⚠️ **The API is not a compose service.** Step 5 of First Run starts it on the host with
`uv run uvicorn`, and `docker-compose.yml` defines only `postgres`, `redis`, and `mailpit` —
so `docker compose logs api` answers `no such service: api`. Capture the API's own output
instead:

```bash
# Start the API with its output redirected (replaces step 5 for this scenario)
uv run uvicorn src.main:app --port 8000 > /tmp/api.log 2>&1 &
```

Run every scenario above, so the log contains real credential traffic, then check for
credential material by **value** rather than by keyword:

```bash
# The tokens you actually hold, from the earlier scenarios
grep -c 'Recon!Engine7'                 /tmp/api.log   # the plaintext password  → 0
grep -cE 'authorization: *bearer'       /tmp/api.log   # any Authorization header → 0
grep -c "$(cut -d. -f2- <<< "$REFRESH")" /tmp/api.log  # refresh-token secret     → 0
grep -c "$RESET_TOKEN"                  /tmp/api.log   # a live reset link        → 0
```

**Do not use a bare keyword grep** such as `grep -Ei 'password|secret'`. On a perfectly
clean run it matches the HIBP hostname `api.pwnedpasswords.com`, the `Reset your password`
mail subject, and the `/password-reset/request` path — none of which is a credential. A
check that cries wolf on a healthy system is a check people stop reading, which is the
opposite of what SC-008 needs.

The refresh token is shaped `<organization_id>.<secret>` (research R1), so search for the
part **after** the dot. The organization id half appears in the logs on purpose — Principle
VI requires `organization_id` on every record — and grepping the whole token reports a leak
that is not one.

---

## Scenario 9 — Schema guard (FR-033 · R9)

```bash
docker compose exec postgres psql -U postgres -d recon -c \
  "UPDATE alembic_version SET version_num = 'deadbeef';"

# No restart needed — readiness re-checks the revision on every probe
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/ready    # → 503
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/health   # → 200, still alive
```

The service must report not-ready rather than serving traffic against a schema it does not
understand, while `/health` keeps answering `200` — liveness is deliberately independent of
dependency state, because restarting a container does not repair a database (T039).

Restore by putting the revision back:

```bash
docker compose exec postgres psql -U postgres -d recon -c \
  "UPDATE alembic_version SET version_num = '0007_maintenance_role';"
```

`alembic upgrade head` will **not** fix this: with an unrecognised revision recorded,
Alembic cannot locate its place in the history and has nothing to upgrade from.

**Validates**: FR-033, SC-010.

---

## Automated suites

```bash
cd backend
uv run pytest tests/contract     -q     # one test per endpoint in openapi.yaml
uv run pytest tests/integration  -q     # real PostgreSQL + Redis via testcontainers
uv run pytest tests/security     -q     # generated cross-tenant matrix — must be 0 failures
uv run pytest --cov=src --cov-fail-under=80

cd ../frontend
npm run test
npm run typecheck
```

The `tests/security` suite is **generated from the route table** (R12): every tenant-scoped
route is automatically exercised with an actor from the wrong organization. Adding an endpoint
without adding a test is therefore impossible — the generator picks it up and the test fails
until the route is correctly scoped.

---

## Definition of done

Spec 001 is complete when all of the following hold. **Verified 2026-08-01 (T138, T139)**
against a database created empty by `docker compose down -v` — every box below was checked
by running the thing it describes, not by reading the code.

- [X] Scenarios 1–9 pass by hand against a clean environment
      — the run surfaced three defects in *this guide* (`docker compose logs api` names a
      service that does not exist; the Scenario 8 leak grep false-positives on the HIBP
      hostname; Scenario 2 locks the source tier and blocks Scenarios 3–8) and one in the
      **code**: a source-tier throttle trip wrote no `auth.throttled` audit entry. All four
      are fixed
- [X] All four automated suites pass; coverage ≥ 80% on **both** `backend/src` and `frontend/src`
      — backend 94.4%, frontend 94.5%. The frontend holds the in-memory token store and the
      refresh interceptor, so gating the backend alone leaves security-relevant code
      unmeasured (plan.md Technical Context, T049, T131, and the `frontend` job in
      `.github/workflows/ci.yml` all already require both; this line was the last place that
      said otherwise)
- [X] `tests/security` reports zero failures (SC-005 — no exceptions permitted)
      — including the generated matrix over all 6 id-addressed tenant routes
- [X] The log-leak grep in Scenario 8 returns nothing (SC-008)
      — checked by *value*: no plaintext password, access token, refresh-token secret, reset
      link, or `Authorization` header appears in the log
- [X] Every action in the CR-Audit list produces an audit entry (SC-006)
      — `test_audit_completeness.py`, asserted against the table parsed out of `spec.md`
- [X] `recon_app` cannot `UPDATE` or `DELETE` `audit_entries` (R5)
      — confirmed live: `permission denied for table audit_entries`
- [X] Every tenant table reports `relrowsecurity = t` **and** `relforcerowsecurity = t`
      — all six, and `test_migration_downgrade.py` now proves it survives a full
      `downgrade base` → `upgrade head` round trip
- [X] A pooled connection carries no residual `app.current_org_id` between requests (R2 risk)
      — `test_connection_isolation.py`
- [X] A new engineer reaches a signed-in dashboard by following this guide alone, with no
      undocumented step (SC-010)
      — true *after* the three fixes recorded in the first item. It was not true before
      them, which is the argument for running this by hand rather than trusting a green
      test suite: every one of those defects sat in a guide nobody had executed end to end
