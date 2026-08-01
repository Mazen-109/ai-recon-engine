# Phase 0 Research: Project Foundation

**Feature**: `001-project-foundation` | **Date**: 2026-07-29

Purpose: resolve every NEEDS CLARIFICATION in the plan's Technical Context and settle the
technology decisions that Phase 1 design depends on. The stack itself is fixed by the
constitution; what follows resolves *how* it is used, not *whether* to use it.

---

## R1. Session and token strategy

**Decision**: Opaque, database-backed refresh tokens paired with short-lived stateless access
tokens. Refresh tokens carry 256 bits of randomness, are stored **hashed** (SHA-256), rotated on
every use, and carry reuse detection. Access tokens live 15 minutes. A session expires after **30
minutes of inactivity** (FR-008, clarified 2026-07-29), tracked on `last_active_at` and enforced
at refresh time, with a 30-day absolute cap that survives rotation.

**Token shape** *(added during implementation)*: `<organization_id>.<256-bit secret>`, not a bare
random value. This is forced by an ordering constraint discovered when the tests first ran against
a real database. Refresh must work when the access token has already expired, and `sessions` is
deliberately unreadable by the pre-authentication role — so at the moment a refresh arrives there
is nothing to resolve a tenant context from, and RLS correctly returns zero rows for every lookup.
The prefix is the only thing that can supply it.

The prefix is not a secret: the same identifier already travels in the `org` claim of every access
token. It is also not the credential — the stored digest covers the whole string, so editing the
prefix invalidates the token rather than redirecting it at another tenant.

**Rationale**: FR-008 and FR-009 require sessions to be revocable by the platform at any time,
and require *all* of a user's sessions to end on password change. A pure stateless JWT cannot
satisfy that without a revocation list — which is a session table with extra steps. The refresh
token is the session record. Access tokens stay short so a revoked session dies within one
access-token lifetime; that bounded window is the explicit trade for not hitting the database on
every request.

The 15-minute access token and the 30-minute idle window interact deliberately: a user idle for
15–30 minutes refreshes silently and continues; past 30 minutes the refresh is refused and they
re-authenticate. `last_active_at` advances on refresh, not on every request, so the idle clock
costs no extra write on the hot path.

Rotation with reuse detection means a stolen refresh token is detectable: if a token that has
already been rotated is presented again, the entire session family is revoked and an audit entry
is written. Storing the hash rather than the token means a database disclosure does not yield
usable credentials.

**Alternatives considered**:
- *Long-lived stateless JWT only* — rejected; cannot satisfy FR-009 without a denylist.
- *Server-side session cookie, DB lookup per request* — simplest and fully revocable, but adds a
  database round trip to every request. Reconsider if the 15-minute revocation window proves
  unacceptable.
- *Refresh token stored in plaintext* — rejected; a read-only database compromise would hand over
  live sessions.

**Consequences for design**: `sessions` table (R4); `POST /auth/refresh` endpoint; FR-035's
"session records which factors were satisfied" becomes a column on that table, not a schema
change later.

---

## R2. Tenant isolation enforcement

**Decision**: Defense in depth, three layers.

1. **Application layer** — all tenant data access goes through a repository base class that
   requires an `OrganizationContext`. There is no code path to a tenant table that does not take
   one.
2. **Database layer** — PostgreSQL Row-Level Security enabled and **forced** (`FORCE ROW LEVEL
   SECURITY`, so it applies to the table owner too) on every tenant-owned table. Policies compare
   `organization_id` against `current_setting('app.current_org_id')`.
3. **Connection layer** — a FastAPI dependency opens the request transaction and issues
   `SET LOCAL app.current_org_id = $1` before any query runs. `SET LOCAL` is transaction-scoped,
   so a pooled connection cannot leak the setting into the next request.

**Rationale**: Principle III calls application-layer scoping alone insufficient, and it is right:
one forgotten `.filter()` in one repository method is a cross-tenant breach. RLS turns that class
of bug from a breach into an empty result set. `SET LOCAL` rather than `SET` is the critical
detail — a plain `SET` persists on the pooled connection and would leak one tenant's context into
the next tenant's request, which is precisely the bug RLS was added to prevent.

**The pre-authentication problem**: sign-in looks up a user by email address before any
organization context exists, so it cannot run under a tenant policy. Rather than weakening the
policy, authentication uses a **separate database role** (`recon_auth`) with `SELECT` on a narrow
column list of `users` and on `one_time_tokens`, and no access at all to `projects`,
`audit_entries`, or `sessions` payloads. The main application role (`recon_app`) is subject to
RLS and cannot read users outside the current organization.

**Alternatives considered**:
- *Schema-per-tenant* — strong isolation, but migration cost grows linearly with tenant count and
  the roadmap expects many small tenants. Rejected.
- *Database-per-tenant* — strongest isolation, operationally unmanageable at this stage.
- *Application-layer scoping only* — rejected by Principle III.
- *Granting `BYPASSRLS` to the app role for the login path* — rejected; a broad, permanent
  privilege to solve a narrow, temporary need.

**Consequences for design**: two DB roles; a `TenantSession` dependency; every tenant table
carries a non-nullable `organization_id`; a mandatory cross-tenant test suite (SC-005).

---

## R3. Password hashing and compromised-credential checks

**Decision**: Argon2id via `argon2-cffi`, parameters `time_cost=3`, `memory_cost=64 MiB`,
`parallelism=4`, 16-byte salt, 32-byte hash. Parameters live in configuration and the verifier
transparently re-hashes on login when they change.

Compromised-password screening (FR-002) uses the Have I Been Pwned range API with k-anonymity —
only the first 5 characters of the SHA-1 of the candidate password are sent, never the password
or a full hash. The check is **fail-open**: if the service is unreachable, registration proceeds
and the event is logged.

**Strength policy** (clarified 2026-07-29, FR-002): minimum 8 characters, requiring at least one
uppercase letter, one lowercase letter, one digit, and one symbol, plus the compromised-corpus
check. Maximum 128 characters. No forced rotation.

**Rationale**: Argon2id is mandated by the constitution. 64 MiB is the OWASP-recommended floor
and is affordable at this scale. Fail-open is the correct trade here — an unavailable third party
must not stop people creating accounts, and the residual risk is one user with a weak password,
not a breach.

The composition policy was chosen by the project owner during clarification, superseding this
document's earlier length-over-composition recommendation. It is a familiar policy that users and
enterprise buyers expect. Note the accepted trade: composition rules bias users toward predictable
shapes (`Password123!` satisfies every rule), so the **HIBP corpus check is what actually carries
the weight here** — it is not optional hardening but the primary defense against the weak-yet-
compliant passwords this policy admits. Rejecting a compliant-but-breached password must produce a
message that names the breach reason, or users will read it as a bug.

**Alternatives considered**:
- *bcrypt* — well understood, but weaker against GPU attack and constitutionally excluded.
- *Downloading the full HIBP corpus locally* — ~40 GB and a refresh burden; unjustified now.
- *Fail-closed on the HIBP check* — rejected; makes a third-party outage into a registration
  outage.
- *NIST 800-63B (12+ chars, no composition rules)* — recommended by this research and by current
  NIST guidance, but **not selected**; the owner chose the composition policy above during
  clarification. Revisit if support load shows users struggling with the symbol requirement.

---

## R4. Preventing user enumeration

**Decision**: Registration, password reset, and confirmation-resend always return the same
generic success response regardless of whether the address exists. Where an address is already
registered, the *existing owner* receives a "someone tried to register your address" email
rather than the requester receiving a duplicate-account error.

Login compares against a dummy Argon2id hash when the user is not found, so response timing does
not distinguish "no such user" from "wrong password". Authorization failures on tenant resources
return `404`, never `403` — a `403` confirms the resource exists (FR-012).

**Rationale**: FR-006 and FR-012 require it, and for a security product the credibility cost of
leaking account existence is disproportionate to the effort of preventing it. The timing defense
matters: constant-shape responses with variable timing still leak.

**Alternatives considered**:
- *Returning `403` on cross-tenant access* — more semantically honest, but confirms existence.
  Rejected. Genuine permission failures *within* an organization may use `403` since the actor is
  already authorized for that tenant.

---

## R5. Append-only audit trail

**Decision**: An `audit_entries` table where the application role holds `INSERT` and `SELECT`
only — `UPDATE` and `DELETE` are revoked at the database level. A `BEFORE UPDATE OR DELETE`
trigger raises an exception as a second barrier. Retention and purge are performed by a separate
maintenance role, not by the application. Entries are written **in the same transaction** as the
action they record.

**Rationale**: Principle VI requires an audit log the application cannot mutate. Revoking the
privilege is what makes that true; the trigger catches a misconfigured grant. Same-transaction
writes mean an action and its audit record cannot diverge — a rolled-back project deletion leaves
no misleading audit entry, and a successful one cannot be missing its record.

**Trade-off accepted**: audit writes are on the request's critical path and an audit failure
fails the request. That is the correct direction for a security product — an unaudited action is
worse than a failed one.

⚠️ **The rule inverts for failures** *(discovered during implementation)*. Same-transaction writes
are right for actions that *succeed*. For actions that fail, the handler raises — which rolls the
transaction back and takes the audit entry with it. A rejected sign-in, a tripped throttle, and a
detected refresh-token replay therefore wrote **nothing at all**: the three entries an incident
responder reaches for first were the three guaranteed to be missing. Worse, the family revocation
that reuse detection performs was rolled back too, leaving a known-stolen token live.

So failure-path records commit in their own short transaction, via
`core/db.durable_tenant_transaction`. The tenant context is still bound and RLS applies exactly as
elsewhere; only the commit boundary differs. The original rationale is unchanged for successes —
a rolled-back project deletion must still leave no misleading entry.

Read as one rule: **an audit entry shares the fate of a successful action, and outlives a failed
one.**

**Alternatives considered**:
- *Emit to a queue, persist asynchronously* — removes audit from the critical path, but an action
  can succeed while its audit record is lost. Rejected on Principle VI grounds.
- *Application-enforced immutability only* — rejected; the constitution says "cannot", not
  "does not".

---

## R6. Failed-attempt throttling

**Decision** (clarified 2026-07-29, FR-010): Two-tier, Redis-backed, both tiers on the same
threshold — **5 failures within a 15-minute sliding window trips a 15-minute throttle**. Tier one
keys on the account, tier two on the source address. The account counter clears on successful
sign-in. Both tiers write an audit entry on trip (CR-Audit action 6).

Lockout is **temporal, never permanent** — a permanent lock is a denial-of-service primitive
against a known email address. The 15-minute window expires on its own; no support contact is
required to recover.

**Rationale**: FR-010 requires per-account and per-source throttling. Redis is already mandated,
so this adds no dependency. Account-tier alone is bypassed by credential stuffing across many
accounts; source-tier alone is bypassed by a distributed attacker; both are needed. A flat
threshold is simpler to reason about and to test than exponential backoff, and 5 failures is
comfortably above the mistyped-password rate for a legitimate user.

⚠️ **Known consequence — shared egress addresses.** Applying the same 5-failure threshold to the
source tier is aggressive for the NAT case: five colleagues behind one office IP each mistyping
once will trip a shared 15-minute throttle, and the fifth user is locked out by the mistakes of
the other four. This research previously proposed 20/15 min for the source tier for exactly that
reason. The clarified 5/15 min is what the spec now states and what implementation must build.
**Revisit trigger**: any support report of an unexplained lockout, or the first enterprise
customer behind a corporate proxy. The threshold lives in configuration (not a constant) so this
is a settings change, not a code change — task generation must honor that.

**Alternatives considered**:
- *20 failures/15 min on the source tier* — the NAT-safe figure; superseded by clarification, but
  it is the value to raise to if the consequence above materializes.
- *Exponential backoff per account* — the earlier proposal here; rejected in favor of the flat,
  clarified threshold for testability.
- *CAPTCHA after N failures* — adds a third-party dependency and hurts legitimate users first.
  Revisit if abuse is observed.
- *Permanent lockout pending support contact* — rejected, DoS primitive.

---

## R7. Email delivery

**Decision**: An `EmailSender` port with two adapters — SMTP (production, provider-agnostic) and
a filesystem/console sink (development and test). Provider selection is configuration. Delivery
is **synchronous in Spec 001**: the request awaits the send with a short timeout, and a failure
returns an actionable error.

**Rationale**: Spec 001 predates the worker fleet (Spec 004), so there is no queue infrastructure
to hand a background job to. Building a bespoke retry mechanism now, only to delete it when Celery
arrives, is waste. The port keeps the provider swappable and keeps tests off the network (SC-004
verification, and the constitution's "no test touches a real third-party host").

**Follow-up, explicitly recorded**: when Spec 004 introduces Celery, email dispatch moves to a
queued task with retry. Until then, transient provider failures surface to the user as a retry
prompt.

**Alternatives considered**:
- *Provider SDK directly (SendGrid, SES)* — faster to write, harder to swap, couples Spec 001 to a
  vendor.
- *Introduce Celery early just for email* — pulls Spec 004 infrastructure into Spec 001 and
  violates Principle I.

---

## R8. One-time tokens (confirmation and password reset)

**Decision**: A single `one_time_tokens` table discriminated by `purpose`. 256-bit random values,
stored SHA-256-hashed, single-use, marked consumed atomically via a conditional update. Email
confirmation expires in 24 hours; password reset in 1 hour. Issuing a new token of a purpose
invalidates that user's outstanding tokens of the same purpose.

**Rationale**: Both flows have identical mechanics; two tables would duplicate the expiry,
consumption, and cleanup logic. Hashing at rest means a database read does not yield a working
account-takeover link. The conditional update (`UPDATE ... WHERE consumed_at IS NULL RETURNING`)
makes double-redemption impossible under concurrency without an explicit lock.

Reset tokens get the shorter life because they are the account-takeover primitive.

**Alternatives considered**:
- *Signed stateless tokens (JWT/itsdangerous)* — no table, but cannot be invalidated before
  expiry, which breaks single-use.
- *Separate tables per purpose* — duplicated logic for no benefit.

---

## R9. Migrations and startup schema check

**Decision**: Alembic, one linear migration history, no branching. Every migration supplies a
working `downgrade()`. On startup the application compares the database's Alembic revision to the
revision the code expects and **refuses to serve traffic on mismatch**, reporting not-ready rather
than starting.

Migrations run as a distinct step before application rollout, never automatically at boot.

**Rationale**: FR-033 requires exactly this. Auto-migrating at boot is a common and dangerous
default — with multiple replicas starting concurrently it produces racing migrations against one
database. Refusing to start on mismatch converts a silent data-corruption class of bug into a loud
deployment failure.

**Alternatives considered**:
- *Auto-migrate on startup* — rejected, race condition across replicas.
- *Serve traffic with a warning on mismatch* — rejected; the application would operate on a schema
  it does not understand.

---

## R10. Structured logging and correlation

**Decision**: `structlog` emitting JSON. Middleware assigns a correlation ID per request —
accepting an inbound `X-Request-ID` if well-formed, otherwise generating one — and binds it,
plus `organization_id` and `user_id` where known, into a context-local logger for the request's
lifetime. The ID is returned on the response.

A redaction processor sits **last** in the pipeline and drops known-sensitive keys
(`password`, `token`, `authorization`, `refresh_token`, `secret`, `set-cookie`) plus anything
matching credential-shaped patterns. A test asserts the processor cannot be bypassed.

**Rationale**: FR-031 and FR-032. Context-local binding via `contextvars` means call sites do not
pass the correlation ID explicitly, which is what makes SC-007 actually hold — an ID that must be
threaded manually will be dropped somewhere. Redaction placed last means it sees the final event
dict and cannot be circumvented by an earlier processor.

The `X-Request-ID` pass-through is what will make tracing work across the API→queue→worker hop
in Spec 004.

**Alternatives considered**:
- *Standard-library `logging` with a JSON formatter* — workable, but context propagation is
  manual and error-prone.
- *Redaction at each call site* — one omission is a leak. Rejected.

---

## R11. Frontend architecture

**Decision**: React + TypeScript (strict) with Vite. TanStack Query for server state, React Router
for routing, React Hook Form + Zod for forms. Access token held **in memory only**; refresh token
in an `HttpOnly`, `Secure`, `SameSite=Strict` cookie.

**Rationale**: Keeping the access token out of `localStorage` removes the standard XSS
token-theft path; an `HttpOnly` refresh cookie is unreadable by script. In-memory storage means a
page reload silently refreshes from the cookie. Zod schemas mirror the API contract, so a contract
drift shows up as a type error rather than a runtime surprise.

**Alternatives considered**:
- *Next.js* — SSR is unnecessary for an authenticated dashboard and adds a server runtime.
- *Tokens in `localStorage`* — rejected; directly readable by any injected script.
- *Redux* — this is server state, not client state; a query cache fits better.

---

## R12. Testing strategy

**Decision**: `pytest` + `pytest-asyncio`, `httpx.AsyncClient` against the ASGI app for contract
tests, and `testcontainers` for real PostgreSQL and Redis in integration tests. `coverage.py`
gate at 80% on `backend/src`. Frontend: Vitest + Testing Library.

Tests run against **real PostgreSQL**, never SQLite — RLS is the isolation mechanism (R2) and
SQLite has no equivalent, so a SQLite-backed suite would pass while the actual defense is untested.

A dedicated `tests/security/` package holds the cross-tenant matrix required by SC-005: for every
tenant-scoped endpoint, an actor from organization A attempts access to a resource in
organization B and must receive `404`. This suite is generated from the route table, so a new
endpoint added without a test causes a failure rather than a silent gap.

**Rationale**: Principle IV mandates the tiers; SC-005 mandates zero exceptions. Generating the
matrix from the route table is the part that keeps it true over time — a hand-maintained list
falls out of date on the first busy week.

**Alternatives considered**:
- *SQLite for speed* — rejected, cannot exercise RLS.
- *Shared long-lived test database* — cross-test pollution and no parallelism.
- *Hand-written cross-tenant tests* — rejected; coverage silently decays.

---

## R13. Resolved Technical Context unknowns

| Unknown | Resolution | Basis |
|---|---|---|
| Performance goals | API p95 < 200 ms for CRUD excluding email send; dashboard first paint < 1.5 s on broadband | SC-002/SC-003 phrased as user-perceptible; these are the engineering targets behind them |
| Scale | 1,000 organizations, 5,000 users, 50 projects/org at the close of Phase 1 | Early-stage SaaS; single Postgres instance is comfortable well past this |
| Concurrency | 100 concurrent authenticated users | Follows from the scale figure |
| Auth latency budget | Argon2id verify ~100 ms by design | R3; deliberate cost, excluded from the CRUD p95 target |
| Availability | Single region, no HA requirement in Spec 001 | HA is Spec 012 per `plan.md` |
| Data retention | Audit ≥ 1 year; consumed tokens purged after 30 days; expired sessions after 30 days | Spec Assumptions |
| Failed sign-in throttle | 5 failures / 15 min sliding window → 15 min throttle, per account **and** per source | R6; clarified 2026-07-29 |
| Other rate limits | 5/min registration per source; 3/hour password reset per account | R6 |
| Session idle timeout | 30 min inactivity; 30-day absolute cap; 15-min access token | R1; clarified 2026-07-29 |
| Password policy | ≥ 8 chars with upper + lower + digit + symbol, ≤ 128, HIBP-checked | R3; clarified 2026-07-29 |
| Project name length | 1–64 characters after trim | FR-017; clarified 2026-07-29 |
| Browser support | Last two major versions of Chrome, Firefox, Safari, Edge | Standard for a technical B2B tool |

---

## Cross-cutting risks

| Risk | Mitigation |
|---|---|
| RLS believed active but not enforced, giving false confidence | `FORCE ROW LEVEL SECURITY`; a startup assertion verifies every tenant table has RLS enabled and refuses to start otherwise; the generated cross-tenant suite would fail loudly |
| `SET` used instead of `SET LOCAL`, leaking context across pooled connections | Single `TenantSession` dependency is the only place the setting is issued; an integration test asserts a connection returned to the pool carries no residual `app.current_org_id` |
| Synchronous email makes registration fragile (R7) | Short timeout, actionable error, resend endpoint; migrates to a queued task in Spec 004 |
| Audit write on the critical path (R5) | Accepted deliberately; monitored via the audit-write latency metric |
| Argon2id memory cost under concurrent sign-ins | 64 MiB × concurrent verifications is bounded by a semaphore around the verifier; load test before launch |
| HIBP unavailable | Fail-open with a logged event (R3). Note this is load-bearing under the composition password policy — see R3 |
| Source-tier throttle locks out colleagues behind a shared office IP | Threshold is configuration, not a constant; raise the source tier toward 20/15 min if observed (R6) |
