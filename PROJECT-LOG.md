# AI Recon Engine — Project Log

A running record of what has been built, what was decided and why, and what is still
open. Maintained alongside the code: **every completed phase and every substantive edit
gets an entry here.**

This is deliberately not a summary of `tasks.md`. That file tracks *what to do*; this one
records *what happened and what we learned* — especially decisions that were reversed,
assumptions that turned out wrong, and bugs that only surfaced under real infrastructure.
Those are the things a task list cannot carry and the next person most needs.

**Last updated**: 2026-10-26 · **Specs 001–004 are complete and merged to `master`** (178/178, 52/52, 142/142 and 97/97 tasks; Spec 004 through PR #5). `master` is at `1c68734`, green on every CI job (push run `39730229734`, and the scheduled full-history secret scan `39774652321`). **Spec 005, multi-factor authentication, is implemented on branch `005-mfa`**: 66 of 67 tasks done, every phase committed separately. **PR #11 is open and green on every CI job.** The quickstart passed on an empty database on 2026-10-26 (T064, 72 of 72, nothing secret in the logs after one fix). Open: the human half of T065, timing a person against SC-001, SC-002 and SC-006; SC-009 is measured. The recon pipeline is Spec 006 and has not started.

---

## Current status

| Phase | Tasks | State |
|---|---|---|
| 1 — Setup (shared infrastructure) | 12/12 | ✅ complete |
| 2 — Foundational (tenancy, audit, observability) | 41/41 | ✅ complete |
| 2R — Clarification remediation | 12/12 | ✅ complete |
| 3 — US1 Get an account and sign in 🎯 **MVP** | 29/29 | ✅ complete |
| 3R — Post-analysis remediation | 6/6 | ✅ complete |
| 3V — Verification repairs | 8/8 | ✅ complete |
| 4 — US2 Organize work into projects | 18/18 | ✅ complete |
| 5 — US3 See the state of the workspace | 13/13 | ✅ complete |
| 6 — US4 Manage profile and settings | 14/14 | ✅ complete |
| 7 — US5 Operate and monitor the service | 7/7 | ✅ complete |
| 8 — Polish & release gates | 11/11 | ✅ complete |
| 8V — Verification repairs (Polish) | 1/1 | ✅ complete |
| 9 — Convergence | 6/6 | ✅ complete |

**178 / 178 tasks complete (100%).** All five user stories and every gate are done.
Spec 001 is complete pending a CI run on a clean Linux checkout.

> **A note on the word "phase".** These are implementation phases *inside* Spec 001. The
> thirteen-phase list in the root `plan.md` is the product roadmap, where one phase means
> one whole specification — roadmap Phase 1 **is** Spec 001, all of the above.
>
> `specs/` also holds `002-ui-design-foundation`, **complete at 52 / 52 since 2026-08-06**. T049
> closed with the interactive review in `DESIGN-REVIEW.md` — the first to drive the signed-in
> screens against a real session — and **SC-001, the five-user review, was carried out by the
> product owner**, which was the one gate that could not be self-certified. All five open design
> decisions were ruled the same day. The roadmap was renumbered when it was inserted, so every spec
> after it shifted by one: targets moved from 002 to **003**, the scan engine from 003 to
> **004**, results from 005 to **006**. References written before that insertion name the
> old numbers and are wrong.
>
> **Renumbered again on 2026-10-22**, the same way: MFA was inserted as **Spec 005**, so every
> spec after Spec 004 moved up by one. The recon pipeline went from 005 to **006**, results from
> 006 to **007**, AI analysis to 008, reporting to 009, continuous monitoring to 010, team
> collaboration to 011, integrations to 012, enterprise features to 013, and the plugin
> marketplace to 014. `plan.md`, `PRODUCT.md`, `specs/` and code comments use the new numbers.
> Dated entries in this log keep the numbers they were written with, so "Spec 005's discovery"
> in an entry before 2026-10-22 means the recon pipeline, which is now Spec 006.

### Verification state

Everything below is now measured **by CI on a clean Linux checkout**, not only on a
developer machine.
Since 2026-10-26 the CI rows are from **PR #11** (branch `005-mfa`, Spec 005, at `888a940`):
`master` itself is unchanged at `1c68734`, and its own figures are kept in each row for
comparison. The distinction was not available before 2026-07-31; see
[First CI run](#2026-07-31--first-ci-run).

| Check | Result | Verified by |
|---|---|---|
| Backend tests | **2294 passed, 0 failed, 0 skipped** on branch `005-mfa` at `888a940` (PR #11). `master` (`1c68734`, run `39730229734`) had 1942; the difference is Spec 005 | CI ✅ run `40269928039` |
| Backend coverage | **96.34%** (floor 80%) | CI ✅ run `40269928039` |
| Security suite (`tests/security`) | **300 passed**, 0 failed, run as its own step (275 on `master`). The cross-tenant matrix discovers id-addressed routes from the OpenAPI schema; Spec 005 adds none, since its routes address factors by kind | CI ✅ run `40269928039` |
| Frontend tests | **1047 passed** in 46 files (943 in 41 on `master`) | CI ✅ run `40269928039` |
| Frontend coverage on `src/` | **92.67%** lines, 90.48% statements, 87.98% functions, 86.90% branches (each floor 80%), vitest's v8 reporter, which counts executable lines only | CI ✅ run `40269928039` |
| `ruff check` / `ruff format --check` | clean, 272 files | CI ✅ run `40269928039` |
| `mypy --strict` | clean, 121 source files | CI ✅ run `40269928039` |
| `eslint` / `tsc` / direction check | 0 errors, 8 warnings (the same eight fast-refresh warnings); `tsc` clean; 26 stylesheets clean against 7 rules | CI ✅ run `40269928039` |
| Live-DOM sweep | **216 checks, 0 findings** against the real stack, now including the Spec 005 screens walked as a seeded account with an authenticator; 20 notes where axe could not decide a node (styleguide and delete dialog). The run before it (`40266785061`) found 40 undersized footer links on the new screens, fixed in `54c96e9` | CI ✅ run `40269928039` |
| Secret scan | gitleaks 8.24.3: no leaks on the push and pull-request runs. The scheduled full-history scan was last confirmed on `master` (`39774652321`) | CI ✅ run `40269928039` |
| `npm audit` (production deps) | **no blocking advisories**, after upgrading zod to 4.6.7 for GHSA-mrhx-c7xc-m3w5 (`888a940`), which had failed run `40266785061` and would fail `master` | CI ✅ run `40269928039` |
| Migrations | `0001` → `0016` applied to an empty database by CI, and `test_migration_downgrade.py`'s round trip through `downgrade base` passes in the same run | CI ✅ run `40269928039` |
| API operations | The contract tests pass with `NOT_YET_IMPLEMENTED` empty, so every operation in the four API contracts (Specs 001, 003, 004, 005) is served | CI ✅ run `40269928039` |
| Quickstart scenarios | Spec 005: Scenarios 1-8, **72 of 72 checks on a database created empty, 0 secret values in the logs**, scripted against the API, Mailpit and the SMS outbox on **2026-10-26** (T064 entry; the screens were walked in the Phase 3-6 entries). Spec 004: all nine, by hand, with its Definition of Done, on **2026-10-19** (two deviations recorded in that entry). Spec 003: 59 / 59 scripted plus Scenario 10 in a browser, **2026-10-17**; Scenario 5's live DNS publish **not run**, no controlled zone. Spec 001: all nine pass and its Definition of Done is 9 of 9; Scenarios 3 and 4 were last run on **2026-09-29**. None re-run since | local, dated |
| Production image | builds, runs as uid 10001 under `--read-only`, serves 24/24 operations. **Recorded during Spec 001 and not rebuilt since**: Specs 003 and 004 added operations and migrations the image has not been checked against | local, stale |

**The coverage row above corrects two earlier ones.** This table once said 94.27% when CI
measured 87.10%, and later 95.78% against 86.87%; both times the local figure was recorded as the
overstatement. It was the other way round — CI's tracer was losing lines run inside SQLAlchemy's
greenlets (see the 2026-09-27 entry) — and the two now agree. Every gate cleared the 80% floor
throughout, so no verdict was ever wrong; only the reading of the dashboard was.

**Both skips are now gone.** The contract reconciliation test cleared itself when US4 landed the
last six operations — all 24 are implemented. The other was the cross-tenant matrix reporting "no
tenant-scoped routes exist yet", which had stopped being true two phases earlier; a skip nobody
re-reads is indistinguishable from a pass.

### What actually works today

A user can register, receive a confirmation email, confirm, sign in, stay signed in across
token rotation, sign out, and recover a forgotten password. They can then create projects,
rename them, archive and restore them, and delete them by typing the name — all on a
tenant boundary enforced by forced row-level security, with an append-only audit trail and
health, readiness, and metrics endpoints.

Signing in now lands on a real dashboard: project counts that partition into active and archived,
the five most recently updated projects, their own recent security activity, and honest
`unavailable` panels where scans and findings will go — carrying no zero, because a zero would read
as "nothing found" rather than "not built".

Three independently deployable increments, and the tenant boundary is now verified by a generated
matrix that actually runs.

**Since 2026-08-11 a project can also hold targets.** A user adds a domain, an address or a CIDR
range, and cannot add any of them without affirming an authorization statement that is stored
verbatim beside the row, with their name and the moment on it. Reserved, private, documentation,
carrier-grade-NAT and multicast space is refused **by name** — as is a range that merely reaches
into reserved space while looking routable — and any casing, trailing-dot or internationalized
spelling of a name already in the project is refused as the duplicate it is.

**Nothing added this way is scannable, and the product says so on the row.** Creation records a
claim, and a claim is not an authorization (FR-046): the eligibility resolver matches the target
and refuses it for want of a basis.

**Both bases now exist.** A user who controls DNS publishes a TXT record or an HTTP file and the
domain becomes scan-eligible on *ownership*, inherited by every host beneath it. A bug bounty
hunter who controls nothing records the program's scope, evidence and expiry, attaches the targets
it covers, and reaches the same eligibility on a *grant* — which is the case constitution v1.1.0
was amended for. Either way an exclusion overrules the answer, absolutely and organization-wide,
and a target can be corrected, retired, restored and deleted, each conditional on the version the
client read.

**Since 2026-08-17 a netblock is one target that actually covers its contents.** Adding
`1.1.1.0/24` makes every address inside it resolve against that row, with the most specific stored
block deciding; excluding a `/28` splits the eligible set without splitting the target. An IPv6
range is accepted by prefix length and answered by containment — it is never enumerated, and the
detail screen says so rather than printing a number nobody can use.

All seven user stories are delivered. What remains for Spec 003 is Phase 10: logging, metrics, the
contract reconciliation, the accessibility sweep, the quickstart by hand, and a CI run to witness
the figures above.

---

## Stack

Fixed by the constitution; deviations require a Complexity Tracking entry in `plan.md`.

- **Backend** — Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x async, Alembic
- **Database** — PostgreSQL 16, forced RLS on all six tenant tables
- **Cache / throttle** — Redis
- **Frontend** — React 18, TypeScript strict, Vite, TanStack Query, Zod
- **Auth** — Argon2id (64 MiB, t=3, p=4); 15-minute access tokens; opaque, rotating,
  reuse-detecting refresh tokens
- **Tests** — pytest + testcontainers (real Postgres and Redis; never SQLite, because
  RLS has no SQLite equivalent and a passing SQLite suite would prove nothing), Vitest

### One accepted deviation

Celery and the worker fleet are **not** introduced in Spec 001. Email sends
synchronously on the request path. Spec 001 has no background work, and standing up a
broker to send three kinds of email would be rewritten the moment Spec 004 lands. The
`EmailSender` port keeps the swap to a queued adapter a one-file change. Recorded in
`plan.md` Complexity Tracking with its trigger.

---

## Timeline

### Before this log began — Phases 1 and 2

The specification set (`spec.md`, `plan.md`, `research.md` with 13 decisions,
`data-model.md`, `contracts/openapi.yaml`, `quickstart.md`, `tasks.md`) and the first 53
tasks were already complete: repository skeleton, toolchain, CI, and the whole
foundational layer — role separation, forced RLS with a startup assertion, the
append-only audit trail, structured logging with correlation IDs, health and readiness,
and the test harness including a cross-tenant matrix generated from the route table.

Critically, **none of the database-backed tests had ever run** — Docker was unavailable —
so Phase 2 was complete on the strength of type-checking, linting, and the unit tier
only. That mattered later; see [First real test run](#first-real-test-run).

### 2026-07-29 — Clarification

Five underspecified values were resolved and written into `spec.md`:

| Decision | Value |
|---|---|
| Password policy | ≥ 8 chars with upper + lower + digit + symbol, ≤ 128, breach-screened |
| Session idle timeout | 30 minutes (30-day absolute cap) |
| Confirmation link expiry | 24 hours |
| Password-reset link expiry | 1 hour |
| Failed sign-in throttle | 5 failures / 15-min window → flat 15-min throttle, per account **and** per source |
| Project name length | 1–64 characters after trim |

### 2026-07-29 — Plan reconciliation

The design artifacts predated those clarifications, so three of the five contradicted
work already written:

| Clarified | Prior artifact state | Action |
|---|---|---|
| Password ≥ 8 + composition | research R3, data-model, and the contract all specified **≥ 12, no composition** (NIST) | Reversed in all three; the superseded option kept in R3's alternatives with a revisit trigger |
| Session idle 30 min | R1 had access 15 min / refresh 14 days and **no idle rule at all** | Value supplied; the contradictory 14-day figure removed |
| Throttle 5 / 15 min | R6 had exponential backoff and **20 failures/15 min per source** | Flattened to 5/15 on both tiers |
| Project name ≤ 64 | data-model and contract said **1–120** (4 sites) | Narrowed; boundary tests added |
| Link expiry 24 h / 1 h | R8 already matched | No change |

### 2026-07-29 — Task regeneration (Phase 2R created)

`tasks.md` was **not** regenerated. 53 tasks were already marked complete and the
implementation cites task IDs in docstrings (`password_policy.py` opens with "T024"), so
renumbering would have broken live references. Instead the file was extended: new tasks
append from T141 and group into remediation phases that execute out of numeric order.
The trade is explicit — non-sequential IDs cost a moment's confusion, renumbering costs
correctness.

### 2026-07-29 — Phase 2R: clarification remediation

The clarifications landed *after* Phase 2 shipped, so the running code still enforced the
superseded rules. Fixed test-first: composition enforcement in `password_policy.py`, flat
throttle in `rate_limit.py`, a new `session_policy.py` for the idle/absolute window, and
all six constants moved to configuration.

A drift source worth remembering: config defaults alone changed nothing, because a local
`.env` — gitignored and invisible to code search — still pinned the old values.

### 2026-07-29 — Phase 3: US1, the MVP

14 test files written and observed failing first (Principle IV is non-negotiable for
auth), then 4 models, migration `0003_identity`, five services, 8 routes, and four
frontend pages.

### 2026-07-30 — Phase 3R: post-analysis remediation

A cross-artifact analysis found six issues in the fresh Phase 3 code. Four were fixed:

- **Rate limits the contract promised but nothing delivered.** `429` was documented on
  six endpoints; only sign-in throttled. `check_fixed_window`, built in T037, had **zero
  callers**, and two rate-limit settings were dead. Every mail-sending endpoint was an
  unbounded way to make the platform email a stranger — the spec's own
  "requests confirmation or reset emails repeatedly" edge case.
- **Rotation was recorded as `logout`**, so every refresh wrote a sign-out the user never
  performed. Added a distinct `rotated` reason.
- **Dead code** — a `NotImplementedError` stub, a pointless re-export, and an unread
  `audit` parameter that one caller was passing `audit=False` to, expecting an effect.

### 2026-07-30 — First real test run

Docker became available. The 124 previously-skipped tests ran for the first time, and
migrations `0003`/`0004` executed for the first time. See the next section — this is the
most important entry in the log.

---

### 2026-07-30 — Artifact reconciliation

A fourth analysis pass found that the verification repairs had left the **code more correct than
the documents**. Four artifacts described mechanisms that were true when written and no longer
were, and one of them had already caused a bug:

| Fixed | Was |
|---|---|
| `data-model.md` pre-auth section | Still asserted *"RLS does not apply to it for this narrow read"* — the exact false claim behind bug #2, with no mention of the `0004` policies that make it true now. A reader would again conclude no policy was needed. |
| `plan.md` Constitution Check gate III | Claimed pre-auth was handled *"rather than by weakening a policy"*. Migration `0004` adds precisely such a policy. The compliance record misdescribed what shipped. Now records the exception and its four bounds. |
| `research.md` R1 + `data-model.md` | Described refresh tokens as bare 256-bit random values; they are `<organization_id>.<secret>`, and the ordering constraint that forced it was undocumented. |
| `research.md` R5 + `plan.md` gate VI | Stated audits are always same-transaction. Now records the inversion: **an audit entry shares the fate of a successful action and outlives a failed one.** |

Also caught a collision that would have broken Phase 4 on its first command: **T091 specified
migration `0004_projects.py`, and `0004_preauth_policies.py` already exists.** Two revisions on one
number leaves Alembic with two heads it cannot resolve. Renumbered to `0005`.

And recorded the verification repairs as **Phase 3V (T159–T166)**. They were substantial, unplanned
work with no task entries at all, so `tasks.md` had been understating what was built — the worst
place for a traceability gap is the fixes nobody planned.

**Lesson worth keeping**: a design document that confidently describes a mechanism which does not
exist is more expensive than one that says nothing. The pre-auth claim was read, believed, built
against, and only the database disagreed.

### 2026-07-30 — Plan re-validation

`/speckit-plan` re-run. Phases 0 and 1 were already complete and were **not** regenerated — the
artifacts had just been carefully reconciled, and regenerating would have discarded that. All five
counts the plan asserts were checked against the files and are accurate: 13 research decisions,
7 cross-cutting risks, 6 entities, 24 contract operations, 9 quickstart scenarios.

What had drifted was the plan's own metadata:

- The Phase Status table still called `tasks.md` stale. It was, once; Phase 2R fixed that and the
  file is now current at 168 tasks.
- The Project Structure tree predated ten modules that now exist (`preauth.py`,
  `session_policy.py`, `revocation.py`, `tokens.py`, `password_reset.py`, and more) and listed
  migrations conceptually rather than the four that exist plus the fifth pending. Rebuilt from the
  real tree, with `⧗` marking what belongs to which upcoming story.
- The Constitution Check gained a third re-evaluation — the first where the answers are
  **evidenced by tests against real infrastructure** rather than reasoned about.

Also added an explicit note that implementation status does not live in `plan.md`. Two files
tracking the same progress disagree within a week; `tasks.md` holds the per-task record and this log
holds the narrative.

One gate answer improved rather than merely held: gate VI originally accepted that "a revoked
session dies within one access-token lifetime", which FR-009 and quickstart Scenario 6 both
contradict. The revocation cache plus Phase 3V's revoke-by-id make session revocation immediate and
exact.

### 2026-07-30 — Phase 4: US2, projects

18 tasks. Nine test files first, then model, migration `0005`, schemas, repository, service,
router, and the frontend. Projects are the first durable user-owned data in the platform,
so this is the phase where the tenant boundary stops being theoretical: the cross-tenant
matrix finally has real routes to generate cases from, and backend tests went 280 → 399.

**Three bugs the tests caught**, none visible to the type checker:

| Bug | Cause |
|---|---|
| `MissingGreenlet` on every update path | `updated_at` carries `onupdate=now()`, which SQLAlchemy resolves server-side and then marks expired. Reading it to render the response triggered a lazy load — which under async is a crash, not a slow query. Now refreshed explicitly after flush. |
| Concurrent delete returned `204` **twice** | Both transactions read the row, and an ORM delete of an already-removed row succeeds silently, so both tabs were told they deleted it. Replaced with a conditional delete that reports whether *this* call did the removing. |
| A US1 test that was only correct while US2 did not exist | `test_no_project_actions_leak_into_this_spec` asserted *globally* that no `project.*` audit action existed. Once projects shipped, other tests in the shared database broke it for a reason unrelated to the identity flows. Now scoped to the organization under test. |

That third one is the second time a global assertion over a shared database has aged badly
— the `family_id` query in Phase 3V was the first. Worth a standing habit: **scope
assertions to the tenant or user under test, even when the scope looks redundant today.**

Also **closed finding C2** from the earlier analysis. FR-021 (record who created each
project and when it was last modified) had no verifying task; its assertions are now folded
into `test_project_lifecycle.py` rather than given a task of their own, because lifecycle is
where modification metadata actually matters and a standalone test would duplicate the
setup.

---

### 2026-07-30 — Audit of Phases 2–4

Asked to check whether Phases 2, 3 and 4 actually followed the rules. **They did not.** Two CI
gates had never been executed, and both were red.

| Gate | State | Now |
|---|---|---|
| ≥80% coverage on `frontend/src` (Principle IV, T049, T131) | **58.22%** | **93.58%** |
| Lint must pass (Workflow gate 4) | **49 eslint errors**, 30 in Phase 3/4 source | **0** |

Phase 2 was clean. Phases 3 and 4 both shipped without either gate being run — I had been checking
`tsc` and `vitest` and treating that as sufficient.

**The coverage gate was hiding a production bug.** `App.tsx` never rendered `AuthProvider`, while
`SignIn.tsx` calls `useAuth()` — so **`/sign-in` threw in the real application**. Every page test
mocked `useAuth`, and no test rendered the real router, so the two files that would have caught it
were precisely the two sitting at 0% coverage: `App.tsx` and `routes.tsx`. The root cause was
duplication — `App` tracked auth state with its own `useState`, `bootstrap()` and `onAuthChange`
subscription while `AuthProvider` did all three and was never mounted. There is now one owner, and
a test renders the real shell.

`ResetPassword.tsx` was also at **0%** — the account-takeover primitive, shipped untested.

**What this changes about how I work here:** a green `tsc` and a green test run are not the gate.
The gate is what CI runs, and the only way to know is to run it. Four new test files
(`reset-password`, `projects-service`, `auth-service`, `shell`) and 61 new frontend tests.

On performance, availability and scalability specifically: no violations found. The list query uses
the `(organization_id, status, updated_at DESC)` index with a row-value cursor comparison, name
lookups match the partial unique index, and connection pooling and the Argon2 semaphore are sized
for the stated scale. Two things are *measured* nowhere yet and remain Phase 8 work — the SC-001 and
SC-002 timings, and the Argon2 load test (T136). `readiness.py` sits at 36% coverage, which is the
weakest spot for availability; its degraded paths are US5's tests (T124, T128) in Phase 7.

---

### 2026-07-30 — First convergence run

Asked whether Phases 1–4 had been through the full nine-step speckit cycle. Seven of the nine
are **spec-scoped, not phase-scoped** — one spec, one pass — and all seven had run: constitution,
specify, clarify, plan, checklist, tasks, analyze (three times, which is where every remediation
phase came from). `implement` is the only per-phase step. **`converge` had never run at all.**

It found six gaps, two of them CRITICAL, and appended them as Phase 9 (T167–T172).

**Four metrics were defined and never emitted.** `AUTH_LOGIN_ATTEMPTS`,
`AUTH_THROTTLE_TRIPS`, `SESSION_REUSE_DETECTED` and `AUDIT_WRITE_DURATION` exist as constants in
`metrics.py` with **zero call sites** anywhere in `src` or `tests`. Only the HTTP and email
metrics are ever recorded. T041 is marked complete and names "audit-write latency, throttle
trips" among its deliverables.

The consequence is operational: `/metrics` cannot report a throttle trip or a detected refresh-token
reuse. Those are the two signals you reach for *during* a credential-stuffing attack, and both read
zero forever. The reuse counter is the stolen-token alarm — the same event the audit trail records
correctly, so the incident is reconstructable afterward but invisible while it happens.

**This is the second time a "defined but never called" defect has shipped here.** Phase 3R caught
`check_fixed_window` with zero callers; this is the same shape in Phase 2, and neither `mypy` nor
`ruff` objects to a module-level string constant nobody reads. T167 therefore adds a test that
asserts every constant in `metrics.py` has an emission site, so the *category* fails the build
rather than this instance being fixed one more time.

**Cache keys are not tenant-namespaced**, which Constitution III states as a flat MUST.
`revoked:session:` and `revoked:user-before:` are the real gap — the organization is known at both
write and read, and they simply omit it. There is no exploitable collision today because the ids
are UUIDs; what is missing is the backstop, in exactly the layer where this project has already
decided once that application correctness alone is insufficient. The five pre-auth throttle keys
cannot carry an organization id — no tenant is resolved before authentication — but that reasoning
lived nowhere, so a reviewer reads five MUST violations and no explanation. T170 records it.

Also: SC-001 and SC-002 finally have tasks. They had been carried as a ⚠️ prose note *inside*
Phase 3R since the second analysis pass — visible, acknowledged, and structurally unable to be
picked up by `/speckit-implement`, which reads checkboxes. A warning that is not a task does not
get done.

**Lesson worth keeping**: `analyze` compares the documents to each other; `converge` compares the
documents to the code. Running the first three times did not substitute for running the second once
— every finding above sat in a phase that analyze had already passed.

### 2026-07-30 — Phase 9: convergence remediation

All six tasks. Backend 399 → **418 passed**, frontend 91 → **94**, backend coverage 88.48% →
**89.02%**, frontend held at 93.58%.

**The four dead metrics now have call sites**, each placed where the event actually is rather
than where it was convenient:

| Metric | Where | Why there |
|---|---|---|
| `AUTH_THROTTLE_TRIPS` | `rate_limit.py`, both tiers | On the **transition** (`==` threshold, not `>=`), so it counts one trip per lockout. Counting every subsequent rejection would conflate "how many accounts locked out" with "how hard the attacker kept pushing"; the first is the alertable number. |
| `AUTH_LOGIN_ATTEMPTS` | `v1/auth.py`, once after `authenticate` returns | One increment covering all four outcomes rather than one per exit branch, so a fifth branch cannot be added without being counted. Label derived from the `AuthFailure` enum, not a literal. |
| `SESSION_REUSE_DETECTED` | `v1/auth.py`, the reuse branch | Emitted *before* the durable audit write, so a failure there still leaves the counter. The audit row makes the incident reconstructable afterward; this makes it visible while it is happening. |
| `AUDIT_WRITE_DURATION` | `audit.py`, around the flush | R5 calls the same-transaction write an accepted cost on the critical path. This is what keeps it observed rather than assumed. |

The guard test is the point, not the four fixes. `test_metrics_emission.py` parses `metrics.py`
for declared constants and scans `src/` for emission sites — a source scan, deliberately, because
a runtime assertion would only catch metrics on paths the suite happens to exercise, which is the
same blind spot that let this ship. It also asserts it parsed at least nine constants, so a silent
parse failure cannot make every case vacuously pass.

**A tenth metric was added**, `TENANT_REQUESTS` (T171), emitted from `current_principal` *after*
`bind_request_context` and deliberately **without** an organization label. A label would put one
registry key per tenant in `_registry.counters` and grow without bound — the classic way a metrics
layer becomes the memory leak. The dimension is not lost: `increment` logs a record, and the
contextvars already carry `organization_id`, so per-tenant usage is aggregatable from the log
stream where cardinality is free.

**Revocation keys are tenant-namespaced** and every caller already held the organization, so it
cost a parameter. While rewriting the class, `clear_user` turned out to have **zero callers** and
was removed — the third instance of that shape in this project, after `check_fixed_window` and the
four metrics above. Worth naming as a pattern: this codebase keeps growing well-written functions
nobody invokes, and neither `mypy` nor `ruff` objects to any of them.

**SC-001 and SC-002 finally measured.** The honest limit is recorded in both files: these are
human-task-time criteria and a harness has no typing speed. What the tests pin is what actually
puts the budgets at risk — the **step count** (three mandatory round trips for first-run; fewer
than four interactions for a first project) and the machine time as a bounded share of the budget.
A flow that grows a required field or an interstitial is the realistic regression, and it regresses
invisibly. The frontend test also asserts the create form is reachable with *no* interaction, since
a "New project" button gating it would silently spend a third of SC-002's allowance.

**A third CI gate was found red.** `ruff format --check` — the second half of CI's Lint step —
failed on **27 files**, and always had. Same class as the eslint and coverage gates the Phase 2–4
audit found, and the same cause: nobody ran what CI runs. Fixed separately from the security work
rather than folded into it; see the next entry.

### 2026-07-30 — US5: operate and monitor

7 tasks. Backend 515 → **567**, coverage 89.8% → **94.27%** (`readiness.py` 36% → 93%,
`correlation.py` → 100%). This story adds almost no product code — it *verifies* the
operational surface Phase 2 shipped. It found that surface substantially broken.

**`/ready` returned 503 in every environment, always — and the service could not boot.**
`check_schema_version()` reads `alembic_version` over the ordinary application connection,
and `recon_app` was never granted `SELECT` on it. Every call raised
`InsufficientPrivilegeError`, was swallowed by the `except`, and returned `FAILING`.
Readiness is the conjunction of its dependencies, so a perfectly healthy service reported
`not_ready` and **no orchestrator honouring the probe would ever have routed traffic to
it**. Worse, `lifespan` raises `StartupCheckError` on the same condition, so
`uvicorn src.main:app` — `create_app()` defaults to `run_startup_checks=True` — would have
refused to start against a correctly migrated database.

Migration `0006` grants the read. The grant is one row of one column holding a revision
string, no tenant data, and `SELECT` only — the alternative was letting the running
service hold owner credentials to answer a health probe.

**Why nothing caught it for four phases**, which is the part worth keeping:

- Phase 2 was built before Docker was available, so `/ready` was only ever asserted for
  its *shape*, never its value.
- Every test builds the app with `run_startup_checks=False`, so the startup guard never
  ran in the suite.
- `readiness_schema_unreadable` was logged at WARNING on every single probe. It was
  visible the whole time. Nobody read it.
- The failure looked exactly like the expected state — "not ready" is what a
  half-configured environment says.

`test_a_correct_schema_passes_the_guard` is the assertion that closes this class: **a
guard that always fires is indistinguishable from a guard that works** until something
asserts it stays quiet when it should.

**FR-031 was unmet: no request produced a log line at all.** The correlation middleware
assigned and echoed identifiers correctly, but nothing logged a completed request — metric
observations log at DEBUG and the level is INFO outside development. SC-007 promises an
operator can trace a request end to end by its identifier; the trace was an empty grep.
`main._observability` now emits one `request_completed` record per request.

**And the middleware order was the reverse of its own comment.** `add_middleware` inserts
at position 0, so the *last* registered is outermost. Phase 2 registered correlation first
with a comment saying it was outermost; it was innermost, and the real order was
observability → CORS → correlation. The new log line therefore came out with no
`correlation_id` — `BaseHTTPMiddleware` runs downstream in a child task, and a contextvar
bound in the child cannot propagate back to the parent. Reordered so the comment is true.

The same task boundary explains why `organization_id` and `user_id` are read from
`request.state` rather than contextvars: `current_principal` binds them inside the route
handler, one level further down, and those bindings are gone by the time the middleware
logs. `request.state` is backed by the ASGI `scope`, which is shared.

**No credential leaks found.** `test_log_leakage.py` drives every auth flow with
distinctive secrets and asserts the actual values never appear in rendered stdout —
scanned against known values rather than patterns, because a regex for "token-shaped
things" is a guess about shape that misses whatever the next release logs. The redaction
processor holds.

`docs/operations.md` is the runbook: probe semantics, schema-mismatch recovery including
the `0006` footgun, log fields, what each metric means, and how to tell a mistyping user
from credential stuffing from the known NAT false positive.

### 2026-07-30 — US4: profile, password, sessions, activity

14 tasks. Backend 450 → **515**, frontend 123 → **160**. All **24 contract operations** are now
implemented, which cleared the last skip in the suite. Like US3, this story needed **no migration** —
`users.display_name` and `users.timezone` shipped in `0003`.

**FR-026 is an asymmetry, and it has to hold in two places.** A password change ends every session
*except* the caller's. Both simplifications are wrong in opposite directions: revoking all of them
signs the user out of the tab they are standing in, right after a deliberate security action, which
reads as the change having failed; revoking none leaves the stolen session they changed their
password to evict still working. So `revoke_all_for_user` gained `except_session_id`, **and** the
revocation cache is driven by explicit session ids rather than `revoke_user_before` — the cutoff
variant is right for a *reset*, where no session is privileged, and would kill the caller's own
token here. Every test asserting a foreign session died is paired with one asserting the caller's
survived, because an implementation can satisfy either alone.

**Three latent defects surfaced, and one of them was live.**

**1. The breach screen had never run on any request path.** `PasswordPolicy.validate()` — the only
method that consults the corpus — had **zero production callers**. Registration enforced
`check_composition` only, through a Pydantic field validator, because a field validator is
synchronous and the lookup is a network call. Verified by constructing a `RegisterRequest`:
**`Password123!` was accepted.**

That is the exact scenario this log already flagged as load-bearing — composition admits
`Password123!`, which satisfies every stated rule and is among the most breached passwords in
existence — and the clarified FR-002 says "≥ 8 chars … **breach-screened**". So it was a
requirement gap, not missing hardening. `assert_password_acceptable` now runs on all three paths
that accept a new password: registration, reset completion, and change. Composition still runs in
the Pydantic layer, so malformed input is rejected before any outbound request.

**2. `tzdata` was not a dependency.** Windows ships no system tz database, so
`zoneinfo.available_timezones()` returned an **empty set** and every `ZoneInfo(...)` raised. CI runs
`ubuntu-latest` and has one, so this would have passed CI and failed on every developer machine —
and FR-025 wants timestamps rendered in the user's zone, which needs the database at runtime too.
Added to `pyproject.toml` with the reason, because "it works in CI" is exactly how this hides.

**3. `password_changed_at` is written and never read.** `password_reset.py` opens by claiming it
"invalidates refresh tokens by comparison"; nothing compares it. Session revocation is done
explicitly, so nothing is broken — the docstring simply describes a mechanism that does not exist,
which this log has now caught four times. Recorded in Open items rather than fixed blind: deciding
whether to wire it or delete it is a real choice, and it belongs with US5's session work.

**Scoping is per-user, not per-tenant, and only one layer enforces that.** RLS confines
`sessions` and `audit_entries` to the organization and stops there. Spec 001 puts one user in each
organization, so a dropped `user_id` predicate changes nothing observable *today* and becomes every
colleague reading each other's sign-in history the moment Spec 010 adds team members. Both security
tests therefore assert against a second user inserted directly into the caller's organization,
because the public API cannot yet produce one. They test the predicate rather than the outcome, on
purpose.

**`Placeholder` is gone from `routes.tsx`.** US4 replaced the last route using it. The component
was a scaffold and a hazard: a placeholder shares its heading with the page it stands in for, so
asserting the heading never distinguished them — `shell.test.tsx` asserts the placeholder's *body
text* is absent instead.

**The mocked-module coverage hole appeared again, and was caught in the same pass.** `account.ts`
sat at **26%** after the page tests, because every one of them mocks it and the Zod parses never
ran — identical to `dashboard.ts` last phase. Two new files close it and cover T121's
involuntary-vs-deliberate decision, which lives in `api.ts` control flow no page test reaches.
`account.ts` is now at 96.7%.

### 2026-07-30 — Phase 5: US3, the dashboard

13 tasks. Backend 418 → **450**, frontend 94 → **123**. The dashboard **owns no table and no
migration** — it is a read model over `projects` and `audit_entries`, and every read goes through
`ProjectRepository` (which cannot be constructed without an `OrganizationContext`) and
`AuditService.list_for_user`. No new query was written, so there is no new place for a forgotten
tenant predicate to hide.

**FR-023 is enforced by shape, not by discipline.** `UnavailablePanel` has no count field and no
optional one to leave unset, so neither layer can express a number for a capability that does not
exist. The reason is worth restating: `Findings · 0` renders perfectly and reads as *"we looked and
found no vulnerabilities"* — a claim this platform has not earned. `test_dashboard_empty_state.py`
therefore asserts no numeric value exists **anywhere** in the panel, including nested and
string-encoded ones, and the frontend test scans the rendered panel for `\d`.

That rule caught something during implementation. `describeAvailability()` was going to render the
contract's `available_in` field as "Arrives in Spec 3" — a digit, inside a findings panel, one
careless glance from "Findings · 3". The server still sends `available_in`; the UI states the *when*
in words. The function was deleted rather than left unused.

**Three bugs the phase surfaced, none of them in the dashboard.**

**1. The cross-tenant matrix had been generating zero test cases since Phase 3.** This is the
serious one. `discover_tenant_routes()` walked `app.routes`, but routers attached with
`include_router` appear there as opaque `_IncludedRouter` entries with `path is None` — so the walk
returned an empty list, the parametrized test was skipped with the reassuring message
*"no tenant-scoped routes exist yet (Phase 2)"*, and **SC-005 — the criterion that admits no
exceptions — was enforced by nothing while two user stories of tenant routes shipped.** The Phase 4
entry in this log claiming the matrix "finally has real routes to generate cases from" was false.

Two things had to be broken for it to stay green. Fixing discovery revealed that
`tenant_client_factory`, the fixture the test asks for, **had never been written** — nobody noticed
a missing fixture because the test never ran. `tests/contract/conftest.py` had already hit the
identical `app.routes` trap and documented it in a docstring; this file never got the fix.

The matrix now generates 5 cases and they all pass, so no IDOR existed — the routes were correctly
scoped all along. The gate was inert, not the code wrong. The generator's own guard test was also
strengthened: it asserted `app.routes` was non-empty, which a bare FastAPI app satisfies with seven
entries. "Some routes exist" cannot detect "no *tenant* routes were found".

**2. `ResetPassword.tsx` produced an unhandled promise rejection.** `void requestPasswordReset(email).finally(...)`
— `.finally` re-throws rather than handling, so a transport failure or a 429 rejected into nothing.
The comment above it read *"Resolves the same way for every address, so there is nothing to catch"*,
which conflated the server answering identically with the promise never rejecting. In the browser
that is a console error on a failed reset; in CI it is a **non-zero exit from `npm run test:coverage`**,
which means the frontend CI job has been red as well. I had reported that gate as passing earlier
today on the strength of the coverage percentage without checking the exit code — that was wrong,
and it is the fourth gate condition found unenforced.

**3. `services/dashboard.ts` sat at 33% coverage** after the page and route tests were written,
because every one of them mocks the module. The only thing it does — validate the response against
`dashboardSummarySchema` — was never executed. Same shape as the `AuthProvider` bug: a mocked module
is a module nobody tested. `dashboard-service.test.ts` now exercises the parse directly, including
that a payload carrying `{"state":"unavailable","total":0}` is rejected at the boundary.

**T174 was worth appending.** `/` rendered `<Placeholder title="Dashboard" />`, and the placeholder
had the same heading as the real page — so asserting the heading would have passed either way. The
shell test now asserts the placeholder's text is *absent* and that the summary fetch fired.

### 2026-07-30 — Plan gate for Phase 5

`/speckit-plan` re-run before entering US3. **Phases 0 and 1 were verified, not regenerated** — the
same call as the previous plan run, for the same reason: the artifacts have been reconciled by hand
twice and regenerating discards that. `setup-plan.ps1` was checked before running for exactly this
risk; it skips the template copy when `plan.md` exists, so it was safe.

**US3 needs no new research and no new design artifacts.** Everything is already specified:
`GET /dashboard/summary` with `DashboardSummary` and `UnavailablePanel` in the contract, Scenario 5
in the quickstart, five acceptance scenarios and FR-022/023/024 in the spec. The frontend Zod
schemas were written ahead of the backend and match the contract field-for-field, `available_in`
included — so the response shape is already pinned from the client side, and the backend must
conform to it rather than the reverse.

Three things the check surfaced that the task list does not say:

- **US3 owns no table and no migration.** It is a read model over `projects` and `audit_entries`.
  `data-model.md` having no dashboard section is correct, and worth recording so nobody later
  "fixes" the omission.
- **`SecurityActivityEntry` is shared with US4.** The dashboard's `recent_activity` and
  `GET /me/security-activity` return the same schema. `tasks.md` says US4 "can run in parallel
  with US2/US3", which is now imprecise — whichever lands first owns that schema and the other
  reuses it. `AuditService.list_for_user` already exists from Phase 2, so neither has to build it.
- **Acceptance scenario 3 is already satisfied.** "Paginated, stable ordering" is `GET /projects`
  with its row-value cursor from Phase 4; the dashboard's `recent` is capped at five and is not a
  paginated surface. T102 is therefore a regression test, not a feature test — it should pass on
  the first run, and that passing means nothing was broken rather than something was built.

Only `plan.md` changed: the Project Structure tree (stale at "through Phase 3V" — it still marked
US2's router, service, model, schema and migration as pending), the task count, the progress line,
and a fifth Constitution Check re-evaluation recording the gate answers for the US3 increment
specifically.

### 2026-07-30 — Phase 5 task refinement

`/speckit-tasks` run. **Not regenerated** — the same call as 2026-07-29, and the reasoning has only
strengthened: 132 tasks are marked complete and docstrings now cite IDs across seven phases
(`rate_limit.py` → T037/T149, `revocation.py` → T168, `test_metrics_emission.py` → T167).
Regenerating discards the completion record and breaks every reference. `setup-tasks.ps1` was read
first and turned out to be read-only, so running it was safe; the *skill* is what would have
overwritten the file.

Refined Phase 5 instead. The plan gate had just validated the design, so this pass checked the ten
existing tasks against it and found **three gaps, all of the same kind — the dashboard would have
been built and never reached**:

| New | Gap |
|---|---|
| **T173** | No task created `frontend/src/services/dashboard.ts`. T106 built the page; nothing gave it an API client, so it would either inline its own fetching or have none. |
| **T174** | **No task touched `routes.tsx`.** `/` renders `<Placeholder title="Dashboard" />` and would have kept doing so with the real page sitting unmounted beside it. |
| **T175** | US3 scenario 5 (signed-out visitor redirected, then returned) had no verifying task. |

T174 is the one worth remembering. It is the **`AuthProvider` bug again** — a component written,
never wired, in the same two files (`App.tsx`, `routes.tsx`) that were at 0% coverage when
`/sign-in` shipped broken. That defect was found by a coverage gate months of tests had missed;
this time it was found by reading the route table before writing the code. The tasks now say to
delete the placeholder explicitly rather than leaving "mount it" as something the implementer is
assumed to infer.

Four descriptions were also sharpened: T101 gains the reason it exists alongside the cross-tenant
matrix (**a leaked count is not a leaked row**, and the generated matrix only sees routes), T102 is
labelled a regression test over US2's shipped surface so passing on the first run is not mistaken
for building something, T103 names `SecurityActivityEntry` as shared with US4, and T104 says to
reuse `AuditService.list_for_user` rather than write a second audit query.

Phase 5 is now 13 tasks. Nothing in Phases 1–4 or 9 was touched.

### 2026-07-30 — Formatter gate

`ruff format --check` now passes on all **101** files, so CI's `ruff check . && ruff format --check .`
succeeds end to end for the first time.

**The config was not the problem — checked before changing anything.** Running the check at
88/90/92/96/100 characters gave 74/64/56/35/**27** files needing changes, so the configured
`line-length = 100` was already the closest fit and no width made the existing code clean. Hand
wrapping does not converge on a formatter's output; there was no one-line escape. The code had
simply never been formatted.

So the 27 files were reformatted (10 source and migration, 17 test — Phase 2, 3 and 4 alike). The
diff is entirely cosmetic: the code sat at roughly 92 characters against a 100-character setting,
so almost every hunk **joins** a wrapped call back onto one line.

Verified rather than assumed, because "the formatter cannot break anything" is exactly the belief
that makes a broken thing hard to find: `ruff check` clean, `mypy --strict` clean on 49 files,
**418 passed / 2 skipped**, coverage **89.02%** — every number identical to the pre-format run.

**Why this keeps happening.** Three CI gates have now been found red long after the phases they
guard shipped: frontend coverage and eslint in the Phase 2–4 audit, and this one. Each was
introduced in Phase 1's `ci.yml` and never executed locally, because there is no git repository
here — so no push, no pull request, and no pipeline has ever run. The workflow file has been
aspirational since T010. Local gate runs are the only feedback available until that changes, and
`ruff check` passing is not the same as the Lint step passing.

> **Resolved 2026-07-31.** The repository now exists and the pipeline runs. The paragraph above
> is left standing because its prediction was exactly right: the first run found three defects,
> all of them in `ci.yml` itself.

### 2026-07-31 — First CI run

The project was committed to git and pushed to a private GitHub repository
(`Mazen-109/ai-recon-engine`). Every entry above this one was written without a pipeline. This
is what happened when one finally ran.

**Nothing was wrong with the application code.** All three failures were in the workflow file,
which had been carried since T010 and never executed. A workflow that has never run is not a
gate; it is a plan for a gate.

| # | Failure | Cause |
|---|---|---|
| 1 | Backend job, 0 tests executed | `SECRET_KEY: ci-only-key` is 11 characters; the validator requires 16 |
| 2 | Secret scan, 22 findings | 21 false positives from generated graph output, 1 synthetic test fixture |
| 3 | Dependency audit | `pip-audit --strict` refusing to audit the project's own package |

**1 — an invalid env var became a collection error, not a test failure.** This is the part worth
remembering. `test_schema_guard.py` and `test_cross_tenant.py` import `src.main` at module
scope, and `src/main.py:202` calls `create_app()` at import time, which constructs `Settings()`.
So an 11-character secret did not fail a test — it aborted *collection*, exiting pytest with
code 2 after 3.92 seconds with **zero tests run**. The job reported failure without ever
executing the suite it exists to run. Had the value been merely wrong rather than invalid,
nothing would have caught it at all.

**2 — the secret scanner mostly found the knowledge graph.** 21 of 22 findings were content
hashes in `graphify-out/cache/stat-index.json` read as `generic-api-key`. `graphify-out/` is now
untracked: it regenerates 240 files on every `graphify update .`, and this is a
single-developer repository, so nothing is lost by rebuilding it on a fresh clone. The 22nd was
`test_log_redaction.py:70` — the stock jwt.io example token, one of five credential-shaped
fixtures that exist precisely to prove the logging filter scrubs them. A suite that tests
redaction must contain things that look like secrets. It is allowlisted in `.gitleaks.toml` **by
exact value rather than by path**, so a genuine secret pasted into that file still fails the
build.

**3 — `--strict` does not mean what the name suggests.** In `pip-audit` it governs *unauditable*
dependencies only; vulnerability detection is unconditional and exits non-zero either way. The
project's own package is unauditable in both directions: audited, it is not on PyPI; skipped
with `--skip-editable`, `--strict` fails it as skipped. Two pushes were spent learning that.
The fix audits the exported lockfile with `--no-emit-project`, which removes the package by
construction and leaves `--strict` at full force for everything with a real advisory feed.

#### What CI verified that nothing had verified before

567 backend tests and the 52-test security suite against a real Linux Postgres and Redis;
`ruff`, `mypy --strict`, `eslint`, `tsc`; both coverage gates; migrations `0001`→`0006` applied
from empty. The backend numbers matched local exactly. **Backend coverage did not**: recorded
here as 94.27%, actually 87.10%.

#### The finding that is not a configuration bug

`npm audit` had never run in this project's life. It reports **11 vulnerabilities — 2 moderate,
7 high, 2 critical** — and every one requires a major version bump; `npm audit fix` without
`--force` resolves none of them.

| Severity | Packages | Fix | Ships to production? |
|---|---|---|---|
| 2 critical | `vitest`, `@vitest/coverage-v8` (^2.1.8) | 4.1.10 — two majors | No — dev only |
| 7 high | `eslint` (^9.17.0) and its tree | 10.8.0 — one major | No — dev only |
| 2 moderate | `react-router-dom` (^6.28.0), `react-router` | v7 — one major | **Yes** |

**The gate is calibrated backwards, and only running it could reveal that.**
`--audit-level=high` fails the build on nine dev-tooling advisories that never reach a user —
the critical one requires the Vitest *UI server* to be listening, and CI runs `vitest run`
headless. Meanwhile the two that do ship are rated moderate and **would not trip the gate at
all**: an open redirect via backslash in `<Link>`/`useNavigate`, and constructor injection via
`deserializeErrors()`. An open redirect is not a generic advisory for this project — this is an
authentication system with a signed-out-visitor redirect flow (US3 scenario 5).

Deferred to Phase 8 rather than fixed in passing: three major upgrades across 160 frontend
tests, a lint config, and the router are not a drive-by change, and doing them badly under
time pressure is how a green pipeline starts lying again.

---

### 2026-08-01 — Phase 8, and the bug that two passing tests were hiding

Phase 8 closed T130–T140 plus one repair the phase itself uncovered. The mechanical work
is in `tasks.md`; three things earned an entry here.

**A source-tier throttle trip was never audited.** `AuthenticationService._record_failure`
decided whether to write `auth.throttled` by consulting `check_account` only. An
**account**-tier lockout was recorded correctly; a **source**-tier lockout produced nothing
at all.

This matters more than a missing row. CR-Audit item 6 is one of two bolded in `spec.md`,
on the stated grounds that "a throttle trip is the signature of a credential-stuffing
attempt" — and credential stuffing is precisely the attack that trips the *source* tier,
because the attacker spreads a few guesses over many accounts and no single account counter
ever reaches five. The audit trail covered the tier that fires when one user forgets their
password, and not the tier that fires when the platform is under attack.

**Two tests covered the two halves and neither covered the case.** `test_audit_auth.py`
and `test_audit_completeness.py` hammer one account — the account tier, always audited.
`TestUnknownAddresses` uses the right attack shape but *unregistered* addresses, which
resolve to no user and therefore no organization, so nothing is audited on that path by
design. Each was correct. Both passed. Together they asserted nothing about the real case:
the stuffing shape against *known* accounts.

SC-006 was therefore reported as satisfied by a test measuring the other tier — which is
the same failure this file recorded in July for coverage, arriving by a different route.
The generalisation worth keeping is that **a test suite cannot detect this class of gap
about itself.** No coverage number moves, no assertion weakens, nothing goes red. It took
running the product.

**Which is what found it.** Not a new test, not review — walking quickstart Scenario 2
against a live service and noticing `auth.throttled` had zero rows while a 429 was plainly
being returned. T138 exists for this and had never been executed; it also turned up three
defects in the guide itself, including a `docker compose logs api` step naming a service
that does not exist and a leak-check grep that false-positives on `api.pwnedpasswords.com`.
A guide nobody runs decays exactly like a test nobody reads.

**The npm audit gate is green, and narrower than before.** Nine of its eleven findings were
dev-only tooling. `npm audit` offers no way to accept one assessed advisory — only to lower
the threshold, which silently stops reporting real ones — so the step now runs
`frontend/scripts/audit-ci.mjs`: production dependencies, gate still at `high`, exceptions
as dated entries that expire. One is recorded, for the react-router RSC advisory, which is
unreachable from a pure SPA. The trade is explicit: dev-tooling advisories are no longer
gated. A red gate everyone learned to ignore was buying nothing.

---

### 2026-08-01 — graphify removed

The graphify knowledge-graph integration is gone: `CLAUDE.md`, `AGENTS.md`, the two
`PreToolUse` hooks in `.claude/settings.json` and `.codex/hooks.json`, the `.gitignore`
entry, and the ~19 MB generated `graphify-out/` tree. The skill, its two binaries, and the
global `~/.claude/CLAUDE.md` pointer were uninstalled outside the repo as well.

**Both instruction files were deleted rather than emptied.** Neither `CLAUDE.md` nor
`AGENTS.md` contained a single line that was not about graphify — they existed only to tell
agents to query the graph first. An empty instruction file is worse than none: it reads as a
place where project rules live, so the next person adds to it instead of asking whether the
convention still holds. Both are recoverable from git history if that judgement was wrong.

**The two JSON hook files were kept as `{}`.** Asymmetric with the above on purpose. They are
config *anchors* — the conventional location a future hook or permission goes — and their path
carries meaning that their content does not. Deleting them would mean the next person has to
know that `.codex/hooks.json` is the right filename.

**The hooks were the load-bearing part, not the data.** They shelled out to a local
`graphify.EXE` on every `Bash`, `Grep`, `Read`, and `Glob` call to inject a "MANDATORY: run
graphify first" reminder. That ordering matters for anyone repeating this: the hooks had to go
*before* the binary, or every tool call in every session would have failed on a missing
executable. Uninstalling a tool that has installed itself into the agent's control flow is not
the same shape of task as uninstalling a library.

**The historical reference on line ~722 was deliberately left in place.** It records why
`graphify-out/` was untracked — 240 regenerated files and 21 false-positive `generic-api-key`
hits in the secret scanner. Removing the tool is not a reason to rewrite the account of a past
decision, and that particular finding is about the secret scanner's behaviour, which outlives
graphify. Deleting history to make the present look tidy is how a log stops being trustworthy.

**One trace was knowingly left behind**: `skillUsage.graphify` in `~/.claude.json`, a dead
telemetry counter. Hand-editing a 44 KB live config that Claude Code rewrites continuously
risked more than the stale counter costs.

The work was delegated to OpenCode (`opencode-go/kimi-k2.7-code`, $0.06) and verified here
before landing. The verification that mattered was not the tool's self-report but a `git status`
snapshot taken *before* dispatch and diffed after: the tree had 56 uncommitted files at the
time, so "did it touch anything it should not have" was not answerable by eye. It came back
exactly five entries. For a deletion against a dirty tree, that snapshot is the gate — the test
suites were skipped on purpose, since no application code was involved and a green `pytest`
would have proven nothing about a docs-and-config removal.

---

### 2026-08-12 — Phase 6: US4, the basis the constitution was amended for

T077–T094. A tenant records an external authorization — a bug bounty program, a pentest
engagement, a customer's written permission — with a declared scope, a retained artifact and an
expiry, attaches the targets it covers, and reaches full eligibility **without controlling DNS
for any of it**. That is the persona `PRODUCT.md` names and Principle II v1.0.0 could not
serve: a hunter cannot publish a TXT record for a domain they do not own, so under the old
constitution a bounty *domain* could not be added at all.

Backend 1335 tests / 95.95%, frontend 755 in 31 files / 95.77%. Six things the work found.

**Scope containment has to be asked at resolve time, not read off the column.** The obvious
implementation of the grant rule is "the matched target has an `authorization_grant_id` and
that grant is live" — and it is wrong in a way that only shows up after an amendment. Narrowing
a scope changes **no target row**: the attachment survives on purpose, because it is the record
of what authorized the traffic already sent. A resolver reading the column and stopping would
therefore keep authorizing every host the *old* scope used to cover, indefinitely, with the UI
correctly showing the narrowed scope beside it. So step 4 asks two questions — is a live grant's
scope covering *this candidate*, and is the matched target attached to one of those grants —
and the attachment decides which grant may answer rather than whether one may. `outside_grant_scope`
exists as a resolver reason precisely for the rows this leaves behind.

**`ck_targets_verified_at_consistent` decided a third design.** It ties `verified_at IS NOT NULL`
to `status = 'verified'`, so a verified target **cannot be written as `authorized`** — attaching
a grant to one records the basis beside the proof and leaves the status alone. That is the
correct precedence (an ownership proof is the stronger claim and does not end when somebody
else's engagement does), and it was not chosen in a design discussion; the schema refused the
alternative. This constraint has now settled how verification expires, that an ownership proof
supersedes a grant, and what `_demote` may write on detach.

**Revocation and expiry are not symmetric, and pretending they were would have been the bug.**
Revocation is an event this service observes, so it writes one timestamp *and* moves every
attached target off `authorized` in the same transaction — the invariant "no `authorized` row
stands on a withdrawn grant" then holds strictly, and T094 asserts it by query. Expiry is time
passing with nothing to observe it, so the column lags exactly as `status = 'verified'` lags a
spent proof. The temptation was to close that gap with a half-measure on the read path; instead
the lag is **asserted** — one test checks that the status still reads `authorized` while
`scan_eligible` and `authorization_basis` both read the clock and say no. A documented gap with
a test on it cannot quietly become a defect. Closing it properly is a maintenance sweep that
rewrites both bases' status columns, and it belongs with the one `verification.py` already
describes rather than as a second partial fix.

**The scope entry's kind is inferred here and demanded at `POST /targets`, and the asymmetry is
deliberate.** A target's kind decides the column, the CHECK constraint and the uniqueness
scope, so guessing it there would let one value land in two different columns depending on what
it happened to look like. A scope is *pasted* out of a published program page, forty lines at a
time, and a form demanding a kind per line is a form people transcribe badly. Both paths still
go through the same `validate_target`, which is what makes `grant_scope_entry_in_reserved_space`
a real refusal: **a published scope cannot unlock the loopback**, because the denylist is a
property of the address and not of the basis.

**A cross-tenant case the generated matrix cannot produce.** The matrix sends a random UUID to
every id-addressed route, which proves an identifier existing nowhere is not found — a property
a broken endpoint also has. The interesting shape here is a request whose project and target are
the caller's **own** and whose `grant_id` belongs to somebody else: a 404 there cannot be
arrived at by the ordinary project-scoping check, so it is specifically the grant lookup being
tenant-scoped. Getting it wrong would not leak an identifier; it would make one organization's
target scan-eligible on the strength of another organization's engagement, with every dispatched
scan carrying a `basis_grant_id` its own tenant never recorded.

**One frontend binding was written and then deleted.** `PATCH /authorization-grants/{id}` is
implemented and tested on the server — it is the operation that produces `orphaned_target_ids` —
but no screen in this phase narrows a scope, so `amendGrant` would have sat in
`services/grants.ts` with nothing calling it and nothing measuring whether its response shape is
right. That is the failure `repositories/target.py` records about `count_by_status`, and the
same answer applies: it ships with the screen that needs it, which has to be designed around the
orphan list rather than around the form. A control that quietly costs a user four attachments is
worse than no control.

The live-preview verification was **not** run: port 8000 is held by an unrelated Docker Desktop
process and freeing it is the user's call. The evidence in its place is stronger than a
screenshot would have been — sixty-six new backend tests driving the real HTTP surface against a
real Postgres, and an axe sweep over the two new screens in both appearances and both densities.
The end-to-end quickstart against an empty database is T129's, and it is still owed.

---

## First real test run

Six genuine bugs, four of them in code marked complete. None was visible to `mypy`,
`ruff`, or the unit tier. Recorded in full because each represents a category of mistake
this project is prone to.

### 1. Row-level security made registration impossible

*237 errors.* Phase 3 used an unscoped session for registration on the reasoning that
"RLS still matches nothing, so these paths address rows by primary key only."

**That is wrong for writes.** `WITH CHECK` on a `FORCE ROW LEVEL SECURITY` table applies
to `INSERT`, so a session with no tenant context cannot write the very first row that
would give it one. Not "sees zero rows" — refused outright.

**Fix**: the tenant context is now bound to the organization id *before* the first insert.
That is not a bypass — the context is the tenant the request is creating.

### 2. The pre-authentication role could never have worked

`research.md` R2 states *"RLS does not apply to it for this narrow read; that is the
entire reason the role exists."* Migration `0001` creates that role **`NOBYPASSRLS`**.

The column grant restricts which **columns** `recon_auth` may read. RLS independently
restricts which **rows** — to zero, absent a tenant context. Sign-in could never have
resolved an address to a user. The design intent and the migration contradicted each
other, and nothing caught it because the test that would have was skipped.

**Fix**: migration `0004_preauth_policies` adds role-scoped permissive policies —
`SELECT` on `users`, `SELECT`/`UPDATE` on `one_time_tokens`, for `recon_auth` only.
`BYPASSRLS` would have been one line but is a permanent, table-wide, all-operations
privilege that would also lift RLS on `projects`, `sessions`, and `audit_entries` the
moment anyone granted this role access to them. A policy is reviewable in `pg_policies`
and cannot silently widen.

**Consequence for refresh**: `sessions` is deliberately unreadable by the pre-auth role,
and refresh must work when the access token has already expired — so there was nothing
left to resolve a context from. Refresh tokens are now shaped
`<organization_id>.<secret>`. The prefix is not a secret (the same id travels in every
access token's `org` claim) and is not the credential (the digest covers the whole
string, so editing the prefix invalidates the token rather than redirecting it).

### 3. The error handler crashed inside itself

`structlog.stdlib.add_logger_name` reads `logger.name` unconditionally, which is only
safe behind a stdlib logger factory. This service uses `PrintLoggerFactory`, whose
loggers have no `name`.

So the unhandled-exception handler's `log.exception` call raised `AttributeError`,
**discarded the real cause**, and returned the wrong failure. It masked bug #1 for the
entire first run. An error handler that fails is worse than no error handler.

### 4. Failure audits were rolled back by the failures they recorded

`research.md` R5 writes audit entries in the same transaction as the action, so a
rolled-back action leaves no misleading record. That is right for **successes** and
exactly wrong for **failures**: a rejected sign-in, a tripped throttle, and a detected
token replay all end with the handler raising, which rolls the transaction back and takes
the evidence with it.

The three records an incident responder reaches for first were the three never written.
Worse, the **reuse-detection family revocation** was rolled back too — a detected stolen
refresh token stayed live.

**Fix**: `db.durable_tenant_transaction` — a tenant-scoped transaction that commits
independently of the request. RLS still applies; only the commit boundary differs.

### 5. Access-token revocation was one second too coarse

Revocation compared each token's JWT `iat` against a cutoff. `iat` is defined at
one-second resolution, so a token issued in the same second as a password change survived
the change meant to end it. Rare in production, trivially reproducible in a test.

**Fix**: `revoke_all_for_user` now returns the revoked session ids and each is revoked
explicitly by id. The cutoff is retained as well, to catch sessions created concurrently
with the transaction.

### 6. `error_code=` collided with the handler's own argument

Passing `error_code` as an extra meant `problem_response` received it twice and raised
`TypeError` *inside the exception handler*, turning every deliberate 400 into an opaque
500. Now consumed as a first-class field.

### Tests that were wrong, not the code

Worth listing so nobody "fixes" the code to match a bad assertion later:

- `SameSite=Strict` — Starlette renders the value lowercase; the attribute is
  case-insensitive.
- A `SELECT DISTINCT family_id FROM sessions` saw every other test's rows, because the
  owner connection is a superuser and RLS does not confine superusers.
- An email-case assertion ignored `EmailStr` lowercasing the domain — correct per RFC
  1035, domains are case-insensitive. The **local part** is what must survive.
- A credential scan flagged `auth_factors: ["password"]`, which names the authentication
  method and is explicitly allowlisted. Narrowed to check keys and secret-shaped values.
- `min()` over an async generator expression is not awaitable.
- A throttle test tripped the **source** tier and blamed the account tier. A successful
  sign-in deliberately does not clear the source counter — otherwise an attacker holding
  one valid account could reset their budget at will.
- The `audit_immutable` tests inserted audit rows against fabricated organization ids,
  which the new foreign key correctly refuses. They now seed a real tenant.

---

## Load-bearing decisions

Things that will look arbitrary later and are not.

**Tenant isolation is three layers, not one.** A repository base that requires an
`OrganizationContext`, `SET LOCAL` (never `SET`, which would persist on a pooled
connection), and forced RLS as the backstop. A startup assertion refuses to serve traffic
unless every tenant table reports both `relrowsecurity` and `relforcerowsecurity`.

**`NULLIF` in the RLS policy is not tidiness.** A GUC set with
`set_config(..., is_local => true)` reverts to the *empty string* on commit, not NULL, and
`''::uuid` raises. Without the `NULLIF`, the first tenant-scoped transaction on a pooled
connection poisons it — the fail-closed path then fails loudly and wrongly instead of
quietly and correctly.

**A guard that always fires is indistinguishable from a broken one.** The schema-revision
check returned `FAILING` on every healthy environment for four phases because nothing
asserted it stayed *quiet* when it should. Every negative-path test passed; the positive
path had no test at all. The same shape produced the inert cross-tenant matrix. Whenever
something exists to refuse, assert both directions — the refusal, and the silence.

**Cross-tenant coverage is generated, not written** — from `app.openapi()`, **never** from
`app.routes`. A newly added endpoint cannot silently escape the matrix, but only because of the
source it reads: `include_router` puts opaque entries in `app.routes` with `path is None`, and
walking those returned zero routes for two phases while the suite stayed green. The generated
schema flattens them and is also what clients consume. The 404 matrix covers **id-addressed** routes
only; a collection route has no foreign identifier to falsify, so its isolation is the different
property "your list contains none of their rows", asserted in `test_project_isolation.py` and
`test_dashboard_counts.py`.

**An aggregate leaks a number, not a row.** `SELECT count(*)` with a missing tenant predicate
returns a 200 containing no foreign identifier, so the cross-tenant matrix passes it while the
response tells the caller how much data the rest of the platform holds. Every count on the dashboard
therefore has an explicit two-tenant test; the matrix is not sufficient for aggregates and never
was.

**The HIBP breach check is load-bearing, not hardening.** Composition rules admit
`Password123!` — it satisfies every requirement and is one of the most breached passwords
in existence. Under this policy the corpus check is what actually catches weak-but-
compliant passwords, so disabling `HIBP_ENABLED` materially weakens the policy rather than
just removing a network call. The two rejection reasons must stay distinguishable, or a
user whose password meets every stated rule reads "invalid format" as a bug and retries
variations of the same breached password.

⚠️ **This entry described a control that was not wired for five phases.** `validate()` had no
production callers until US4; only `check_composition` ran, so `Password123!` was accepted at
registration the entire time. The claim above was *true as a design statement and false as a
description of the running system* — the most expensive kind of note in this file, because it reads
as verification. It is now enforced by `assert_password_acceptable` on all three password paths.
**The lesson generalises**: a docstring asserting that something is load-bearing is worth a grep
for its callers, not a nod.

**Forbidden responses are indistinguishable from missing ones.** A 403 confirms
existence. Cross-tenant access returns 404.

**Registration, resend, and reset-request return one constant response.** Whether the
address exists only chooses which email is sent. Timing is equalized with a dummy hash,
because a constant-shape response with variable timing still leaks.

**The per-address mail cap is keyed on the target, not the source.** The harm is using
the platform to mail a third party, and the victim is the address; a per-source limit
alone is walked around by rotating IPs. The budget is shared across all three
mail-sending endpoints, or an attacker simply alternates.

**Audit actions are an enum, asserted by enumeration.** A count passes when one action is
dropped and another duplicated. All 16 CR-Audit actions are pinned against the list.

**The database arbitrates name collisions; the application only explains them.** Project
creation pre-checks for a duplicate *and* catches the unique-index violation. Both halves
are needed: pre-checking alone loses the concurrent case, and catching alone produces a
message with no useful detail. The partial unique index is the only thing that actually
guarantees one winner.

**Project uniqueness is scoped, case-insensitive, and active-only** — three separate
choices. Scoped, because two tenants may both have an "Acme Corp" and a global index would
leak that a name is taken elsewhere. Case- and whitespace-insensitive, because users expect
names they cannot visually distinguish to collide. Active-only, because archiving must free
the name — otherwise a project the user can no longer see permanently squats a name they
want back, with nothing on screen to explain why.

**Interior whitespace is significant; edge whitespace is not.** "Acme  Corp" stays distinct
from "Acme Corp", and both are trimmed. Collapsing interior runs would silently merge names
the user considers different; not trimming the edges would reject a valid 64-character name
for a trailing space the user cannot see.

**Deletion asks the user to type the name, not to click OK.** The failure mode is not
"didn't realise delete deletes" — it is deleting the wrong project. Reproducing the name
forces attention onto *which* one. The confirm button is unreachable until it matches, and
the server checks again regardless.

**Restore refuses rather than resolving.** If the name was taken while archived, there are
two reasonable fixes — rename either project — and only the user can choose. A 409 with the
resolution spelled out beats picking one silently.

**`auth_factors` ships now.** FR-035 requires the session model not to preclude a second
factor. The column costs nothing today; adding it later means migrating a live sessions
table.

**Session expiry is two independent limits.** 30-minute idle from `last_active_at`, and a
30-day absolute cap from `issued_at` that rotation does not extend. Without the cap,
refreshing inside every idle window keeps a stolen session alive indefinitely, and "idle
timeout" bounds nothing.

**⚠️ The source-tier throttle at 5 is aggressive for shared egress.** Five colleagues
behind one office IP each mistyping once trip a shared 15-minute throttle. Research R6
proposed 20 for exactly this reason and 20 remains the NAT-safe value to raise to. It is
configuration, so that is a settings change. **Revisit on the first unexplained-lockout
report, or the first customer behind a corporate proxy.**

---

## Spec 002 Phases 1–2 — the token layer, and making contrast measurable

`0c306d9`, 2026-08-01. The application shipped with **no CSS whatsoever** — no stylesheet, no
styling dependency, no `className` beyond one line in `App.tsx`. Every screen rendered in
user-agent defaults. This phase lands the token layer that every later screen is written
against.

### The spec would never have produced CSS

Worth recording because it nearly shipped that way. Spec 002's Out of Scope originally
excluded *"implementing styles, changing application code"*, making its entire deliverable a
set of documents. Principle I requires each specification to produce a working increment a
user can exercise end to end, and a handoff nobody can open in a browser is not one. The
amendment (`6d7f85f`) pulled implementation into scope and added FR-016 and FR-017. Without
it the phase would have closed "complete" with the sign-in page still unstyled.

A second contradiction surfaced during planning: `spec.md` forbade touching "routing" while
FR-007 required discoverable global navigation the app does not have. Read literally, both
could not hold — the navigation has to render somewhere. Clarified in `258a6a1` to mean
paths, the auth guard, and redirects, not composing unchanged routes inside a layout. Caught
before implementation rather than during it, which is the only reason T025 is not now blocked.

### The contrast test is the actual deliverable

`a11y.test.tsx` has been titled "WCAG 2.1 AA" since Spec 001 while being structurally
incapable of measuring contrast: jsdom implements no layout or paint, so axe's
`color-contrast` rule short-circuits to "incomplete". Its own header note said so honestly and
disabled the rule rather than letting it short-circuit silently — good practice that
nonetheless left contrast unverified for the whole of Spec 001.

`contrast.test.ts` closes that. It **parses the shipped `tokens.css`** and computes WCAG 2.1
relative luminance from the declarations it finds. The rejected alternative was re-declaring
the palette in TypeScript, which is easier and worthless: a test holding its own copy of the
values only ever proves the copy agrees with itself, and it would still pass the day someone
edits the CSS and forgets the test.

**The gate was verified by mutation, not by watching it pass.** Degrading `--text-muted` made
it fail naming the token and the ratio (1.71:1 against three surfaces); deleting one dark
token made it fail naming that token as one-sided; both also tripped the byte-identity and
light-drift checks. Restored afterwards. A contrast test that cannot fail is worse than none,
because it gets trusted — the same false-assurance failure mode FR-023 exists to prevent on
the dashboard.

### One deliberate exemption

`--border-subtle` sits at 2.1–2.8:1, under the 3:1 boundary floor. This is not an oversight
and not a rounding. Its role is a divider between rows *already separated by spacing* — never
a sole boundary, which is the exact condition `contracts/design-tokens.md` attaches to it.
Forcing it to 3:1 makes it visually identical to `--border-default` and collapses two distinct
roles into one, leaving later specs no way to express "quiet divider". The exemption is
asserted in the test at a visibility floor, so it lives in code rather than in a reviewer's
memory.

### Numbers

194 pre-existing frontend tests still pass with **no assertion weakened**; 226 total with the
new gate's 32. Backend untouched at 603. Typecheck and lint clean. No new dependency — CSS
custom properties and CSS Modules are native to Vite.

T008 narrowed the old contrast test rather than deleting it: its original assertion, that no
authored stylesheet exists, recorded *why* contrast was unmeasurable, and half that reason is
now obsolete. The surviving half is what it pins now.

---

## Spec 002 restarted — a design can satisfy every requirement and still be wrong

2026-08-03. The work logged in the section above is being deleted and redone. It is worth
recording precisely, because nothing in it was defective by the standards it was built to.

### What actually failed

The token layer met FR-004 exactly: deep ink/navy structure, warm clay action accent, muted teal
verified state, restrained neutrals. Contrast was computed and passing in both appearances. No
requirement was violated. And the result read as an unstyled application wearing a coat of paint
— the product owner's description was "looks unfinished".

The diagnosis is that **the direction was derived rather than chosen**. FR-004 named a palette,
the implementation rendered that palette faithfully, and at no point did anyone make a design
decision. A requirements document can say what to avoid; it cannot supply a point of view. The
failure mode is specific and worth naming for later specs: *a phase whose acceptance criteria are
all satisfiable by construction will be satisfied by construction, and will produce whatever the
default is.*

### How the replacement was chosen differently

Through the impeccable new-work flow rather than from the spec text. Seven visual worlds were
derived from the audience's own world — forensic chain-of-custody documentation, IETF plaintext
standards, as-built survey drafting, Swiss timetable signage, aeronautical sectional charts,
sky-survey plates, strip-chart recorder logs — ordered by resonance, spanning seven material
families. A seeded roll (`f4b1f87e`) assigned candidate 7 so the pick could not just be the
top-ranked one, and dealt catalog challengers against it. The product owner chose a challenger,
the **interactive type specimen**, over the assignment.

The fusion that makes it a system rather than a costume: a specimen exists to show every instance
of a thing at every size and state so a professional can judge it, which is what an attack-surface
inventory is — and *this product's specimen subject is technical values, not letterforms*. So the
monospace becomes the display face and the glyph grid becomes the asset grid. Recorded in full,
with its guardrails, in `specs/002-ui-design-foundation/design/design-brief.md`.

`PRODUCT.md` was written at the repository root in the same pass — the durable product record
(users, positioning, binding anti-patterns, the fact that zero scans have ever run) that the first
attempt had no equivalent of.

### Two research decisions reversed, and why that is not churn

**R5, the handoff medium.** The original plan built nine static HTML screens under `design/` *and*
the same nine in React. Its reasoning about the medium was right — a browser page beats images and
prose. It was wrong about the *source*: a byte-equality test guarded the token file while nothing
guarded the component layer, which is where a design actually lives. Replaced by a **dev-only
styleguide route** built from the real components. Nothing can drift from itself.

**R6, typography.** The original rejected a self-hosted face as "~100 KB for a difference most
users cannot name". Correct answer, different question. Under the new direction the monospace *is*
the display face, so a system stack would render the product's most prominent typographic element
differently on every operating system — that is not an unnameable difference, it is the absence of
an identity. Now Recursive Variable, self-hosted, one file for both registers, with the original
objections addressed individually rather than waved off.

### The lesson encoded as checks, not as prose

The first execution's failure was invisible to every gate it had, so `research.md` R12 converts
the new direction's non-negotiables into greps that run beside lint: no `border-radius`,
`box-shadow`, gradient or glass in any component stylesheet; no literal colours outside the token
layer; none of the banned terminal motifs. "Calm and precise" is unfalsifiable. "No rounded cards"
is not.

Explicitly *not* claimed: that a green check means the result is good. That is what the styleguide
review gate and the SC-001 five-user review are for. Treating the checks as approval would repeat
the original mistake wearing new clothes.

### Scope changes

FR-004 rewritten to the specimen world. FR-018 added — density as a second persisted client-only
preference, sharing one mechanism with appearance and resolving entirely in CSS. The handoff is
app-first: nine duplicate static screens dropped, the running app is the artifact.

Phase A of the new plan reverts the previous execution's 18-file frontend footprint to `258a6a1`
and **re-measures** the baseline. The 194-test reference in the section above is superseded; Spec
001's remediation is older than that commit and is untouched.

---

## Spec 002 (redo) Phase 2 — the token layer, and two gates verified by breaking them

2026-08-03, T005–T010. The specimen direction's vocabulary, and the two mechanical checks
that exist because the first execution had no gate capable of noticing it had gone wrong.
Frontend **194 → 333 tests** (16 files), coverage held at **94.47%**, lint and typecheck
clean, production build green. No backend file touched.

### `--border-subtle`'s exemption is gone, and that is a direction change not a fix

The first execution shipped `--border-subtle` at 2.1–2.8:1 under a documented exemption:
its role was a divider between rows *already separated by spacing*, so it was never the
sole boundary, and forcing it to 3:1 would have made it identical to `--border-default`.
That reasoning was correct for that direction.

It is wrong for this one. The specimen is **flat, ruled, butted** — panels meet edge to
edge and a hairline *is* the boundary, which is precisely the condition
`contracts/design-tokens.md` attaches the 3:1 floor to. So the exemption is not carried
forward and every border token is measured at the full floor, in both appearances, against
all three surfaces it is drawn on.

Worth naming because it is the same token and the same contract clause producing opposite
answers: **the exemption was never about the colour, it was about the layout around it.**
A visual direction can change what a contrast requirement demands without changing a word
of the requirement.

### The contrast gate was verified by mutation, not by watching it pass

139 computed assertions over 30 colour tokens. The gate was checked by breaking it three
ways and confirming each failure names the thing that broke:

| Mutation | What it reported |
|---|---|
| `--text-muted` degraded in dark | six failures naming the token, both hex values, the measured ratio (1.76:1) and the floor it missed |
| `--status-warning` deleted from both dark blocks | `declared for light but not dark: --status-warning`, plus every pair that consumed it |
| One of the two dark blocks edited alone | `dark blocks disagree — edit both or neither: --action-primary: #7d63ff vs #6247e8` |

A contrast test that cannot fail is worse than none, because it gets trusted — the same
false-assurance failure mode FR-023 exists to prevent on the dashboard.

**Three things about how it reads the file** cost more than expected and are worth
recording, because each would have produced a *passing* test that measured nothing:

- `import … from '…tokens.css?raw'` is the idiomatic way to read a stylesheet in a Vite
  project and returns **an empty string** under vitest, which runs with `css: false`. It
  does not throw. It would have parsed zero tokens and passed every assertion.
- `new URL('../src/styles/tokens.css', import.meta.url)` resolves against the **document**
  base under the jsdom environment, yielding `http://localhost:3000/src/styles/tokens.css`
  — jsdom replaces the global `URL`. The path is built with `node:path` instead.
- Node then rejects a jsdom `URL` object outright: *"The URL must be of scheme file"*.

The `found both palettes and a plausible number of colour tokens` test exists for exactly
the first of those. It is the same guard as `test_metrics_emission.py`'s "assert at least
nine constants parsed": **a parser that silently returns nothing makes every case below it
vacuously green**, and this project has now been bitten by that shape three times.

### The dark palette is written twice, on purpose

Vanilla CSS cannot share one declaration list between a media query and an attribute
selector, and the appearance contract needs an explicit choice to beat the OS preference
in **both** directions — a user picking light on a dark-mode machine is the half that is
usually wrong. So the dark values appear in both blocks and the test asserts they are
identical.

`light-dark()` would have collapsed the duplication into one declaration per token and is
Baseline-available. It was rejected here for a process reason rather than a technical one:
T005 names the three-selector structure explicitly, and quietly substituting a different
mechanism for a written instruction is how a plan stops describing what shipped. The
duplication is guarded by a test; that is a smaller cost than an unrecorded deviation.

### `check-direction` — and why the grep bans things a grep barely catches

`frontend/scripts/check-direction.mjs`, wired into `npm run lint`, so **it runs in CI
without a workflow edit**. Seven rules over every stylesheet under `src/`: no corner
rounding (only the pill token), no `box-shadow` *or* `text-shadow`, no gradient, no
backdrop-filter or blur, no literal colour outside `tokens.css`, no `blink`/`steps()`, no
prompt glyphs or ASCII box drawing in `content:`.

It was mutation-checked the same way — all seven fire, with true line numbers, while a
commented-out `border-radius` and a legitimate `var(--radius-full)` correctly do not.

`text-shadow` is an addition to R12's list, on the grounds that CRT glow is a text-shadow
and the no-elevation and no-terminal rules were otherwise both missing it.

The script refuses to report success on fewer than two stylesheets. `tokens.css` and
`global.css` always exist, so an empty result means the directory walk broke — the third
instance of the same guard in this entry, and it is beginning to look like a house rule
rather than a precaution.

**What this script explicitly does not claim** is stated in its own header: a green exit
is not approval. It prevents one observed regression — the direction reverting to the
category default — and treating it as a quality verdict would repeat the original mistake
wearing a new coat.

### Type: one file, two registers, and a footgun

Recursive's `MONO` axis (0 = sans, 1 = mono) is why one 81 KB file serves both registers,
and CSS has **no way to pin a variation axis inside `@font-face`**. So a family token used
without its axis token silently renders the wrong register. Rather than publish that trap,
`global.css` sets the mono pair on the document — mono is the product default here, since
the direction promotes it from label face to display face — and exposes the sans register
through one `[data-register='sans']` hook. Two tokens added, `--font-axis-mono` and
`--font-axis-sans`, recorded in the contract.

The fallback faces are **derived, not guessed**: the shipped woff2 was read with
`fontTools` (`unitsPerEm` 1000, ascent 950, descent −250, advance 0.6em) and each
`local()` fallback restates those metrics in its own units. Consolas is nine percent narrow
at 0.5498em and gets `size-adjust: 109.13%`; Menlo/DejaVu need 99.66%. `size-adjust`
matches **advance width, not x-height** — deliberate, because this product's columns are
domains and hashes and tabular alignment is worth a fallback that renders slightly large.

### Two facts handed forward rather than resolved

Both are written into T047's text so the task that owns them meets them as evidence rather
than as a discovery:

- `tokens.css` is **11,560 bytes as authored, 5,605 comment-free**. The 10 KB budget is
  comfortably met by what ships and exceeded by the source. Which one the budget meant is a
  judgement, and silently picking the flattering reading is how a budget stops meaning
  anything.
- `package.json`'s `scripts` changed; `dependencies` did not. The zero-dependency
  constraint holds. T047's "package.json unchanged" wording does not.

### Still open

The **accent hue** (R11). Violet-indigo ships as the working value and blocks nothing; the
choice is made at the Phase C gate on `/_styleguide`, against the real grounds at the real
component scales with computed contrast beside each candidate — not from a hex value in a
document, which is how the replaced palette was arrived at.

---

## Spec 002 (redo) Phase 2 complete — the primitives, and a styleguide that cannot lie

2026-08-03, T011–T021. Every FR-006 pattern, plus the review surface the accent decision
gets made on. Frontend **333 → 388 tests** (18 files), coverage **94.47% → 95.15%**, lint,
typecheck, `check-direction` and the production build all clean. No backend file touched,
and no existing frontend test edited — the eleven new components changed no markup any
existing test queries, which is the expected result at this point and the thing worth
checking rather than assuming.

### The states had to be reviewable, or the contract was decorative

`contracts/component-states.md` requires each pattern to ship every state it lists. A state
behind `:hover` or `:active` cannot be reviewed: seeing all of them at once would mean
holding a mouse button on each of forty controls. The obvious fix — a second set of
"example" styles on the styleguide — is how a styleguide starts lying, because the copy
drifts from the real rule and nothing notices.

So every stylesheet pairs the real pseudo-class with a demo attribute **in the same
declaration block**:

```css
.button:hover:not(:disabled),
.button[data-demo-state='hover'] { … }
```

Drift is now impossible by construction rather than by discipline: there is one set of
declarations, and the styleguide renders the same one a user meets. The attribute is inert
in the application — nothing outside `/_styleguide` sets it.

This is the same shape of decision as R12's grep checks. The first execution's failure was
not that someone violated a rule; it was that the rules in force were unfalsifiable. A
review surface that *could* diverge from the product would be another one of those.

### The table restates ARIA roles, and that is not belt-and-braces

Below 640px the table lays its rows out as cards, which needs `display: block` on the
table, rows and cells. That has a cost the technique's popularity tends to bury: **changing
a `<table>`'s display removes its table semantics from the accessibility tree.** The
sighted user gains a readable card; the screen-reader user silently loses the
header-to-value association at exactly the same breakpoint.

So `Table.tsx` writes `role="table" | "rowgroup" | "row" | "columnheader" | "cell"`
explicitly. They are redundant at desktop and load-bearing at mobile, and `primitives.test.tsx`
asserts them — the header text in the card comes from `content: attr(data-header)`, a second
copy for the eye, while the association assistive technology follows is still the real
`<th scope="col">`.

### Reduced motion is written inside-out, on purpose

`global.css` collapses every animation to 1ms under `prefers-reduced-motion: reduce`. Two
patterns here — the button's busy rule and the skeleton's sweep — would be *broken* by that
if written the usual way: the bar would come to rest at its final keyframe, which is off the
end of the element, and a reduced-motion user would see no busy signal at all.

So the **static** bar is the base state and the sweep is added only under
`prefers-reduced-motion: no-preference`. The reduced-motion user gets a still indicator that
still says "busy"; everyone else gets the movement. Worth recording because the natural
reading of a global `reduce` block is "it removes motion", and what it actually does is
freeze motion wherever it happens to be.

### A test file the task list did not ask for

Phase 2 lists no test task. The plan's reasoning is that the primitives are proved when
Phase 3's nine screens adopt them under the existing suite's queries — which is true of the
*styling* and false of the behaviour. A roving tabindex, an `aria-describedby` assembled
from three sources, and the restated table roles above are things no page-level test would
notice breaking.

The measurement settled it: shipping eleven components unmeasured took coverage on `src/`
from 94.47% to **41%**, far under the constitution's 80% floor, at a checkpoint whose text
is "existing suites still green". A green `vitest` alongside a red `test:coverage` is the
same false signal this log has recorded three times now.

`tests/primitives.test.tsx` is 51 behaviour assertions — roles, names, keyboard, aria
wiring. **No assertion reads a class name or a colour**, because jsdom implements no layout
or paint and one that did would be measuring nothing. Visual truth stays where it already
lives: computed ratios in `contrast.test.ts`, mechanical rules in `check-direction.mjs`, and
human judgement at the `/_styleguide` gate.

### The styleguide is excluded from coverage and tested anyway

It is dev-only — mounted behind `import.meta.env.DEV`, which Vite replaces with `false`, so
Rollup drops the module rather than emitting a chunk nothing loads. Verified, not assumed:
the production bundle contains none of its strings and gained no chunk. Measuring a surface
no user can reach would buy a number rather than a guarantee, so it joins `main.tsx` in the
coverage exclusions.

"Excluded from coverage" is not "unverified", and the distinction matters more here than
usual: **this page is the Phase C gate.** A styleguide that throws on mount does not fail
loudly — it fails at the moment someone sits down to choose the accent, and then the choice
gets made from a document instead, which is exactly how the replaced palette was arrived at.
`tests/styleguide.test.tsx` asserts the four things that would silently disable the gate: it
mounts, every section renders, the accent candidates are real `<button>`s rather than colour
chips, and it restores the root attributes it borrows.

### Two limitations stated rather than worked around

**The appearance × density matrix is reviewed by switching, not side by side.** The token
layer is `:root`-scoped by contract, so a light panel inside a dark page would need a second
copy of the palette living outside `tokens.css` — the one thing that file exists to prevent.
Four combinations, four clicks. The tidier-looking alternative would have cost the property
that makes the palette checkable at all.

**The accent candidates are literal hexes in TSX.** They are the *subject* of the R11
decision, not part of the palette, and they stop existing the moment the choice is made.
`check-direction` scans stylesheets, so no rule is being dodged — and the rule's purpose,
one home for the palette, is intact, because none of them can reach a component without
going through `tokens.css` first.

### Handed forward to the accent gate

Using `--action-primary` as a **rule** — the active tab's marker, the selected row's leading
edge — puts the accent against `--surface-base` and `--surface-raised` as a boundary, and
`contrast.test.ts` measures no such pair: it measures the accent as a *fill* carrying
`--text-inverse`. The working violet-indigo computes at **6.84:1** on the light page ground
and **7.51:1** on light raised, against **3.38:1** and **3.16:1** on their dark peers — it
clears the 3:1 non-text floor in dark with almost nothing to spare.
The state is never carried by that rule alone — weight and a second boundary carry it first —
but a candidate that failed there would be a bad choice made invisibly. So the styleguide
prints that measurement beside each candidate, and it is the number to look at hardest.

---

## Spec 002 — the accent is decided: deep indigo

2026-08-03, same day. The R11 deferral closed the way it was designed to: at the gate, from
rendered evidence, in one file.

The product owner chose **deep indigo** over the working violet-indigo after reviewing
`/_styleguide`, where four candidates rendered as real primary and destructive buttons on
the real grounds with their computed contrast beneath.

| | Light | Dark |
|---|---|---|
| `--action-primary` | `#3730c7` | `#5b57e0` |
| `--action-primary-hover` | `#2f29ab` | `#6864e2` |
| `--action-primary-active` | `#26228b` | `#4c49bc` |
| `--border-focus` | `#3730c7` | `#9d9aec` |

**`--border-focus` moved with it**, and that was not a detail. The brief gives focus to *the
accent*; leaving the ring violet while the actions turned indigo would have shipped two
accents under a rule that says one. Light takes the accent value itself, as it already did.
Dark takes a lighter tint of the same hue, because the accent at full strength does not
clear 3:1 against `--surface-overlay` — which is why the dark ring was already a tint rather
than the accent, and the reason survives the hue change.

### The measurement that mattered was one no test makes

`contrast.test.ts` measures the accent as a **fill** carrying `--text-inverse`. It does not
measure the accent as a **rule** — the active tab's marker, the selected row's leading edge
— against the grounds, because that pair is a boundary rather than text. The Phase 2 entry
above handed that gap forward to this gate deliberately, and it is what the numbers said:

| Accent as a rule | Violet-indigo | Deep indigo |
|---|---|---|
| On `--surface-base`, dark | 3.38:1 | **3.66:1** |
| On `--surface-raised`, dark | 3.16:1 | **3.43:1** |

Both pass the 3:1 non-text floor. Deep indigo passes it with room, in the appearance that
leads. Every pair the test *does* measure stayed green — 139 assertions, first run after the
swap, no value touched but the seven.

Worth naming as a pattern rather than a one-off: **an unmeasured pair does not become
measured by being noticed.** It became decidable because the gate was built to print it, and
the note in the previous entry existed so the person at the gate met it as evidence instead
of discovering it. A warning nobody is assigned to act on stays a warning — the same lesson
SC-001 taught this log three entries running.

### The risk that was checked and not found

Deep indigo sits nearer the enterprise blue the brief steers away from, and nearer
`--status-pending`. Not a collision in practice: the accent is only ever a fill or a rule,
a status colour is only ever text on a surface, and the two never carry the same kind of
mark — the contract already forbids the filled status pill that would put them side by side.
Recorded because it is the thing to re-examine if a later spec ever wants to break that rule.

### The rejected candidates stay on the page

`/_styleguide` still renders all four, with the chosen one marked in words rather than in
colour — the one section where a colour cue would be actively misleading, since colour is
the variable under review. A decision with its alternatives deleted is indistinguishable
from a default nobody examined.

---

## Spec 002 — the two frames (T022–T024)

2026-08-03. Phase 3 opens. The primitives from Phase 2 now have something to sit inside:
`WorkspaceShell` around every protected route, `AuthScreen` around the four signed-out
screens, and `visual-language.md` stating the rules both speak.

Frontend **388 → 403 passed**, coverage **94.47% → 95.30%**.

### The route table is composed at the element, not restructured

T023 says the shell wraps the protected routes "without changing any path, guard, or
redirect". The idiomatic react-router v6 spelling is a layout route with `<Outlet />`, and
it was rejected: it turns four sibling routes into a nested tree, and *"the table is shaped
differently but every path, guard and redirect still behaves identically"* is a claim that
needs proving rather than asserting. A `Protected` helper composing `RequireAuth` with the
shell leaves every `path` character-for-character what it was, and `RequireAuth` itself
untouched.

The order inside that helper is load-bearing: the guard runs first, then the frame. The
shell reads `/me`, so mounting it outside the guard would fire an authenticated request for
a visitor who is about to be redirected to sign-in.

**The shell renders no `<main>`.** Each page already has one and two nested `main`
elements is a landmark error axe reports — and `a11y.test.tsx` runs axe over these screens.
So the shell contributes banner, nav, and the readout's region, and T031–T034 do not have
to strip anything.

### The readout says what it does not know

Two decisions that look like omissions and are not.

**A failed `/me` shows "Unavailable", never a remembered name.** Organizations are a hard
tenant boundary and this strip is the interface's answer to CR-Tenancy. The dangerous
failure is not an empty strip — it is a *stale* one, because the consultant with three
engagements open acts on what it says.

**The project slot is empty on purpose.** There is no current-project concept in this
product: `/projects/*` renders one list page, there is no detail route, no route parameter,
and nothing in `currentUserSchema` carries a selection. Defaulting to the first project or
to the last one visited would put an invented value in the one place the design forbids
ambiguity. It says "None selected", which is what `ReadoutItem.placeholder` exists for.

### An assumption that was wrong, caught by trying to break it

The nav's root entry carries `end: true`, and the comment beside it said `/` matches every
path as a prefix so only it needs the exact-match rule. **That is false.** Removing the flag
left every active-link test green: react-router's prefix test already requires the next
character to be a segment boundary, and `/settings` fails that against `/`.

The mutation is the only reason this was found. The tests passed on their first run, which
this project treats as a reason to check a guard can fail rather than as a result — and the
guard could not. The flag is kept, with a comment that now says what is true and why it is
retained (legible intent; load-bearing the moment that entry points at a real prefix), and
the test's comment says it asserts the behaviour rather than the prop, so nobody deletes it
alongside the flag.

Worth keeping as a pattern: **a comment that explains why code is necessary is a claim, and
the cheapest way to check it is to delete the code and watch.** Four of this log's entries
are documents describing mechanisms that did not exist; this is the same defect caught
before it shipped instead of four phases later.

### A test file Phase 3 does not ask for, for the third time

Phase 3 lists no test task, on the reasoning that the restyle is presentation over markup
the existing suite already queries. True of the styling, false of two new components with
real behaviour — and the measurement settled it: `WorkspaceShell` at **88.23%** with its
entire sign-out path uncovered, `AuthScreen` at **0%**.

Sign-out is the specific gap. It is the control a user reaches for on a shared machine, it
had **no test anywhere in the suite**, and there is no sign-out control in the product today
at all — `signOut` has lived in the auth context since T080 exercised only by a synthetic
component in `auth-service.test.tsx`. That is the same shape as `ResetPassword.tsx` shipping
at 0%, and as `check_fixed_window` with zero callers.

`tests/frames.test.tsx` is 15 behaviour assertions. Following `primitives.test.tsx`, **none
reads a class name or a colour** — jsdom implements no layout or paint. One of them asserts
a failed sign-out is announced and leaves the button usable, because a silent failure tells
the user they are signed out when they are not.

### Two test files gained a mock, and no assertion changed

`shell.test.tsx` and `dashboard-route.test.tsx` render authenticated routes, so they now
render the shell, which reads `/me`. Both gained a `services/account` mock for exactly the
reason `shell.test.tsx` already carries a dashboard mock ("the dashboard is now a real page
behind `/`, so rendering the router authenticated would otherwise reach the network") — one
component further out. This is T035-class work landing early: no assertion was weakened,
none was skipped, no matcher was loosened.

Residual `act()` warnings remain where those suites assert synchronously against an async
settle. They are the same class as the pre-existing `AuthProvider` warnings in the baseline
output, not something this change introduced.

### T022 was delegated, and verified rather than accepted

`visual-language.md` was written by OpenCode (`opencode-go/kimi-k3`) against a brief naming
the source artifacts, the five required sections, and a ban on copying hex values into prose
— the palette has exactly one home, and a second copy is the drift source R5 already deleted
once.

Three of its "enforced in code" claims were checked against the tree rather than taken from
the report: `StatusPill`'s `label` is a required prop with no colour-only form,
`UnavailableCapability` accepts no count prop, and `PRODUCT.md` has the "Evidence on Hand"
section it cites. One imprecision was corrected — T036–T039 is the appearance-and-density
story, not the workspace-shell phase.

The document's most useful contribution is the table stating **which anti-patterns are
mechanically enforced and which rest on review**, including the boundary nobody had written
down: `check-direction` scans stylesheets, so a prompt glyph typed into JSX passes every
gate and must be caught by a reader.

It also surfaced four artifact drifts. **The two that were load-bearing were fixed
immediately**; the two cosmetic ones are in Open items.

### The two that were fixed, and why the fix was not a fresher word

**`contracts/design-tokens.md` described the accent as "warm clay"** — a value from the
mineral palette that §3 superseded, still standing in the **published contract Specs 003–013
are told to depend on**. Someone starting Spec 003 would have picked a colour from a palette
that does not exist, out of the one document whose whole job is to not drift.

The fix is not "deep indigo". That word would drift the same way on the next re-tune. The
contract's own header says it fixes **names, roles and rules** and that values are set
elsewhere — so a hue in the role column is a value wearing a role's clothes, and that is the
defect. Both hue mentions are gone: the accent's because it was wrong, and
`--status-verified`'s *"muted teal"* because it was **right** and still did not belong. That
second removal is the one worth noting — the pattern is what recurs, not the instance, and
this log has now recorded four separate documents that described a superseded mechanism.
What replaced them is the rule that survives a re-tune: the accent is far from the
destructive hue by design, every status token has a required non-colour partner, and the
values are read from `tokens.css`.

**`global.css` claimed `a11y.test.tsx` asserts a visible focus style per pattern.** It does
not — that file contains no focus-style assertion at all, and `check-direction` has no rule
for it either. The comment sat directly above the `:focus-visible` rule telling the next
reader the property was tested, so the no-`outline: none` guarantee rested on review while
reading as enforced. Same shape as the pre-auth claim in `data-model.md`, which was read,
believed, built against, and only the database disagreed. The comment now states the gap and
names T040 as the task that closes it.

Neither was found by a gate. Both came out of a delegate being asked to verify every claim
it made against the tree, and then those claims being checked here rather than accepted —
which is the only reason the report's four findings were three real ones and a nit.

---

## Spec 002 — the two states that mean opposite things (T025, T026)

2026-08-03. `EmptyState` and `ConfirmDelete` restyled. **403 tests still pass, and not one
test was edited** — which is the result these two tasks predicted ("presentation only",
"preserve exactly") and therefore the only acceptable one. Coverage 95.30% → **95.35%**.

### The hatch that is not in the stylesheet

`design-brief.md` §3 describes the unavailable field as **hatched** — an inventory row that
was never instrumented. Hatching in CSS is `repeating-linear-gradient`, and
`check-direction`'s `no-gradient` rule fails any `gradient(`.

That rule is not incidental: it is one of the non-negotiables that exists because the first
execution of this spec drifted back to the category default while violating no requirement.
Adding an exception to the check for a *texture* would spend a non-negotiable on decoration,
and the check's own header says an exception belongs in that file as a visible edit rather
than hidden in a stylesheet. So the meaning is carried by the direction's existing
vocabulary instead — **dashed boundary, sunken ground, tracked-label register, no action** —
against the first-run state's solid boundary on a raised ground with a filled call to
action.

Recorded because the brief's word and the shipped stylesheet deliberately differ, and the
next person to read §3 will otherwise think the hatch was forgotten. FR-011's requirement is
that the two are *visually distinct*; it does not name the mechanism.

### The failure message is a Notice, not a field error

`Field` has an `error` slot and `ConfirmDelete` deliberately does not use it. A failed delete
is a statement about the **operation**, not about what was typed — the name may have matched
perfectly and the request still failed. Routing it through the field would claim the input
was invalid and would fold the message into the input's `aria-describedby`, where a screen
reader meets it as standing guidance about the control rather than as the thing that just
went wrong. `Notice` with `alert` keeps `role="alert"` exactly where the tests expect it.

### One id moved, and that was safe for a reason worth naming

The hint's id went from `confirm-delete-hint` to `confirm-name-hint`, generated by `Field`
from the input's id. Nothing broke, because `a11y.test.tsx` reads `aria-describedby` off the
input and follows it rather than hard-coding the id:

```js
const hintId = field.getAttribute('aria-describedby');
const hint = document.getElementById(hintId);
```

That is the difference between a test that asserts *the description is wired* and one that
asserts *the description has this name*. The first survives a refactor; the second would have
turned a correct change into a red build and invited someone to "fix" it by pinning the id.
Worth copying when the remaining screens adopt `Field` in T027–T034.

### A branch removed rather than tested

Wrapping the optional `action` in a styled div introduced `action != null ? … : null` — a
branch **no caller exercises**, since every call site passes an action, and coverage
immediately showed it at 60%. It is now rendered unconditionally with `:empty` collapsing
the wrapper in CSS.

The instinct to reach for a test here was the wrong one. This codebase's recurring defect is
paths nobody runs — `check_fixed_window`, four metrics, `clear_user`, `PasswordPolicy.validate`
— and the fix for a speculative branch is to not write it, not to write a test that makes it
look exercised.

---

## Spec 002 — the four signed-out screens (T027–T030)

2026-08-03. `SignIn`, `Register`, `ConfirmEmail` and `ResetPassword` now sit on the
`AuthScreen` frame and are built from `Field`, `Button` and `Notice`. **403 tests still pass
and not one test was edited** — the third consecutive task group where that is the result,
and the outcome T035 predicts for a page whose queries still match. Coverage 95.35% →
**95.32%**, above the 94.47% T003 baseline.

### The 0.03pp coverage dip is two new files, not a lost test

Nothing became less covered. `password-policy.ts` and `PasswordRules.tsx` are new modules
whose only uncovered line is the module docstring v8 counts as a statement, and two small
files with large headers move a 95% average by a hundredth. Recorded because a coverage
number that goes *down* on a green run is exactly the shape someone reads as a regression,
and this log has twice been wrong about a coverage figure it did not interrogate.

### A duplicated password policy, found by the restyle rather than by review

`Register.tsx` and `ResetPassword.tsx` each carried their own copy of the five composition
rules — same labels, same regexes, maintained by hand in two places. That survived review
while both were unstyled `<ul>`s. It would not have survived the restyle: these are the two
screens a user is most likely to meet minutes apart, and the moment the list acquired a
glyph set and a met colour, a drift between them would have read as two different products
or, worse, two different policies.

Both now render `PasswordRules`, over `PASSWORD_RULES` in `password-policy.ts`. The split
between the two files is not ceremony — `react-refresh/only-export-components` warns on a
module exporting both a component and a constant, and the eight existing warnings in
`services/auth.tsx` are enough of that.

Worth naming that this is the *client's* copy of a rule the server enforces. It exists so a
user is told what is required before they submit rather than after; if the two ever
disagree, the server wins and this file is what is stale.

### The tick is a glyph swap, not a colour swap

The rules list distinguishes met from unmet by **shape** — `IconCheck` against `IconDot` —
with `--status-verified` reinforcing it. Colour alone would leave a user with a red-green
deficiency unable to see which requirement they still owe, on the one control where that is
the entire purpose of the list (FR-005). The `✓`/`·` characters it replaces were already
`aria-hidden`, and every `icons.tsx` glyph is too, so each label is still announced once.

### What the frame took, and the one thing it must never take

The four pages dropped their own `<main>` and `<h1>` to `AuthScreen`. Two nested `<main>`
elements is a landmark error axe reports, and `a11y.test.tsx` runs axe over all four
screens, so keeping both would have been caught — but only after the styling looked right,
which is the expensive order to find it in.

The heading *string* stays the page's, because the existing suite finds every one of these
screens by it. `AuthScreen` owns the element; the page owns the words.

The constraint worth carrying forward is the tab order. `a11y.test.tsx` walks
email → password → submit on the sign-in screen and asserts exactly that sequence. The error
notice and the unconfirmed notice both sit in that gap, and the resend button inside the
second one is reachable only in a state the test does not enter. A future "show password"
toggle placed after the password field would break that assertion, and the failure would
read as a test problem rather than as the accessibility regression it is. It is now written
in `SignIn.tsx` where someone adding that toggle will see it.

### Two small judgements

**The submit button spans the frame.** `design-brief.md` §3 gives the accent to one
intentional action per view, and on these four screens there genuinely is only one — so it
is drawn at the width that says so rather than being one more content-width control the eye
has to locate.

**The waiting state of `ConfirmEmail` reserves the space the answer will fill.** All three
of its states are one screen swapping under the same heading, and the failure state is the
tallest — a sentence plus a form. A bare heading meant the frame grew under the user at the
moment the outcome arrived. `Skeleton` exists for exactly that and adds no copy, which
matters on a screen whose every string is deliberately vague about *why* a link failed.

---

## Spec 002 — Phase 3 closed: the four signed-in screens (T031–T035)

2026-08-04. `Dashboard`, `Projects`, `Settings` and `Sessions` restyled. **All nine FR-008
screens are now on the design system**, which closes Phase 3. Frontend **403 → 405 tests**,
coverage 95.32% → **95.50%**.

### One test was edited, and it is the one T035 was written for

`settings.test.tsx` did `entry.closest('li')` to find the row containing a failed security
event. That collection is a `Table` now, so the row is a `<tr>`. The edit changes the
element name and nothing else — same query, same `within(row).getByText(/failed/i)`, same
strength. Every other assertion across nine screens still matched unedited.

That ratio is the useful number: **one selector moved out of the whole suite**, because the
existing tests query by role, label and text rather than by structure. The one that broke is
the one that reached for a tag name.

### The activity log was hiding its most important row

The old markup rendered a bare "Failed" span for a failed event and **nothing at all** for a
successful one — so success was carried by an *absence*. On a security product's activity
log that is the wrong way round: the row a user is scanning for is the one that did not
succeed, and an absence is not something you can scan for. Every row now states its outcome
as a `StatusPill`, glyph first.

The dashboard's activity panel had it worse — it dropped `outcome` entirely, so a failed
login and a successful one rendered identically. The field was in `DashboardSummary` and on
the wire the whole time. T031 asked for a `StatusPill` there, and a pill needs the field it
reports on.

### A shared vocabulary, because the restyle made drift visible

`formatWhen` and `describeAction` were defined twice, identically, in `Dashboard.tsx` and
`Sessions.tsx`. Both screens render the same audit entries, and the moment an outcome became
a pill the word inside it became a visible contract — "Failed" on one screen and "Failure"
on the other is drift no test greps for. They are now in `lib/format.ts` with one set of
words. This is the second time in two days that a restyle surfaced a duplication that had
been survivable only while both copies were unstyled; the first was the password policy.

### A branch deleted rather than tested, again

`describeAuditOutcome` was first written taking a `string` with a neutral fallback for
anything unrecognised. Coverage showed that branch at zero — and it is **unreachable**, not
merely untested: `outcome` is `z.enum(['success', 'failure'])`, so a third value fails the
response parse and never arrives. It now takes the union, and a new outcome becomes a type
error, which is where that failure belongs rather than shipping as a grey pill nobody
notices. Same lesson as the `EmptyState` action wrapper two entries ago.

### Two primitives grew, both to keep something that already existed

- **`Table.rowData`.** Three collections carried a domain attribute on their `<li>` —
  `data-status`, `data-current`, `data-outcome` — and T032/T034 required them to survive the
  move to `Table`. Narrowly typed: values only, every key `data-` prefixed, spread before
  the row's own attributes so a caller cannot draw a `data-selected` the selection model
  does not have. Two new assertions in `primitives.test.tsx` cover both, because without
  them `rowData` could be dropped in a refactor and every suite would stay green.
- **`Notice.status`.** The settings screen has three messages that must be announced
  *politely* — a restored draft, a saved profile, a changed password — and `Notice` had a
  `success` tone with no way to announce a success without interrupting. `alert` was kept
  rather than renamed to a mode, so no existing caller churned.

### No stat cards, enforced by there being no rule to write one

FR-010 forbids metric cards displacing evidence, and the dashboard's three project counts
are exactly the shape that becomes three tiles. They are one ruled readout line in the
tenant strip's register instead. `workspace.module.css` — the signed-in peer of
`auth.module.css` — contains no `.card` rule at all, which is the enforceable form of that
decision rather than a note asking someone not to.

### `Filter` exists and this screen deliberately does not use it

The projects status filter stays a `<fieldset>` of radios. `Filter`'s facets are
`<button aria-pressed>` toggles, which are right for *independent* facets and wrong for
three mutually exclusive views — a user shows active **or** archived **or** all. Recorded
because "there is a primitive for that" is the argument that would have made the swap, and
`projects.test.tsx`'s `getByRole('radio', { name: 'archived' })` is what would have caught
it afterwards.

---

## Spec 002 — Phase 4 closed: appearance and density (T036–T040)

2026-08-04. `preferences.ts` is the only new logic in Spec 002 and the only state this
product persists on the device: two preferences, each stored under its own key, validated on
read, applied as its own attribute on `<html>`. Everything downstream is the cascade.
Frontend **405 → 467 tests** across 19 → 20 files; `check-direction` clean over 19
stylesheets. Both P1 stories are now delivered.

T036 was written first and watched fail, as the task required. Nothing else in this feature
had non-trivial logic to gate that way.

### The pre-paint script duplicates the module it is tested against, on purpose

`index.html` re-implements the keys, the value lists and the defaults inline. Nothing from
the module system exists that early — no import, no bundle, no type checking — and the
alternative is a white flash for anyone who chose dark and a reflow under the cursor for
anyone who chose compact, on a tool opened forty times a day.

What makes the duplication safe rather than merely necessary is that `main.tsx` calls
`applyPreferences()` the moment the module loads, before `createRoot`. The inline copy
governs exactly one frame; the tested implementation is the authority from then on, so a
drift between the two costs a frame rather than a wrong interface.

**One thing this hands forward:** the inline script needs a hash or a nonce in `script-src`
the day a Content-Security-Policy lands, or it is silently dropped and the flash returns —
silently, because nothing else would fail. That note is in the HTML beside the script rather
than only here.

### A comment that had been a warning for two entries is now a guarantee

`global.css` had claimed a focus style was asserted per pattern, which was false; the
correction left an honest warning in its place saying the property rested on review. T040
closed it. `a11y.test.tsx` now parses every authored stylesheet under `src/` and asserts
three things: every `:focus-visible` selector draws its ring with `var(--border-focus)`; no
rule suppresses an outline without drawing a replacement; and `--border-focus` is declared
in all three palette blocks, so the ring cannot resolve to nothing in whichever one the
reader lands in.

Asserted over the **authored CSS rather than through the DOM**, because jsdom resolves no
styles and `getComputedStyle` on a focused button has nothing to report. That constraint
produced the stronger test: it covers every rule in the codebase instead of the handful a
test remembered to focus.

### The matrix does not test colours, and saying so is the point

Four presentations — light and dark × comfortable and compact — now run axe, the keyboard
walk and the accessible-name sweep. It would be easy to read that as verifying both
palettes. It does not: jsdom applies no stylesheet, CSS modules resolve to empty objects,
and re-running axe over identical DOM four times returns four identical results.

The assertion carrying the signal is **presentation invariance** — the markup must be
byte-identical across all four. That is the direct enforcement of R10: the way "no component
branches on density in JavaScript" gets broken is a well-meaning
`density === 'compact' ? <TightRow/> : <Row/>`, which passes every test that only ever
renders the default and changes the markup here. The colours stay in `contrast.test.ts`,
which measures both palettes arithmetically. Recorded because a matrix that looks like it
tests appearance, and does not, is worse than no matrix — it is something to be trusted.

The same instinct put a `expect(ALL_RULES.length).toBeGreaterThan(100)` in front of the
stylesheet walk. A walk that found nothing would report every rule clean over zero rules,
which is the vacuously-green shape this file has recorded before.

### A test that was wrong before it was right

The focus-ring check first grouped declarations **per rule** and reported `Readout` as
missing a ring. It is not: `Readout` legitimately splits its focused state across two rules,
expanding a clipped value in one and drawing the ring in the next. Grouping by *selector*
fixed it. The property being asserted is "this selector gets a ring somewhere", not "in this
block" — and the first version would have forced a real component to be restructured to
satisfy a test's idea of where a declaration belongs.

### The task allowed a slider; it is radios

T039's text permits `<input type="range">` **or** a radio group, and the binding rule is
*never an unlabelled drag target*. Radios clear that by not being a drag target at all.
With two stops a slider is also simply a worse control — harder to hit, ambiguous about
which end is which, and unreadable to a screen reader without an `aria-valuetext` that
restates what two radio labels say for free. A `<fieldset>` of radios says "exactly one of
these" in the platform's own vocabulary and arrives with arrow-key navigation working.

Two consequences worth keeping:

- **The panel does not ride the density axis.** Every other control in the system sizes
  itself from `--density-*`. This one is the control that *changes* those properties, and a
  panel that resized itself the instant it was operated would move the stop out from under
  the pointer that just clicked it and shift the element holding focus. Fixed micro-scale
  instead, so the axis stays still while the workspace behind it recomposes.
- **Changing either axis must not move focus**, and that is now asserted by arrow key rather
  than by click — a pointer user can look at the screen and click again, a keyboard user has
  lost their place. The failure it guards is the obvious implementation: keying a wrapper on
  the appearance so React discards and recreates it.

### `watchAppearance` is not what makes system mode work

Easy to assume and wrong. `data-appearance="system"` matches neither attribute block, so
`tokens.css` falls through to its `prefers-color-scheme` query and re-resolves on its own
with no JavaScript involved. The subscription exists for one reason: so the **control** can
say which appearance "System" is currently resolving to. Without it, a user who picked
System and then changed their OS reads a stale word on the one control whose entire purpose
is following something else.

Recorded because it is the shape of code that gets deleted as dead, or expanded as though it
were load-bearing. It is neither — it labels a caption, and only `system` subscribes, because
only `system` can change without the user acting.

### A test that only failed in the gate CI actually runs

Phase 4 did not touch the projects screen, and it broke a projects test anyway.
`projects.test.tsx > renaming > disables save for an over-long name` timed out at 5,000 ms
under `npm run test:coverage` while passing under a bare `vitest run`. The mechanism:
`user.type(field, 'a'.repeat(65))` is sixty-five sequential keystrokes, each a full render,
and v8 instrumentation makes every render slower. Phase 4 took the suite from 405 tests to
467; the extra load tipped a case that had been sitting on the edge.

**There were three of these, and only one tripped.** The two boundary cases on the create
form — 65 characters rejected, 64 accepted — are the same sixty-five-render shape and were
equally exposed. All three now paste.

Three things worth keeping:

- **The fix is pasting, not a longer timeout.** Raising the budget keeps the race and hides
  it behind a number that has to be raised again. Pasting is still a real user action
  through the same `change` handler, and what all three assert is a property of the
  resulting *value* — never of the act of typing. The one case that genuinely depends on
  per-character behaviour, the live `4 / 64` counter, keeps its `user.type`.
- **Each now asserts the field holds what was pasted.** Two of the three assert a *disabled*
  button, and an empty field produces that too — so a paste that silently did nothing would
  have passed. Making a test faster is exactly when it can quietly become vacuous, which is
  the same failure the `expect(ALL_RULES.length).toBeGreaterThan(100)` guard above exists
  for.
- **It took two runs to see, because the first was piped.** `npm run test:coverage | tail`
  returns `tail`'s exit status and prints the coverage table after the failure summary, so a
  red run reads as a green one. CI invokes the script directly and would have caught it —
  this is a local-invocation hazard, and the same family as the green `pytest` that was once
  mistaken for a green pipeline. **Do not pipe the gates when what you want is the verdict.**

---

## Spec 002 — the direction reversed after it shipped, and what that cost

2026-08-04, later the same day Phase 4 closed. The *specimen* direction — monospace promoted
from label face to the product's voice, zero corner rounding, zero shadow — was built through
forty tasks and then rejected by the product owner **on the built article**, on two named
grounds: mono as the voice, and a flatness that read as unfinished rather than as severe.

The replacement is *operator tooling*: the density of the consoles this audience already
trusts, at the finish of a made product. Sans leads and mono is reserved for values with no
word boundaries; the surface ladder is re-spaced in perceptual lightness so grouping can be
carried by ground; the spacing scale is modular instead of twelve flat 4px steps; rounding
and elevation are restored; `--weight-display` goes 300 → 600 so the largest type is no
longer the lightest.

### The reversal cost one file, and that is the whole argument for the token contract

**Nine stylesheets of font-axis changes and one rewritten `tokens.css` — values only. Every
token name published to Specs 003–013 still resolves, no test was weakened, and the full
suite stayed at 467.** A direction change at this scale is normally a migration; here it was
a diff, because the contract's rule — adding a token is compatible, renaming or removing one
is breaking — was held to when it was inconvenient rather than only when it was free.

The three P1 findings from the `/impeccable` critique (28/40) were the input, and two are
answered in the values: surfaces now step by ΔL* 3.3–5.8 in dark where they stepped 1.4–1.9,
and the accent is balanced across appearances instead of scraping the floor in the leading
one. **The third is not answered**, and that is recorded below rather than implied away.

### The tokens were restored into a gate that forbade them

Landing the retune surfaced something the retune itself had not noticed. `check-direction.mjs`
still carried `no-corner-rounding` and `no-elevation` from the previous direction — an outright
ban on `border-radius` and `box-shadow` in any stylesheet. The restored tokens passed the
check only because *declaring* `--radius-sm: 3px` does not match a rule looking for the
property `border-radius`. **Declaring the token passed; using it failed.** Grep confirmed the
consequence: not one `border-radius` or `box-shadow` existed anywhere in `src/`. Depth was
real in the token file and absent from every screen, and the file's own header said "depth is
real again."

A token no stylesheet may consume is a dead entry in a published contract. The two rules are
now scale rules rather than bans — rounding must come from `var(--radius-*)`, elevation from
`var(--shadow-*)`, and `text-shadow` stays banned outright because CRT glow is a text-shadow.
That keeps the property that was actually load-bearing: the thing that made the old interface
read as the category default was *arbitrary values chosen per component*, not the existence of
a corner. And because the two palettes cast shadow differently — paper casts down, a
near-black ground lifts a surface over a darker well — a hand-written shadow is wrong in one
appearance by construction.

Verified the way this project verifies gates: by breaking it. A throwaway stylesheet with a
literal radius, a literal shadow, a tokenised pair, and a `text-shadow` produced exactly three
violations and passed the tokenised line.

**The general lesson, which is the expensive one**: a mechanical check derived from a
direction has to be revisited when the direction moves, or it quietly goes on enforcing the
previous one. That is the standing price of having these checks, and it is still worth paying —
they are why no literal colour, no gradient and no terminal motif ever shipped.

### The accent crossed a line the brief drew, and that was confirmed rather than inherited

`--action-primary` went from deep indigo to blue. The problem was real: indigo measured
**3.43:1 against `--surface-raised` in dark and 8.71:1 in light**, so the primary action was
more than twice as prominent in the appearance the product treats as secondary, and the
brief's "light and dark are peers" claim did not survive contact with its own accent. Blue
balances it — 5.91:1 dark, 5.82:1 light.

But `design-brief.md` §3 said the accent was "deliberately not the enterprise blue", and §7
recorded indigo as a decision **the product owner made on screen** at the Phase C gate, which
a builder must not reopen. So it was put back to the product owner rather than ratified
quietly, and confirmed: the blue stands, §3's guardrail is amended, and §7 decision 3 is
superseded rather than overwritten.

What the brief now says, and what is worth keeping: **the distinctiveness that sentence was
protecting does not live in the hue.** It lives in what the accent is spent on — the primary
action, the active navigation rule, and the current-tenant marker, and nothing else. A
category-default blue used on three deliberate things reads as deliberate; a distinctive
indigo sprayed across a template does not.

One regression is recorded as a regression: **indigo was chosen from rendered candidates on
the real grounds, and blue was chosen from computed ratios.** That is the weaker method. It is
flagged in the brief, in R11, and in the quickstart for on-screen confirmation at T049.

### Reconciling nine artifacts, and the line between history and a live claim

`tasks.md` tracks what to do and this file tracks what happened, but the *contracts* have to
describe what is true now. Nine were reconciled: the brief, `contracts/design-tokens.md`,
`contracts/component-states.md`, `visual-language.md`, `handoff-note.md`, `research.md`,
`quickstart.md`, `spec.md`, `plan.md`.

The rule applied throughout, because it decides most of the edits: **a record of what was
decided on a date stays; a present-tense claim about how the product looks gets fixed.** So
T005's description still says `--shadow-*` resolve to `none` — that is what T005 did, and
rewriting it would be falsifying the record — while `spec.md`'s identity assumption, which
said "the monospace is the display face" in the present tense, is amended. `tasks.md` gains a
note saying that where a completed task and the current brief disagree, the brief wins.

Two live-claim fixes worth naming because they were both being *read* by people:

- **`visual-language.md` opens by claiming "every mechanism cited below exists at the path
  linked."** After the retune that was false in ten places, in the document whose entire
  audience is the designer joining Spec 003.
- **`quickstart.md` scenario 1 required "no rounded corners, no drop shadows"** and scenario
  11 grepped for them expecting nothing. The T049 walkthrough would have failed the interface
  for doing the right thing.

Two items carried in **Open items** for several entries also closed as a side effect: the §3
guardrail that still said "a violet accent", and `handoff-note.md`'s header asserting
completion at a T046 that has not run.

### What is honestly not done

The critique's largest finding was that structure was carried entirely by lines, and the fix
has two halves. **The token half landed; the usage half did not.** The working tree still
declares roughly two borders for every background, and only the delete dialog is elevated —
so "ground first, then line" currently describes the token layer's intent rather than what a
screen looks like. The current-tenant marker is in the same state: decided in the brief,
absent from the Readout strip.

Both are now **T051 and T052** rather than notes here, which is this log's own repeated
lesson applied to itself: a warning nobody is assigned to act on stays a warning. T052 is
marked as needing the browser connected, because the critique that identified it was
explicitly degraded by having no browser inspection and a second pass from the stylesheets
alone would inherit the same blind spot.

### The review gate returned a correct answer to a question that was too narrow

The Phase C checkpoint put a human in front of `/_styleguide` and asked *which of these four
accents*. It got a good answer. The direction underneath the four candidates — the thing that
would be rejected a day later — was never in scope for the question, and Phase 4 then closed
green on it.

This is the same shape as the failure that caused Spec 002 to be restarted in the first
place: every acceptance criterion satisfiable by construction, so satisfied by construction,
and a phase closing green on an interface the product owner called unfinished. **A gate that
offers four options cannot return "none of them, and here is why."** The accent question
should have sat inside a question about the screen, not replaced it.

---

## Spec 002 T052 — the surface-over-line pass, run with the browser attached

2026-08-04. The half of the retune that shows on screen. Done against the rendered app in
Chrome, in both appearances, which is the condition the task carried — the critique that
identified this finding had no browser and said so.

### What actually changed, and the one measurement that matters

Declaration counts moved from **78 borders / 39 backgrounds to 71 / 40** in the product
stylesheets. That understates it, and the honest number is the rendered one: `.row` carried a
hairline along its bottom edge, so a forty-row collection drew **forty lines** from that single
declaration. Removing it removes forty. The masthead's rule was one declaration on every
signed-in screen.

Six removals, each of the same shape — a border drawn along an edge a ground step had already
marked:

| Surface | Was | Is |
|---|---|---|
| Table rows | hairline per row | banded by `--surface-sunken` on even rows |
| Masthead | full-width rule under the mark | raised ground + `--shadow-md` |
| Counts readout | boxed | raised ground; the dividers *between* readings stay |
| Notice | box + tone rule on the leading edge | raised ground + the tone rule alone |
| First-run empty state | boxed | raised ground |
| Skeleton bar | outlined | sunken well |
| Signed-out frame | outlined rectangle | raised ground + `--radius-md` + `--shadow-sm` |

### The banding step had to be `sunken`, and that was decided by the states

The obvious way to band a table is to lift alternate rows to `--surface-raised`. That would
have been wrong here: **hover and selected both already live on `raised`**, so banding there
erases two states to fix a line. Banding *down* to `sunken` leaves `raised` free, and hover
then reads as a row lifting out of the field rather than joining half of it.

The specificity is load-bearing and is commented as such: `.row:nth-child(even)` ties with
`.row:hover` and `.row[data-selected]` at (0,2,0) and loses on source order, which is the
required outcome. The first attempt wrote `.body .row:nth-child(even)` — which would have
outranked both and killed hover on every even row, except that it also matched nothing,
because `.body` is not a class this component has. Verified in the browser rather than
reasoned about: hovering an even row returns `rgb(26, 31, 39)`.

### A shadow ladder that means something, fixed by looking at it in dark

The masthead is `sticky`; rows scroll underneath it. A ground step states an edge but cannot
say *which surface is in front*, which is the one thing a reader needs when content is sliding
under a bar — so it takes elevation, not a rule and not nothing.

`--shadow-sm` was the first choice and it was visibly wrong in dark: a 1px offset at 40% black
over a near-black ground is invisible. Not a token bug — `-sm` is correct for what it is — so
the fix was to say what each step *means* rather than treat them as three sizes:

**`-sm` rests · `-md` floats over moving content · `-lg` is modal.**

That is now in the contract and in `visual-language.md`, because the next person will
otherwise pick by weight and get the same invisible result.

### What was deliberately left alone

- **`.unavailable`'s dashed rule.** A pass whose job is removing lines is exactly the pass that
  will remove a line carrying meaning. This one is the visual difference between *you have not
  used this yet* and *this cannot be measured yet* (FR-011), and it stays.
- **Control boundaries** — inputs, filter facets, the outlined status pill. The brief forbids a
  filled pill, and a border is genuinely a control's only edge. The critique said this too; the
  target was never "fewer borders" but "no border doing a surface's job".
- **Dividers within a shared surface** — between the three counts, between readout pairs, under
  the filter bar. Nothing else marks those, which is the case `--border-subtle` exists for.

### Verified on screen, and where it was not

The styleguide, the sign-in screen, and both appearances were looked at directly. **The
signed-in screens were not**: the access token lives in module memory rather than in storage by
design (`services/auth.tsx`), so a session cannot be faked from the console, there is no backend
running, and signing in is not something to do on the user's behalf. The masthead and counts
changes were verified through a harness built from the real tokens and through the token math.
**T049 is where they get looked at**, and that is now the second thing on its list after the
accent hue.

Gates: `check-direction` clean over 19 stylesheets against 7 rules, lint and typecheck clean,
**467 tests passing, coverage 95.49%** — unchanged, because nothing here touched behaviour.

---

## Spec 002 T051 — the accent points at the tenant, and a test that measures the right thing

2026-08-04. The last piece of the retune. The Readout strip already solved the hardest recall
problem this audience has — *which client am I in* — by holding a fixed position and never
scrolling away. What it did not do was **look** like the answer: it was drawn in the same
muted register as the page above it, so the one value that must never be ambiguous carried the
same weight as everything that may be.

The tenant item now takes a `--rule-heavy` leading edge in `--action-primary`, and its value
takes `--text-primary` at medium weight. That completes the accent's three jobs — primary
action, active navigation, tenant boundary — and there is no fourth.

### Marked by a flag, not by position

`ReadoutItem` gained `tenant?: boolean`, and the shell sets it on the organization. The
tempting version was `.item:first-child`, since organization is first at the only call site.

That would have been a decision **invisible at the call site**. A later caller reordering the
strip — adding a region, putting project first on a project page — moves the tenant marker off
the tenant without touching anything that looks like a design decision, and the failure mode is
the interface confidently marking the wrong thing as the client boundary. On this product that
is the failure `PRODUCT.md` says ends an engagement.

The specificity is commented because it is load-bearing: `.item.tenant` at (0,2,0) has to
outrank the `.item:first-child` reset at (0,1,1), which suppresses the leading rule so the
strip does not open with a divider against its own edge. Written as `.tenant` alone it loses
that cascade and the marker vanishes **in exactly the position it will normally occupy** —
green tests, correct-looking CSS, no mark.

### Greyscale checked, not asserted

FR-005 says colour never carries meaning alone. The claim here is that weight states the mark
and colour raises it, so the strip was rendered and put through a `grayscale(1)` filter in the
browser. The heavy edge is still the only thick rule among hairline dividers and the tenant
value is still the brightest text in the strip. That is a claim worth *looking* at, because it
is the kind that is easy to write and easy to be wrong about.

### The test that should have existed before the accent shipped

`contrast.test.ts` now measures the accent **as a mark** against three surfaces. It never had:
every prior assertion sees `--action-primary` as a button fill carrying `--text-inverse`, which
says nothing about whether a 3px rule of it is visible on the surface it is drawn on. That was
the number the Phase C gate printed by hand and left in a document.

More importantly, a second assertion holds the accent's prominence in light and dark **within
2× of each other**, and this is the one that expresses what actually went wrong in the
reversal. The old indigo measured 8.71:1 in light and 3.43:1 in dark. *Both cleared every
floor.* A threshold test cannot fail on that, because the defect was not a floor breach — it
was that the two appearances were not peers, which is a property of the **relationship between
the palettes** and therefore needs an assertion shaped like one.

Verified by mutation: restoring the indigo pair fails the balance guard at 2.85× with a message
naming both numbers, and passes the 3:1 floor while doing it — which is the whole point.

**475 tests** (contrast 139 → 147), coverage 95.5%, `check-direction` clean, lint and typecheck
clean.

### Phase 5R closes

T051 and T052 are done and the 2026-08-04 direction reversal is fully applied: the token layer,
the mechanical gate, nine artifacts, the stylesheets, and now the accent. What remains of Spec
002 is what remained before the reversal — Phase 5's blueprints and inventory, then Phase 6.

One thing is carried forward rather than closed: **the signed-in screens still have not been
looked at** since any of this. Everything signed-out was checked in the browser in both
appearances; the masthead, the counts readout, and now the tenant marker in its real context
were verified through the styleguide, a token-built harness, and the maths. T049 owns that.

---

## Spec 002 T041–T044 — four blueprints for screens that do not exist

2026-08-04. FR-009 asks for design-only blueprints of targets, scan history, findings and reports
so later phases inherit a system instead of inventing one under deadline. The whole difficulty is
in the second half of that sentence: this product has **run zero scans**, and a blueprint is a
picture of a screen that would only exist if it had. A drawing of a findings table is one crop away
from being a claim that findings were found.

So the design problem was not *what do these screens look like* — the primitives already answer
that — but **how does a drawing keep saying it is a drawing** once it leaves the page it was drawn
on.

### The label is in the accessible name, not on top of it

Each blueprint is a `<section>` labelled by **two** ids: the badge and the heading, in that order.
Its accessible name is therefore "Design-only · not built — Targets", and a screen-reader user
learns the screen is imaginary at the moment they enter it rather than never.

The badge is text in a bordered box, not a coloured chip, for the reason the status pills are:
a chip is the first thing lost to a greyscale print or a red-green deficiency, and this is the one
label on the page that must survive both. The separation from the real sections is carried by the
sunken ground and one heavy leading rule — deliberately **not** the accent, which has three jobs
and would have four.

That property is now the one test Phase 5 has. The task list asks for none — "verification is the
quickstart design review" — and this is the fourth time in Spec 002 that a test file arrived
unasked. The justification is the same each time: a badge that silently disappears leaves four
sections that look like product screenshots, and nothing else in the pipeline would notice.

### `Slots` names positions, never plausible values

The run-detail view is the sharpest case. A detail screen wants a window, a dispatcher, a duration
— and every one of those, written plausibly, is a screenshot of a scan this product has never
performed. `design-brief.md` §2 makes never implying one a condition of the work.

So `Slots` renders a label and a **description of what will go there**: "Reserved — start and end,
in the timestamp register". The word is deliberate. An em-dash or a skeleton bar would read as a
value that failed to load, which is a different and worse lie than an empty position honestly
named — and `UnavailableCapability` already refuses the placeholder dash for exactly this reason.

The findings register follows the same rule harder: it renders its column headers with **no rows
at all**. Filling it would have invented identifiers twice over, once as findings and once as CVEs.

### T043 asked for two things that look contradictory

"Severity as glyph + text label with colour as reinforcement only" **and** "no invented
severities". Showing the rule seems to require showing severities.

It does not, once the two are separated. The severity *taxonomy* — which levels exist, what they
are called — is a product decision belonging to the spec that builds findings. The *rendering rule*
is this spec's, and it can be demonstrated against the marks that already exist. So the section
shows the four existing tones and says in as many words that these are the marks and not a
severity scale, and that the later spec inherits them and adds none.

That turned out better than a fabricated scale would have been, because it let the section prove
the rule instead of asserting it: the same markup is rendered twice, once normally and once under
`grayscale(1)`. R7 has been a sentence in the component contract since it was written. It is now
something a reviewer can check in one glance — every mark still reads, because the glyph and the
word were never doing decorative work.

### What the browser caught that the stylesheet could not

T052 recorded that a design pass reviewed only from CSS is degraded. Applied here, the rendered
page produced three corrections no reading of the source would have surfaced:

- The severity pills **stretched into full-width bars**. A flex column stretches its children, and
  a pill at container width stops looking like a mark and starts looking like a row — undoing the
  exact distinction the section exists to demonstrate.
- The slot ledger ran the **full 78rem**, leaving each label about a screen away from its value.
  It shares a ruleset with the accent measurements, which were sized for a 20rem card; the shared
  ruleset was right and the width was not, so the cap is a second class rather than a fork.
- A note claimed the empty state "has a count". It does not render one — the contract says a zero
  *would be* honest there. Copy that describes the rule as though it described the instance.

One false alarm is worth recording too, because it cost a detour: a screenshot appeared to show
content overflowing the viewport horizontally. Measuring rather than believing it —
`scrollWidth === clientWidth`, no element past the right edge — showed the frame was a stale
capture taken after a CDP timeout. The screenshot was the unreliable instrument, not the layout.

### Numbers

**476 tests** (475 → 476, the blueprint-label assertion), coverage **95.53%** — unchanged, since
`pages/styleguide/**` is excluded by contract. `check-direction` clean over 19 stylesheets, lint
and typecheck clean. Reviewed on screen in both appearances.

Zero new dependencies, and no existing path, guard, component or stylesheet outside the styleguide
was touched.

---

## Spec 002 T045–T048, T050 — the handoff, and what writing it down found

2026-08-05. Five tasks, all of them documentation or measurement, and between them they found
**three defects that four phases of implementation did not**. That is the entry's whole point: the
artifacts at the end of a spec are not a formality that follows the work, they are a distinct
instrument that catches a distinct class of error.

### The scenario 12 walkthrough is a real test, and it failed twice

`quickstart.md` scenario 12 asks whether a second designer could sketch a target-list screen and a
finding-detail screen from the contracts, the component inventory and the styleguide alone. It has
been sitting in the quickstart since the spec was written, and the obvious way to close T046 was to
assert that it passes.

Run properly — on paper, against the four sources — it produced six unanswered questions, and **two
of them are defects in this spec's own delivery rather than deferrals**:

- `contracts/component-states.md` carries a full required-state row for **checkbox / radio**, and no
  primitive was ever built. Radios are hand-rolled in three places: `InstrumentPanel.tsx`,
  `Projects.tsx`, `Styleguide.tsx`. Three independent implementations of one pattern is the exact
  drift this specification exists to prevent, shipped inside the specification that prevents it.
- The **value card** is contracted as "the table's collapse target **and** the standalone unit for a
  single asset". Only the collapse target was built; it exists solely inside a `≤639.98px` media
  query. Half a component, measured against its own contract.

The other four — no sort affordance, no pattern for a collection larger than one screen, no
detail-page layout or return path, no mapping from six `--status-*` tones onto a severity scale —
are legitimate deferrals. But they are deferrals a second designer meets on their **first** screen,
which is a different thing from a deferral nobody trips over.

Recorded in the handoff note rather than fixed. The scenario says a question the four sources cannot
answer *is a defect to record before Spec 003 begins*, and recording is the artifact that obligation
asks for. Building two primitives is a scoping decision, not a documentation task.

**Why this is worth an entry**: nothing in Phases 2–5 could have caught either one. The contract was
satisfied task by task, every task was individually complete, and the gap only appears when someone
tries to *use* the set as a set. A checklist verifies the parts; the walkthrough verifies the whole,
and it is the only thing here that does.

### T047 asked for a ruling and the facts had moved underneath it

The task text was unusually careful: it recorded two facts — `tokens.css` at "11,560 bytes as
authored and 5,605 comment-free" — and told this task to **rule on them rather than discover them**,
precisely so the budget question got decided instead of re-measured.

Both had moved. The file is now **16,858 authored / 6,130 comment-free**; the 2026-08-04 direction
rewrite added the reasoning for the L\* ladder, the border argument and the twice-written dark
palette. The verdict is unchanged — it was already over 10 KB as authored when the task was
written — but a task that says *do not discover this* still has to check that what it is ruling on
is true. A fact written into a task text is a snapshot with no mechanism to stay current.

**The ruling**: the budget is on the shipped payload, **5,430 bytes** in the built stylesheet. It
sits under *Performance Goals* beside "no regression in bundle size" and "font ≤ 100 KB subsetted",
and every neighbouring number counts bytes a browser downloads. Read against the source it would be
a documentation budget wearing a performance budget's clothes — and it would penalise exactly the
commenting this project treats as load-bearing.

### The bundle baseline was built, not remembered

"No regression beyond the stylesheet and the font" is unfalsifiable without a number to compare
against, and no build of the pre-spec tree had ever been measured. So `258a6a1` was checked out into
a worktree and built. The lockfile is byte-identical between the two trees, so the baseline could
share `node_modules` and the comparison is genuinely like-for-like.

| | `258a6a1` | Now |
|---|---|---|
| `query.js` · `forms.js` | 32.56 · 53.04 kB | **identical** |
| `react.js` | 173.19 kB | 173.20 kB |
| `index.js` | 30.03 kB | 48.26 kB |
| CSS | *none* | 34.26 kB · gzip 6.03 |
| Build | 2.81 s · 113 modules | 3.05 s · 146 modules |

The vendor chunks coming out byte-identical is the check that actually matters: **no dependency crept
in under cover of a design change.** But `index.js` grew 18.23 kB for fifteen new components, and
that is not "the stylesheet and the font". The budget's wording assumed a design foundation ships as
CSS; this one ships as CSS *and* a component library, which is what FR-006 asked for. Recorded as a
**wording defect rather than smoothed over**, because the next spec adds components too and deserves
to know which number it is measured against.

### T048: eleven of sixteen test files untouched, which is the result to want

The R9 review reads the test diff separately from the styling diff, on the theory that a weakening
hides best next to a large legitimate change. Sixteen frontend test files existed at `258a6a1`;
**eleven were never touched**, which is the expected outcome for a page whose queries still match.
All 34 deleted lines across the other five are accounted for, and two of the changes made the suite
*stronger*:

- `projects.test.tsx` swaps `user.type` for `paste` on three boundary-length cases. Typing a
  65-character name one keystroke at a time passed under bare `vitest run` and **timed out under
  `test:coverage`** — a test that fails only in the gate CI actually runs. Each case gained a
  `toHaveValue` assertion, which closes the hole the swap opens: two of the three assert a *disabled*
  button, and an empty field satisfies that too. Without the addition, the speed fix would have
  bought a test that passes for the wrong reason.
- `a11y.test.tsx`'s accessible-names check was extracted to a helper so it runs across the
  **appearance × density matrix** as well as per surface.

The one deletion worth naming: T009 dropped the assertion that *no authored stylesheet exists*. That
assertion was written with a comment predicting its own obsolescence — "the day a stylesheet lands
this fails and forces the contrast question to be reopened rather than inherited". It did exactly
that, and the question was reopened into `contrast.test.ts`, where colour is computed instead of
claimed. **A test designed to fail on a foreseen change, firing on that change, is the mechanism
working — not a regression.**

Frontend **476 / 20 files at 95.53%**; backend **603 / 61 at 94.39%**, untouched to the test — the
expected negative control for a frontend spec.

### T050 caught an error T045 introduced, which is the argument for writing it last

`DESIGN.md` is specified to be written **from the built system, not from intention**. Verifying it
line by line against source turned up a claim that navigation has "five flat destinations". It has
three — Dashboard, Projects, Account.

The instructive part is the provenance. The source comment in `WorkspaceShell.module.css` says
*three* and always did. The error was introduced while writing `component-inventory.md` at T045, from
memory rather than from the file, and by the time it was caught it had propagated into **three
documents**. Nothing in the build could have caught it: prose does not typecheck.

Which is precisely why T050 is scheduled at the end. A document written from intention defends the
intention; a document written from the artifact has to agree with it, and the disagreements are the
findings.

### Where this leaves Spec 002

**51 of 52 tasks.** Only **T049** remains — the end-to-end quickstart walkthrough, at both widths, in
both appearances and both densities. It needs a live session, and it is the gate that finally puts
eyes on the **signed-in screens**, which have not been seen since the 2026-08-04 retune because the
access token lives in module memory by design and there is no session to borrow. It also carries the
two things that cannot be self-certified: the SC-001 five-user review, and the **accent confirmation**
— blue supersedes the product owner's deep indigo on computed contrast alone, which is a weaker
method than the on-screen choice it overrode. Both candidates still render in the styleguide, and the
product owner has asked to see them side by side before that closes.

---

## Spec 002 T049 closed, and the first interactive review of the signed-in screens

2026-08-06. The application was started — infrastructure, API, Vite — and driven in a real Chrome
over CDP: register, confirm through Mailpit, sign in, create a project, open the delete dialog. Every
screen at two widths, both appearances, both densities. `DESIGN-REVIEW.md` holds the full report;
this entry records what the exercise *taught*, which is mostly about instruments.

**Sixteen issues, eleven fixed, five left for the product owner.** But the number that matters is
that **the four most serious findings were all invisible to every gate this project owns**, and three
of them were invisible to source reading too.

### The gates that hold, and the space between them

Three sweeps ran against the live DOM. Two came back perfect on the first attempt, before any fix:

- **Contrast: zero failures** on every screen, both appearances, both densities, computing each text
  node against its composited background at the correct floor for its size and weight. `contrast.test.ts`
  is not a formality — it is load-bearing and it works.
- **Horizontal overflow at 390px: zero elements.** FR-012 holds.

The third found **eight controls under the WCAG 2.5.8 target-size floor** — the five appearance and
density stops at 13px tall, the three status filters at 16px, the wordmark and the Readout values at
23px. The instructive part is the stylesheet comment sitting directly above the failing rule:

> Still a 12px target inside a label that extends the hit area across the whole word.

That is true, and it is about the horizontal axis. The label was 44px wide and 13px tall. **A
correct sentence about one axis reads as a claim about both**, and no test measured the boxes, so it
stood for four phases. Contrast had a computing gate; target size had a comment.

### Two screens the product could not reach

`/settings/sessions` had **no link from anywhere**. Enumerating every anchor on every signed-in
screen returned four destinations — wordmark, Dashboard, Projects, Account — and none was this one.
It holds the paginated audit history and the only control that ends a session someone else is
holding. Session revocation was reachable by typing a URL.

The provenance is worth keeping, because nobody was careless. `5f7eef9`'s own docstring describes the
split precisely — *"Sessions keeps the paginated log for the full history; this is the recent extract
you meet on arrival"* — and that commit was written to fix an earlier move that had deleted the
section instead of relocating it. The intent was correct and recorded. **The half of it that needed
a link was never built, and no test asks whether a route is reachable**, only whether it renders when
you go there. Both the earlier bug and this one are the same shape: a move verified at the departure
and not at the arrival.

### The confirmation link that told the truth about half the time

Opening a fresh confirmation link showed *"That link did not work"* while the account it named was
being successfully confirmed. Verified three ways: the page, the backend log — one 200 and one 400
per confirmation, with `one_time_token_rejected` between them — and the database, where
`email_confirmed_at` was set on the account being told to request a new link.

The cause is StrictMode's deliberate double-mount racing two redemptions for a single-use token. It
is development-only, which caps the severity, but it is **not** development-only as a *pattern*: the
same shape produced 39 failed `/refresh` calls against 156 successes, because refresh tokens rotate.
Any effect that performs a single-use or rotating-token mutation has this bug latent in it.

The fix is the part worth recording. The obvious guard — a ref saying "already ran" — is wrong, and
the new test proved it before it shipped: skipping the second run leaves the only live request owned
by the first mount, whose cleanup has already set `cancelled`, so the answer arrives and is discarded
and the page waits on a skeleton forever. **The ref has to hold the promise, not a boolean**, so the
request is made once while every mount attaches its own handlers.

### Measurement is not evidence, and neither are pixels

Two mistakes were made during the review, in opposite directions, and they belong together.

The T049 note recorded that Projects renders `CREATE PROJECT` as the quiet variant while `DELETE` is
a filled red. Reading `getComputedStyle` on the enabled button returned `#1b2027` and `--text-muted`
— the exact disabled treatment — while `button.disabled` was `false` and the engine's own
`CSS.getMatchedStylesForNode` said `.primary` won with `var(--action-primary)`. Four measurements
agreeing on an impossibility. **The screenshot settled it: the button is accent blue.** The reads
were stale against a React-replaced node.

The previous entry records the mirror of this — a screenshot that appeared to show overflow, which
measurement disproved as a stale capture after a CDP timeout. So: *the screenshot was the unreliable
instrument last time, and the measurement was this time.* The rule is not "trust pixels" or "trust
numbers". It is that **a surprising result from one instrument is a reason to reach for a second
one**, and the disagreement is the finding.

The second mistake was mine and it shipped a regression, briefly. Fixing the two-line "Sign out"
label by refusing to let the account cluster shrink produced **67px of horizontal overflow at 390px**
— breaking the FR-012 property the same review had just certified. Caught by re-running the
measurement rather than by assuming the fix worked. A fix is a change, and a change is exactly what
the gates exist for; running them *after* the fix is not optional.

### One test was widened, and why that is not a weakening

The hidden `autocomplete="username"` field the password form now carries for credential managers
tripped `a11y.test.tsx`'s accessible-name sweep. The helper already skipped `type="hidden"` for
precisely this reason; it now also skips `[hidden]` and `[aria-hidden="true"]`. A control outside the
accessibility tree cannot carry an accessible name and does not need one — **every control that is
exposed is still held to the identical requirement.** R9 is about not lowering a bar; this widens the
net the bar is applied through. Recorded here rather than buried in the diff because "I changed a
test because my code failed it" deserves to be said out loud and checked.

### Numbers

**494 tests** (487 → 494, seven added for the behaviours fixed), coverage **95.61%** — above the
95.53% baseline, because the new tests cover more than the new lines. Backend **603 at 94.39%**,
untouched, the expected negative control for a frontend change. `check-direction` clean over 19
stylesheets; typecheck and lint clean; production build succeeds. Console clean, no failed requests.

Vendor chunks byte-identical to the `258a6a1` baseline — no dependency crept in. `index.js`
48.26 → 49.12 kB, CSS 34.26 → 34.79 kB.

### What this does not close

**SC-001, the five-user review, remains unscheduled and is not substituted by this.** A single
operator driving a browser is not five users, and the accent decision (D1) is still the product
owner's — both candidates render live at `/_styleguide` with every ratio computed from the shipped
tokens. T049's walkthrough is now complete; the two things it could never self-certify are unchanged.

---

## Spec 002 complete — the five decisions ruled, and the modal built

2026-08-06, later the same day. The product owner answered every open decision from
`DESIGN-REVIEW.md`, and **SC-001 was carried out on their side**. Spec 002 is closed at **52 / 52**.

### The rulings

| Decision | Ruling |
|---|---|
| The accent | **Blue, final** |
| `DELETE` as the loudest element on Projects | **No change** — hierarchy approved |
| The confirmation dialog's modality | **Make it a true modal** |
| The mobile masthead at 21% of the viewport | **No change** |
| The two stale labels | *Not addressed* — carried forward |

Three of the five are "leave it", and that is worth recording rather than skipping past. Two of
those three were findings this review argued for at some length. **A design review's output is a
list of things worth deciding, not a list of things owed a change** — and a reviewer who treats "no
change" as a failed finding will start trimming the list to the ones likely to be accepted, which is
how the awkward items stop being raised.

### R11 closes on the ground it was reopened on

The accent question had been *reopened*, not merely left. The objection was never that blue looked
wrong: it was that blue superseded an on-screen choice **by computation alone**, a weaker method than
the one it overrode. That is a procedural objection, and it is spent the moment the call is made the
way the first one was. Blue would have been the likely outcome either way — 7.11:1 against indigo's
3.68:1 for inverse text on the fill — but *"the measurements favoured it"* and *"it was chosen"* are
different sentences, and only the second one closes R11.

### The token that had been waiting for this

Making the dialog a real modal needed a scrim, and `--surface-scrim` was **already declared in both
palettes and consumed by nothing**. `check-direction`'s own header calls a token no stylesheet may
use "a dead entry in a contract". `--shadow-lg` was likewise already documented as the modal step of
the elevation ladder, and `ConfirmDelete.module.css` already carried a comment claiming the shadow
was "the cue that the page behind is inert".

So the design system had described this modal in three places before anything rendered one. **The
gap was never a missing decision — it was a decision recorded in tokens and comments and never
spent.** That is a more comfortable failure than the alternative, but it is still one an interactive
review found and no gate did: a declared-and-unused token passes every check in the repository.

### What "true modal" had to mean

The ruling asked for focus trapping, initial focus, keyboard navigation, Escape and modal behaviour
to best practice. Implemented, and each part is asserted:

- **The trap reads the focusable set on every Tab rather than caching it.** This is the detail that
  matters: `:not([disabled])` is what keeps "Delete permanently" out of the cycle until the typed
  name matches, and that unreachability is the T097 safety property. A cached list would reintroduce
  the hard delete as a tab stop the instant it was built.
- **Focus returns to the opener**, not to `<body>`. Dropping focus on dismissal sends the next Tab
  to the top of the document — for a user deleting the fortieth project, the whole page again.
- **The scrim is not click-to-dismiss.** Every other part of this flow refuses reflexes; the typed
  name exists for exactly that reason. A click-outside would be the single reflex-sized exit in it.
- Scroll lock behind, released on close.

Verified in the browser, not only in jsdom: focusing DELETE and pressing Enter opens it, focus lands
on the field, Tab cycles field → Cancel → field with the destructive button excluded, Escape closes
and focus returns to the DELETE button. Contrast and target sweeps clean over the modal in both
appearances; no overflow at 390px.

### Numbers

**499 tests** (494 → 499), coverage **95.56%** — above the 95.53% baseline. Backend **603 at 94.39%**,
untouched. typecheck, lint and `check-direction` clean; build succeeds. Vendor chunks still
byte-identical; `index.js` 49.12 → 49.89 kB and CSS 34.79 → 35.07 kB. **No dialog library was
added** — the modal is hand-rolled against tokens that already existed.

### What Spec 002 leaves for Spec 003

The two contract gaps found by the T046 walkthrough are still open and are now the largest items:
**no checkbox/radio primitive** against a contract that specifies one, and **the value card built
only as the table's collapse target**. Both were deferred deliberately; both get more expensive as
soon as another spec consumes the component set.

One new piece of debt was created by this work, and it is worth naming while it is fresh:
`ConfirmDelete` now contains a correct focus trap, focus restore, scroll lock and Escape handler.
**That is a dialog primitive wearing one component's name.** Extract it when the second dialog
arrives — from the working one, rather than writing a second copy of the trap.

---

## The masthead collapses into an account menu, and a breakpoint that was never reached

2026-08-06, after Spec 002 closed. Product-owner request: move **appearance, density and sign
out** into a hamburger menu, responsive across desktop (≥1024), tablet (768–1023) and mobile
(≤767). New `AccountMenu` component; the shell's account cluster is gone.

### This reverses a decision that was argued, not defaulted into

`InstrumentPanel`'s header refused exactly this: *"A popover would need focus management, an
escape key, an outside-click, and a decision about where focus lands when it closes — new
behaviour nothing scheduled, in service of hiding two controls that are the direction's own
motif."*

Every one of those costs is real and all four are now paid. What changed is the other side of the
ledger, which that note never priced: **six controls were living permanently in the masthead** —
three appearance stops, two density stops, a sign-out button — and below 640px they took a whole
second row of a band that also carries the mark, three destinations, and the tenant Readout
beneath it. Settings changed once a week were renting the most expensive strip on every signed-in
screen, permanently.

The old reasoning is **quoted in place rather than deleted**, in both the component and the new
test file, because "we considered a popover and declined" and "we never thought about it" are
different states and only one of them is worth inheriting.

The navigation did **not** move. Three destinations behind a disclosure costs a tap and hides
where you are, and the Readout may not disappear at any width — a shell that hid its own
navigation while pinning the tenant strip would have its priorities backwards. That half of the
original argument survives intact and is now written into the media query that keeps it.

### What running it found, which reading it would not have

The breakpoint pair was written `max-width: 767px` for the sheet against the base rules for the
dropdown. At a nominal 767px viewport the browser reported a media-query width of **767.1844px** —
viewport widths are fractional whenever a device pixel ratio or a zoom level does not divide
evenly, which is the common case and not the exotic one. So `max-width: 767px` misses **every
width in the open interval (767, 768)**, and a device sitting there got the dropdown on a screen
the design intends to be a sheet.

It fails *safe* — the base rules are the dropdown, so the gap degrades rather than breaking — and
that is precisely why no gate and no reading would ever have caught it. Fixed with the standard
`767.98px`, in all three places the number appears: both stylesheets and the `matchMedia` guard
behind the swipe gesture. The guard is the one that would have hurt: a gesture that thought it was
on a sheet while the cascade drew a dropdown.

Two other observations from the same session are environment, not product, and are recorded so the
next person does not chase them:

- The browser pane was not compositing (`visibilityState: "hidden"`), which **freezes CSS
  animations at keyframe zero** and serves **stale used-values after a resize**. The sheet measured
  532px below the viewport bottom; with the animation removed it sat on the edge exactly. Fresh
  nodes carrying the same class resolve correctly, and that is the probe to use — `getComputedStyle`
  on an existing element is not trustworthy in that state.
- A light-appearance panel measured near-white text on white at **1.19:1** and was not a cascade
  failure: the custom property resolved to `#11151b` on the same element while the used value was
  stale. A fresh probe node read `rgb(17,21,27)`. **The alarming number was the instrument, not the
  interface** — worth stating plainly, because the honest response to a 1.19:1 reading is to check
  the instrument before rewriting the palette.

### Decisions inside the component

- **A disclosure, not a `role="menu"` and not a modal.** `menu` requires `menuitem` children,
  which would mean rebuilding two radio groups as `menuitemradio` and re-implementing the
  arrow-key behaviour the platform gives for free — against T039's binding constraint that
  operating these controls must not disturb focus. `aria-expanded` + `aria-controls` is the whole
  contract. And no `aria-modal` in either presentation: `ConfirmDelete`'s note is the precedent —
  a claim of modality the keyboard does not honour is worse than no claim. Tab walks in and out,
  and leaving closes it.
- **It does not close when a setting is chosen.** The request allowed "close on selection **or**
  on tapping outside"; the second was taken. Closing on selection makes changing both axes a
  two-open job and unmounts the radio group the user is arrowing through, which is the one place
  the focus guarantee would actually be lost. Outside click, Escape, Tab-out, the sheet's close
  button and a swipe down all dismiss it.
- **Sign-out moved here whole, including its failure.** The Notice used to be a full-bleed band
  under the masthead; below 768px this panel is a sheet over a scrim, so that band is *behind* the
  thing the user is looking at. Being told nothing after pressing sign out on a shared machine is
  the exact failure `frames.test.tsx` exists for. The menu now stays open to hold the message.
- **The request arrives as a prop, the busy and failed states stay in the component.** Not
  ceremony: it is what lets `/_styleguide` render the real thing. A `useAuth()` call inside would
  have made the control that is now the entire masthead cluster the only one absent from the
  review surface every other pattern appears on — and that page mounts outside any provider.
- **`closing` is a real phase, not a CSS class on a permanently mounted panel.** Leaving it
  mounted and hiding it would keep five radios and a sign-out button in the tab order and the
  accessibility tree of every signed-in screen — a closed menu that is still fully operable.
  Unmounting is driven by `animationend` with a 600ms backstop, so `--motion-base` can be retuned
  in `tokens.css` without anyone remembering this file. The backstop is not theoretical: it is
  what closed the menu in the frozen-animation environment above.
- **One focus case worth naming.** An outside click does not restore focus — correct, the user is
  aiming elsewhere — but `pointerdown` fires *before* the browser moves focus, so at that instant
  the active element is still a radio in a panel with 600ms to live. Left alone it lands on
  `<body>` and the next Tab starts from the top of the document. The unmount checks and hands
  focus back to the trigger only when the panel still holds it.

### Numbers

**520 tests** (499 → 520, +21: a new `account-menu.test.tsx` at 19, plus a shell wiring test and an
axe scan of the menu open and closed). Coverage **95.65%**, above the 95.56% baseline; `AccountMenu`
itself at 97.45%. typecheck, lint and `check-direction` clean. Backend untouched.

Build: `index.js` 49.89 → **53.08 kB**, CSS 35.07 → **39.27 kB**. The CSS is the honest cost of a
component with two full presentations and four keyframe pairs; comments are stripped, so that is
all rules. Vendor chunks unchanged. No menu, popover or dialog library was added.

Measured in a real browser at 1280, 768, 767, 400 and 375: right-aligned 280px dropdown that stays
in the viewport, full-width sheet on the bottom edge with a scrim covering the viewport, every
target at or above 44px in the sheet and 24px in the dropdown, no child overflowing the panel. A
DOM probe confirmed the shell's `position: sticky` masthead does **not** establish a containing
block for the fixed sheet — the one structural assumption the styleguide could not exercise.

### What this leaves open

The interactive walkthrough was done against `/_styleguide`, **not against the signed-in shell**,
because reaching the shell needs a password and that is not something this session could type. The
component was measured in a real browser and the shell's containing-block behaviour was probed
directly, but the assembled masthead at 375px — mark, three destinations and the trigger, wrapping
to two lines — has not been seen. That is the one claim here resting on reading rather than on
running.

`AccountMenu` also now carries an outside-click handler, an Escape handler, a focus-out close and a
mount/close phase. Paired with the focus trap `ConfirmDelete` grew on the same day, **there are now
two hand-rolled overlay components and no overlay primitive.** Extract when the third arrives, from
the working two.

---

## The checkbox/radio primitive, built before Spec 003 made it a fourth copy

The contract gave "Checkbox / radio" a full required-state row — default, hover, focus-visible,
selected, disabled, error — and nothing was ever built. Three screens hand-rolled it instead:
`InstrumentPanel.tsx`, `Projects.tsx` and `Styleguide.tsx`. This has been carried as an open item
since the T046 walkthrough found it, with the note **"build it before Spec 003 makes it four"**.
Spec 003 is target management, and a target form wants a record-type radio group on its first
screen. So it was built now.

### The stylesheets had already written the case for it

`workspace.module.css` carried this, in a comment, above the projects filter:

> Same correction as `.stop` in InstrumentPanel.module.css — these are the same control doing the
> same job, and the header there explains why they stay visually identical.

That comment was added while fixing the WCAG 2.2 SC 2.5.8 target-size bug in the *second* of the
three copies. The third never got the fix. **A comment asking two files to stay in step is a
missing component with extra steps** — and the copy nobody wrote the comment in is the one that
stayed broken. This is the same lesson as the unreachable route and the seven-point coverage
overstatement: a note is not a mechanism.

### The one real variant, and the one that was invented

`scale="fixed"` is real. `InstrumentPanel` must not ride the density axis because it is the control
that *changes* density, and a panel that resized itself as it was operated would move the stop out
from under the pointer that just clicked it. That was a documented decision in one file; it is now
a prop the rest of the system can find.

The AccountMenu sheet's 44px-row treatment below 768px stayed with the caller, because **768px is
AccountMenu's breakpoint** — new in this codebase, where everything else collapses at 640px. A
general pattern must not inherit one surround's breakpoint. Making that override work without a
specificity war is why every scale variant in `Choice.module.css` is written through `:where()`:
the primitive's rules contribute zero specificity and say so in the selector, so a caller's single
class wins outright instead of escalating toward `!important`.

### Two things running it corrected

**The focus ring.** The first version drew the ring around the whole label — mark plus word, the
thing the user actually operates — which needs `outline: none` on the input to avoid two nested
rings. `a11y.test.tsx` failed it: *"never removes an outline without drawing a replacement"*. The
gate is right. That suppression is indistinguishable, in a diff, from the one that silently deletes
a focus ring, and all three copies put the ring on the control anyway. Reverted to ring-on-control.
**A gate refusing a change that is arguably an improvement is the gate working**, not an obstacle:
the rule it enforces cannot tell good intentions from bad ones, which is the entire point of it.

**Two dead rules, and a comment that justified them with a falsehood.** Both the projects filter
and the styleguide preview got a `flex-direction: row` override "to keep the legend beside its
stops, as it looked before the extraction". Measured in Chrome at 1280px against the stacked
default: **pixel-identical, to one decimal, in both callers.** A `<legend>` is rendered out of a
fieldset's flex flow whatever the container declares, and with the stops in a single child there is
no second item for a direction to order. The pre-extraction markup laid out identically for exactly
the same reason — so the rules were never restoring anything.

Worth recording because of *how* it was found. Both rules type-check, lint clean, pass every test,
and read as obviously correct. Nothing but measuring the rendered box could have caught them, and
the comment attached to them was more wrong than the code — it asserted a visual consequence that
does not exist. **A plausible explanation beside a no-op is worse than the no-op alone**, because
the next reader inherits the false belief and preserves the rule.

### Numbers

**538 tests** (518 → 538, +20 on `Choice` and `ChoiceGroup` in `primitives.test.tsx`). Coverage
**95.78%**, above the 95.53% baseline; `Choice.tsx` at 99.17%. typecheck clean, eslint 0 errors and
the same 8 pre-existing warnings, `check-direction` clean over 21 stylesheets.

Measured in a real browser against a real session — registered, confirmed through Mailpit, signed
in — at 1280px and 375px, both scales. Every label is a **24px** target on both axes at the density
scale and at the fixed scale, which is the floor all three copies had failed on the vertical axis
at one time or another. The AccountMenu sheet still restacks to 44px rows with 16px marks below
768px, confirming the `:where()` hooks carry the override. Selected renders at weight 500 against
400, so the state is not carried by colour alone even before the native mark is counted.

### What this does not close

`Choice` covers checkbox and radio and `ChoiceGroup` covers a radio group. **A multi-select
checkbox group was deliberately not built** — it is a different control (`role="group"`, no
arrow-key roving, an array value) and no screen wants one today. When one does it gets built from
`Choice`, not by adding a mode to `ChoiceGroup`.

The other item gated on Spec 003 — the **StrictMode double-fire pattern** — is untouched and still
open. The value card is closed by the entry below.

---

## The value card gets its other half, and a placeholder that cannot lie

`contracts/component-states.md` contracts this pattern as two things: the table's collapse target
below 640px, **and** the standalone unit for a single asset. Only the first was built, inside
`Table.module.css`'s `≤639.98px` media query. `design/handoff-note.md` item 4 is blunt about what
that is — not a deferral but *"a defect in this spec's own delivery"*, alongside the checkbox row
above. Both of Spec 002's self-identified defects are now closed; items 2, 3, 5 and 6 in that table
remain legitimate deferrals for Spec 003 to answer.

### The design is one line of the API

`ValueCard` takes **the same `Column<Row>[]` array `Table` takes**. Not the same shape — the same
array, passed to both. Field set, order, header text, which column is monumental, which is
technical: one object.

The contract's requirement is that the card carries *"the same fields as its table row, in the
FR-010 priority order"*. Written as a second list of fields it is a promise somebody keeps; written
as a shared array it is a property that cannot be false. That is the same move as the checkbox
extraction and it is the lesson this file keeps re-learning: **the fix for two things that must
agree is one thing, not a comment.**

The markup deliberately differs — `<dl>` here, re-displayed `<tr>` there. `Table`'s card must
restate every ARIA role because `display: block` strips table semantics; none of that applies to a
single asset, where `<dt>`/`<dd>` gives real header-to-value association instead of the
`attr(data-header)` copy that exists for the eye only.

### Running it found the styleguide lying, not the component

The state matrix rendered the default card at **475px** and the loading card at **107px**. The
obvious reading is that the loading state fails the contract's *"skeletons occupy the final
dimensions"*.

The obvious reading was wrong. Dropped into a plain 600px block container, loaded and loading both
measure **exactly 600px**. The specimen wrapper — a flex row with `align-items: flex-start` — was
content-sizing every card, and skeleton bars are narrower than a domain. Right for a button, wrong
for a card, and it made the one property that section exists to let a reviewer check unreviewable.

**A styleguide that misrepresents how the real screens behave is worse than no styleguide**, which
this file already recorded once for a timestamp breaking mid-digit in a blueprint. Same failure,
different section. The card matrix is now an equal-track grid.

### The placeholder was then wrong, and the fix has a stated limit

With the widths equal, the loading card was genuinely 23.7px short: a default-height bar under a
`--size-xl` subject. Placeholder heights are now derived from the same tokens the values are set in
— `calc(var(--size-xl) * var(--leading-tight))` for the subject — rather than pixel constants, so
retuning the type scale moves them with it.

Measured after: in a 700px container **four of five fields match to 0.0px** and the card is 3px
short, the residual being a `StatusPill` at 22.5px against a 19.5px text line. At 358px the same
card is 30px short because that domain wraps to two lines there and one line at 700px.

That gap is not closeable and the component says so rather than leaving it to be rediscovered as a
bug: **a placeholder can reserve a line box; it cannot reserve a line count.** `Table` has the same
limit for the same reason. The intermediate measurement — where the fix looked like it made things
*worse*, 23.7px → 30.6px — was the wrap, not the change, and checking at a second width is what
distinguished them. One measurement would have reverted a correct fix.

### Numbers

**550 tests** (538 → 550, +12 on `ValueCard`). Coverage **95.85%**; `ValueCard.tsx` at 98.68%.
typecheck clean, eslint 0 errors and the same 8 pre-existing warnings, `check-direction` clean over
22 stylesheets.

### What this does not close

**No production screen consumes it yet.** The contract requires the pattern and the styleguide
reviews all five of its states, but the finding-detail and target-detail screens that want a
standalone card belong to Specs 003 and 006. This is a contracted primitive delivered ahead of its
caller, which is the same position `Choice` was in until three screens adopted it in the same
session — the difference is that those three already existed.

One incident worth keeping: the styleguide threw `ReferenceError: ValueCard is not defined` on a
hot update while every test and the typecheck passed. A full reload cleared it. Stale Vite HMR
state, not a defect — but it is indistinguishable from a real import bug for the ten seconds before
you reload, and it is worth knowing that this page's size makes it a repeat visitor.

---

## The StrictMode double-fire becomes a hook, and the guard is verified by breaking it

The third and last item gated on Spec 003. The confirm-email race was fixed on 2026-08-06 in the
one screen it was found on; what stayed open was the *shape*. Any effect performing a single-use or
rotating-token mutation carries it latent, and Spec 003 adds screens, which add effects.

`useOncePerKey` in `src/lib/` now owns the guarantee, and `ConfirmEmail.tsx` is its first caller —
that screen dropped from ~45 lines of effect and three `useState`s to one hook call and a status
mapping.

### The name the open item suggested would have been the wrong one

The item said *"worth a shared `useOnce` or a lint rule"*, and `useOnce` is precisely the mental
model that produces the worse bug. The same entry says so two paragraphs earlier: a boolean "have I
already run" guard strands the only live request on the first, unmounted run — whose cleanup has
already set its cancelled flag — so the answer arrives, is discarded, and the page waits on a
skeleton **forever**. That is not an intermittent wrong message; it never finishes.

So the hook is keyed on the token and holds the **promise**, not a boolean, and it is named for the
guarantee it actually makes. A note suggesting a name is not a design, and this is the second time
in this session that acting on a carried item meant partly disagreeing with how it was written down.

### What was deliberately *not* unified

`api.ts` already has `refreshInFlight`, which looks like the same thing and is not. `refresh()`
clears its in-flight promise in a `finally`, so it deduplicates *concurrent* callers and allows a
later refresh to run again — the access token has to be renewable more than once. The hook never
clears its entry: a consumed token must not be redeemed later at any distance.

**Single-flight and once-per-key are different guarantees.** Merging them behind a mode flag would
produce a helper that is a lie in one of its two modes, so they stay separate and the hook's header
says why — because "these two look identical, unify them" is exactly the plausible-looking change
someone makes next.

### Verified by mutation, not by watching it go green

The eight new tests were checked by replacing the keyed promise with the boolean guard. Two fail —
`requests once across the StrictMode double mount` and `reports the result even though the first run
was cancelled` — and both fail by **hanging on `working`** rather than by reporting a wrong value,
which is the exact signature of the regression. A guard that cannot be shown to fail is worse than
none, because it gets trusted; this file has recorded that twice before, for the contrast gate and
the metrics-emission guard.

Note what a call-count-only suite would have done here: the boolean guard *does* make exactly one
request. It would have passed, and shipped a page that never finishes loading.

### Verified in a browser, on a real single-use token

Registered `once-per-key@example.com`, took the token from Mailpit, opened the link in the dev
build — which runs under `<StrictMode>`, so the race is live. The screen showed **"Email confirmed.
Your account is active."** The network panel shows **one** `POST /api/v1/auth/confirm-email → 200`,
where the bug produced two, a 200 and a 400. The server log shows the matching single 200 and **no
`one_time_token_rejected`**, which is the line that sat between them in the original diagnosis.

### Numbers

**558 tests** in 23 files (550 → 558, +8 in a new `use-once-per-key.test.tsx`). Coverage **95.85%**;
`useOncePerKey.ts` at 97.14%. typecheck clean, eslint 0 errors and the same 8 pre-existing warnings,
`check-direction` clean over 22 stylesheets.

The screen-level test in `auth.test.tsx` stays. It is the one that caught the bug, it still passes
unchanged through the refactor, and it proves the wiring the hook's own tests cannot see.

---

## The review of the three gated items, and a severity call that was wrong

The work above was committed and then read back against the clean-code guard. Three findings
survived, all three are fixed, and the most interesting outcome is that **the finding rated
Critical was not Critical** — which took driving a real browser to establish, and is the same
lesson this file has recorded twice before from the other direction.

### `useOncePerKey` did not hold the guarantee in its own name

The docstring said *"Runs `request(key)` at most once for each distinct key"*. The ref was one
`{ key, result }` slot, evicted whenever the key changed, so leaving a key and returning to it
requested it again — once per *current* key. Measured: three calls for two keys.

Fixed with a `Map`, which is what "per key" needs to be expressible at all. The map is
per-hook-instance and never cleared. Module-level was considered and rejected: a global cache
keyed on a bare string lets two unrelated callers sharing a key — `"1"`, a page number, an id —
silently receive each other's answer, which is a quieter bug than the one being closed.

### The part the review got wrong, and how it was caught

The review rated this **Critical** on a reproduction: a synthetic navigator driving
`ConfirmEmail` from token A to token B and back re-redeemed A and rendered *"That link did not
work"* over an account confirmed seconds earlier. The reproduction is real. The severity was not.

Driving it in Chrome against the live API showed why. A user reaches a confirmation link by
clicking it in an email client — a **full document load**, not a client-side route change. So
the app remounts, the map starts empty, and pressing Back re-requests regardless of this fix.
The server log for the walkthrough is `200`, `200`, `400`: two clean confirmations and one spent
token on the way back. The map changes nothing about that path, because the path never had a
mounted component to remember anything.

What the fix actually buys is the hook's *stated contract* for callers that navigate in-app —
which the single caller does not do today and which Spec 003's detail screens, keyed on an id
the user moves between and returns to, will. That is worth having and is not what the review
said it was.

Two things worth separating, because the review ran them together. The original bug **lied**: it
reported failure on a link's first use, while the account was being confirmed, and the log
carried a 200 and a 400 for one action. The Back case **tells the truth** — that token is spent —
just unhelpfully, since the account behind it is already active. A screen that recognised "you
have already confirmed this" would be an improvement, and it is a different piece of work from
the race that started all this.

**A reproduction proves reachability in the harness it ran in, not in the product.** The
harness here was a component written to make the navigation happen. That is the mirror image of
the entry above about a browser walkthrough finding four defects no gate could see: the browser
is what settles this in both directions, and this time it settled it *against* the finding.

### The value card announced its selection to nobody

`aria-selected` on an `<article>` — valid on `Table`'s `role="row"`, which is where it was
copied from, and not allowed on `article`. axe reports `aria-allowed-attr (critical)`. It is now
`aria-current`, and the visual treatment never moved: it hangs off `data-selected`, which is why
correcting the ARIA attribute changed no rule.

The gate hole is the real finding. `a11y.test.tsx` scanned nine **production screens**, and this
card has no production caller — the finding-detail screen is Spec 006. A primitive built ahead of
its caller sat outside the sweep entirely, and stayed outside for exactly as long as it went
unused, which is precisely when nobody is looking at it. `/_styleguide` is the tenth surface now.
It passes clean in all four presentations, and restoring `aria-selected` fails it — the check is
real, not merely present.

This spec is *obliged* to build primitives ahead of callers; the contract names them. So "gates
only cover shipped pages" was never a small gap here, and it would have swallowed the next one
the same way.

### Verified by breaking it, in both directions

Neither fix was accepted on a green run. The single-slot behaviour was restored precisely — a map
holding at most one entry — and it fails **exactly three** tests: the two returned-to-key tests
in `use-once-per-key.test.tsx` and `does not redeem a token again when Back returns to it` in
`auth.test.tsx`. The other nineteen pass. That number is the finding: the suite that shipped
covered the mount lifecycle thoroughly and the key lifecycle barely, **because the bug it was
extracted from was a mount bug**. A suite shaped by one incident tests the incident, not the
contract.

A first mutation attempt was thrown away for being too strong — clearing the map on every effect
run also broke StrictMode dedup, so it failed six tests and would have "proved" the new ones
caught something they do not. A mutation that breaks more than the bug did is not a
demonstration.

### Also fixed

The render-phase `latestRequest.current = request` moved into an effect. React forbids mutating a
ref while rendering, and it was the only such write in the codebase — the other four are all in
handlers or effects. Nil impact today, in the one module whose whole purpose is correctness under
StrictMode.

`resendConfirmation` had no `.catch`, so a 429 or a transport failure was an unhandled rejection
and the button appeared to do nothing. Pre-existing, not from this work. It now matches
`ResetPassword`'s form, which had already met the same problem and written down why swallowing is
the deliberate half of refusing to be an enumeration oracle.

### Numbers

**565 tests** in 23 files (558 → 565: +2 on the hook, +1 screen-level, +4 from the styleguide
joining the a11y matrix). Coverage **95.79%**, down 0.06 from 95.85% and above the 95.53%
baseline. `useOncePerKey.ts` 97.43%, `ValueCard.tsx` 98.63%, `Choice.tsx` 99.17%. typecheck
clean, eslint 0 errors and the same 8 pre-existing warnings, `check-direction` clean over 22
stylesheets. Backend untouched.

Driven in Chrome against the live API and Mailpit: two accounts registered, both confirmed from
real single-use tokens, **one `POST /confirm-email → 200` each** and no
`one_time_token_rejected` — the original StrictMode race does not reproduce.

---

## Spec 003 opens: the specification that carries Principle II

`specs/003-target-management/spec.md` is written, on branch `003-target-management`. Five user
stories, 27 functional requirements, ten success criteria, and — deliberately — three open
questions that are *not* answered in it.

### What this spec actually is

`plan.md` describes Phase 3 as seven CRUD-shaped features: add domain, add IP, add range, edit,
delete, validation, metadata. Read that way it is a form and a table.

It is not. This is the first specification in which a tenant tells the platform what it intends to
attack, which makes it the one that carries **Principle II (Authorized-Use Reconnaissance)** — the
constitution's only NON-NEGOTIABLE principle besides test-first for auth. The deliverable is a
defensible record of who claimed the right to scan what, on what evidence, and the validation that
makes a target safe to hand to the Spec 004 engine.

### The distinction the whole spec hangs on

**An attestation is a claim; a verification is a proof.** They are separated everywhere in the
document, including in a table in the overview, because collapsing them produces the exact failure
Principle II exists to prevent: a checkbox authorizing live traffic against infrastructure the
tenant does not control. Attestation gates *creation* (FR-002). Verification gates *traffic*
(FR-014 to FR-019). One is user-supplied, one is not.

Spec 002's handoff already assigned both steps here by name — "Targets | Where the authorization
attestation and ownership-verification steps will live (CR-Scanning) | Spec 003" — so verification
ships in this spec rather than in the scan engine that needs it. Spec 004 inherits a gate instead
of building one.

### The denylist is specified here and enforced somewhere else, on purpose

The constitution puts the reserved/critical-infrastructure denylist "at the scan-dispatch layer"
and makes it non-overridable. This spec applies it at creation too — but CR-Scanning states
explicitly that creation-time validation is **not** the enforcement point, and that Spec 004 must
re-apply it. Two reasons, both written into the spec so the next reader cannot mistake convenience
for control: a name that validates today can resolve into reserved space tomorrow, and a
non-overridable control cannot live only in the layer the user is talking to.

`internal.example.com` resolving to `10.0.0.5` is in the edge-case list for exactly this reason. It
passes every name check this spec can perform.

### Three questions left open rather than defaulted, and ruled the same day

The template allows informed guesses and caps clarifications at three. These three got no guess,
because each had multiple defensible readings whose implications diverge sharply. All three were
ruled by the product owner on 2026-08-07.

**D1 — a verified apex authorizes its subdomains, and discovered hosts become derived targets.**
Spec 005's pipeline opens with `subfinder`, whose entire job is producing hostnames nobody added.
Verifying each host individually is the strictest reading of Principle II and unworkable at volume;
the ruling keeps one proof per zone but records a per-host audit trail, so "what was scanned and
under whose authorization" is answerable per host.

**D3 — exclusions are built now.** Ruled together with D1 and for D1's sake: a verified apex now
authorizes hosts nobody has seen, so without exclusions that authorization could not be narrowed at
all. The first host Spec 005 discovered under a partially-authorized domain would be scannable with
no way to say no. Real authorizations are written as inclusions *and* exclusions.

**D2 — IP and range targets are scannable on attestation alone, and this is a recorded exception to
Principle II.** DNS TXT and HTTP file challenges do not exist for a bare netblock. Three
alternatives were offered — RDAP/WHOIS abuse-contact challenge, reverse-DNS PTR challenge, manual
operator review — and set aside. The spec does not dress this as a design choice: Principle II
requires verification to gate traffic-generating scans, it is NON-NEGOTIABLE, and the constitution
says such principles "are resolved, not justified" and admit no Complexity Tracking exception.

So the specification states plainly that it is **knowingly non-compliant on that point**, lists the
compensating controls that remain (attestation record, creation-time rejection of non-routable
space, the range size cap, the non-overridable denylist re-applied at dispatch, worker rate limits,
exclusions, audit attribution), and says explicitly that those reduce blast radius and are not proof
of control. Closing it needs an amendment PR to the constitution or a later ruling supplying an
equivalent proof. It is carried as a **blocking item on the checklist**, not as a note.

Writing a known violation down as a violation is the point. The alternative — describing
attestation-only as "risk-tiered" or "pragmatic" — is how a non-negotiable principle quietly stops
being one, and this file already records two occasions where a gate nobody could see fail got
trusted anyway.

### What the two compatible rulings did to the eligibility answer

D1 and D3 together reshaped the thing Spec 004 actually consults. It began as a per-target flag:
*is this target scannable?* It is now FR-027 to FR-029 — **resolve an arbitrary candidate host
against the organization's stored scope**, combining inclusions, inheritance from a verified parent,
and exclusions, and state the reason when the answer is no.

That is a better shape and neither ruling asked for it directly. It falls out of the two together:
once a host can be authorized without being stored (D1) and denied without being stored (D3), a
lookup keyed on a target row cannot answer the question. Spec 005's discovery output can now be
evaluated without creating rows first, which is SC-008.

The reason field matters for the same argument the denylist entry makes: a dispatcher that records
only *that* it refused, and not *why*, produces an audit trail that cannot be reviewed.

### Two inherited design gaps, named before they get invented

Spec 002's handoff deferred three component gaps with the note that a target list would need them.
One — the checkbox/radio primitive — was closed 2026-08-06. The other two are still open and are
now due: **`Table` has no sort affordance** (FR-009 needs one) and **no pattern exists for a
collection larger than one screen** (FR-010 needs one). Both are recorded in the spec's Assumptions
and in the checklist notes, with the instruction that they be contracted at the plan gate rather
than invented during implementation.

This is the deferral working as intended. Spec 002 wrote down what its own shipped screens were too
small to force, and named the spec that would force it. That note is what makes these two gaps a
scheduled decision now instead of an ad-hoc invention in three weeks.

`ValueCard` — carried in the open items below as a primitive with no production caller — gets its
first one here (FR-013).

### Status

Specification only. No plan, no tasks, no code. Six user stories, **37 functional requirements**
(27 before the rulings), twelve success criteria. The quality checklist passes all sixteen items and
four of five constitution-alignment rows; **the fifth is the D2 exception, carried as a blocking
item**. Next is `/speckit-plan`, which must not wave that item through.

---

## The plan gate fails, on purpose, and four things the interpreter said that memory would not have

`/speckit-plan` ran for Spec 003. Five artifacts: `plan.md`, `research.md`, `data-model.md`,
`contracts/` (three files), `quickstart.md`. **Constitution Check: 5 PASS, 2 N/A, 1 FAIL.**

### The empty Complexity Tracking table is the entry

Gate II fails on D2. The obvious move — and the one the template invites — is a Complexity Tracking
row: *violation, why needed, simpler alternative rejected because*. The plan leaves that table
**empty** and says why in the space where the row would have gone.

A NON-NEGOTIABLE principle that appears in Complexity Tracking has been converted from a blocker
into a justification. It reads as handled. Every later reviewer sees a table entry, which is what a
resolved thing looks like, and the gate has been laundered rather than failed. The constitution
anticipates exactly this — "resolved, not justified" — and the only way to honour that in an
artifact whose main affordance is a justification table is to refuse to use it.

### The failure is narrower than the spec, which is worth knowing before panicking

Enumerating what Gate II actually blocks turned up: almost nothing. Domain targets end to end,
exclusions, the list, lifecycle, audit, and the resolver itself are all unblocked, because none of
them depends on D2. **Only "an address target reports scan-eligible" is blocked.**

So the plan builds that path returning `address_target_unverifiable`, behind one branch in
`eligibility.py`, with a test on each side. Closing the gate becomes a reviewable one-line change
instead of an archaeology exercise. The whole spec stays buildable while the violation stays a
violation — which is a better outcome than either shipping it or stopping.

### R7 found the exception could be smaller than the ruling assumed

Designing the domain verification model made the challenge/attempt tables **method-agnostic**:
a method, an expected value, an expiry, an outcome, an evidence field. Three of the four D2
alternatives reuse that almost entirely, and the reverse-DNS PTR proof is nearly free once the DNS
checker exists in Phase E.

That opens an option D2 did not have when it was ruled: **PTR where the provider delegates reverse
DNS, attestation-only where it does not** — shrinking the constitutional exception from *all*
address targets to *those whose provider withholds it*. The estimate changed because the design
happened, which is the argument for planning before amending governance.

### Four things measured, three of which contradict the obvious code

Run in the project's own venv rather than recalled, and each one is a defect the plan now prevents:

| Measured | The trap |
|---|---|
| `100.64.0.1` has `is_private=False` | `if addr.is_private: reject` lets **carrier-grade NAT** through |
| `224.0.0.1` and `ff02::1` have `is_global=True` | `if not addr.is_global: reject` **accepts multicast** — a target that makes a scanner spray a segment |
| `203.0.112.0/23` has `is_global=True` and contains all of TEST-NET-3 | Network flags describe the network's **own address, not its contents**. FR-005 requires refusing partial overlap, and the flag check passes precisely the partial case |
| 1,024 IPv6 addresses is a `/118` | The spec's IPv6 cap, read literally, **excluded every real netblock** |

The third is the one worth remembering. It is invisible to a test suite that tries a fully-reserved
range and a fully-public range, which is the suite anyone would write. The fix is `overlaps()`
against an explicit table; the gate is that a **straddling** range is a named test.

The first two are the reason `validation.py` holds an ordered category table rather than a boolean.
One flag cannot both decide and explain, and FR-007 requires the explanation.

### Two spec corrections, applied rather than raised

Both were demonstrable errors, so the careful-colleague reading is to fix them and say so:

**User Story 6's example was `203.0.113.0/24`** — TEST-NET-3, which this feature is required to
refuse. The spec's own example failed the spec's own rule. Neither half was wrong in isolation: the
range is what documentation ranges are for, and refusing it is what the validator is for. Every
RFC 5737 / RFC 3849 range is non-routable, so **a valid-target example cannot be written with a
documentation range at all** — the story now carries no literal and a note explaining why. The
implementation consequence is real: the obvious happy-path fixture is the one everybody reaches
for, and it fails, and the tempting repair is to weaken the validator.

**The IPv6 cap** now caps by prefix length and states that IPv6 ranges are containment tests, never
enumerations. The cap exists to bound scan volume; volume comes from enumeration; IPv6 `/64` cannot
be enumerated by anybody. An address-count cap was answering a question IPv6 does not pose.

### The pattern that got decided by the backend

`contracts/component-states.md` settles the two gaps Spec 002 deferred and named this spec for.
Sortable columns went as expected — a `<button>` inside the `<th>`, `aria-sort` on the `<th>`
because that is the only element it is valid on, checked by the axe sweep rather than by inspection,
since `ValueCard` already shipped one invalid ARIA attribute copied from a context where it was
legal.

The large-collection pattern was decided somewhere unexpected: `pagination.py` exposes `next_cursor`
and nothing else, deliberately, because offset pagination lets a concurrent insert shift every later
row. **Numbered pages are therefore not implementable without giving up FR-017's no-repeat
guarantee.** So the component is "Load more" — not as a style preference but because the contract
forecloses the alternative. Worth recording as the direction that argument ran: the component
followed the contract instead of the contract bending toward a familiar component.

### Status

Design artifacts only. No tasks, no code. Next is `/speckit-tasks` — and the D2 item travels with
it. The quickstart's Definition of Done makes that explicit at item 15: if Gate II is still open at
the close of this spec, the honest outcome is that it is **recorded as open**, not that the
checklist quietly completes. A blocking item that vanishes without a resolution is the failure this
file already recorded once for a skipped test nobody re-read.

---

## The gate was right about the wrong thing: Principle II is amended

Gate II failed. The failure was correct, it was carried honestly rather than laundered, and then it
was examined — at which point it turned out to be **a product assumption inside the constitution**,
not a defect in Spec 003. Principle II is now **v1.1.0**.

### What the product had said all along

`PRODUCT.md` defines both primary users as *"offensive-security practitioners working **outward** at
infrastructure they have been **authorized to test**"*, and states the purpose as registering
"targets they are **authorized to test**". The word *own* appears nowhere in it. The success
criterion is even scope-shaped: "from *here is a scope* to defensible evidence".

Principle II v1.0.0 required **ownership** verification. That contradicted the document defining who
the product is for, and nobody noticed for nine days because nothing had yet tried to satisfy it.

### Why the ownership rule was actively harmful, not merely strict

A bug bounty program publishes a scope. The hunter is authorized by that program and is
**structurally incapable** of completing any ownership challenge — DNS, PTR, RDAP, HTTP file — because
they are not the owner. No amount of engineering fixes that; it is a category error.

Two consequences, one of which nobody had seen:

- The known one: address targets had no route to eligibility, which is what ruling D2 exempted.
- **The unseen one: a bug bounty *domain* could not be added at all.** D2 exempted addresses and
  left domains requiring DNS control. Every revision of this spec made the primary persona's most
  common target unusable, and the whole D2 debate missed it because the debate was framed around IP
  ranges.

A non-negotiable rule that the primary personas cannot satisfy does not get met. It gets worked
around. That is the failure mode this amendment prevents.

### The amendment makes the control stricter

The obvious risk in broadening a security principle is that "authorization verification" quietly
becomes attestation with extra steps — D2 wearing better clothes, and worse than D2 because D2 was
at least visibly an exception. Four clauses v1.0.0 did not have close that:

| Clause | What it prevents |
|---|---|
| **An attestation is never a basis** (FR-046) | The rename this amendment could have been |
| A grant authorizes only targets inside its **declared scope** | A grant that authorizes everything |
| Every basis **expires** and is revocable | An engagement that authorizes traffic forever |
| The denylist applies **regardless of basis** | A published scope unlocking reserved space |

The last one matters specifically here: third-party assets inside published bug bounty scopes —
shadow IT, shared hosting, SaaS subdomains — are a documented way to reach infrastructure whose
owner agreed to nothing. A program listing a shared range does not make it safe.

The minimum for a grant was ruled at **named scope + retained artifact**, plus the expiry the
principle now requires. `expires_at` is `NOT NULL` in the schema and `evidence_ref` is enforced by a
`CHECK` rather than a Pydantic validator — a validator can be bypassed by a future service path, a
constraint cannot.

### The process point, which is the part worth keeping

**Complexity Tracking stayed empty the whole way through.** The violation was never converted into a
justification row; it was carried as a failure until the assumption underneath it was fixed. Had it
been entered in that table at the plan gate — the template's most natural affordance — it would have
read as handled, a reviewer would have waved it through, and the product assumption would still be
sitting in the constitution today.

The gate did not catch a bug. It caught a wrong requirement, which is the more valuable thing and
only possible because the failure was left visible.

The amendment followed the constitution's own procedure: principle changed, rationale, migration
plan, maintainer approval, Sync Impact Report updated, and the two dependent templates
(`plan-template.md`, `spec-template.md`) realigned in the same change — the governance section
requires that last part and it is easy to skip.

**MINOR, not MAJOR**: no compliant code is invalidated. The set of things satisfying Principle II is
enlarged, not redefined; an ownership proof remains fully compliant, and no scan-dispatch code
exists yet.

### What it cost the spec

Seven user stories (was six), **46 functional requirements** (was 37), fifteen success criteria (was
twelve), eight tables (was six), 19 API operations (was 12 — and 22 after the cross-artifact analysis
below found the grant-exclusion routes missing). New: `authorization_grants`,
`grant_scope_entries`, and a nullable `authorization_grant_id` on `targets` with `ON DELETE
RESTRICT` — nulling it would leave a target that looks attested and is authorized by nothing, which
is the exact state FR-046 exists to make impossible.

The `attested` status is gone, replaced by `authorized`, and it is reachable by **any** target kind
— a program's scope names domains as often as ranges.

Three of the eight tables — `targets`, `grant_scope_entries`, `target_exclusions` — deliberately
share one column shape and one operator set, so the resolver's containment and ancestry logic is
written once and pointed at all three. That is what keeps the grant model from becoming a second
scope system running beside the first.

### The eligibility answer took its final shape

D1 and D3 had already made it a resolution rather than a lookup. D4 added the last piece: a
candidate's *authority* can come from a scope rather than a row, so **step 3 (is it in scope?) and
step 4 (is it authorized?) are separate steps on purpose**. Collapsing them is precisely how an
attestation quietly becomes a basis.

The `Decision` now carries `basis` and `basis_grant_id`, because v1.1.0 requires that *what
authorized this traffic* be answerable per dispatch rather than per tenant.

---

## The cross-artifact analysis, and what an amendment leaves behind

`/speckit-analyze` ran over spec, plan, tasks, data model, contracts, research and the checklist
before implementation began. **Zero critical issues, zero constitution violations** — the axis this
spec spent three entries getting right is the axis it is clean on. Eighteen findings, four of them
HIGH, and the interesting thing is that three of the four share one cause.

### D4 landed in the prose and not in the tables

The amendment was written into every artifact's *argument* and into none of their *inventories*.
`plan.md` still described `contracts/targets-api.md`, a file that no longer exists under that name;
annotated `spec.md` as "Six stories, 37 FRs, rulings D1–D3"; listed five model files with
`authorization_grant.py` and `derived_target.py` missing; said "nine audit actions" where the data
model says fourteen; and gated Phase B on "RLS forced on all **five**" tables when there are eight.
Its Complexity Tracking note still called Gate II "an open blocking item" three sections below the
gate it marks PASS.

None of that would have failed a test. All of it would have been read by whoever implements this as
the current shape of the work. **A stale cross-reference that still resolves is worse than a broken
one** — the checklist's Notes cited FR-009, FR-010 and FR-013 for the sort affordance, the pagination
pattern and `ValueCard`, which were the right numbers before D1/D3/D4 renumbered the requirements and
now point at inheritance, derived targets and exclusion precedence instead. A reader following them
lands somewhere plausible and wrong.

### Labels were an entity in four documents and a column in none

The spec named **Label** a key entity, CR-Tenancy asserted label rows carry `organization_id`, SC-010
put labels in the cross-tenant matrix, and `openapi.yaml` accepted them on create, on patch, as a
filter and in the response. `data-model.md` has eight tables and not one of them stores a label.
`targets` carries `note` and stopped there. No task created the storage; T051 tested a filter over
data that had nowhere to live.

Resolved as a **column, not a ninth table**, which is the answer the data model's own test gives: a
label has no lifetime of its own and is queried by equality, where `target_exclusions` earns its
table by being queried by containment. `varchar(32)[]` with `cardinality(labels) <= 16` — and the
per-element bound is carried by the column type rather than a CHECK, so T017a inserts a
33-character label and expects the write to fail. FR-036 says the bounds live "at the storage layer";
that is only true once something has watched the storage layer refuse.

The honest consequence is written into the spec rather than papered over: labels are **not** rows, so
their tenant scoping is *inherited* from the target rather than declared, and FR-037 now says exactly
that instead of "scoped to the organization", which had implied a registry this spec never builds.

### One parameter, two meanings

`GET /targets?status=` enumerated `[active, retired, all]`. `Target.status` enumerates
`[unverified, verified, verification_failed, authorized, retired]`. Same name, different vocabulary,
and the collision made User Story 2's opening sentence — "filter to unverified domains" —
inexpressible against the contract that was supposed to serve it. It is now the five-value enum,
repeatable, with absent meaning *everything but retired*: FR-031's default exclusion falls out of
the filter rather than needing a second parameter to compete with it.

The spec had its own half of this: US2's acceptance scenario listed four statuses and omitted
`authorized` — the status D4 had just made the primary personas' normal case.

### The endpoints nobody wrote down

FR-043 gives a grant its own exclusions, so a bug bounty program's published out-of-scope list is one
edit rather than a transcription onto every target. It had a test (T098), an implementation task
(T100), a UI task (T103), a quickstart step, and a `GrantDetail.exclusions` array in the response —
and **no route to create or delete one**. Three operations added, 19 → 22.

FR-008 had the mirror-image gap: a test task for stripping schemes, ports, paths, credentials and
query strings, and no implementation task. Test-first would have caught that one loudly, which is
the system working; it is still a task that had to exist.

### What was left alone, deliberately

Two findings were not "fixed". The FR numbers run 001–026, then 038–046, then 027–037 — an artifact
of grants being added late — and renumbering 46 requirements across eight files to tidy the sequence
would invalidate every cross-reference in the repository for zero functional gain. That is precisely
the churn that produced the stale-reference finding above. And the D4 rationale genuinely is restated
in four places; the duplication is deliberate, and the entries above are what it costs. The fix for
that is not deleting three copies, it is knowing that four copies drift.

### Numbers

Seven tasks added (T011a, T017a, T052a, T053a, T073a, T092a, T109a), taking 132 → 139, all suffixed
rather than renumbered so no existing reference moved. Three API operations added, 19 → 22, of which
20 are id-addressed and therefore owed a cross-tenant test. Three new `ValidationProblem` rules —
`exclusion_outside_grant_scope`, `label_count_exceeded`, `label_too_long` — bringing the enum to 33,
every one of which T127 now checks is reachable from *some* endpoint, because a rule defined and
reachable from nowhere is an error message no user can ever be shown. **Requirement coverage 45/46 →
46/46.** Nothing was implemented; every change is to a specification artifact, and the code this
describes still does not exist.

---

## Spec 003 Phase 1: the baseline, and the example that cannot be used

T001–T005. Dependencies, configuration, a pinned Public Suffix List, the test factories, and the
number Phase 10 will be measured against. **First code of Spec 003** — though "code" overstates it:
one empty package, one data file, seven settings and a block of fixtures. No behaviour yet.

### The baseline, measured before the edits rather than after

T005 asks for a pre-change number, so both suites were run before anything was touched. Both green,
both unpiped — `npm run test:coverage | tail` returns `tail`'s status, which is how a red run once
read as a green one here.

| | Tests | Coverage | Exit |
|---|---|---|---|
| Backend | **603 passed**, 0 failed, 0 skipped | **94.39%** (2,423 statements, 107 missed) | 0 |
| Frontend | **565 passed** in 23 files | **95.79%** lines · 89.17% branch · 92.27% functions | 0 |

Two honest footnotes. First, `src/services/targets/__init__.py` was created while the backend run
was in flight and appears in its coverage table; it holds zero statements, so the 94.39% is
unaffected, but the file is not strictly pre-change. Second, **94.39% is the local figure and CI
last measured 87.10%** — the seven-point gap this file already documents. The Phase 10 delta has to
be read on one instrument or the other, never one against the other, and the CI number is the one
that counts.

### `münchen.example` is a name FR-003 requires refusing

The IDN round-trip is illustrated with `münchen.example` ≡ `xn--mnchen-3ya.example` in four places:
quickstart Scenario 3, research R1, the spec's Edge Cases, and T006 itself. FR-003 refuses
reserved-use names and lists **`.example`** among them — in the same sentence T006 quotes.

So the canonical example of a name that must round-trip is a name that must be refused, and T006 is
written to assert both. This is R9's trap one layer up: there, the obvious fixture for "a valid
CIDR" was a documentation range the validator has to reject; here, the obvious fixture for "a valid
IDN" is a reserved-use name the validator has to reject. Both are cases where *the examples are
reserved for being examples*, which is exactly what makes them non-examples for a validator.

Measured, not assumed — the pinned list answers `publicsuffix('xn--mnchen-3ya.example') = 'example'`
via the PSL's wildcard default rule, so it is not the public-suffix check that would catch it; it is
the reserved-use check, and only if that check is written to the spec.

**Flagged, not fixed.** R8 and R9 set the precedent: a correction to an example in the specification
is the product owner's edit, not the implementer's. `tests/conftest.py` carries a routable pair
instead — `münchen-fixture.com` ≡ `xn--mnchen-fixture-gsb.com`, verified through `idna` UTS-46 — and
a comment saying which constant to change if the ruling goes the other way. Added to Open items.

### The PSL is vendored byte-identical, and the header lives beside it

T003 asked for a snapshot "with a header recording its date and the refresh procedure". The header
is in `data/README.md` rather than prepended to the file, which is the one place this departs from
the task's literal wording. The reason: a pin is only checkable if the bytes are the upstream bytes.
With the file untouched, `sha256sum` settles what it is — `084a5674…`, upstream VERSION
`2026-07-25_14-20-03_UTC`, COMMIT `e1b8015c` — and with a local preamble it would settle nothing.
Upstream carries its own `// VERSION:` line in the first ten lines anyway, so the date is recorded
inside the snapshot as well as beside it.

The bundled copy inside `publicsuffixlist` is deliberately *not* the one used. That copy moves
whenever the dependency is upgraded, which would make a validation boundary shift as a side effect
of an unrelated version bump. The library is the parser; the vendored file is the data. Both were
proved to work together before the phase closed — the list loads from disk and answers
`is_public('co.uk') = True`, `is_public('example.com') = False`.

The wheel was built and inspected to confirm `public_suffix_list.dat` actually ships inside it.
A data file that exists in the repository and not in the image is the same outage as a runtime
fetch that fails, arriving at the same moment.

**And the pin nearly failed at the version-control layer**, which is where it was caught — at
`git add`, not at design time. This repository has `core.autocrlf=true`, so Git would have rewritten
the snapshot to CRLF on every Windows checkout: the same commit would hash to the documented
`084a5674…` on Linux CI and to something else on a developer machine. The README would have been
correct in exactly one environment, which is the failure this whole vendoring exercise exists to
avoid. A `.gitattributes` marking the file `-text` closes it, and `git check-attr` confirms the
attribute lands. It is the first entry in that file — the repository had none.

### The attestation wording now exists, and it is a product decision

FR-002 stores the statement verbatim, so something had to *be* the statement. It is in `Settings`
(deployment-visible, not buried in a template) at version `2026-08-09`, and it names both bases the
amended Principle II recognises — ownership *or* a named engagement or published program scope —
because a wording that only mentions ownership would contradict the constitution this spec spent
three entries amending. **The text is a first draft and the product owner's to rule on.** A
`field_validator` refuses an empty one at startup, since an empty statement fails nowhere else:
creation still succeeds and every target from then on carries an attestation that says nothing.

**Phase 1 grew one test file that no task asked for**, and the reason is worth recording because it
is this file's own argument turned on the work being done. The first post-change run came back at
94.31% against a 94.39% baseline, and the missing lines were the guard just added — the validator
that refuses an empty attestation statement had never been watched refuse anything, which is the
exact standard T017a sets for the label bound. `tests/unit/test_target_policy_settings.py` closes
it: the empty statement, the out-of-range IPv6 prefix, the zero cap, and the defaults themselves.
Eleven tests, no container. Writing the guard and leaving it unexercised in the same commit that
quotes the principle would have been the more expensive kind of inconsistency.

Two settings carry a research finding in their defaults rather than in a comment nobody reads:
`target_ipv6_min_prefix_length` (/32, because R8 measured that the address-count cap admits only
/118 and narrower — excluding every real allocation) and `target_ipv4_range_max_addresses` (1,024,
where the count is doing real work because IPv4 ranges are swept and IPv6 ranges are not).

### The local interpreter is not the constitution's interpreter

Noticed while running the fixtures: `backend/.venv` is **Python 3.14.2**, created 2026-07-29. The
constitution says Python 3.12, `pyproject.toml` says `>=3.12`, and `ci.yml` pins **no Python version
at all** — it has no `setup-python` step, so `uv sync` on the runner resolves whatever it likes
inside that floor. Nothing is broken and every gate is green on both, but "runs identically in dev,
CI, and production" is currently unenforced for the interpreter itself, which is the one dependency
the lockfile cannot pin. Carried to Open items rather than fixed here — it is a CI change, and
Phase 1 is not where it belongs.

### Gates after the change

**614 backend tests pass, 0 failed, coverage 94.42%** — above the 94.39% baseline, which is the
eleven new tests paying back the two lines the new guard added and a little more. `ruff check` clean
(134 files) · `ruff format --check` clean · `mypy --strict` clean (57 source files) ·
`pip-audit --strict` on the exported lockfile: **no known vulnerabilities**. Three
dependencies added and pinned — `idna` 3.18, `publicsuffixlist` 1.0.2.20260726, `dnspython` 2.8.0.
`idna` and `dnspython` were already resolvable transitively — through `httpx` and `email-validator`
respectively — so only `publicsuffixlist` is a genuinely new package. Declaring the other two
directly is the difference between using a library and relying on someone else's use of it: a
transitive dependency can vanish in a minor bump of the thing that pulled it in, and the import
that breaks would be ours.

**Phase 1 is 5/5. Phase 2 has not started** — validation core first, then schema, deliberately in
that order so a normalization decision is not discovered after a column already holds the other form.

---

## D5 and D6: the wording is fixed, and the example that could never pass

Both were ruled by the product owner on **2026-08-09**, the day the Phase 1 entry above flagged
them. Neither changes a requirement — D5 fixes wording the requirements had always assumed existed,
and D6 corrects an example that contradicted a rule. `spec.md`'s Resolved Decisions section now
carries both, so the reasoning survives the artifacts that prompted it.

### D6 — the example moved, the rule did not

The ruling on `münchen.example` was the narrow one, and the narrow one is right: **change the
example, keep the reserved-use rule.** `.example` stays on FR-003's refusal list; the IDN round-trip
is now illustrated with `münchen-fixture.com` ≡ `xn--mnchen-fixture-gsb.com` in all four places that
carried the contradiction — spec Edge Cases, quickstart Scenario 3, research R1, and T006 — plus
`spec.md` now records D6 with the reasoning, so the next reader does not have to re-derive why the
obvious example is the wrong one.

The old value did not simply disappear. It is now a **refusal fixture**: `münchen.example` and
`xn--mnchen-3ya.example` are both parametrized cases in the reserved-use test, which is the only
place the previous confusion can be permanently settled. An example that was wrong and was deleted
teaches nothing; an example that was wrong and is now asserted to be refused cannot come back.

### D5 — the attestation wording is a spec artifact now, and a test holds it there

The wording drafted in Phase 1 is ruled as-is and reproduced verbatim in `spec.md` under D5, with
`data-model.md` and `config.py` both pointing at it as the authority rather than each restating it.
FR-002 gained one sentence saying the wording is fixed by ruling.

The interesting part is the test. `test_the_attestation_statement_is_ruling_d5_verbatim` pins the
**entire string**, not a substring — deliberately the most brittle assertion in the backend. D5 says
the version must move whenever the text does, and nothing in the schema can enforce that: change the
text alone and every stored row stays accurate while every label on it silently becomes wrong. A
brittle test is the only place that failure can surface, so a wording change is *meant* to land here
and be updated on purpose. A second, non-brittle test asserts the property that survives rewording —
that the statement names both authorization bases — so a future rewrite still has to satisfy the
constitution and not merely match a string.

### Gates

Backend **615 tests pass, 0 failed**, coverage **94.42%** · `ruff check` and `ruff format --check`
clean (134 files) · `mypy --strict` clean (57 source files) · `pip-audit --strict` on the exported
lockfile reports no known vulnerabilities. Verified on this commit's tree with Phase 2's modules
moved aside, so the claim that these two commits are independently reviewable is measured rather
than asserted.

---

## The validation core the tests wrote twice

Phase 2, T006–T013: `denylist.py`, `validation.py`, and the two test modules that came before them.
Tests first was not a formality here — they were run, watched fail on `ModuleNotFoundError`, and
then caught two defects in the implementation that followed.

### The tests found two defects in the implementation, which is the whole reason for the order

Written first, run first, red for the right reason (`ModuleNotFoundError`), then implemented. Two
cases went red against the finished implementation, and neither was a test bug:

**A CIDR prefix is not a path.** `sanitize_value` refused `1.1.1.0/24` as
`value_carries_scheme_or_path` — the slash after the host looked exactly like `/admin`. The fix is
that the **caller's chosen kind decides what a slash means**, not the text: a range keeps its
prefix, and `example.com/24` submitted as a domain is still a path and still says so. Inferring it
from the shape of the value would have made a typed path plausible enough to store.

**`1.1.1.1` was accepted as a domain.** Digits are perfectly legal DNS labels, so an all-numeric
dotted quad satisfies every IDNA rule, is not a single label, is not a public suffix, and is not
reserved — it passed cleanly. Without an explicit check, the same value lands in
`normalized_value` or in `address` depending only on which kind the user picked, and FR-006's
duplicate detection can never see the two as related. **This one also changed a test**: it had
asserted `domain_single_label`, which was a guess made while writing the test and is a description
of neither problem. It now asserts `domain_malformed`, whose message can say *"add it as an address
target instead"*. The property under test never changed — the kind you choose is the kind that gets
validated — only the name of the reason.

### Containment and overlap are different answers, and both are needed

The denylist exposes three questions, not one. `203.0.113.0/24` **is** TEST-NET-3 and is refused as
`address_documentation`; `203.0.112.0/23` merely reaches into it and is refused as
`range_overlaps_reserved`. Quickstart Scenario 4 expects exactly that pair of rules, and collapsing
them to a single overlap answer would have made the first refusal true but unhelpful.

**The denylist runs before the size cap**, which is a decision that looks like ordering and is
really about which of two controls is speaking. `192.168.0.0/16` holds 65,536 addresses and is
private; reported by size first, the message tells a user to submit a smaller private block. The cap
is a capacity control and the denylist is a safety one, and the safety one has to answer first.

`.localhost` was added to the reserved-use suffixes beyond FR-003's literal list. FR-003 names
`localhost`, and a bare `localhost` is caught one rule earlier as a single label — which is what
quickstart Scenario 2 expects — so the suffix form is the same intent, and RFC 6761 agrees.

### T013: four mutations, each caught by a test named in the assertion

The mutation check is executable rather than a procedure in a comment. Each of the obvious wrong
implementations — `is_private` alone, `is_global` alone, network flags instead of `overlaps()`, and
the stdlib IDNA2003 codec instead of UTS-46 — is patched over the name the test module imported, and
the specific test that must catch it is invoked and asserted to go red.

Two details make it a real check rather than a ceremony. It patches the **test module's** binding,
not `validation`'s: the suite imported those names directly, so rebinding the source module would
leave every test calling the real implementation and every mutation would look survivable. And a
control case runs all four named tests **unmutated**, because a renamed or gutted test raises
`AttributeError`, which is also red — without the control, "the mutation was caught" and "the case
no longer exists" are the same result.

### Two conventions followed rather than bent

`TargetRefused` became `TargetRefusedError`: every exception in this codebase ends in `Error` and
there are no `N818` suppressions anywhere, so the lint was right and the name was wrong. It
deliberately does **not** derive from `api/errors.py`'s `AppError` — that module imports FastAPI and
Starlette, and the whole point of these two modules is that Spec 004's dispatcher can import them
with no web framework in scope. The mapping from `rule` to a problem response belongs at the API
boundary in Phase 3.

Two lint findings were suppressed at the line with a reason rather than by widening the `tests/**`
ignore list — `S104` for `"0.0.0.0"` as a refusal fixture and `RUF001` for a U+2010 hyphen where the
ambiguity *is* the case under test. Widening the ignore would have silenced a `# noqa: S104` already
carrying its own explanation in `test_error_leakage.py`, which is how a suppression stops being a
decision and becomes a default.

### A coverage number that was wrong, and how it was caught

The first full run after the validation core reported **93.27%**, down more than a point, with
`denylist.py` at an implausible 24% — the shape of a module imported but never called, which
contradicted `validation.py` sitting at 95% while calling into it on every path.

The cause was mine: the docstring of `denylist.py` was edited **while the suite was running**, so
coverage mapped line numbers recorded against the old file onto the new one and reported nonsense.
Re-run against a stable tree, the same suite gave **94.40%** and `denylist.py` **92%**. Worth
recording because the artifact was entirely plausible — a real regression looks exactly like that,
and the instinct to explain it away as "probably the edit" is right here and would be wrong most
other times. The check was to re-measure, not to reason.

The two genuinely uncovered lines it then exposed were the **backstops** — the flag check under the
table, which no test had ever fired because every non-global value in the suite was already in the
table. A backstop nobody has watched fire is the same thing T017a says about a bound nobody has
watched reject. They are now covered by 6to4, benchmarking and ORCHID space (`2002::1`,
`2001:2::1`, `2001:10::1`, `2002::/16`) — reserved, non-global, and deliberately absent from the
table, which is exactly the case the floor exists for.

### Gates

**748 backend tests pass, 0 failed, coverage 94.87%** — up from the 94.42% that closed Phase 1, and
**100% statement and branch coverage on both new modules**, measured on the unit tier alone.
`ruff check` clean (138 files) · `ruff format --check` clean · `mypy --strict` clean (59 source
files). 134 of those tests are new: **128** in the validation suite, **5** in the mutation check,
and one from splitting the attestation assertion into its brittle half and its durable half.

**Phase 2's validation core is 9/9 (T006–T013). The schema half — T014–T027 — and the resolver
skeleton — T028–T030 — have not been started**, so Phase 2 is 9 of 25 and no user story can open yet.

---

## The timing test was measuring the wrong two things

Assert the mechanism, not a proxy for it.

### The enumeration timing test compared a known address with a known address

`test_unknown_address_is_not_measurably_faster` failed once during the commit-1 verification, under
load, at a moment when nothing it covers had changed. The obvious repair — widen the tolerance until
it stops — weakens the guard until it catches nothing, so the property was moved to where it is
actually decided: **the unknown-address path performs a real Argon2 verification, against a hash
whose cost parameters equal a real user's.** That is deterministic, immune to load, and closes a
hole a call-count alone would leave, since keeping the call and making the hash cheap would pass one.

Writing that assertion immediately found something the clock never could. **The "unknown" address
was registered.** The file used one shared constant, `nobody-here@example.com`, and its own first
test *registers* that address — so every later test in the file, including the timing test whose
entire subject is the unknown-address path, was comparing a known address against another known
address. It had passed throughout, because the two paths it accidentally compared really are
identical. A wall-clock comparison of two identical paths cannot tell you that you are comparing two
identical paths. Each test now mints its own never-registered address.

**Then the mutation check said something worse about the old test.** Deleting the `verify_dummy`
call outright: the new mechanism test failed, and **the timing test passed**. At the suite's Argon2
parameters (`t=1`, `m=8 MiB`) the hash is small next to the database and audit work in the same
request, so removing it does not move the ratio. The test that existed to catch that regression
could not catch it. It is kept as end-to-end corroboration at production cost — interleaved sampling
so neither address is measured in a busier window, reduced by minimum because contention only ever
makes a sample slower — and it now **abstains** rather than failing when the machine is too noisy to
measure. In practice it runs when the file runs alone and abstains during a full-suite run on this
machine, which is the honest trade: it is no longer the guard, so a skip costs nothing.

**The mechanism test has no skip path of its own** and must never grow one — it is the enforcement.
The one way it can be skipped is the module-level Docker guard that skips every database-backed test
in the suite, which is a statement about the machine rather than about this assertion.

**749 backend tests pass, 0 failed** (was 748), coverage **94.87%**, `ruff` and `ruff format` clean
on 138 files, `mypy --strict` clean on 59.

---

## T014: the constraint that could not be true

The first attempt at `0008_targets` stopped before a line was written, because `data-model.md`
contradicted itself. The state machine promised *"retirement preserves the prior state so restore
returns a verified target to verified"*, while `ck_targets_verified_at_consistent` was an equality
that forced `verified_at` to NULL the moment status became `retired` — destroying the proof the
sentence above it promised to keep, with no column anywhere holding the interrupted state.

Ruled: add `retired_from_status`, keep `verified_at` and `authorization_grant_id` intact through
retirement, and make restore **conditional** — back to the previous state only while that basis is
still live, otherwise `unverified`. The downgrade is the safe direction and the reason the amendment
is not merely bookkeeping: a target must never return from retirement more trusted than time has
left it, which is what FR-024 and FR-041 mean by an expiring basis.

`ck_targets_authorized_has_grant` became an **implication rather than an equality** in the same
pass. An expired or revoked grant stays attached — it is the record of what authorized the traffic
already sent — so `unverified` with a grant attached is a legal row, and the constraint forbids only
the reverse: an `authorized` target with nothing backing it.

**Every comparison against the new nullable column is NULL-safe, and one test is the whole reason.**
A CHECK admits a row when it evaluates to UNKNOWN, so `retired_from_status <> 'verified'` on a live
target — where that column is NULL — passes the exact rows it was written to reject, and looks
identical to a constraint that worked. `test_an_unverified_target_may_not_carry_a_verification_
timestamp` is the discriminator: under `=`/`<>` it is admitted, under `IS DISTINCT FROM` it is
refused. The spelling is not style.

30 schema tests, written before the migration and watched fail against a database with no `targets`
table. Two of the early failures were the fixture's fault rather than the migration's —
`organizations` needs a `slug`, and its `owner_user_id` and `users.organization_id` reference each
other, so the owner id is minted before either row exists.

**T015 owns two things this revision could not**: `authorization_grant_id` and its CHECK, which
cannot exist before `authorization_grants` does. **T018 must also extend `TENANT_TABLES` in
`core/db.py`** — it is an explicit six-tuple, which is why adding `targets` without RLS does not
trip the startup assertion today, and exactly why it would go unnoticed.

**779 backend tests pass, 0 failed, 0 skipped** - the timing check measured cleanly on this run rather than abstaining - coverage **94.87%**, `ruff` and
`ruff format` clean on 140 files, `mypy --strict` clean on 59. Phase 2 is 10 of 25.

---

## T015: the second basis, and a constraint that trimmed less than it read as

`authorization_grants`, `grant_scope_entries`, `targets.authorization_grant_id` and
`ck_targets_authorized_has_grant` land in the same `0008_targets.py`. This is the schema half of
constitution v1.1.0 — the basis that lets a bug bounty hunter reach eligibility for a domain whose
DNS they will never control.

24 tests were written first and watched fail against a database with no `authorization_grants`
table. Adding `authorization_grant_id` to the shared target-insert helper made the *existing* 30 fail
too, which is the correct noise: the helper describes the post-T015 schema, and a fixture that still
described the old one would have hidden the column being missing.

### `btrim` trims spaces, and only spaces

`data-model.md` specified `ck_grants_evidence_present` as `length(btrim(evidence_ref)) > 0`.
Single-argument `btrim` removes **spaces** — not tabs, not newlines. So the constraint written to
enforce FR-040's "a grant without a retained artifact is not recordable" accepted `"\t"` as a
retained artifact.

`test_whitespace_is_not_evidence` was the only red test after the migration was written, and it was
red because the spec was wrong rather than because the migration was. The rule now names its
character set — `btrim(evidence_ref, E' \t\r\n')` — and `data-model.md` carries the correction and
the reason, because the next person to read that line will otherwise reintroduce the shorter
spelling as a tidy-up.

The general shape is the one this file keeps finding: a default that means less than it reads as. A
required field satisfiable by an invisible character is not a stricter validator away from being
correct — it is a bypass, and it was in the schema, where the argument for putting it there is
precisely that a schema holds for callers that never met a validator.

### A constraint the tables section did not list

`grant_scope_entries` was specified with three indexes and no CHECK. Its uniqueness index is
`(grant_id, kind, COALESCE(normalized_value, text(network)))`, and a row with *neither* value
COALESCEs to NULL — NULLs are distinct, so any number of valueless rows fit. They would sit in the
table looking like declared scope while authorizing nothing, and T077's `grant_scope_empty` refusal
would be defeated by scope that is present and empty rather than absent.

`ck_grant_scope_kind_value_consistent` is therefore added, mirroring `ck_targets_kind_value_
consistent` with the address folded into `network` — which is what `target_exclusions` was already
specified to do, under a line saying all three tables share one shape deliberately. The data model
asked for the shape and omitted one of its constraints; the tests asked for the row and found the
gap.

### The test that tells an implication from an equality

`ck_targets_authorized_has_grant` is one-directional: `authorized` requires a grant, but a target
whose grant has lapsed returns to `unverified` **with the grant still attached**, because that row is
the record of what authorized the traffic already sent. Written as an equality the constraint reads
almost the same and is wrong in the direction that erases history at the moment history becomes
interesting.

`test_a_lapsed_basis_keeps_its_grant_attached` is the discriminator — under an equality it fails,
under the implication it passes — and `test_retiring_an_authorized_target_cannot_launder_away_the_
grant` covers the other half, where `status` becomes `retired` and the authority moves into
`retired_from_status` where a constraint written only against `status` would never look.

### Still open, and now two tables larger

**T018 remains the gate.** `authorization_grants` and `grant_scope_entries` ship with **no
row-level security**, exactly as `targets` and `target_attestations` did from T014, and the startup
assertion says nothing about it because `TENANT_TABLES` in `core/db.py` is an explicit six-tuple.
That assertion fails *open* for anything it was not told about: a tenant table missing from the
tuple reports no problems, which is indistinguishable from a tenant table that is protected.

T018's task text now says so — applying `enable_tenant_rls` in the migration is half the task, and
the other half is the tuple. `tests/integration/test_migration_downgrade.py` keeps a second
hardcoded copy of the same six names, so the round-trip test would otherwise go on proving FORCE
survives for six tables while eight exist. Both copies move together or neither means anything.

**803 backend tests pass, 0 failed, 0 skipped**, coverage **94.87%** (unchanged — the migration adds
no `src/` lines), `ruff check` and `ruff format` clean on 140 files, `mypy --strict` clean on 59,
and `0008` round-trips through `downgrade base` with data present. Frontend gates were not run:
nothing under `frontend/` changed. Phase 2 is 11 of 25.

---

## T016: the index that cannot say what it means, and a test that passed on an empty answer

`target_exclusions`, `verification_challenges`, `verification_attempts` and `derived_targets` — the
last four of Spec 003's eight tables. 35 tests written first and watched fail against tables that
did not exist.

### The one-live-challenge index enforces less than its name

`data-model.md` specifies `ux_challenges_one_live` as `UNIQUE (target_id) WHERE consumed_at IS NULL
AND expires_at > now()`, and records — correctly — that this is **not creatable**, because `now()`
is not immutable and an index predicate must be. What is creatable drops the expiry half.

The consequence is not neutral, and it is the kind that surfaces in production rather than in
review: an **expired but unconsumed** challenge holds its target's slot indefinitely. A user whose
challenge timed out asks for a new one and the issuance fails with a duplicate-key error, which
reads like a bug in the button they just pressed. `test_an_expired_challenge_still_occupies_the_
slot` asserts exactly that behaviour, so the requirement it places on T068 — retire the stale row
before issuing — is written down as a passing test rather than as a hope that someone rereads the
data model.

Naming the index after the rule it *cannot* fully enforce is a hazard on its own. It stays, because
renaming it to match the weaker predicate would lose the link to the rule; the comment at the index
and the test carry the difference instead.

### Absence is the enforcement, and the first way of asserting it was empty

Two of these tables are defined by what they do not have. `verification_attempts` has no column a
token could be written to — the audit sanitizer and the log config enforce the same rule at call
sites, and only the missing column cannot be forgotten. `derived_targets` has no attestation
column, because a nullable one would eventually be filled in and inheritance would quietly stop
being the rule (FR-010).

Both assertions were first written against `information_schema.columns` on the application
connection, and both failed with *"table does not exist"* — because `information_schema` is
**filtered by privilege**. It shows a role only the columns it holds a grant on, and `recon_app`
holds none on these tables until T018. The failure was luck: the tests carried an `assert columns`
guard, so an empty column list failed loudly. Without that guard, `"token" not in columns` is
trivially true of the empty set, and both tests would have passed while asserting nothing — and
would have gone on passing after T018 granted privileges, for a different reason.

They now read `pg_attribute` on the owner connection. The general shape is worth keeping: **a
negative assertion is only as good as the proof that its source was non-empty.**

### Two more gaps in the tables, same class as T015's

`ux_exclusions_target_value` is specified over `target_id` alone, which leaves grant-level
exclusions unconstrained — a grant-level row carries NULL there, NULLs are distinct, and a
program's published out-of-scope list could be entered twice. FR-015 shows an exclusion count in
the list, so the duplicate reaches the user as a wrong number. `ux_exclusions_grant_value` is the
symmetric index.

`target_exclusions.created_by_user_id` was specified with no foreign key, while every other
`*_by_user_id` column in this schema references `users` with `RESTRICT`. Added. Both corrections
are in `data-model.md`.

### What CASCADE says about what a row is for

Exclusions cascade from both owners; a target's grant attachment is `RESTRICT`. That is not
inconsistency: an exclusion is a *narrowing* of something, meaningless once that something is gone,
while an attachment is the record of the authority a target still stands on and must not vanish
silently. Verification attempts survive their challenge (`SET NULL`) for the same reason — the
attempt is the evidence a rate limit fired or a proof failed, and cleaning up spent challenges must
not delete the history of what was tried against them.

### T018 is now the only thing between these tables and tenant isolation

All eight tables exist. **None of them has row-level security**, and `TENANT_TABLES` still names
six. That is the next task and it is a security gate, not bookkeeping: `assert_row_level_security()`
fails *open* for any table it was not told about, so a tenant table missing from that tuple is
indistinguishable at startup from one that is protected.

**838 backend tests pass, 0 failed, 0 skipped**, coverage **94.87%** (unchanged — no `src/` lines
added), `ruff` and `ruff format` clean on 140 files, `mypy --strict` clean on 59, and `0008`
round-trips through `downgrade base` with data present. Frontend untouched. Phase 2 is 12 of 25.

---

## T018 and T027: a gate that fails open, and the three lists that had already drifted

Row-level security now applies to all eight target-management tables, `TENANT_TABLES` names all
fourteen, and the startup assertion has been watched refuse each one of them.

### The shape of the bug this task existed to prevent

`assert_row_level_security()` reads `TENANT_TABLES`, queries `pg_class` for those names, and raises
if any is not `(enabled, forced)`. It is a good check with one property that undoes it: **it
inspects only what it is told about.** A tenant table missing from that tuple produces no row to
inspect, therefore no problem to report, therefore a green startup. The failure mode is not "the
check is wrong" — it is "the check is silent", and silence is what a passing gate looks like.

Between T014 and now, eight tenant tables existed with no RLS and the assertion said nothing, four
times over, across three commits. That was expected and sequenced. What would not have been
noticed is the ninth.

So the fix is not only "append eight names". `test_every_table_with_a_tenant_column_is_a_tenant_
table` derives the expected set from `pg_attribute` — every table in `public` carrying an
`organization_id` must appear in `TENANT_TABLES` — and fails with the missing names. The list is
still hand-written; it is simply no longer *trusted*. The next tenant table is covered whether or
not anyone remembers the tuple exists.

### Three copies of the same list, and only one was ever updated

- `src/core/db.py` — the real one, six names.
- `tests/integration/test_migration_downgrade.py` — its own six-name copy, which meant the round
  trip went on proving `FORCE` survives for six tables while eight more existed. Now **imported**.
- `tests/security/test_auth_role_scope.py::FORBIDDEN_TABLES` — the tables `recon_auth` must not be
  able to read. It never included the target tables, so nothing asserted that the pre-authentication
  role cannot read `verification_challenges`, which holds live proof-of-ownership tokens. Extended
  to all eight.

That last file had a second, quieter problem: its guard was `assert checked`, where `checked` is
the forbidden tables that actually exist. One surviving name kept it true, so a renamed or
misspelled table would have dropped out of the loop silently — and **a forbidden table nobody
probed reads exactly like one that refused the probe.** It now asserts every name was reached.

### The mutation is performed for real, on all fourteen tables

`test_the_gate_fails_when_force_is_removed` executes `ALTER TABLE … NO FORCE ROW LEVEL SECURITY`,
commits, asserts `assert_row_level_security()` raises naming that table, restores in a `finally`,
and then re-runs the check to prove the restore took. Doing this against the shared container is
safe for a reason worth stating, because it is also the reason `FORCE` matters: **`recon_app` is
not the owner of these tables, so removing `FORCE` changes nothing about what the application can
see.** It changes only what an owner connection sees — migrations, and anything that ever runs as
owner — which is precisely the hole the flag closes.

The complementary test matters as much: `test_the_gate_passes_against_the_real_schema` asserts the
check stays *quiet* when nothing is wrong. A guard that always fires is indistinguishable from a
guard that works, which is the argument `test_schema_guard.py` already makes about its own.

### Flags set is not rows filtered

`relrowsecurity` being true proves a flag, not that a policy compares the right column. So two
organizations are seeded with one row in each of the eight tables, and each is read back through
the **application role with a tenant context bound** — the path production uses. Each tenant sees
exactly its own row, an unscoped session sees zero rows *with both tenants' rows present*, and an
insert stamped with the other organization's id is refused by `WITH CHECK` rather than merely
hidden by `USING`. A `USING`-only policy hides other tenants on read and happily writes rows into
their organization, which is worse than a leak: the row is invisible to whoever created it and real
to whoever did not.

### Numbers

**885 backend tests pass, 0 failed, 0 skipped** (838 before; 47 new), coverage **95.00%**, up from
94.87% — the rise is the failure branch of `assert_row_level_security()`, which until now had never
been executed by anything. `ruff check`, `ruff format` clean on 140 files, `mypy --strict` clean on
59, `0008` round-trips through `downgrade base` with data present and all fourteen tables come back
forced. Frontend untouched. Phase 2 is 14 of 25.

---

## T017: the indexes are right, and the application cannot use half of them

Eight indexes across the three containment tables, plus `btree_gist`. The tests that were supposed
to confirm them found something else.

### An assertion that passed on the wrong plan

The first version asserted that each index's **name** appeared in the query plan. Every one of these
indexes leads with `organization_id`, so it can be chosen to satisfy the *tenant* predicate alone
while the operator it was built for is applied afterwards by scanning — a plan that names the index
and does none of the work it exists for. Two of the five specialised indexes passed on exactly that
plan.

They stopped passing when the seed grew from 601 rows to ~10,000, because at 10,000 rows a different
index was the cheaper way to satisfy the tenant predicate. That is the tell: **an assertion whose
result depends on table size was never testing what it claimed.** The fix was to assert on the
`Index Cond` line, which is the only line that says the index answered the operator.

### What that then exposed: `>>=` and `@>` are not leakproof

With the assertion sharpened, five containment tests failed against the application role and none
failed against the owner. The plans are unambiguous:

```text
owner      Index Scan using gix_targets_network   (cost=0.28..8.29)
             Index Cond: (organization_id = … AND (network)::inet >>= '45.1.7.9')
recon_app  Bitmap Heap Scan on targets            (cost=203.31..569.32)
             Filter: ((network)::inet >>= '45.1.7.9')
             ->  Bitmap Index Scan on ix_targets_org_normalized
```

A row-security policy contributes a *security* qual, and PostgreSQL will not evaluate a
non-leakproof expression ahead of one — a non-leakproof function could reveal a row the policy was
about to hide, through an error message or a side channel. An index condition is evaluated inside
the access method, ahead of everything, so a non-leakproof operator cannot become one while a policy
is in force. `pg_proc` settles it: `network_supeq` (`>>=`) and `arraycontains` (`@>`) are
`proleakproof = false`; `texteq` is **true**.

That last fact is why this was invisible. The three btree lookups — ancestry, grant scope, exclusion
by name — all use `=` on text, index perfectly under RLS, and look like proof the whole scheme
works. The half that does not work is the half FR-037 and the resolver's containment steps depend
on.

**So the indexes are correct and the application currently cannot use them for containment.** The
resolver's exclusion step (T101), range containment (T120) and the label filter (T053a) would each
scan every row in the organization. Three ways out, none of which belong inside an index task:
mark the two operators `LEAKPROOF` — one statement, and they genuinely raise nothing, but it is
superuser-only and cluster-wide, which makes it a security ruling; route containment through a
`SECURITY DEFINER` function taking the organization id explicitly, which restores the index and
reintroduces exactly one trusted code path that RLS exists to make unnecessary; or accept the scan
while organizations stay small, and measure. Recorded as **D7** in `tasks.md`, to be decided before
those three tasks.

The behaviour is pinned by `TestContainmentIsFilteredUnderRowLevelSecurity`, which asserts the
operators are not leakproof, that `texteq` is, and that the plans are filters. **If those tests
start failing, the limitation is gone** and the class says so in its own failure message.

### `btree_gist` is required, not preferred

Every GiST index here is multicolumn and leads with `organization_id`. Core PostgreSQL has no GiST
operator class for `uuid`, so without the extension the `CREATE INDEX` statements fail outright. It
is trusted from PostgreSQL 13 — a database owner can install it without superuser — and `0001`
already creates `citext`, so contrib was an established dependency rather than a new one.

### T017a, asserted on the connection that matters

The label bounds already had tests from T014, on the **owner** connection. T017a now runs the same
two writes through the application role with a tenant context bound, which is the connection a
request travels on and the one a future service path would use to route around a Pydantic
validator. A bound that held only for the superuser would satisfy the letter of "enforced in the
database, not only in the form" and none of its purpose.

### Numbers

**921 backend tests pass, 0 failed, 0 skipped** (885 before; 36 new), coverage **95.00%**,
unchanged — the migration adds no `src/` lines. `ruff check` and `ruff format` clean on 141 files,
`mypy --strict` clean on 59, and `0008` round-trips through `downgrade base` with data present,
dropping and recreating the extension with it. T018's RLS suite is untouched and green. Frontend
untouched. **Phase 2 is 16 of 25.** The schema is finished; what remains of Foundational is the ORM
models (T020–T024), the audit actions and sanitizer allowlist (T025), the org-scoped repository
(T026) and the fail-closed resolver skeleton (T028–T030). T019 is satisfied in substance — the
`downgrade()` path exists and the round trip has been run against a seeded database on every one of
the last four tasks — and is left unticked until someone confirms that is what it asked for.

---

## D7 ruled: the index comes back because the *policy* is constant, not because the role is privileged

T017 left a decision rather than a fix. This is the fix: migration `0009_resolver_functions`, four
`SECURITY DEFINER` functions, and a new role that cannot log in.

### The mechanism was measured before anything was written

The obvious reading of D7 is "SECURITY DEFINER bypasses RLS". It does not. RLS is evaluated against
the *current user*, which inside a definer function is the function's owner — and if that owner is
the table owner, `FORCE ROW LEVEL SECURITY` (which T018 asserts on all fourteen tables) applies to
it anyway. A definer function owned by the wrong role changes nothing at all.

Three plans, on the same 10,000-row fixture, settled it:

```text
A  role with a permissive `USING (true)` policy
     Index Scan using gix_targets_network   cost 8.29
       Index Cond: (organization_id = … AND network >>= …)
B  the *same role* with a tenant-shaped policy
     Bitmap Heap Scan                       cost 569.32
       Filter: (network >>= …)
D  recon_app today
     Seq Scan on targets, Rows Removed by Filter: 10000
```

A and B differ only in the policy's qual, so the index recovery comes from the qual being the
constant `true` — the planner folds it away, and with no security qual left there is nothing for a
non-leakproof operator to be ordered behind. **It is not a privilege effect.** That distinction is
what made it possible to solve this without `BYPASSRLS`, without touching `FORCE`, and without
marking a built-in function `LEAKPROOF` cluster-wide.

### What the decision actually costs, stated rather than buried

`recon_resolver` can read every row of four tables in every organization. That is real, and it is
the price. Four things confine it, and each is a test rather than a sentence:

- **`NOLOGIN`.** Nothing connects as it. It exists to own functions.
- **`SELECT` only, on four tables.** Not attestations, challenges, attempts or derived hosts — a
  challenge row holds a live proof-of-ownership token.
- **Four fixed `LANGUAGE sql` functions.** A SQL-language body *cannot* execute dynamic SQL; the
  feature does not exist in the language. `plpgsql` would have made this a code-review promise.
- **The caller cannot choose the tenant.** Each function takes an `organization_id` and returns
  nothing unless it equals the context bound on the connection. Without that line, `EXECUTE` would
  be a complete cross-tenant read — the function runs with rights over every organization and the
  caller supplies the organization.

`recon_app` gains exactly four `EXECUTE` grants and nothing else. Asserted, along with `FORCE` still
being set on all fourteen tables and the permissive policies naming `recon_resolver` and no one
else — a `USING (true)` policy that named `recon_app` would be ORed with the tenant policy and end
tenancy entirely, while every flag test stayed green.

### One privilege is taken and given back

`ALTER FUNCTION … OWNER TO` requires the incoming owner to hold `CREATE` on the function's schema.
So `0009` grants `CREATE ON SCHEMA public` to `recon_resolver`, creates and re-owns the four
functions, and revokes it — and a test asserts it did not survive, because a forgotten revoke leaves
the one role whose objects run with rights over every organization able to add objects to `public`.

### Two fixture bugs the tests caught, both mine

The address-containment test failed returning two rows. Correctly: the bulk `/24`s seeded for the
scan comparison span roughly `46.1–46.16`, and the address fixture sat at `46.2.0.7` — inside one of
them. The function was right and the fixture was asking a question with two true answers. Moved to
`46.40.0.7`.

The security fixture bound one parameter to both a `text` and a `cidr` column; asyncpg deduces a
type per placeholder and refused the ambiguity outright. Worth keeping in mind: it is a driver-level
error with no server-side equivalent, so it appears only in code that binds rather than interpolates.

### Numbers

**1037 backend tests pass, 0 failed, 0 skipped** (921 before; 116 new), coverage **95.33%**, up from
95.00% — `repositories/resolution.py` is at 100%. `ruff check` and `ruff format` clean on 145 files,
`mypy --strict` clean on 60, the security suite green at 205, and `0009` round-trips through
`downgrade base` with data present: the functions, policies, grants and role are all removed, which
`DROP ROLE` proves by refusing if anything still depends on it.

Measured on the 4,000-row fixture, through the real application role:

| path | rows discarded | execution |
|---|---|---|
| RLS, direct | 4,013 | 3.116 ms |
| D7 resolver | 0 | 1.136 ms |

The time is the less interesting half. The rows are the point: the direct path reads the tenant's
whole inventory and throws it away, so its cost is the organization's size; the resolver path seeks.

---

## The launcher that announced instead of checking, and the port that proved why

`scripts/dev.ps1` existed to start the stack: compose up, wait for postgres and redis,
migrate, launch uvicorn and vite in their own windows, print three URLs. It was rewritten to
**verify** each of those instead of announcing them. Five defects came out of that, and only
the first was visible by reading. The other four each needed a different branch to be taken —
which is the entry's real subject.

**It could not survive the case it was written for.** The readiness loop probed with
`docker compose exec ... 2>$null` inside a 30-attempt retry. Under Windows PowerShell 5.1 with
`$ErrorActionPreference = "Stop"`, stderr from a native command is wrapped in an ErrorRecord and
becomes a *terminating* error — so the first probe, the expected "service is not running" one,
threw and killed the run rather than retrying. The loop's whole purpose was to tolerate that
reading. Confirmed by executing it, not by inspection:

```
THREW: RemoteException: service "postgres" is not running
```

**It exited 0 whether or not anything came up.** `Start-Process` returns as soon as the child
is spawned; the script printed "Development environment is starting" and stopped. That is the
green-`pytest`-mistaken-for-a-green-pipeline mistake in launcher form, and it is worse here,
because the developer reads success and then debugs the *application* instead of the launcher.
Every stage now has a verdict and a stage that cannot prove itself fails the run.

**Then the environment supplied the reason it matters.** Port 8000 was already held — by
`alhuda-app`, an unrelated project's container, publishing `0.0.0.0:8000` and `[::]:8000`.
A published container port binds the IPv6 wildcard in dual-stack mode, so it answers
`127.0.0.1` too: `GET http://127.0.0.1:8000/health` returned a stranger's **404**. The old
script would have started uvicorn, printed `http://localhost:8000`, and exited 0.

This is not a new hazard. It is written down, in a comment, in `frontend/vite.config.ts:23` —
*"any other process holding IPv6 :8000 — a WSL port relay is the usual one — silently answers
the proxy instead of uvicorn, and the auth calls fail against a stranger's 404 rather than our
API."* The comment was right and had been right for weeks. Nothing acted on it, because a
comment is not a check. **A warning nobody owns stays a warning** — the same lesson SC-001 and
the missing pipeline each taught, arriving a third time in a new place.

So the check is now in the launcher, and it is deliberately not "is the port free". A free port
is not the requirement; *our service answering* is. Both HTTP probes assert the response
**body** — `/health` must return this service's payload — because "something replied" is exactly
the reading that made the 404 look like a working backend.

**Running it found the third defect, which reading it could not.** With `Set-StrictMode`,
`Get-PortHolders` returning an empty array is unrolled by PowerShell into `$null`, and
`$null.Count` is an error rather than a zero. The first run never reached that line: port 8000
was occupied, so it took the holder branch. The bug lived only on the free-port path — the
normal one. A script exercised once, on one branch, is not an exercised script.

**The fourth defect was in the verification itself, and it accused a working server.** With
8000 freed, the API verified and vite was started — and the UI check timed out after 120
seconds on *"not listening yet"*. Vite was serving the whole time. It had bound **`::1:5173`
and no IPv4 address at all**, because its default host is `localhost` and Windows resolves that
to IPv6 first; the probe was hard-coded to `127.0.0.1`, which cannot reach an IPv6-only
listener. A browser opening `http://localhost:5173` would have worked perfectly.

That is the same IPv4/IPv6 loopback split as the port-8000 hazard, arriving from the opposite
direction — and it is the more instructive failure of the two, because **a check that is wrong
about a working system is worse than no check**: it sends you to debug the wrong thing, with a
confident red result in hand. The frontend probes now try both loopback families and take the
first that answers. The API is still probed on `127.0.0.1` specifically, and that asymmetry is
deliberate: the API check must confirm the literal address the vite proxy targets, while the UI
check asks the different question of whether a browser can reach the page at all.

**The fifth surfaced only when restarting.** `Get-PortHolders` reported listeners whose owning
process had already exited — a socket still draining reads as a holder — so the script would
refuse to start over a port that was in fact free. That happens on every restart, because
restarting means killing the previous server first. Listeners with a dead owner are now skipped.

One incidental repair: the file is UTF-8 **with BOM**. PS 5.1 parses a BOM-less file as ANSI,
which mangled every em-dash and box-drawing character in the comments into syntax errors.

Verified end state — a clean `./scripts/dev.ps1` from nothing, exit 0, then re-probed
independently of the script's own opinion:

| stage | verdict |
|---|---|
| postgres, redis | `healthy`, via the healthchecks `docker-compose.yml` already declares |
| schema | `0009_resolver_functions (head)` |
| `/health`, `/ready` | 200 — `database`, `cache`, `schema_version` all ok |
| UI | app shell served on :5173 |
| UI → API | `/ready` **through the vite proxy** returns the same dependency report |

That last row is a check nothing else in the repo has. Everything above it can be green while
the browser still fails, because the browser reaches the API through that proxy and no other
gate uses it.

**What it cost to get there**: port 8000 had to be freed, which meant stopping an unrelated
project's container. The proxy target is still hard-coded — see the open item below — so the
full stack still requires 8000 to be free on the machine. That is the remaining defect, and it
is in `vite.config.ts`, not in the launcher.

---

## T019: the rollback was green because nobody had asked it anything

T019 reads "write the `downgrade()` path and verify it". The writing was already done —
`0008` and `0009` have had downgrade bodies since the revisions that introduced them, and
`test_migration_downgrade.py` has been running `downgrade base` then `upgrade head` and
passing throughout. The D7 entry above says so in as many words: *"T019 is satisfied in
substance — the `downgrade()` path exists and the round trip has been run against a seeded
database on every one of the last four tasks — and is left unticked until someone confirms
that is what it asked for."*

**Someone confirmed, and it was not.** The round trip had indeed been run against a seeded
database on every one of those four tasks. The seed contained no row of anything any of
those four tasks built. **It was the verification half that had quietly stopped being worth
anything**, in three separate ways — and the reason the claim above reads as true is that
each half of it *is* true, which is how a compound claim survives being checked in pieces.
The commit messages for T015, T016 and T017 each carry the same sentence in the same good
faith.

**The fixture had drifted out from under its own argument.** That module's docstring
explains at length why the database is seeded before the rollback: *"An empty schema drops
cleanly almost by definition. The failure this test exists to catch is the one that only
appears with rows present."* Its `seed()` wrote into `organizations`, `users`, `projects`
and `audit_entries` — the four tables Spec 001 shipped. `0008` then added eight more, and
the seed was not extended, so every run since T014 proved of the new schema precisely what
the docstring says proves nothing. The seed now writes a row into all eight, shaped for the
drop order rather than for realism: the grant is written first and the target carries it as
`authorized`, because `fk_targets_authorization_grant` is `ON DELETE RESTRICT` and a target
may not hold that status without one.

Worth stating the limit honestly, because this file is read for calibration: `0008`'s
downgrade is `DROP TABLE` throughout, and a dependent foreign key refuses a drop with or
without rows. **Seeding those eight buys less today than the docstring's paragraph implies.**
What it buys is that the fixture means what it says again, and that the next edit to a
downgrade body — the first one that deletes rather than drops — meets data on the first run
instead of in production.

**The second gap was a security object nothing was watching.** `existing_roles()` asked
PostgreSQL for two role names, spelled as literals in the query: `recon_app` and
`recon_auth`. D7 then added a third. `recon_resolver` owns four `SECURITY DEFINER`
functions and holds `SELECT` on four tables **in every organization** — and a role is not a
schema object. It is cluster-wide; it survives `DROP DATABASE`. A downgrade that leaves it
behind leaves that standing cross-organization read on a machine an operator believes they
rolled back, and the next `upgrade head` takes the `IF NOT EXISTS` branch and never mentions
it.

Proved rather than argued, by removing the `DROP ROLE` from `0009`'s downgrade and running
it: **the rollback still exited 0**, `0001` still dropped both of its roles, every existing
assertion still passed, and the role was still there. That is the whole point — nothing
downstream fails when this goes wrong, which is why it needed an assertion of its own rather
than a reader. The round trip now asserts all three roles are gone at base, and that the
four functions come back **owned by `recon_resolver`**. Ownership is the assertion that
matters: a `SECURITY DEFINER` function restored under the migration superuser answers every
query identically and does it with none of the four things D7 costed the decision against.

**The third was subtler and would have shown up as a wrong answer much later.** `0008`
creates six enum types and its downgrade drops them with `IF EXISTS`; the re-upgrade creates
them with SQLAlchemy's `checkfirst=True`. A type that survives a downgrade is therefore
*adopted* by the next upgrade rather than rebuilt — carrying whatever labels the old one had
into a schema that expects the new ones. A rollback that appears to have worked and did not.
Asserted at base, which is the only moment a survivor is visible.

**One comment was wrong about what it was doing.** The downgrade's
`DROP EXTENSION IF EXISTS btree_gist` carried the note *"`IF EXISTS` because a downgrade
must not fail on a database where an operator installed it first for something else"*.
`IF EXISTS` does the opposite: it guards the *absent* case, and an extension someone else
installed is exactly the one that exists, so it gets dropped — or, if their objects depend
on it, the un-CASCADEd drop is refused and the rollback will not run at all. `0001` carries
the same shape for `citext`, which makes this a repo-wide pattern rather than a T019 defect;
the comment is corrected to describe the real behaviour and the pattern is now an open item
rather than a silent rewrite of two migrations under a task about a third.

Verified end state — `tests/integration/test_migration_downgrade.py`, 2 passed, against a
dedicated container: `upgrade head` from empty, seed fourteen tables, `downgrade base`,
`upgrade head` again. Every tenant table returns with RLS **enabled and forced**, all three
roles return, and the four resolver functions return owned by `recon_resolver`.

---

## T020–T024: the models, and a registry that had described one table in six

Five model modules for the eight tables `0008` created. The work itself was mechanical —
the schema was already settled, and mapping it is transcription. Two things were not.

**One table had no owner.** T020 through T024 name a module for seven of the eight tables;
`target_attestations` appears in none of them. It is not a large omission and it would have
surfaced the first time anything tried to read an attestation, but the shape of it is worth
recording: the task list was written from the *design* document, where the attestation is
described inside the `targets` section, and a table that lives in a subsection of another
table's chapter is exactly the one a per-table task list misses. `TargetAttestation` is in
`models/target.py`, which is where it belongs on the merits too — created in the same
request, cascaded by the same delete.

**The model registry had not done its job since Spec 001.** `migrations/env.py` imports
`src.models` under the comment *"Import every model module so `Base.metadata` is
complete"*, and `src/models/__init__.py` imported `audit_entry` and nothing else. Metadata
therefore described one of the six tables Spec 001 ships. Nothing broke, and nothing was
ever going to: every migration in this project is written by hand and nothing calls
`create_all()`, so the only consumer of complete metadata was an autogenerate path nobody
uses. **A guarantee with no consumer is one nobody notices losing** — which is the same
shape as T019's unseeded fixture and T018's three copies of `TENANT_TABLES`, three
instances now in as many tasks.

It stopped being harmless here specifically. These five modules declare eight tables'
worth of CHECK constraints and indexes, mirroring how `project.py` declares its own — and a
constraint written into a model is read, by anyone opening that model, as a rule the
database enforces. Declaring eight tables of them into a registry nothing compares would
have been eight more unverified copies, in a file whose last three entries are about
exactly that failure.

So the registry now imports every model module, and
`tests/integration/test_model_metadata.py` compares the two descriptions: column names in
**both** directions, nullability per column, and the existence of every CHECK and every
index a model names. Both directions matter and they fail differently — a column in the
migration and not the model is invisible to the application, a column in the model and not
the migration is a query that fails at runtime, and it is the first that gets shipped.

**`alembic check` was tried first, and rejected for a reason worth writing down.** It
compares precisely these two things in one line. It cannot pass here, and not for anything
fixable: four unique indexes are over `COALESCE(normalized_value, host(address),
text(network))`, and alembic compares a textual index expression as unconditionally
different, so those four would report a difference on every run forever. Five
`server_default` values on Spec 001 columns render differently from PostgreSQL's own
normalisation of them, which is formatting rather than schema. **A gate that cannot go
green is a gate that gets ignored**, and one whose output must be read past is worse than
one that does less and means it. The hand-written test asserts what can be compared exactly
and states in its docstring what it does not cover.

`alembic check` was still worth running once, as a probe rather than a gate: it reported
**no column, type or constraint difference on any of the eight new tables**. Everything it
flagged was one of the two categories above. That is the strongest single piece of evidence
that the transcription is right, and it is recorded here because the run is not repeatable
as a test.

Two smaller decisions, both places where the obvious choice is wrong:

* **`version` is a plain integer, not `version_id_col`.** SQLAlchemy's mechanism would
  increment it on flush and raise `StaleDataError` on a mismatch, which reads like exactly
  what R10 asked for. R10's precondition arrives as an `If-Match` header and fails as a 409
  carrying `version_conflict` (T106, T109). Wiring both would give one requirement two
  mechanisms at different layers, and the ORM one fires on writes that carried no
  precondition at all.
* **`TargetKind`'s SQLAlchemy type object is shared, not repeated.** Three tables name the
  same PostgreSQL type deliberately, so that the resolver's containment logic is written
  once; three equivalent type objects would be three chances to disagree about its labels.

Verified: the parity gate was checked by breaking it — a column added to `Target` and a
nullability flipped, each caught by its own assertion — and reverted. **1038 backend tests
pass, 0 failed, 0 skipped**; `ruff check`, `ruff format --check` and strict `mypy src`
clean on 139 and 65 files.

**And counting them found the dashboard five tests out.** 1038 is 1032 plus this entry's
six, and 1032 is what the tree *already* collected — while the status table above and the
D7 commit message both said 1037. The first suspicion was the alarming one, that five tests
had gone missing under T019 or this work, so it was checked rather than assumed: a
throwaway worktree at D7 collects **1032**, exactly what the tree collects today minus the
new file. Nothing was lost; the 1037 was never right. It is a small error and it was
propagated by being quoted rather than re-measured, which is the failure mode this file
warns about in its own closing section — *a stale dashboard is worse than none, because it
gets trusted*. Corrected above.

Worth keeping the method rather than only the number: the first worktree run reported 971
and two collection errors, because a fresh checkout has no `.env` and two modules failed to
import. **971 was not a smaller count, it was an interrupted one** — and taken at face
value it would have "confirmed" a 61-test loss that never happened. A count from a run that
did not finish is not a smaller measurement of the same thing.

---

## T025: two lines of task text, and the three things that made them work

T025 asks for two edits: fourteen members on `AuditAction`, and fourteen entries in the
`sanitize_metadata` allowlist. Both are Python, both are ten minutes. Neither of them is
what took the time, and the pattern is now familiar enough to name: **the task text
describes the change, and the codebase decides what the change requires.**

**`audit_action` is a PostgreSQL enum, so fourteen members is a schema change.** `0002`
created the type with sixteen labels and `audit_entries.action` is that type. A Python
member with no matching label does not fail at import, at startup, under `mypy`, or in any
unit test — it fails on the first `INSERT` that uses it. For `target.created` that is the
first time a user adds a target, which is the first user-facing action Spec 003 has. So
migration `0010` exists, and it was not in the task list at all.

The interesting part is what makes that class of mistake invisible, because "remember to
write a migration" is not a control. Nothing in the repository compared a mapped enum to
its type — `test_model_metadata.py` was two days old and compared columns, nullability,
constraints and indexes, and would have watched this ship. It now compares enum labels in
both directions, and only one direction is urgent: **a label in the code and not the
database is the runtime failure**; a label in the database and not the code is merely a
value nothing can name. Verified by adding a member with no migration and watching the
gate fail.

**`PROJECT_ACTIONS` was a subtraction, and subtractions adopt.** It read
`frozenset(AuditAction) - IDENTITY_ACTIONS`, which is exactly right for an enum with two
groups and silently wrong the moment there is a third: all fourteen target and grant
actions would have become "project actions", and `test_audit_projects.py` asserts every
member of that set is written by driving the project endpoints — so it would have demanded
nine target actions from a flow that creates no targets.

That much would have been loud. **The direction worth guarding is the other one**: a group
defined by exclusion silently claims whatever is added elsewhere, so a future action
belonging to no group would be absorbed without any test noticing. All four groups are now
written out, and `test_audit_grouping.py` asserts they partition the enum exactly —
covering it, without overlap. A subtraction cannot distinguish "not identity" from
"project"; it only looked like it could because there was nothing else to be.

**The completeness test was right, and failing it correctly was the point.**
`test_audit_completeness.py` exists because every other audit test compares the code
against itself — it reads the *documents* and asserts the enum agrees. Adding fourteen
members broke it, exactly as designed: they appear in no Spec 001 document. The temptation
is to relax the assertion; the fix is a second authority. It now parses Spec 003's
`## Audit actions` block as well, and the union is what a member must appear in. A third
assertion guards the new parser itself, because a parser that silently returns an empty set
makes two assertions above weaker without failing either — which is the same failure this
file has recorded four times now under different names.

**On the sanitizer, three keys are absent and the absences are the rule.** `token` is
caught loudly by the credential-shaped fragment check, because a call site naming it is a
mistake worth a stack trace. `expected_record` and `observed_evidence` are dropped quietly
by the allowlist, and they are the ones worth writing down: the first renders as
`recon-verify=<token>` — **an instruction that carries the credential** — and the second is
whatever was found at the far end, which on every successful attempt *is* the token. Both
read like innocuous diagnostic fields. Neither is.

Also absent: `evidence_ref` from `grant.recorded`. FR-040 requires the artifact retained
and the grant row retains it; copying a storage key into an append-only table creates a
second, uneditable copy of a reference that may later need withdrawing. And
`grant.target_attached` carries `grant_id` rather than the column's own name
`authorization_grant_id`, which the fragment check would reject on the substring
"authorization" — worth knowing before someone reaches for the obvious spelling.

**One rollback is now meant to fail, and that is asserted rather than described.**
PostgreSQL cannot remove an enum label, so reversing `0010` rebuilds the sixteen-label type
and moves the column onto it — and no row holding one of the fourteen can make that move.
The choice at that moment is discard the rows or refuse the rollback. `audit_entries` is
append-only: no `UPDATE`, no `DELETE`, a trigger and a revoked privilege behind it. **A
downgrade that quietly dropped what it could not represent would perform the one operation
the table exists to prevent, from inside the tooling.** So the cast is left to fail, and a
test with its own container watches it fail — after first proving the rollback *succeeds*
while nothing has used the new labels, so a merely broken migration cannot pass itself off
as a principled refusal. That container is its own because proving the point means writing
a row that an append-only table offers no way to clean up.

**1045 backend tests pass, 0 failed, 0 skipped** — 1038 plus exactly the seven added.
`ruff check`, `ruff format --check` clean on 153 files, strict `mypy src` clean on 65.

---

## T026: the repository has one hard question, and it is not a Python question

`TargetRepository` mirrors `ProjectRepository`, which makes most of it transcription. One
method is not. `find_duplicate` has to see exactly what `ux_targets_project_value` sees,
and that index is over `COALESCE(normalized_value, host(address), text(network))`
restricted to non-retired rows — three value columns, one per kind, and a partial
predicate.

`ProjectRepository.normalize_name` already carries the warning: its comparison must stay
identical to `lower(btrim(name))` in its migration, or the application accepts a value the
database then refuses. Targets inherit that hazard with a much larger expression, and with
a worse failure: the user is told the create succeeded, the insert reaches the index, and
they get a 500 naming a duplicate they were just offered.

**So the test file never asks a second Python opinion.** Every assertion compares the
repository's answer against *the database's own verdict* — the second insert either trips
the unique index or it does not, and `find_duplicate` either returns a row or it does not,
and the two have to agree. A test that reimplemented the COALESCE in Python would agree
with the repository forever and with PostgreSQL only by luck, which is the failure mode of
every check that compares code to code.

Mutation-checked, and the shape of the result is the useful part: swapping `host` for
`text` — which renders `203.0.113.7/32` where the index renders `203.0.113.7`, so every
address duplicate is missed — and separately dropping the retired filter produced
**exactly two failures, each the test written for it**. No collateral. Two independent
mutations hitting two independent tests is what says the tests are pinning distinct
behaviours rather than overlapping on one.

**A method was written and then removed, which is worth more than the method.**
`count_by_status` came across from `ProjectRepository` in the first draft. Its sibling has
a caller — the dashboard summary — and this one would have had none until T053 builds the
list view it feeds. Mirroring a module is a good way to find the *shape* of a class and a
bad way to decide its contents: an unexercised method reads to the next caller as a
supported operation, and nothing measures whether it is right until something depends on
it. This file already carries `ValueCard has no production caller` as an open item for the
same reason, so adding a second instance knowingly would have been the wrong direction.
The reasoning is left in the module docstring so it is not re-added reflexively.

**Two gaps came from measuring instead of assuming, and one of them mattered.** The full
run reports coverage with `skip-covered`, and the new file did not appear in a grep — read
as "it is at 100%". It was at 84%: the grep pattern used a forward slash and the output
uses backslashes. Measured properly, the misses were `canonical_value`'s refusal branch
and — the one that counts — **`exclude_id`, which had no test at all**. That parameter is
what stops an edit reporting a target as a duplicate of *itself*: without it the first
save of an unchanged value 409s on a label change (T109 depends on this). Both closed, and
the new test asserts the other half too — that `exclude_id` still finds a *different* row
holding the value, so it cannot become a way to switch the check off.

One repeat worth noting because it is now twice: the insert fixture reused a single bind
parameter as both `text` and `target_status`, and **asyncpg deduces one type per
placeholder**. The D7 fixtures hit the identical error with a value used as `text` and
`cidr`. Derived in Python instead, and written down at the helper this time.

**And the `exclude_id` test was wrong twice over, in a way worth keeping.** Its first
draft proved the parameter cannot switch the check off by creating a second live row
holding the same value — a state `ux_targets_project_value` exists to forbid, so the test
failed on the very constraint it was written to respect. The construction that works is
the one the edit path actually takes: the row being edited holds one value, another row
holds a different one, and moving the first onto the second's value is still refused.

The way that surfaced is the part to remember. It was reported as passing on the strength
of a coverage table — the file reached 100% and the run's `grep` pattern did not include
the summary line, so **a test that executed every branch and then failed looked exactly
like a test that passed.** Coverage says code ran; it never says an assertion held. The
figure was believed because it was precise. It took a full-suite exit code to say
otherwise, and the correction is procedural rather than clever: read the pass count, not
the artefact next to it.

**1059 backend tests pass, 0 failed**, coverage **95.39%** on `src/` with
`repositories/target.py` at 100%. `ruff check`, `ruff format --check` clean on 155 files,
strict `mypy src` clean on 66.

---

## T028–T030: writing the fail-closed resolver found a gap in its own contract

Phase 2 closes with the piece the plan calls load-bearing — `eligibility.py`, the answer
Spec 004's dispatcher and Spec 005's discovery consume. Almost none of it decides anything
yet. Every rule that could return `eligible: true` is stubbed to "nothing matched", and
each user story enables exactly one: T073 the verified domains and their D1 inheritance,
T089 the grants, T101 the exclusions, T113 project archival, T120 range containment. What
landed is the shape, the order, and the default.

**Stubbing to deny is what makes the stories independent, and it is not a placeholder.**
The alternative — enable inclusion now, tighten it as each story arrives — ships a window
in which the resolver answers yes for reasons no story has tested. A rule that has not
shipped makes its own path unreachable, never wrong.

**Implementing "any error resolves ineligible" found that the contract had no way to say
it.** `contracts/eligibility.md` guarantees that any error, ambiguity or unreadable state
resolves to ineligible, and it enumerates thirteen reasons — every one of them a statement
about the *tenant's* data. There was no reason for "the resolver could not complete". The
nearest fit, `no_matching_target`, means *this organization's scope covers nothing here*,
which is a claim about their configuration; recording it because a database was unreadable
writes a false tenant fact into the trail FR-029 exists to make reviewable, and it is false
in the direction that gets believed — the operator reads "they authorized nothing" and
looks at the tenant instead of at the outage. So the contract gained a fourteenth reason,
`resolution_failed`, at the task that implemented the guarantee rather than at the task
that wrote it down. **This is the argument for writing a contract before its callers
working in the other direction**: the document was right about the guarantee and silent
about the vocabulary the guarantee needs, and only an implementation asks that question.

The same paragraph gained a second sentence while it was open: the resolver **never
raises**. A caller that has to remember a `try` around an authorization check is a caller
that will eventually forget one, and that omission fails open in whichever direction the
caller's own error handling happens to point.

**`Decision.deny` has no parameter for a basis.** FR-046 — an attestation is never a basis
— is the single most important line in the contract, and the shape of its failure is a
refusal that travels carrying an authorization anyway. The two constructors are the whole
defence: `allow` requires the matched target and the basis and refuses a refusal reason,
`deny` cannot express a basis at all. The rule is then unreachable rather than merely
tested, which is a different quality of guarantee than a test that says nobody has done it
yet. The ✅/❌ column of the contract's table is `ELIGIBLE_REASONS` in code, and
`test_eligibility_contract.py` reads the markdown table and fails if the document and the
enum disagree **in either direction** — a reason implemented but undocumented is one a
dispatcher can receive and nobody can look up.

**"Before any tenant data is read" is asserted as an absence of statements.** The contract
puts the denylist at step 1 so the answer for `127.0.0.1` cannot depend on what a tenant
stored, and ordering is exactly the property a later refactor breaks without noticing. The
test attaches a `before_cursor_execute` listener to the engine the session runs on, calls
`resolve`, and asserts nothing executed. That assertion has an obvious way to pass for the
wrong reason — a listener wired to the wrong engine sees nothing either — so a companion
test issues a `SELECT 1` through the same session with the same listener and asserts it
*was* seen. Two tests, because the first one alone cannot tell silence from deafness.

**One test in that class is deliberately vacuous today.** The fixture stores
`10.31.0.0/24` as a target — inserted directly, because creation refuses reserved space
(FR-004), which is precisely the case the denylist's second line exists for: a row that
predates a rule, or a range reassigned into reserved space afterwards. Nothing resolves
containment yet, so the assertion passes trivially. From T120 it is the test that fails if
inclusion is ever ordered above the denylist. A test written for a rule that has not
shipped is worth having when the failure it catches is one nobody would look for.

**Mutation-checked, and the counts are the useful part.** Removing the denylist step from
the pipeline failed **fourteen** named tests; replacing the ancestor set's public-suffix
boundary with "stop at the TLD" failed **seven**, each one written for it. The
parametrized denylist rows are paired with a routable control — `1.0.0.1`, `1.1.1.0/24`,
`2606:4700:4700::1111` reaching `no_matching_target` — because without it a denylist that
refused everything would pass every test in the class.

**The ancestor set's boundary is the pinned Public Suffix List, and the case that proves
it is `user.github.io`.** `github.io` is a public suffix, so the set is the name alone and
two unrelated tenants of the same host cannot inherit from each other. A "strip to the last
two labels" implementation passes `a.b.example.com`, passes `a.example.co.uk` if it is
careful, and fails only here — which is why that one line is its own test. The stopping
point comes from `privatesuffix` on the same list that refuses a public suffix at creation:
one authority, so the two answers cannot drift apart on a refresh.

**A property was written and then deleted, for the second time in three tasks.** The
resolver had an `organization_id` accessor mirroring `TenantRepository`'s. It had no
caller, and — worse than T026's `count_by_status` — it meant the class held two copies of
*which tenant is this*, its own context and the repository's. Two copies can disagree; one
cannot. The context now lives only inside `ResolutionRepository`, which is the only thing
in the module that will ever read a tenant table.

**Reading ahead surfaced something T035 will need and its task text does not say.** T035
(US1) asserts that a freshly created target is not scan-eligible and that the resolver
answers `no_authorization_basis`. That reason is reachable only if step 3 matched and step
4 refused — so US1 has to enable exact-match inclusion *and* the FR-046 denial, not merely
the create endpoint. It is consistent with "each story flips its own rule", but it is one
rule US1's task list does not name, and discovering it while writing T035 would look like
the skeleton being wrong rather than the task text being short.

Phase 2 is complete: validation, schema, models, audit vocabulary, repository, and a
resolver whose default is no. **1115 backend tests pass, 0 failed**, coverage **95.58%** on
`src/`, with `eligibility.py`, `validation.py` and `denylist.py` all at 100% line *and*
branch. `ruff check` and `ruff format --check` clean on 158 files, strict `mypy src` clean
on 67.

---

## Phase 3 (US1): a claim you cannot skip, and three harnesses that had gone single-contract

The MVP works. A user creates a project, adds a domain, an address or a range, and cannot
do any of it without affirming a statement that is stored verbatim beside the row. Every
refusal names its own category. Nothing is scannable, which is the correct outcome and the
one the phase exists to prove.

**The attestation is refused before the value is even looked at.** A user who submits an
unaffirmed form containing a malformed domain has two problems, and reporting the typo
first sends them to fix it and walks them into the same refusal on the next submit. So
`_require_affirmed` runs ahead of validation, and a contract test pins the order rather
than the implementation happening to have it.

**A stale statement version is refused too, and that was a decision.** The client sends the
version its form displayed. If the wording in force has moved on, the user affirmed
something this service is no longer offering — and storing today's text against yesterday's
affirmation would make the record say they read a sentence they never saw, which is the one
thing an attestation exists to be true about. The refusal reuses `attestation_not_affirmed`
because the rule enum has no separate category and the shortest true statement is that the
*current* statement has not been affirmed.

**Building the form found that the contract had no way to read the statement.** FR-002
stores the wording as shown and D5 puts it in deployment settings, so the copy displayed and
the copy stored have to be one string. A constant in the client would drift on the first
wording change and nothing could detect it: the stored text would still be correct, and only
the claim about what was displayed would be false. `GET /attestation-statement` was added to
`contracts/openapi.yaml` and implemented, and a contract test asserts the version it
advertises is the one `POST /targets` accepts — two ends of one handshake, because a
mismatch there would refuse every submission for a reason the user cannot act on. This is
the second time in two phases that writing the caller found a hole in a contract written
before it had one; the first was `resolution_failed`.

**T035 made US1 touch the resolver, which the task list did not expect.** It requires a
created target to answer `no_authorization_basis`, and that reason is reachable only if
something *matched* and then failed the basis check. With every inclusion rule stubbed, the
answer would have been `no_matching_target` — ineligible either way, but a claim that the
organization never named the host, which is false and is a different thing to fix. So T036
enabled step 3's exact match and step 4's FR-046 refusal together. It is still one rule per
story. What the original plan got wrong was assuming the MVP's central safety claim could be
stated with nothing able to match: FR-046 says an attestation is never a basis, and until
something matches there is nothing for it to refuse.

The assertion is made **against the resolver, not against the response's `scan_eligible`
flag**. That flag is a denormalization of the same question, and a denormalization agreeing
with itself proves nothing.

**Registering the first Spec 003 route broke three harnesses that had quietly become
single-contract.** All three read Spec 001's `openapi.yaml` as though it were *the* contract:

- **Contract reconciliation** reported the new route as an undocumented surface — a true
  statement about the wrong document, and the kind of failure that gets silenced by adding
  an exception rather than by fixing the question.
- **The error-leak sweep** enumerated operations from that same file, so twenty-two Spec 003
  endpoints would have sat outside it while it reported a clean bill of health. Its own
  guard was `assert len(operations()) == 24`, which reading a second file could only satisfy
  by being bumped on every new operation — and a number that has to be bumped routinely is a
  number people bump without reading. It now asserts each contract *contributed*, which
  catches both an empty parse and a dropped file and needs no maintenance.
- **The reconciliation test's other half was a `skip`**, which this file has twice recorded
  as indistinguishable from a pass. Unbuilt operations are now named in
  `NOT_YET_IMPLEMENTED`, and a second test fails if an entry there ships without being
  removed or was never documented at all.

**The front end got the vocabulary, not a generic error.** Twenty rules, twenty sentences,
each saying what to do instead — these refusals are unguessable (carrier-grade NAT, a public
suffix, a range that merely *overlaps* reserved space), and "invalid" would leave the user
exactly where they started. The coverage test reads the enum out of the contract, so a rule
added there fails the front end until someone writes a sentence for it; a second test asserts
no two rules share a message, because that is the generic error wearing a costume.

**The session list refuses to say something it cannot know.** There is no list endpoint until
US2, so the only targets the screen knows about are the ones it just created. An empty state
reading "no targets" would be a claim about the *project* that the page has no way to check —
the same shape of lie the dashboard's `unavailable` panels exist to avoid, where a zero reads
as "nothing found" rather than "not built". It says "only what you added in this session",
and the test asserts the words "no targets" appear nowhere.

**Two smaller things worth keeping.** `canonical_value` now coerces its arguments: a `Target`
read back from the database carries `IPv4Network`/`IPv4Address` objects in those columns —
asyncpg maps `inet` and `cidr` to `ipaddress` types whatever the model annotates — while the
same fields hold strings on a row this process just built. Both reach that function, and the
caller should not have to know which side of a flush it is on. And the concurrent-create test
is the only thing that exercises the `IntegrityError` translation at all: the advisory
duplicate check stands in front of it, so without two tabs racing, a unique violation reaching
a user as a 500 would never be caught.

**1180 backend tests pass** (1115 before this phase), coverage **95.79%** on `src/`, with
`api/v1/targets.py` and `eligibility.py` at 100% and `lifecycle.py` at 98% — the one miss is
the re-raise of an integrity error this code has no answer for, exactly as in
`services/projects.py`. **597 frontend tests pass** in 25 files (585 before), coverage
**95.80%**. `ruff check`, `ruff format --check` clean on 163 files; strict `mypy src` clean on
70; `eslint` and `tsc` clean. The a11y matrix now covers **eleven** surfaces — the add-target
screen is scanned *in place*, opened through its own button on the projects page, so a form
that stops rendering fails rather than passing over an empty scan.

---

## T046–T050: the two deferred patterns, and a focus rule that passed every test and did not work

Spec 002's handoff deferred three component patterns with the note that a target list would
need them. The third was left long enough to be hand-rolled three times and `Choice` had to
be extracted afterwards to end the drift — so this phase builds the other two **before** any
screen consumes them, reviews them on `/_styleguide`, and only then goes near a list. That
ordering is the contract's, and it earned itself back three times over below.

**The sort button's label is the column name and nothing else.** "Sort by Asset" is better
copy read aloud on its own, and it is wrong here: a `<th>`'s text content is the header a
screen reader announces with *every cell in that column*, so the instruction would follow the
value into all 500 rows of a real list. The affordance's purpose is carried by `aria-sort` on
the cell instead, which is the only element that attribute is valid on — and `none` rather
than nothing on the sortable-but-unsorted columns, because an omitted attribute leaves a
screen-reader user no way to tell a sortable column from a fixed one until they have operated
it.

**The announcement is a sibling of the table, not part of its `<caption>`.** A `<caption>` is
the one element legal inside a `<table>` and it takes flow content, which makes it the obvious
home for a live region — and it is the table's *accessible name*. Putting the region there
would have renamed the collection to "Specimen assets Sorted by Asset, ascending" every time
it was reordered.

**The collapse to cards hid the only control that reorders the list.** Below 640px `Table`
clips its header band out of sight and keeps it for assistive technology, which is right when
the band holds labels each card restates beside its own value. It is wrong the moment the band
holds a button: the control stays focusable inside a 1px box, so a keyboard user tabs into
something nobody can see and a touch user cannot reach it at all — at the width FR-012 exists
to make usable. A sortable band now un-hides and becomes a sort bar above the stack; a table
with no sortable column keeps the hidden band exactly as before. Measured at 375px: the bar
fills the container, its controls are 78×33 and 112×33, and the cards below still fill the
column, so the 2026-08-05 collapse regression stays fixed.

**Sorting is a request. The component never reorders.** `sort` and `onSortChange` change what
is *asked for*; the rows rendered are the rows passed, in the order passed. The reason is
FR-017: the query orders by the sort key with `id` as the tiebreak and cuts the cursor against
that pair, so a client-side re-sort would break ties by whatever `Array.prototype.sort` did to
the rows it happened to hold — a different order from the one the next page was cut against,
and a row at a tie boundary would arrive twice or not at all. The guarantee would be gone with
every test still green. "One sorted column at a time" is enforced the same way, by shape
rather than by rule: `sort` is a single `SortState`, so a second sorted column is unstateable.

### The bug this phase exists to record

The pager's contract has two rules that collide exactly once. The control is **removed** when
the collection is exhausted rather than left disabled — a permanently disabled control is a
dead affordance the user keeps returning to — and focus stays on the button. On the final
press the focused element is unmounted, and a browser does not move focus when that happens:
it drops to `<body>`, so the next Tab restarts from the top of the document, hundreds of rows
above where the user was. The resolution keeps both rules by moving focus to the count, which
is the sentence explaining where the button went.

**The first implementation of that tracked its claim with the button's `blur` event, passed
all fifteen tests, and was dead in a browser.** A browser fires `blur` when a focused element
is removed; jsdom does not. So the claim was released microseconds before the effect that
would have used it, and focus landed on `<body>` anyway — in the product, while the suite
reported the feature working in the one environment where it was. Driving `/_styleguide`
found it in a single click-through, which is why the styleguide carries a *working* instance
of each pattern beside the pinned matrices: a matrix reviews states, and only an operable
control reviews the transitions between them.

The mechanism now asks `document.activeElement === document.body` — the same question,
phrased in a state both environments answer identically rather than in an event they
disagree about. Re-driven in Chrome: focus lands on the paragraph reading "12 of 12 targets
shown". **This is the third time this project has recorded a green test measuring nothing**,
and the first where the *test* was right and the implementation under it was environment-
specific. The rule this leaves: when a behaviour depends on what the platform does at the
moment a node is removed, the suite cannot be the witness.

**Two smaller decisions worth keeping.** The count is `role="status"` with `aria-atomic`
spelled out, not a bare `aria-live="polite"`: the sentence is three elements, and a
non-atomic region announces only the fragment that changed — the user hears "40", the number
with the fact removed. And the muted-versus-full-contrast sort mark is drawn from the `<th>`'s
`aria-sort` in the stylesheet rather than from a class the component sets alongside it, so the
state assistive technology reads and the state the eye reads are one attribute and cannot
disagree.

**Both mutations were checked rather than watched go green.** A sort cycle that never returns
to ascending fails the cycle test and nothing else; a pager whose button is disabled instead
of removed fails the removal test and both focus tests. Four failures, all named, no
collateral.

**629 frontend tests pass** in 27 files (597 before), coverage **95.92%** on `src/` — up from
95.80%, with `Pager.tsx` at 98% and `Table.tsx` at 99%. `eslint` and `tsc` clean;
`check-direction` clean on 23 stylesheets; the axe sweep over `/_styleguide` is clean in all
four appearance/density combinations with both new patterns on the page. The target sizes
above were measured **by driving the page**, not by a gate — the open item about gates walking
production screens rather than the styleguide is unchanged by this phase.

---

## T051–T056: the list reads, and an index that cannot do the thing it is named for

The backend half of User Story 2. A project's targets are listable — filtered by status,
kind and label, sorted by value or creation time, paged by cursor — and one target is
readable with the claim that admitted it. Two of the three things it found were found by
writing the test the task asked for and watching it disagree with the task.

**The cursor could not be reused, and the reason is worth keeping.** `Cursor` encodes a
timestamp because `GET /projects` has one ordering. This list has four (`value` or
`created_at`, ascending or descending), so `SortCursor` carries the key as text — and
carries **the ordering it was issued for**. Handed back with a different `sort`, a cursor's
key would be compared against a column it never described: the request succeeds, returns a
plausible page, and repeats or skips rows with nothing to indicate it. That is the exact
failure FR-017 exists to prevent, arriving through the mechanism that prevents it. It is
now a 400 naming the mismatch.

`total_count` stays null for the neighbouring reason. A count taken in a second query
describes a different instant from the page beside it; the contract makes the field
nullable, and the front end's `Pager` already renders an absent total as absent rather than
as `0`, which is the whole point of having built the pattern first.

**Three of the five statuses cannot be produced by any endpoint this phase ships**, so the
contract test writes them directly. `verified` is US3's, `authorized` US4's, `retired`
US6's. The alternative was to defer FR-031 — "excludes retired targets unless explicitly
requested" — to a story three phases away and ship the parameter with its meaning
unasserted. The fixture writes the *whole consistent column set* each status requires,
because `ck_targets_retired_at_consistent` and its siblings make a partial write an
integrity error rather than a wrong row; it refuses to fake `authorized`, which needs a
grant, because that is precisely what `ck_targets_authorized_has_grant` exists to require.

### The index that cannot order the list

T052a asked for two assertions: the 500-target budget, and that the plan "uses
`ix_targets_project_status_created` rather than a sequential scan". The budget holds with
room. **The second is false**, and it took three attempts to find out, each of which is
its own lesson.

The first attempt passed nothing: the plan showed `rows=1` on a table holding 500. The
seed had run `ANALYZE` on the tenant session, and **the application role does not own
`targets` — PostgreSQL skips an `ANALYZE` it is not entitled to run rather than failing
it.** The statistics never moved, the planner went on guessing, and a plan assertion
against a guess is a coin toss. `test_targets_indexes.py` seeds through the owner
connection for exactly this reason and does not say so; it does now.

The second attempt, with real statistics, showed the planner reaching the rows by index
and then sorting them anyway. The third — ten thousand rows, no `enable_seqscan` forcing —
showed a sequential scan feeding a top-N sort, and that is correct: the query must fetch
every matching row to sort it, so an index that only reaches them is worse than a scan.

The mechanism is two independent disqualifications:

1. **The stable ordering is `(created_at DESC, id DESC)` and `id` is not in the index.**
   PostgreSQL reads an index in place of a sort only when the index's order satisfies the
   whole `ORDER BY`. The tiebreak FR-017's cursor depends on is exactly what stops the
   index providing the order.
2. **The default filter is an inequality on the middle column.** `status <> 'retired'`
   (FR-031). Even with `id` appended, an ordered scan needs everything before the sort key
   equality-bound.

So the index is misdescribed rather than merely imperfect, and it has been since `0008`.
At 500 targets nothing is wrong — the budget test measures it. At fifty thousand in one
project it is the difference between reading 51 index entries and reading all of them,
which is the case SC-004 is a claim about. **The fix is a migration and it is carried as an
open item**, not slipped into the task that measures the query: an index change is a task
that also verifies its own rollback, which is what T019 is in this log for. The finding is
pinned by a test that fails the day the ordering index arrives, and the model's comment —
which claimed the index "serves the list view and its stable ordering" — now says what it
actually does.

**What was deliberately not asserted**: the access path. It follows table statistics that
every other test in the session moves, and the first version of that assertion passed
alone and failed in the full suite. An assertion that flips with the row counts of
unrelated tests is one that gets deleted rather than read.

**Two smaller things.** A `sortable` column with no `onSortChange`, a cursor whose key is
not a timestamp, a real target id under the wrong project id — each is a request a client
can make, and each now has a named refusal rather than a 500 or a silent success. And the
cross-tenant matrix grew from seven id-addressed routes to nine **without a test edit**:
it discovers them from the OpenAPI schema, and both new GETs passed on the first run. That
is the payoff from the T038 fix that stopped it reading one contract as though it were the
contract.

**1216 backend tests pass** (1180 before), coverage **95.78%** on `src/`, with
`api/v1/targets.py` and `repositories/target.py` at 100%. `ruff check`, `ruff format
--check` clean on 163 files; strict `mypy src` clean on 70. The frontend is untouched by
this entry — T057 onward is where the list becomes a screen.

---

## T057–T061: the inventory becomes a screen, and the first breakpoint decided in JavaScript

User Story 2 is complete. A project's targets are a real list — filtered, sorted, paged,
openable — and the two primitives built at T046–T050 have production callers. So does
`ValueCard`, which has been carried in this file as *"built ahead of its caller, unexercised
by any real data path"* since 2026-08-06.

**The controls are shaped by what the endpoint accepts.** `status` is repeatable and
returns the union, so it is a row of `aria-pressed` toggles; `kind` takes one value, so it
is a radio group with an "any" option. Two questions, two controls. Rendering both as chips
would have looked more uniform and left a user discovering by experiment that one is
multi-select and the other is not.

The label field says *"exact label, e.g. prod"* in its placeholder, because it is exact:
FR-037 is array containment against a `text[]` column served by a GIN index, and a prefix
match would break the exactness and lose the index in the same edit. A search box that
silently requires an exact value is a search box that looks broken.

**`Filter.totalCount` became optional**, which is the same ruling the `Pager` contract
already made in its own words. Every caller that primitive was written for holds its whole
collection in memory and can honestly say "3 of 40". A cursor-paginated list cannot: `3 of
3` would be a claim about the project rather than about the page — the `0`-means-unknown lie
wearing a different number.

### The first breakpoint this product decides in JavaScript

Every other one is a media query over the same DOM: `Table` collapses to cards,
`AccountMenu` becomes a sheet, the masthead reflows. FR-020 asks for something those cannot
do — the small-screen presentation of this list is `ValueCard`, an `<article>` with a `<dl>`
inside it, not a `<tr>` re-displayed as a block. Two element trees cannot be one DOM.

The alternative was to render both and hide one with `display: none`, which needs no
JavaScript and was rejected for what it does to *verification*: jsdom applies no CSS, so
every test and the entire axe sweep would see both presentations at once — duplicated
headings, two sort controls, two of every row. The environment that exists to catch
mistakes would be the one place the page is wrong.

The narrow presentation needs its own sort control, because `aria-sort` is valid on a `<th>`
and a card has none. It is one radio group over the four sort states people actually name
("newest first", "value A–Z"), driven by the same state as the table's headers, so the two
cannot disagree about what is sorted.

### What driving the real app found

The stack could not start: an unrelated project's container held :8000, and
`vite.config.ts` hard-coded its proxy there — the open item carried since 2026-08-10, met in
the exact form it predicted. **It is fixed**: the proxy reads `RECON_API_PORT`, `dev.ps1`
exports it from `-BackendPort`, and the script's end-to-end proxy check now runs at *every*
port instead of being skipped on the non-default one — which meant the configuration most
likely to be misrouted was the configuration nothing checked. Verified on :8010.

With the app running, registered through Mailpit and seeded with five targets: the list
sorts (`?sort=value&order=asc` on the wire), the label filter matches `prod` and not
`production`, ticking *retired* alone empties the list and shows the filtered empty state,
the detail panel shows the stored statement text and the value as typed, and at 375px on
load there are five value cards, no table, no horizontal page scroll, and cards filling the
container at 343px of 343.

**And one thing no test environment can produce.** Resizing the viewport through devtools
emulation changes what `matchMedia(...).matches` *reports* and fires **neither** a `change`
on the media query list nor a `resize` on the window — verified by installing both listeners
and watching neither fire across two viewport changes. The page re-lays-out and the hook is
told nothing, so the previous presentation stays mounted and looks exactly like a broken
switch. Reloading at the target width is correct, which is the path a phone user takes
anyway, and a real window resize fires `change` normally. It is recorded in `useNarrow.ts`
because the obvious "fix" — adding a `resize` listener — buys nothing, and someone will
otherwise add it while chasing this. The live switch is covered by a fake media-query list
that carries its handler and fires it, which is the only place that behaviour is asserted at
all.

**A US1 assertion inverted, deliberately.** `projects.test.tsx` used to assert the page
*refuses* to say "no targets" — with no list endpoint, that was a claim about the project it
had no way to check, so it said "only what you added in this session" instead. The endpoint
exists now: an empty result is an empty project, and FR-019 asks for a state that explains
what a target is. The test now asserts the opposite of what it did, and the comment says
why, because a test quietly rewritten to match new behaviour is indistinguishable from one
that was wrong.

**667 frontend tests pass** in 28 files (629 before), coverage **95.75%** on `src/` — down
0.17, which is US2's two screens adding branches faster than covered ones. `eslint` and
`tsc` clean; `check-direction` clean on 23 stylesheets. The axe sweep covers **thirteen**
surfaces: the target list and detail are scanned *in place*, opened through the row that
reaches them, so a list that stops offering a way in fails rather than passing over a panel
nobody can reach.

---

## T062–T076: the first thing that can say yes, and a fetch that had to be built as a weapon and disarmed

User Story 3 is complete. A tenant publishes a challenge, the check finds it, and the target
becomes scan-eligible with `basis: "ownership"` — **the first `eligible: true` this product
can produce**. Everything before this recorded claims; `eligibility.py` has been shipping a
resolver whose every rule was stubbed to deny since T029, and one of them now authorizes.

### The contract names one fact twice, and the tests had already chosen

`contracts/eligibility.md` lists both `target_unverified` ("matched a domain target that has
never been verified") and `no_authorization_basis` ("matched a target carrying only an
attestation"). Those describe the same row. US1's tests pinned the answer for exactly that
row — `test_target_lifecycle.py` asserts `no_authorization_basis` for an unverified *domain*
— so `target_unverified` is now defined, documented, and unreachable.

It stays that way deliberately rather than being wired to something. `no_authorization_basis`
is the fact that is true of **every** kind: an address target can never be verified at all
(FR-026), so a reason naming verification would be unanswerable advice for a third of the
inventory. The reason enum carries the argument in a comment so the next reader does not
"fix" it by finding a use for the unused member.

### Nearest-match would have made adding a target reduce what you can scan

The first version of step 3 read exact matches and fell back to ancestry only when there were
none, on the reasoning that a candidate which *is* a stored target should be decided by that
target. Writing the test for it exposed the anomaly: with a verified `example.com` and a
separately-entered, unverified `www.example.com`, the subdomain resolves **ineligible** — while
the identical host, *not* entered as a target at all, inherits from the apex and resolves
eligible. Entering something would make it less scannable, and the user's fix would be to
delete a target they added for clarity. Narrowing scope is what an exclusion is for, and
exclusions run two steps earlier with absolute precedence.

So a hostname candidate is now resolved against its ancestry alone, and the basis step takes
**the first authorization it finds** rather than the first match. That also removed a query:
`ancestor_domains` yields the candidate itself as its first element, so the ancestry lookup
already contains the exact row and returns it first — the separate exact-match query was
asking a question the next one already answered, and keeping both would have meant
de-duplicating two overlapping lists without disturbing an ordering the basis step depends on.

### A CHECK constraint decided how expiry works, and then decided something else

`ck_targets_verified_at_consistent` says `verified_at IS NOT NULL` **iff** the status is
`verified` (or retirement interrupted a `verified`). Two consequences, neither of them chosen:

**Expiry cannot be a lazy column update.** Recording a lapse means writing `status` and
`verified_at` together — the schema will not hold one without the other — which is a
maintenance sweep with the grants to do it, not something a read path can do on the way past.
So FR-024 is answered **when the question is asked**: `Target.has_current_verification` reads
`verification_expires_at` against the clock, and every path to `eligible: true` consults it
instead of the status column. The stored status therefore lags a spent proof, and that is
stated in three places rather than hidden. It is also the difference that matters — a resolver
reading `status = 'verified'` would authorize traffic on a proof that expired months ago, and
nothing would look wrong.

**An ownership proof supersedes a grant as the basis of record.** The obvious kindness — a
successful check on a grant-authorized target leaves it `authorized` and records the proof
beside it — is not expressible: `verified_at` cannot be set while the status says anything
else. The schema had already made the ruling.

### "Never the token" cannot be a property of the checkers

`observed_evidence` records what was actually found, and *the far end decides what that is*. A
TXT record holding `recon-verify=<token>-extra` differs from the expected value by four
characters, fails the comparison, and quotes the live secret straight back into a column that
outlives the challenge. Principle VI's rule here was an argument about the far end's
cooperation, and the parametrized test that publishes the record with a suffix is what turned
it into a fact: one redaction at the single point where an observation becomes a row.

The trailing-space case in that same table is not a mistake — a trailing space *is* the record,
because values are stripped before comparison, so it verifies. The two that fail are the ones
carrying the secret.

### The test seam is at the transport, and putting it at the client would have been worthless

The HTTP file method is server-side request forgery by construction: the user nominates the
host and this service makes the request. Research R6 lists five mitigations and each one has an
assertion — resolve-then-connect (the URL carries the address, the name travels as a `Host`
header and a TLS server name), every resolved address judged against the denylist, redirects
refused outright, size and time caps, and the body never returned.

The seam a test replaces is `checkers.http_transport`, **not** `http_client`. A fixture that
swapped the whole client would have to restate `follow_redirects=False` in its own
scaffolding — and would then pass whether or not production still set it, which makes the most
important assertion in the module a test of the fixture. One test reads the real client's flags
directly, because a faked transport can show a redirect *response* being refused and cannot
show that the client would not have followed one on its own.

Two assertions are about what did **not** happen, which is the only honest shape for these:
a name resolving into reserved space is refused with `transport.requests == []`, and a redirect
is refused with exactly one request recorded. An implementation that connected and then refused
would pass the first written the obvious way.

`_resolve_addresses` judges **every** A and AAAA rather than the one it will connect to. A name
answering with one routable address and one loopback address is hostile, and which comes back
first is the attacker's to choose.

### Two refusals that must survive the response that refuses them

FR-023 requires a rate-limited check to perform no outbound lookup **and** to be recorded. Those
pull against each other: the handler raises 429, which rolls back everything the request wrote,
including the record of the refusal. The refusal path therefore commits through
`durable_tenant_transaction` — the same mechanism, and the same reasoning, as a throttled
sign-in in `services/authentication.py`. A rate limit nobody can audit is a rate limit that
cannot be shown to have worked.

The other one is the challenge's unique index. `ux_challenges_one_live` cannot include
`expires_at > now()` — `now()` is not immutable, and `data-model.md` recorded that. What it did
not record is the consequence: an expired, unconsumed challenge holds the slot **forever**, so
without issuance retiring stale rows first, a user whose challenge timed out is locked out of
the one affordance that would fix their problem, by a duplicate-key error. That is a test now.

### A status pill with no branch for a state nothing could reach

`TargetDetail.tsx` drew status as `status === 'verification_failed' ? 'danger' : 'warning'`.
Correct while `verified` was unreachable; wrong in the direction that matters the moment this
story made it reachable, and it would have drawn a verified target as a warning. The list had a
complete version as a private helper. Both now share `describeTargetStatus` in `lib/format.ts`,
whose header already argued for exactly this — the divergence arrived not as a second copy
written by hand but as one copy that quietly stopped being complete.

### What the test environment hid

`userEvent.setup()` installs its own `navigator.clipboard`. A stub defined in `beforeEach` is
silently replaced by the time a click lands, so every assertion about what was copied is an
assertion about a spy nothing calls — it does not error, it just never records. The helper that
fixes it is one line and the comment above it is six, because the failure has no symptom.

### Driving the real app

Registered, signed in, added a domain target, issued a DNS challenge and checked it against the
running API on real infrastructure. The record name and value render and are copyable; the check
answered `record_absent` with its own sentence; the challenge stayed live so the user can publish
and retry. Nothing was broken that the suites had not already caught — the value of the run was
confirming the two-panel flow is reachable from the row, which no unit test asserts.

Port 8000 was held by an unrelated container again. `RECON_API_PORT` — added on 2026-08-11 for
this exact reason — meant the stack moved to 8001 in one edit instead of running API-only.

### Numbers

**1269 backend tests pass** (1216 before, +53), coverage **95.93%** — *up* 0.15, which took a
second pass to earn: the first run of this phase left `checkers.py` at 85%, and reading which
lines were missing separated two guards for cases dnspython's contract excludes (deleted) from
six reachable paths nobody had asked about (tested). Both checkers are now at 100%. **689
frontend tests** in 29 files (667 before, +22), coverage **95.44%**. `ruff`, `ruff format --check`, `mypy --strict`, `eslint`, `tsc` and
`check-direction` all clean. The axe sweep now covers **fourteen** surfaces; the new one is
opened through the row and then through the detail panel's own button, so a regression that
stops offering verification for a domain — or starts offering it for an address — fails there
rather than passing over a panel nobody can reach.

The contract's `NOT_YET_IMPLEMENTED` list loses two entries and now stands at fourteen.

### What the guard pass changed after the phase was already green

Every gate was passing before this, which is the point of recording it. Three findings had
survived a full suite:

**A historical attempt was being stamped with today's status.** `recent_attempts` read the
target's current `status` and put it on every row it returned, against a contract field
documented as *"the target's status after this attempt"*. A target verified in March and
unverified since would have had all of its past attempts claim the current answer — a fact
about now, presented as a fact about then. The field is now optional and set only by the
check that produced it, which also removed a query.

**Two guards for cases the resolver's contract excludes.** `_txt_value` fell back to
`str(rdata)` for a TXT record with no `.strings`, and `check_dns_txt` handled an empty
answer that `resolve()` raises `NoAnswer` for instead. Both were unreachable; both were
deleted. What replaced them is the reasoning in one line so the next reader does not
re-add them.

**`normalized_value or ""`.** A domain target always has one — `ck_targets_kind_value_
consistent` says so — but the column is nullable for the other two kinds, so the type
forced a decision. The empty-string version issues a challenge for `_recon-verify.` and
tells the user to publish it: a broken invariant turned into instructions that cannot work.
It now fails loudly, the way `lifecycle.get_detail` already treats a target with no
attestation.

### One rule ships before its caller, on purpose

`discard_verification` implements FR-025 — editing a target's value discards its proof — and
**nothing calls it yet**, because the value edit is `PATCH /targets/{id}` at T104–T106. It is
written now so that endpoint inherits the rule rather than re-remembering it; the alternative is
that the edit ships and someone notices later that a target is carrying a proof of a name it no
longer holds. T067 asserts it at the service seam and says why in the test.

The same reasoning covers `find_derived_parents`: Spec 003 writes no `derived_targets` rows
(plan Gate I, T124), so the FR-011 inheritance path is exercised by fixture-inserted rows alone.
Two tests cover it — one that a derived host resolves through its parent's basis, and one that
it loses eligibility the moment the parent does. The second is the one that matters, and the
fixture puts the discovered name **outside** the parent's ancestry, or D1 would authorize it and
the test would pass without the derived path existing at all.

---

## 2026-08-16 — Phase 7 (US5): the one rule that can overrule a yes, and an operator that was right three times out of four

T095–T104, plus **T101a**, a migration this phase discovered it needed. A tenant can now express
*all of `example.com` except `legacy.example.com`* — at the target, and at the grant, where a
program's published out-of-scope list belongs (FR-043). Every phase before this one added a way
to reach `eligible: true`. This is the first that can take it away.

Backend **1390 tests / 96.00%** (1335 before, +55), frontend **777 in 32 files / 95.73%** (755
before, +22). Every local gate green. Four things worth recording.

### `>>=` is the right operator for inclusion and the wrong one for denial

Migration `0009` gave all four resolver functions the same containment test, `network >>=
candidate` — "does this row cover the whole candidate". For the three that *authorize*, that is
exactly right: a scope covering half a `/16` authorizes none of it, and answering otherwise would
let a grant authorize hosts it never named.

The exclusion function inherited the same operator and it is wrong there, in the direction that
matters. With an exclusion of `10.0.5.0/24` inside a range target `10.0.0.0/16`, the candidate
`10.0.0.0/16` matches **no exclusion** — the carve-out does not cover the whole block — so the
range resolved eligible, and a dispatcher expanding it would have sent traffic to every host the
tenant had carved out. FR-013 calls the precedence absolute; this made it conditional on how the
caller phrased the question.

`&&` — overlaps — is the fix, and it is a one-operator change because *for an address candidate
the two are identical*: a single address either falls inside a network or does not. The
difference exists only where the candidate is itself a network, which is why nothing caught it
and why no existing test changed its answer. Migration `0011` replaces the one function;
`gix_exclusions_network` serves `&&` unchanged, so the plan assertions still pass.

**What caught it was writing the docstring, not writing the code.** The step reads two lookups
and the sentence explaining why the shapes differ would not finish. `test_resolution.py` now
pins all four operators in one table with the asymmetry stated, because the next reader's
instinct will be to make them consistent.

### A carve-out does not lapse

Neither lookup filters by the owner's state: a retired target's exclusion still denies, and so
does a revoked or expired grant's out-of-scope list. That is deliberate and it is the opposite
of how the *authorization* side works, where revocation bites instantly with no grace period.

The asymmetry is the fail-closed direction stated twice. An authorization that outlived its
grant would authorize traffic nobody agreed to; a narrowing that expired with its grant would
**widen scope by the passage of time**, with no act to audit and nobody to notice. Removing a
carve-out is something a user does, and `target.exclusion_removed` records it. A grant expiring
is not an act at all. So `add_to_grant` accepts an exclusion on a dead grant too — recording what
a program put out of scope only ever removes reach, and a grant renewed later would otherwise
come back with its exclusions silently absent.

### The audit entry carries the value, which `target.created` does not

`target.created` records the kind and not the value, because the target row survives to be read.
An exclusion does not survive: `DELETE` removes it. An entry naming only an id would be an audit
trail that cannot say what stopped being excluded — and FR-015 exists to make exactly that
reviewable. The rule is not "log more", it is that a record of a deletion has to hold what the
deleted thing was.

### Two refusals, because they are fixed on different screens

`exclusion_outside_target` and `exclusion_outside_grant_scope` are one containment check —
`_contains`, shared, with a target contributing one scope and a grant contributing its whole
declared list. They stay two rules because the *fix* differs: one moves the exclusion to the
target that contains it, the other amends the grant. A shared `exclusion_outside` would have
been shorter and would have made the UI guess which screen to send the user to.

The same check refuses an address under a domain target and a domain under a range target. A name
has no address until something resolves it, and resolution is dispatch time — so accepting either
would record a containment nothing here established, on the strength of a lookup whose answer
changes hourly.

### What the guard pass changed after the phase was already green

Three findings, all in code that passed every test:

**One rule written twice.** `scope_value` and `exclusion_value` both encoded "an address is
stored as a `/32`; render it back without the prefix". Two row types, one fact about the column.
Now `validation.unfold_network`, called by both.

**A frontend binding with no caller.** `listExclusions` parsed the list endpoint that both detail
responses already embed — an unexercised function that reads as a supported operation to the next
caller, which is the failure `services/grants.ts` records for `PATCH` and `repositories/target.py`
for `count_by_status`. Deleted, with the reason in its place.

**Coverage that pointed at real gaps rather than at ceremony.** `exclusions.py` came out of the
first run at 90%, and the missing lines were not unreachable guards: a retired target's refusal,
an unknown target's 404, a sub-range carve-out, and every containment path where a grant's scope
entry is a netblock rather than a domain. Six tests, and the module is at 95% with only the
`IntegrityError` race left — the same line `lifecycle.py` leaves, for the same reason.

### Driving the real app, and the first CI run since 2026-08-04

The screens were exercised against a real session on a real database: register, confirm
through Mailpit, sign in, create a project, add a target, record a grant, attach it. The
exclusion column appears in the list as `—` and becomes `1` without a manual refresh; the
detail panel adds, refuses and removes; the grant detail carries the same control under
"Out of scope". The refusal arrives as `role="alert"`, wired into `aria-describedby`, with
the typed value **kept** — which is the behaviour that matters, because the usual fix for
`exclusion_outside_target` is to paste the same value onto a different target.

Then the resolver was asked directly, on the rows the browser had just created:

```text
walkthrough-fixture.com                    eligible=True   grant_authorized
api.walkthrough-fixture.com                eligible=True   grant_authorized
out-of-scope.walkthrough-fixture.com       eligible=False  excluded
deep.out-of-scope.walkthrough-fixture.com  eligible=False  excluded
```

The fourth line is the one worth having driven by hand. The exclusion was entered as
`out-of-scope.…` and it suppresses `deep.out-of-scope.…` as well, because an exclusion
inherits downwards exactly as an inclusion does — otherwise the narrowing is defeated by
naming a deeper host, which is the same defeat FR-013's organization-wide precedence
closes from the other direction.

**CI ran green for the first time since 2026-08-04**, on a clean Linux checkout: 1390
backend tests, 777 frontend, lint, types and both coverage gates. The open item warning
that every figure since was local and unwitnessed is closed — and it had been carried
across four entries, so what closed it was pushing rather than noting it again.

It took two runs. The third job failed the first time, and **not on this phase's code**. `gitleaks` flagged
`frontend/tests/targets-verify.test.tsx:56` — the challenge-token fixture Phase 5 landed on
2026-08-12, four days and two phases ago, in the window where nothing was running the scan.
The string has never authorized anything; the verification screen's job is to display a
token for transcription, so the fixture has to *be* token-shaped or the assertion is about
a value nothing resembles. It is allowlisted by exact value in `.gitleaks.toml` — the
pattern that file already established for the jwt.io example, and chosen over a path
allowlist for the reason written there: a real credential pasted into that file must still
fail the build. The fixture now carries a comment saying not to regenerate it, because a
new value would fail the scan again under a new fingerprint.

The follow-up run, `31952374710`, is green on all three.

Worth stating plainly: this is what four days without CI costs, and it is the cheap version.
A finding that sits unwitnessed for two phases is one that gets discovered by whoever pushes
next, attached to a commit they did not write.

### The two tests that were already right

`test_no_stale_exemptions` failed the moment the six routes shipped, because they were still
listed as pending — the list is now four entries, all US6's. And
`test_the_probe_matches_the_shipped_function_body` failed on the operator change, which is the
whole reason it reads `pg_proc.prosrc` instead of trusting the migration file. Neither failure
was a defect; both are the infrastructure doing the job it was built for, and a phase where they
stayed green would have been the surprising outcome.

---

## 2026-08-17 — Phase 8 (US6): the step that was missing, and a retired target that authorized traffic

T105–T115. A target can now be corrected, retired, restored and removed, and every one of those
writes is conditional on the version the client read (FR-030 to FR-034). The phase was meant to
be the inventory's maintenance surface. It turned out to close a hole that had been open since
Phase 5.

Backend **1461 tests** (1390 before, +71), frontend **794 in 32 files** (777 before, +17). Every
local gate green, and run `31974939345` green on all three CI jobs with both counts confirmed.
Coverage: frontend **94.84%** in both places, backend **86.87%** in CI against **95.78%** locally —
see the note below. Seven things worth recording.

### Step 5 did not exist, and a retired target with a live proof was scan-eligible

`contracts/eligibility.md` lists five steps and the fifth is "not retired, project not archived".
`eligibility.py` had shipped steps 1–4 across four phases with a comment saying step 5 was T113's.
It was, and until T113 the resolver **authorized retired targets**.

The path is exact. `find_by_value` returns retired rows *deliberately* — the contract wants a
retired target to answer `target_retired` rather than `no_matching_target`, because "you retired
this" and "you never claimed this" are different facts a user fixes differently. So a retired
target reached step 3 as a match. Step 4 then asked whether it had a basis, found
`has_current_verification` true, and returned `eligible: true` with `basis: "ownership"`. Nothing
downstream re-checked the status.

Every surface a *user* can see was correct. The row said `retired`. The list hid it. The row's
own `scan_eligible` flag said false, because `scan_eligible()` checks `is_retired` first. Only
the resolver disagreed — and the resolver is the one of the four that Spec 004's dispatcher will
actually consult. The denormalization and the authority disagreed, and the denormalization was
the one being displayed.

**Implementing it also found that the contract's numbered order is about precedence, not
sequence.** Written literally — check the basis, then check the status — step 5 never fires,
because step 4 *returns* on the first authorization it finds. Suspended rows are removed from the
match set before the basis question is asked instead. That is the same answer for every case the
contract enumerates and the correct one for the case it does not: a candidate covered by a retired
target *and* by a live one is eligible through the live one, because suspension is a property of a
row rather than of the answer.

### T111 asks for a refusal the schema cannot produce, and T026 had already said so

The task text is "implement delete, refusing when a grant attachment would be orphaned by
`ON DELETE RESTRICT`". That constraint is on `targets.authorization_grant_id` and it runs the
other way: it protects the **grant** from being deleted while a target stands on it. Every foreign
key pointing *at* `targets` cascades. Deleting a target with an attached grant is not merely
permitted, it is the case the constraint exists to leave alone — and `repositories/target.py`
recorded the direction at T026, three phases before the task that got it backwards.

What ships is the backstop the task was reaching for rather than the pre-check it described: an
`IntegrityError` on the delete path becomes a refusal naming the obstruction instead of a 500, so
the day a `RESTRICT` does arrive it is a message. A contract test attaches a grant, deletes the
target, and asserts the grant survives — which is the case that would have gone the other way
under a literal reading.

Worth noting how the two failure modes differ. Implementing the task as written would have added
a pre-check that never fires, and nothing would ever have failed: a refusal for an unreachable
state is invisible forever. Reading the schema instead cost one grep.

### The precondition is all six routes or none, and the note that deferred it said so

`If-Match` is documented on six target mutations. Four are this phase's; the other two are the
grant attach and detach, which shipped in Phase 6 with a docstring explaining that honouring the
header on one route while five ignored it would be *worse* than honouring it nowhere — a client
seeing a `428` would reasonably conclude the whole resource was guarded. That note named T106 as
the phase that would settle it.

Settling it rippled further than the two routes. `GrantService.attach`/`detach` gained the version
parameter, ten test call sites gained a header, and the security tier's `TenantClient` turned out
to be unable to send one at all: `headers=` in `**kwargs` collided with the credential the wrapper
exists to attach, so the only way to send a header was to send no token.

The generated cross-tenant matrix needed a different fix, and the choice matters. A missing
`If-Match` is judged at the boundary before any tenant table is read — which is what keeps it from
becoming an existence oracle, since it answers `428` identically for a target that exists, one that
does not, and one belonging to somebody else. That safety is exactly what made the matrix stop
measuring anything on those four routes: every request would have earned a `428` and never reached
the scoping underneath. Widening the accepted status set would have "fixed" the test by deleting
its subject. Sending a plausible version instead drives each route through to the 404 the matrix is
about, and SC-005 keeps its teeth.

`428` and `409` stay distinct for the reason R10 gives: an absent precondition is a client that
never read the row and cannot have seen what it is overwriting, and a stale one is a client that
read *a* state and lost a race. The first is fixed by sending the header and the second by
re-reading and deciding again. `If-Match: *` is refused rather than honoured — RFC 9110 reads it as
"if the resource exists at all", and accepting it would publish a documented way to opt out of a
requirement that concurrent modification be detected.

### A value edit takes both bases with it, and the second one is not obvious

FR-025 says editing a value discards the verification, and the reason generalizes: a proof is bound
to the name it proved. The same argument reaches the grant. FR-042 makes scope containment a
*precondition* of an attachment, and it was checked against a value that no longer exists — so
keeping `authorization_grant_id` would leave the row reporting `scan_eligible: true` and naming a
basis while the resolver, which asks the grant about the *candidate* rather than about the row,
refused it. That is the denormalization-disagreement failure again, one phase after the resolver
version of it.

So an edited value detaches. This is not the silent clearing `GrantService.amend` refuses to do,
and the difference is the record: `amend` narrows a scope while every target keeps the value the
grant genuinely authorized, so clearing the column there would destroy evidence of what authorized
traffic already sent. Here the value itself changed, so the column would assert something false
about the row as it now stands. The detachment writes `grant.target_detached` with
`reason: "value_changed"` — the `reason` key was already in T025's audit allowlist with exactly one
value in use, which reads like the design anticipating this.

**And a submitted value that normalizes to the stored one is not an edit.** That follows from
FR-006 rather than being a convenience — casing, a trailing dot and an IDN spelling are one value,
which is the premise the duplicate rule stands on. A form posts every field it displays, so
treating a re-typed spelling as a change would cost a user a DNS round trip and a wait for touching
a label.

### An operation that changes nothing does not increment the version

Retiring a retired target, restoring a live one, and saving a form where every field already held
its value all return the row unchanged. The counter is what every *other* reader's `If-Match` is
compared against, so bumping it for a no-op would invalidate their preconditions on behalf of a
request that asked for nothing — a conflict the system manufactured rather than one it detected,
which is the inverse of what FR-034 is for.

The same reasoning is why the version check runs *after* the target resolves. A `409` for an
identifier that exists in another organization would confirm it is real, which is the whole of
FR-012; the header parse runs earlier still and is safe there precisely because it reads no tenant
data.

### `NOT_YET_IMPLEMENTED` is empty, and the frontend gate flaked once

The contract-reconciliation list had four entries at the start of this phase and they were these
four routes. It is now an empty frozenset, which is the strongest form of the assertion it feeds:
every operation `openapi.yaml` documents is served. `test_no_stale_exemptions` failed on cue the
moment they shipped — the second phase running in which one of the suite's own guards fired
correctly rather than a defect being found by hand.

One honest note on the frontend gate. The first `npm run test:coverage` run reported two failures
in `grants.test.tsx`, both **timeouts** at the 5-second default under coverage instrumentation and
parallel workers; the same two tests take ~1.6s in isolation and the immediate re-run was green at
794/794. Recorded rather than dismissed: a 5s timeout on tests that take a third of it under load
is a gate with less headroom than it looks, and the next person to see it red should know it is
load and not a regression before they go looking.

### The local backend coverage number was nine points high, again

CI measured backend coverage on this commit at **86.87%**. The local run on the same tree said
**95.78%**, which is what this entry said until run `31974939345` contradicted it. Frontend agreed
to the decimal in both places, as it did the last time this happened.

This file recorded exactly this failure in July — 94.27% locally against 87.10% in CI — and its
own §Running it says to trust CI for the verdict. Recording it a second time is the point: the
correction was written down, the mechanism was not, so the next local run overstated it again by
about the same margin. Both figures clear the 80% floor, so no gate was ever wrong and the
dashboard was, which is the failure mode that survives longest.

What the CI number shows that the local one hid: backend coverage moved **88.15% → 86.87%** across
this phase, a 1.3-point drop, against a local move of 96.00% → 95.78%. The phase's new code is
further below the mean than the local figure suggested. The cause of the divergence itself is
still uninvestigated and is now an open item rather than a paragraph — a note is not a mechanism,
which this file has also already said once.

`ConfirmDelete` was generalized to serve targets as well as projects — three props for the subject,
the noun and the reversible alternative, none of them defaulted. A default would be one caller's
copy, and the caller who forgot to override it would ship a target-delete dialog offering to
*archive* it: wrong in a place nobody would think to check. The safety mechanism is untouched, and
`a11y.test.tsx` still walks the typed-name gate, the disabled confirm button and the focus trap.

---

## 2026-08-17 — Phase 9 (US7): a range that covered nothing, and a form that suggested what it refuses

T116–T122. An allocated netblock is now one target instead of 256, and — this is the part that
was missing — the addresses inside it resolve. All seven user stories are complete.

Backend **1475 tests** (1461 before, +14), frontend **803 in 32 files** (794 before, +9). Every
local gate green: ruff both ways, mypy strict on 79 files, eslint/tsc at 0 errors and the same 8
pre-existing warnings, backend coverage 95.79% local, frontend 94.85%. **Both coverage figures are
local and unwitnessed** — the open item below says why the backend one should be read as roughly
nine points high until CI (T132) says otherwise.

Four things worth recording, and only one of them was on the task list.

### Most of this phase was already built, and the one part that was not is the one that mattered

T119 and T116 asked for range validation and its refusals. Both had shipped at T012 in Phase 2 —
the size cap, the straddling-overlap check, the IPv6 prefix rule, all covered. The frontend
already offered `range` as a kind. What had never shipped was **containment**: the resolver
matched an address candidate only against an address target, so a tenant who stored `1.1.1.0/24`
and asked about `1.1.1.1` was told `no_matching_target`.

Every surface a user can see disagreed with that answer. The target existed, the list showed it,
`scan_eligible` said true once a grant was attached — and the resolver, the one reader Spec 004
will consult, said nothing covered the host. **This is the second time this spec has found that
exact shape**; Phase 8 found the first, where retired targets stayed authorized. Both were rules
whose only reader was the resolver, and in both cases the visible product was correct, which is
what kept them alive.

The deferral was at least honest. `test_an_address_inside_the_scoped_netblock_is_not_yet_reached`
asserted `no_matching_target` for two phases and named T120 as the task that would flip it. It has
been rewritten in place rather than deleted, because the assertion changing *is* the evidence the
deferral closed — a test quietly removed leaves no record the boundary ever existed.

### Containment replaced the exact-match lookup rather than joining it

The obvious implementation adds a containment query beside `find_by_value`. That would have been
two round trips producing an overlapping list to de-duplicate, because `resolve_target_matches`
asks `t.address >>= candidate` as well as `t.network >>= candidate`, and **`>>=` is equality for a
host address**. Containment answers everything the exact match answered.

So `find_by_value` is deleted. Keeping it would have left two ways to perform step 3 — two chances
to disagree about what a match is, on the one query whose answer decides whether traffic is
authorized. The property it documented is the non-obvious one and had to survive the deletion:
retired rows come back deliberately, so step 5 can answer `target_retired` rather than
`no_matching_target`. That paragraph now lives on `find_by_ids`.

`Candidate.value` went with it, for the same reason one step further out: it existed to
render a candidate into the string that equality test compared against, and its docstring
said so. Nothing called it once the comparison was gone. A property nobody calls, carrying
a docstring describing a mechanism that no longer exists, is worse than no property —
it is a confident answer to a question the code stopped asking.

**The ordering turned out to be load-bearing and is not expressible in SQL here.** `_basis_step`
walks the match set and takes the first *authorization* it finds, which only means something if
the order does. For a hostname that ordering is the ancestry walk. For containment it has to be
prefix length — and a stored row's prefix length is not a fact the rows can be sorted by
independently of the candidate, so it is sorted in Python. Without it, a `/22` carrying no basis
and a `/24` carrying one decide between `no_authorization_basis` and `grant_authorized` by whichever
row Postgres happened to return: correct today, different after the planner changes its mind.
`test_the_more_specific_range_decides_where_two_overlap` is the assertion, and writing its fixture
found FR-005 refusing the fixture itself — the `/16` it originally used is 65,536 addresses against
a 1,024 cap.

### The address count cannot be stored, and for IPv6 it must not be shown

T119 says "storing the address count for display". It is not stored, and the task text is wrong in
two independent ways.

There is nowhere to store it that is not a denormalization: the count is a total function of the
CIDR, so a column would be a second copy of a fact the row already holds, kept correct by nothing.
It is derived on read, at the cost of no query at all.

The second way is the interesting one. **For IPv6 there is no count to report.** The `/32` minimum
prefix is 2^96 addresses — a number that does not fit the integer every JSON client assumes, and
one that research R8 measured as meaningless here: an IPv6 range is a containment test, never an
enumeration, which is the entire reason the cap is by prefix length rather than by count. Printing
`79228162514264337593543950336` beside an IPv4 `/24`'s `256` invites comparing a work queue against
a set-membership question. So `address_count` is null for IPv6, and null for the other two kinds
as well — an address is genuinely one address and a domain's host count is *unknown* rather than
zero, and one field cannot mean "exactly one" in one row and "we have no idea" in the next. Null
in all three says the question does not apply, which is the only thing true of all of them. The
screen renders "Not enumerated — an IPv6 range is matched by containment" rather than a blank cell,
because a blank reads as data the page failed to load.

T118 asserts the never-enumerated half as behaviour, which no existing test did. A timing
assertion would have stated it badly — `/32` is large enough that a test which merely *finished*
would be asserting the clock — so the test substitutes a network subclass that raises on `__iter__`
and `hosts()`, and then checks the trap is armed, since otherwise it passes just as well when the
monkeypatch silently fails to apply.

### The add-target form suggested three values the validator refuses

Found by reading the file T121 was going to touch anyway, not by a test.

The placeholders were `198.51.100.10` (TEST-NET-2) and `198.18.0.0/24` (RFC 2544 benchmarking), and
**both `range_malformed` messages — the backend's and the frontend's — recommended the second one
by name**. All three are on the denylist. A user who typed what the form showed them was refused,
and a user who then followed the refusal's advice was refused again by a different rule.

Research R9 predicted this exactly, and predicted it for *fixtures*: every RFC 5737 / RFC 3849
range is non-global, so the obvious example of "a valid CIDR" is one FR-005 requires refusing. The
prediction was acted on in the test suite two phases ago and the same trap was sitting in the
shipped UI the whole time.

**There is no literal that fixes it**, which is why this took a decision rather than an edit. An
example has to be recognisable as an example — that is what the documentation ranges are *for* —
and it has to be acceptable, which no documentation range is. The only remaining literals are
somebody's real production addresses, and a scanner whose add-target form proposes a third party's
netblock is teaching the wrong habit on the one screen where scope is chosen. So the address and
range placeholders describe a shape (`a routable CIDR block`) and the hints carry the rule instead.
`example.com` stays: RFC 2606 reserves it, it is a real registrable name, and it passes.

The regression test asserts the property rather than the strings — no dotted quad in any
placeholder, hint or address/range refusal message this form can show — because the failure mode
is somebody helpfully putting a literal back.

The new hints then broke two assertions by naming the same categories the refusals name. That
overlap is deliberate: warning before a round trip is worth more than the duplication costs. The
tests were scoped to the alert region, which they should have been all along — an assertion about
what a *refusal* says should look where refusals are rendered, and the unscoped version passed only
while nothing else on the screen mentioned a public suffix.

### Verified in a browser, on a port the machine did not have free

Driven end to end against a real session: registered, confirmed through Mailpit, signed in, created
a project, added `1.1.1.0/24` and `2606:4700::/48`, opened both, and submitted `203.0.112.0/23` to
see the straddling refusal. The detail rows read **"256 addresses"** and **"Not enumerated — an
IPv6 range is matched by containment"**, and the refusal named the reserved portion. Console clean
apart from the pre-auth 401s and the 400 that was the point of the exercise.

Port 8000 was held by an unrelated project's container, which is the scenario the closed
`RECON_API_PORT` item was built for — the API ran on 8001 and the UI followed it. `launch.json`
still says 8000, since that is the documented default everywhere else and a local port conflict is
not a reason to change a committed file.

Phase 10 (T123–T132) is what remains: the cross-tenant matrix confirmation, the `derived_targets`
assertion, logging and metrics, the contract reconciliation, the a11y sweep, the quickstart by
hand, and CI.

---

## 2026-09-27 — Phase 10 (T123–T132): the coverage gap was the tracer, and the phase's own log line turned CI red

Spec 003 closes at **142 / 142**. T123–T128's code landed as `ed585aa`; T128's live-DOM sweeps,
T129's browser half, and T130–T132 ran in a cloud Linux container, which is the first time this
project's gates have run anywhere that measures the same thing CI measures. That is what found the
first item below.

Backend **1496 tests** (1475 before, +21), frontend **819 in 32 files** (803 before, +16). Against
the T005 baseline of 603 / 94.39% and 565 / 95.79%: backend **+893 tests**, frontend **+254**.
Coverage, **as CI measured it** in run `36342557413` (green on all three jobs, the security suite
243 / 243 as its own step): backend **96.06%**, frontend **94.85%**. The local run said 96.19% and
94.85%. For the first time since July the two backend figures agree, and the next section is why.

### The nine-point coverage gap was coverage.py losing lines to greenlets

Carried as a ⛔ open item with the words "nobody knows why". Now known. SQLAlchemy's async session
resumes coroutines through **greenlets**, and coverage.py's default tracer on Python 3.12 is
installed per thread, not per greenlet: every line that runs *after* an `await` which went through
the bridge is executed and not recorded. `services/projects.py` read 48% with every project test
passing; `services/targets/lifecycle.py` read 57%. The Windows venv is **3.14**, where coverage
uses `sys.monitoring` and sees them — so the *local* number was the right one all along, and
CI's was the under-measurement.

The evidence is a controlled pair on one Linux/3.12 checkout: **86.85%** as configured, which is
CI's number for `ed585aa` to the hundredth, then **96.06%** with `concurrency = ["greenlet",
"thread"]` and nothing else changed. `COVERAGE_CORE=sysmon` alone did not move it on 3.12. The
setting now lives in `pyproject.toml`, so both runs measure the same set. The earlier entries'
guess — that CI's separate `tests/security` step or the `.venv` tree differed — was wrong on both
counts, which is the argument for having left it an open item instead of a settled paragraph.

The first run in this container read **54.55%** for a different reason worth one line: the
integration tests skip with "Docker is required" when no daemon answers, and the suite still
exits 0. A coverage number from a run that skipped half its tests is a number about a different
suite. The daemon was started by hand (`dockerd`) and every figure here is from zero skips.

### `ed585aa` was red in CI, and the test was checking the wrong thing

T125 added one `audit_recorded` line per audited action. Sign-in's sanitized metadata carries
`factors: ["password"]` — which factor was used, not a credential — and it is logged as
`meta_factors`. `TestForbiddenKeys` asserted `'"password"' not in out` over the raw output, so a
**value** failed a test whose own constant is named "field names that must never appear as log
keys". CI run `36339913022` failed on it: 1 failed, 1495 passed.

The previous session did not see it because it ran only the targeted files after T125, which the
handoff said plainly; locally the test passed in a full run and failed when `tests/security`
ran alone, so order decided it. The fix parses each JSON line and collects keys at every depth,
and **asserts that it parsed at least one line** — a key check over zero lines passes, and nothing
before this said so. The value scans elsewhere in the file are untouched; they are the ones that
find a leaked password, and they are exact.

### The sweeps, and the one control under the floor

96 checks: eight states (target list, add-target in range mode, a domain's detail, a range's
detail with its exclusion, verification with a challenge issued, the target delete dialog, the
grant list, the grant detail with its exclusions) × 1280 / 390 / 375 px × light / dark ×
comfortable / compact. Each measured document overflow, every visible control's box against
SC 2.5.8's 24px (a radio or checkbox by its label), and axe's `color-contrast` in the live DOM.

- **No horizontal overflow** anywhere, including a 90-character domain at 375px.
- **No contrast violations.** axe left 1–3 nodes "incomplete" on the delete dialog only — the scrim
  makes the background undecidable for it — so those were computed directly against the dialog
  surface: lowest **5.36 : 1**, in all four appearance/density pairs.
- **The label chip was 22px tall in every combination.** It is a button in a table cell (T114),
  styled deliberately quieter than a facet, and the quietness took the line box to 22px. It now
  carries the same `min-block-size: 1.5rem` as the sort header and readout values. jsdom has no
  layout, so `a11y.test.tsx` could not have seen it; this is the Spec 002 lesson again —
  **measure the rendered boxes, not the type scale**.
- The renamed "Filter by kind" legend renders on one line at 390 and 375.

Scenario 10 was driven on the same session: the list collapses to seven `ValueCard`s at 375px and
back to the table at desktop; the pager shows no control once the list is exhausted; an empty
project explains what a target is instead of drawing an empty table; the sort control states its
choice in words, not colour.

### The quickstart's own SQL did not run

Beyond the `exec db` the previous session found (the compose service is `postgres`), running
each command rather than reading it found two more. Scenario 9's audit query errored —
`audit_action` is an enum and `LIKE` needs `action::text`. The prerequisites RLS query matched
indexes and a system catalog, so "both columns `t` on every row" could never be true of its
output; it now lists `relkind = 'r'` in `public` and returns exactly the eight Spec 003 tables,
all `t | t`.

**Not done, and recorded as such:** Scenario 5's publish-to-a-real-zone step needs a DNS zone this
project controls, and there is none. Verification's DNS path is covered by the checker tests at
the resolver seam, and a challenge was issued through the real UI; a live TXT lookup succeeding
end to end has not been witnessed. Scenario 6 — the no-DNS path SC-015 is about — does not depend
on it and passed.

### What Phase 10 found before this session, recorded because the handoff asked

1. `no_authorization_basis` sat in the `ValidationProblem` enum and **no endpoint returned it** — it
   is an eligibility reason, not a validation one. Removed from the enum.
2. Five rules (`verification_not_applicable`, `challenge_already_live`, `grant_revoked`,
   `grant_expired`, `outside_grant_scope`) were raised by `src/` with no contract test. The new
   union test caught `outside_grant_scope` on its first run.
3. The contract has **23** operations, not the 22 the task text said.
4. Two fieldsets named "Kind" shared one screen — the add form and the list filter — so a screen
   reader user moving by group heard one name for two different questions. The filter is now
   "Filter by kind".
5. Target counts and the grant expiry horizon are **log-only gauges**, per T171's cardinality
   argument: a per-organization label on a Prometheus gauge is unbounded.

---

## 2026-09-29 — PR #1: the first pull request found a path no push had taken, and a CVE behind it

Opening PR #1 (`003-target-management-qtlxop` into `master`, Specs 002 and 003 together) ran the
workflow under `pull_request` for the first time in this repository. The scan job failed twice,
for two unrelated reasons, the second hidden behind the first.

### The secret scan had never run on a pull request

On `pull_request` events, `gitleaks-action` asks the API for the PR's commit list before it
scans. The scan job's `permissions` block granted `contents: read` and
`security-events: write` and nothing else, so that call was a 403 — the response header named the
missing scope, `pull_requests=read` — and the job failed in thirteen seconds without scanning
anything. Every green scan before this was a push run, so the permission had never been needed.
`ci.yml` now grants `pull-requests: read` to that job alone (`39ff8ee`).

The lesson is the one this file keeps relearning in other shapes: **a gate proves only the paths it
has executed.** A workflow with two triggers is two workflows, and this project had only ever run
one of them.

### Behind it, pyjwt 2.13.0 had a CVE published since Saturday

With gitleaks passing, the job reached `pip-audit`, which reported **CVE-2026-102274** in pyjwt
2.13.0, fixed in 2.14.0. It was published after Saturday's green runs on the same lockfile, so
nothing in this branch introduced it — the lockfile stood still and the advisory feed moved. PyJWT
signs and verifies every access token this API issues, so it was **upgraded, not allowlisted**:
`uv lock --upgrade-package pyjwt` resolved 2.15.1, the `pyproject.toml` floor (`>=2.10`) already
admits it, and nothing else in the lock moved (`50f9d16`).

Verified before pushing: `pip-audit --strict` on the exported lockfile reports no known
vulnerabilities; ruff and `mypy --strict` clean; **1496 backend tests pass with zero skipped**,
coverage 96.06% — the skip count checked explicitly, per the Phase 10 entry. CI then went green on
all three jobs in both the push run (`36630508976`) and the `pull_request` run (`36630515637`).

The dated `npm audit` exception in `frontend/scripts/audit-ci.mjs` is the model for accepting an
advisory; nothing here needed one. A backend equivalent does not exist yet, and should be written
the first time a fix is *not* available rather than before.

---

## 2026-09-29 — Five open items closed overnight, and a plan test that asserted its own fix would fail it

Unattended work after PR #1 merged, on the items this file had already written a fix for. Each
was checked against the code or schema it describes, not against the item's own wording — which
found two of the five wrong in small ways.

### The list index, which the test was written to fail for

`ix_targets_project_status_created` could not order the list (T052a). Migration **`0012`**
adds `ix_targets_project_listing` on `(project_id, created_at DESC, id DESC)`, partial on
`status <> 'retired'` — the list's `ORDER BY` itself, behind the equality every list query
binds, and predicated on FR-031's default filter so the planner matches rather than re-checks
it. The old index stays: it still reaches `?status=` filtered rows, and dropping an index is a
decision about queries this change did not measure.

`test_the_ordering_cannot_come_from_the_index_and_says_so` failed the moment the index existed,
exactly as its docstring promised, and printed the new plan: `Index Scan using
ix_targets_project_listing`, no Sort node, at 10,000 rows. It is replaced by two tests — the
first page, then the cursor page and `order=asc` (an `Index Scan Backward`) — asserting **the
absence of a Sort node**, not only the index name, since a plan can name an index for access and
still sort.

Rewriting it found the helper's docstring wrong: it said the plan was taken with
`enable_seqscan = off`, copied from `test_targets_indexes.py`, and the code never set it. The
result is therefore stronger than the docstring claimed — the planner *chooses* the index on
real statistics with scans allowed — and the docstring now says so. It also claimed the index
led with `organization_id`; neither list index does, and the tenant filter shows up in the plan
as a `Filter` behind the `project_id` condition.

### Python is pinned, because every other declaration already was

`backend/.python-version` is `3.12`. The production image, ruff's `target-version`, mypy's
`python_version` and the constitution all said 3.12 already; the interpreter `uv sync` picked
was the one unpinned thing, and it had been 3.14 on the Windows venv since July. That
difference is also why the coverage gap in the Phase 10 entry existed at all. **The local venv
becomes 3.12 on its next `uv sync`.**

### CI now fails instead of skipping when Docker is absent

`_require_docker` skipped the database tiers when `docker info` failed, and a skip exits 0 —
Saturday's first run here read 54.55% coverage that way. It now calls `pytest.fail` when `CI` is
set and still skips on a developer machine. Checked both ways with a `docker` shim that exits 1:
an error under `CI=true`, a skip without it.

### Two task texts and a docstring, checked against what they describe

- `auth.py`'s module docstring still said the unscoped auth paths were safe because "RLS still
  matches nothing" — bug #1's disproved reasoning. It now says what the code does: all five
  unscoped paths (the item named two) bind the tenant context before touching a row.
- T016's text said `0001` grants `recon_auth` SELECT on six columns and `one_time_tokens`.
  `0001` grants neither; `0003_identity` does, and it grants **SELECT and UPDATE** on
  `one_time_tokens`, which the old text also understated.
- T064 and T143 now state the 880–900 bound the tests assert instead of "≈ 900".

Backend **1497 tests, 0 skipped**, coverage 96.06%, ruff, format and `mypy --strict` clean; the
security suite passes on its own under `CI=true`.

---

## 2026-09-29 — vitest 2 → 5: the dev advisories, and a frontend coverage figure that was mostly comments

The frontend's full-tree `npm audit` had grown to six advisories, all dev-only — the production
gate never tripped. `npm audit fix` cleared two without a major bump (brace-expansion, js-yaml;
`9ca981c`). Three of the remaining four were vitest itself, so it went **2 → 5** along with
`@vitest/coverage-v8`. vite 6.4.3 already satisfies vitest 5's peer range; nothing else moved.

**One test needed a type, and it was the test's type that was wrong.** `auth.test.tsx` typed its
mocks as `ReturnType<typeof vi.fn>`. Under vitest 5 that generic defaults to a function returning
`void`, so the one mock given a Promise-returning implementation — the spent-token test — tripped
`no-misused-promises`. It is now `Mock<typeof auth.confirmEmail>`, typed from the function it
replaces, and the `String(call[0])` that had been compensating for the untyped mock became a
redundant conversion lint could name, so it went too. The same loose type sits in 21 other test
files; lint flags none of them under vitest 5, so none was touched — a type is fixed where it is
wrong, not everywhere it appears.

**The frontend coverage figure fell 1.6 points without a test changing, and the new one is the
honest one.** Lines read 94.85% under vitest 2 and 93.29% under vitest 5; statements 94.85 →
90.96. Per-file JSON summaries from both versions, keyed by path, cover the same 58 files — but
vitest 2 counted **5,579 lines** and vitest 5 counts **1,446**. The old v8 reporter treated every
physical line as a line, and in a codebase whose comments explain every decision, most of those
are comments and type-only declarations that always read as covered. That inflated the
denominator with lines that could not fail, which is the same *kind* of error as the backend gap
closed in the Phase 10 entry, in the opposite direction. All four thresholds still clear 80%.

One thing it does not fix: **nanoid 3.3.16**, reached only through vite → postcss. npm will not
move it past the `"vite": "$vite"` override, and forcing it means adding an `overrides` entry —
a policy decision for a dev-only transitive, left for a person. Recorded in the open item.

eslint 0 errors (the 8 pre-existing warnings), `tsc` clean, **819 tests**, production audit green.
vitest 5 now prints React's error for the test that *expects* `useAuth` to throw outside its
provider; the test passes, and the noise is React reporting a render error the test caught.

---

## 2026-09-29 — The live-DOM sweep becomes a script, and its first styleguide run finds a real overflow

The target-size and overflow checks this file cites as gates were never code. Every sweep —
2026-08-06's, and Saturday's for T128 — was run by hand in a browser, which is why the open item
said they "walk production screens": they walked whatever a person opened. `/_styleguide`, where a
primitive exists before any screen uses it, was never one.

`frontend/scripts/sweep-live-dom.mjs` (`npm run sweep`) is Saturday's scratch sweep made
permanent: overflow, SC 2.5.8's 24px floor (a radio or checkbox measured by its label, the inline
link exception honoured), and axe `color-contrast`, at 1280 / 390 / 375 px × both appearances ×
both densities. It always covers the styleguide, sign-in and register, and covers the Spec 003
screens when `RECON_SWEEP_EMAIL` / `RECON_SWEEP_PASSWORD` name an account with a project and a
target. It depends on `playwright-core` only — no browser download on `npm ci`; it drives the
installed Chrome, or `RECON_SWEEP_CHROMIUM`. Exits 1 on any finding.

**Its first run reported 34 findings, and 18 of them were the sweep being wrong.** The styleguide
keeps appearance and density in its own React state and computes its accent candidates from it;
the sweep had switched appearance by setting `data-appearance` directly, as `preferences.ts` does
for the app, so the page drew light-appearance hexes on dark tokens — a combination no reviewer can
reach — and axe duly failed them. The script now switches the styleguide through its own radios.

What remained was real, and of two kinds:

- **The token grid overflowed a 375px screen by 9px**, in all four combinations. `minmax(22rem,
  1fr)` floors a column at 352px, and 352 plus two 16px gutters is exactly the 384px measured. Now
  `minmax(min(22rem, 100%), 1fr)`.
- **Two accent candidates fail contrast in dark** — violet-indigo and deep indigo, the two rejected
  ones, whose own notes on the page record that failure as the reason they lost. That is the page
  doing its job. Rejected candidates now carry `data-candidate` without `data-chosen`, and the
  sweep excludes exactly those; the chosen blue is still checked, since it is the one that ships.

Final run: **96 checks, 0 findings.** axe leaves nodes undecided on the delete dialog (the scrim)
and the styleguide (overlapping specimens); those are printed as notes rather than passed silently.
The dialog's were computed by hand on 2026-09-27 at 5.36:1 or better.

---

## 2026-09-29 — Thirteen warnings on every backend run, reduced to one that is deliberately kept

Every `pytest` run printed the same thirteen warnings, and a warning seen on every run is one
nobody reads — which is how a deprecation becomes a breakage on the next upgrade. Twelve are gone
(commit `45b1ef3` says "ten of eleven"; it was counted before the third testcontainers import
turned up, and this entry is the corrected count):

- **`src/core/revocation.py` called redis-py's deprecated `setex`**, the one production-code
  source. Now `set(key, value, ex=ttl)` — the same command semantics; the unit test's fake
  implements `set` instead.
- **`alembic.ini`** used `version_path_separator`; alembic now reads `path_separator` and warned
  that it was falling back to legacy splitting of `prepend_sys_path`. Renamed; `alembic current`
  and the round trip both confirm the configuration still resolves.
- **testcontainers** is imported from `testcontainers.community.*`, the path its deprecation
  names, in `conftest.py` and both fixtures in `test_migration_downgrade.py`.
- **Six sync tests carried an `asyncio` mark** from a module-level `pytestmark`. `asyncio_mode =
  "auto"` already runs the async tests, so the mark is dropped from both modules.

**Kept: httpx's per-request `cookies=` deprecation**, 25+ call sites across five refresh-token
test files. The obvious rewrite — an explicit `Cookie` header — is not equivalent: httpx also
persists response cookies on the shared client, so a replay test could send two `refresh_token`
values, and which one the server reads would decide whether the test still tests replay. That
ambiguity is the deprecation's own stated reason. Doing it properly means a client per test
where the jar matters, which is a change to how those tests are built, not a warning fix.

1582 backend tests, 0 skipped; ruff, format and `mypy --strict` clean.

---

## 2026-09-30 — PR #2's scan: three urllib3 CVEs, a day after the same lockfile passed

PR #2's `pull_request` run failed `pip-audit` on **urllib3 2.7.0** — CVE-2026-97687, -97688 and
-97689, all fixed in 2.8.0 — on commit `2088f8e`, which had passed the same job the evening
before. The second time in two days that the advisory feed moved under a lockfile that did not
(pyjwt, 2026-09-29).

urllib3 reaches the lock only through `testcontainers` → `docker` → `requests`, all dev
dependencies; nothing that ships imports it. It was upgraded anyway rather than allowlisted: the
fix is a plain minor release, and an exception is for an advisory with no fix, which this is not.
`uv lock --upgrade-package urllib3` moved it alone. `pip-audit --strict` on the exported lock is
clean, and — because testcontainers is exactly what starts the integration tiers — the full suite
was run on the new version: **1582 tests, 0 skipped**, coverage 96.06%.

Two feed-driven failures in two days is the pattern the open item on audit thresholds anticipated:
a scan that gates on a moving feed will go red on unchanged code. That is the gate working. What
it argues for is running it on a schedule as well as on push, so the red arrives on a quiet
morning rather than on the next unrelated PR — a CI change for a person to decide.

---

## 2026-09-30 — The last warning, and the reasoning that kept it was backwards

The 2026-09-29 warnings entry kept httpx's per-request `cookies=` deprecation, arguing that an
explicit `Cookie` header "is not equivalent" because the shared client's jar could add a second
`refresh_token`. **Measured, it is the other way round.** A probe against httpx with a jar
populated by a sign-in response:

| Request | `Cookie` sent |
|---|---|
| `cookies={"refresh_token": X}` | `refresh_token=<jar>; refresh_token=X` |
| `headers={"Cookie": "refresh_token=X"}` | `refresh_token=X` |

Per-request `cookies=` *adds* to the jar, so every refresh test since Spec 001 has sent two
values; an explicit header replaces the jar for that request. The tests were right only because
Starlette's `cookie_parser` keeps the **last** duplicate, which happened to be the one each test
named. A parser that kept the first would have made the replay tests exercise the jar's token
instead — silently, and still green.

So the rewrite is the unambiguous one, and it preserves exactly what the server was already
reading. `tests/conftest.py` gains `refresh_cookie(token)`, and the 23 call sites across the four
refresh-token test files use it (commit `77286da` says 22; one call, which also carried an
`Authorization` header, was merged by hand and missed the count). **A full backend run now prints no warnings at all** — 1582
tests, 0 skipped, coverage 96.06%.

The earlier entry is left as written; this one is its correction. It is the same lesson this file
records most often, from the inside: the reasoning was plausible, it was written down as a
finding, and one measurement would have reversed it.

## 2026-09-30 — A daily dependency scan, and the last dev advisory

Two items the 2026-09-29 summary left "for a person", taken on the owner's instruction to keep
going. Both are one-line reversals if unwanted.

**The scan now also runs daily** (`cron: "17 6 * * *"`, plus `workflow_dispatch`). pyjwt on
2026-09-29 and urllib3 on 2026-09-30 each turned an unchanged commit red and were found by the
next unrelated push; a scheduled run finds such a change on its own. Only the scan job runs on the
schedule — backend and frontend carry `if: github.event_name != 'schedule'`, since nothing they
test has changed — and scheduled runs get their own concurrency group, so the daily scan and a
push to `master` cannot cancel each other. GitHub only schedules from the default branch, so this
takes effect once merged.

**nanoid is pinned to `^3.3.18` for postcss only**, via a scoped `overrides` entry. A top-level
override would force every nanoid in the tree onto 3.x; postcss is the only consumer today, and
the scope keeps it that way if a v5 consumer arrives. The full-tree `npm audit` reports **0
vulnerabilities** for the first time since the gate existed. postcss processes every CSS module,
so the change was checked with a production build as well as the gates: eslint 0 errors, `tsc`
clean, build clean, 831 tests.

---

## 2026-09-30 — The sweep runs in CI

`npm run sweep` was a script a person had to remember. It is now a fourth CI job, **Live-DOM
sweep**, on every push and pull request (not the daily schedule, which only scans dependencies).

It needs a real stack, and each piece is the production path rather than a shortcut:

- **Postgres and Redis** as service containers, migrated to head, as the backend job does.
- **The API on `EMAIL_ADAPTER=filesystem`**, the adapter that already existed "for when a test
  needs the link back". The seed reads its confirmation link from `MAIL_OUTPUT_DIR` and follows
  it, so the account is confirmed the way a user's is — not by a database write, which is what
  the scratch version of this seed did until Mailpit was available.
- **`frontend/scripts/sweep-seed.mjs`**, dependency-free (Node's `fetch`): one confirmed account,
  a project, a domain, a 90-character domain for wrapping at 375px, an address, an IPv4 and an
  IPv6 range, a target exclusion, a grant and a grant exclusion. It prints `RECON_SWEEP_*` lines
  in `$GITHUB_ENV`'s shape; the job masks the throwaway password before appending them.
- **The runner's preinstalled Chrome** — `playwright-core` downloads no browser.

**Its first CI run swept clean and still failed.** All 96 checks passed, and then setup-uv's
post-job cache prune waited five minutes and exited 2: the API had been started with `uv run`,
and a long-lived `uv run` holds uv's cache lock. The job now starts the venv's `uvicorn`
directly and stops both servers in an `always()` step before any post-job cleanup — nothing
background outlives the steps that started it.

Its first draft used `statement_version` from `GET /attestation-statement`; the field is
`version`, and the API said so in a 400 naming the missing field, which is the problem document
doing its job. Locally the seed then ran clean and the sweep reported **96 checks, 0 findings**
against the seeded account.

---

## 2026-09-30 — The API answered before it committed

**Found by the CI sweep job's seed, on its second run.** `POST /register` returned 202, the seed
read the confirmation link from the filesystem mailbox and followed it about 70 ms later, and
`POST /confirm-email` answered *"That link is invalid, expired, or has already been used"*. The
token did not exist yet. The first run had passed; 30 immediate confirms in a row locally all
passed. It was a race, and the window was the commit.

**The cause is FastAPI's default dependency scope.** Since 0.121, a `yield` dependency's exit code
runs *after* the response is sent unless the dependency declares `scope="function"`. The exit code
of `tenant_session` and `unscoped_session` is the transaction's `COMMIT`. Measured under a real
uvicorn with a teardown made deliberately slow: the client held its response **500 ms before** the
teardown finished; with `scope="function"`, the response waited for it.

Two consequences, and the second is why this is a correctness fix rather than a test fix:

1. **Read-your-writes breaks.** Anything that acts on a 2xx at once — a fast user on an emailed
   link, the frontend reading back what it just created — can race the commit and find nothing.
2. **A failed commit was reported as a success.** The client already had its 201 when the
   `COMMIT` ran; had it raised, the write was gone and the only record was a server log line after
   the fact.

Both session aliases in `src/api/dependencies.py` now declare `scope="function"`.
`tests/integration/test_commit_before_response.py` pins it for each, and was red before the change
(`['response 200', 'commit']`) and green after.

**The first probe of this bug said there was no bug.** Driven through `httpx.ASGITransport` — the
transport every API test here uses — the ordering looked right, because the transport returns
only once the whole application call has finished, teardown included. So the new test drives raw
ASGI and records the `send` of `http.response.start` against SQLAlchemy's `after_commit`, which is
what a socket sees. The suite's 1,582 other tests could not have caught this, and no amount of
them would have: they all observe through that transport.

**Left open, deliberately:** the confirmation email is still *sent* inside the handler, before the
commit. The client now learns of a failed commit, but a message already dispatched for it points
at a token that never existed. The fix is an outbox — write the message in the transaction,
deliver after commit — which is a design decision, not a line.

1584 backend tests, 0 skipped, no warnings, coverage 96.06%.

---

## 2026-09-30 — CI was running vitest 5 on a Node it does not support

The vitest 2 → 5 upgrade (2026-09-29) raised the frontend's real Node floor to `^22.12`, and every
CI job still pinned `node-version: "20"`. `npm ci` said so on each run — three `EBADENGINE`
warnings, for vitest and two of its coverage packages — and passed anyway, because npm treats an
engine mismatch as a warning. The tests happened to work on an engine their runner does not
promise to support.

Node now has one declaration, `frontend/.nvmrc` (`22`, the current LTS), read by all three CI
jobs through `node-version-file`, and `package.json` states `engines.node: ">=22.12"` — vitest's
actual floor — so a local install on an older Node says so up front. The local container was
already on 22; your Windows machine should be too before its next `npm ci`.
## 2026-10-17 — Merge: two Spec 003 lines meet

Phase 10 ran twice after `ed585aa`: on `003-target-management-qtlxop`, merged to `master` through
PRs #1–#3 (the 2026-09-27 to 09-30 entries above), and on `003-target-management` (the 2026-10-17
entries below). The second line did not know the first had landed, so several findings below were
**made twice, independently**: the greenlet coverage tracer (master's T130 entry, 2026-09-27, is
the earlier one), the leakage test reading values instead of keys, the urllib3 2.8.0 lock bump, and
the quickstart's RLS query matching indexes. Where an entry below calls something "still open" — the
target list index, the full-tree npm advisories, the contrib extensions — master had already closed
it; the open-items table reflects the merged state. What the second line added that master did not
have: the lapsed-grant field, the org-slug collision fix, IPv4 loopback for every test container
(the 21-second connects), the body-shape contract test, `Pager`/`Filter` pluralisation, and CI's
first witness of the merged coverage setting at 96.11%.

The merge itself kept both sides' intent in five conflicts: the leakage test now has master's
vacuity guard *and* this line's non-JSON fallback and self-test; `pyproject.toml` carried the same
`concurrency` setting on both sides and keeps one comment; the quickstart takes master's stricter
RLS query (it also filters to the `public` schema); `tasks.md` keeps this line's evidence notes.

**Measured on the merged tree** (local, Python 3.14): backend **1,588 passed, 95.94%**, one warning;
frontend **848 passed in 33 files, 93.35% lines** under vitest 5 (master's last push run read
93.29%, so the drop from this line's 94.92% is the reporter change master documented, not lost
tests); ruff both ways, mypy on 80 files, eslint 0 errors with the same 8 warnings, tsc clean.
`pip-audit --strict` clean and the production `npm audit` gate clean. Two things the merge surfaced
that neither line had recorded:

- **Master's daily scan has been red every day since 2026-10-03** — and not on dependencies. The
  scheduled run scans the whole history with gitleaks, and finds 22 `generic-api-key` matches, all
  in `89ae3d1` (the Spec 001 commit): one is the fake `token=abcdef…012345` URL in
  `test_log_redaction.py`'s redaction cases, and 21 are file-content hashes in a
  `graphify-out/cache/stat-index.json` that was committed then and deleted since. All 22 are false
  positives; push-triggered runs never see them because they scan only new commits. Nobody read
  fifteen red runs — the third time this file has recorded a gate whose result nobody looked at.
- **Full-tree `npm audit` is no longer 0.** `source-map-js` 1.2.1 (GHSA-68fv-2mgg-jv7q, high,
  event-loop DoS) arrives through `vite`/`postcss` and `@vitest/coverage-v8`; dev-only, not shipped,
  and the production gate CI enforces passes. Master's line recorded 0 on 2026-09-30.

---

## 2026-10-17 — Phase 10 (T128–T131) and Spec 003 closed locally: the walk-through found what four reconciliations had not

T128's sweeps, T129's browser half, the six gates, this entry, and T132's CI run. Backend and
frontend are now witnessed on a clean checkout; the scan job's dependency fix is below.

**Backend 1498 tests, coverage 95.90%** (T005 baseline: 603 tests, 94.39%). **Frontend 829
tests in 32 files, coverage 94.86%** (baseline: 565 in 23, 95.79%) — down 0.93 points across the
whole spec, still fourteen above the floor. Ruff both ways, mypy strict on 80
files, eslint 0 errors and the same 8 pre-existing warnings, `check-direction` clean over 23
stylesheets. Each delta is read against the baseline on the same instrument; the open item about
local backend coverage overstating CI's applies to both ends of it.

### T132: CI on the pushed commit, and what it had already said three weeks ago

Run `39014174912` on `1396a9e`: **Backend green and Frontend green on a clean Linux checkout** —
the first CI witness of Spec 003 Phases 8 to 10. **The scan job was red**: `pip-audit --strict`
found 17 advisories published since the last green scan, fourteen against **pyjwt 2.13.0** — the
library that signs this service's access tokens — and three against urllib3 2.7.0. Both were
lock-only pins under open constraints (`pyjwt>=2.10`), so the fix is `uv lock --upgrade-package`
for those two and nothing else: pyjwt 2.15.1, urllib3 2.8.0, and a local `pip-audit --strict`
over the same export CI audits reports no known vulnerabilities. One pyjwt advisory listed no fix
version and cleared at 2.15.1 anyway, which is why the audit was re-run rather than inferred.

The more uncomfortable finding is the run before it. `36339913022`, on the T123–T127 commit, had
**already failed** — on `test_no_credential_shaped_key_appears_in_any_line`, the exact test this
phase found red locally and fixed. CI named it on 2026-09-27 and the branch sat red for three
weeks, because nobody read the result. That is the closed item "CI has not run green since
2026-08-04" arriving a second time in a new shape: the pipeline was running, and **a gate whose
result nobody reads is the same as no gate**. A push is not done until its run has been looked at.

**Then it was looked at.** Run `39027792782` on `c3912c6`: **all three jobs green** — backend
1,498 tests at **86.85%**, frontend 829, the scan job clean. Spec 003 is complete. The backend
figure is 9.05 points under the local 95.90%, the same gap the open item records, now measured on
a third commit; and the suite that took over an hour here ran in **3m14s** on the runner, which
is worth knowing the next time a local run looks hung.

### The fresh database would not take a registration

T129 asks for `docker compose down -v` first, and the first request against the empty stack was a
**500 on register**. Not a schema problem: `redis.exceptions.TimeoutError`. Redis was healthy and
answered `PONG` inside its container; from the host, `redis://localhost:6379` timed out and
`redis://127.0.0.1:6379` answered at once. SMTP to `localhost:1025` did the same thing — a 6.3s
connect timeout, then a 202 to the user and no mail.

It is the **third arrival of one hazard** in this file — `:8000` held on IPv6 by another project,
vite binding only `::1` — and the one that hurts most, because it fails *inside* a request rather
than at startup. `localhost` resolves to `::1` first on Windows, Docker Desktop accepts on the
IPv6 side of a published port and then hangs, and the clients differ in what they do next:
**asyncpg tries every address `localhost` resolves to; redis-py and aiosmtplib try only the first.**
That is the whole reason the database URLs in the same `.env` worked and these two did not.

`/ready` reported it correctly — `503`, `cache: failing` — which is the gate `dev.ps1` checks, so
the launcher would have refused loudly. Running the API by hand skips that, and a skipped readiness
check is how a 500 on registration becomes the first symptom. The shipped defaults in `config.py`
and `.env.example` are now `127.0.0.1` for both, with the reason beside them. **A local `.env`
copied from the old example keeps `localhost`** and keeps the failure; it needs the same two-line
edit by hand.

**The fourth arrival was in the test suite.** The backend gate then errored on every
database-backed test, and overriding `REDIS_URL` changed nothing — because the suite starts its own
Redis with testcontainers and builds the URL from `get_container_host_ip()`, which on Docker
Desktop returns `localhost`. The suite had been green here at Phase 9 on the same code, so what
moved was the machine — a Docker Desktop that now answers on `::1` and hangs — and the project had
been one environment change from an entirely red local gate. `conftest.py` now maps that host to
`127.0.0.1`. CI is unaffected either way: Linux answers `localhost` on IPv4.

### The previous commit's logging failed a security test nobody ran

The full backend run, once Docker stayed up for it, failed exactly one test of 1,497:
`test_no_credential_shaped_key_appears_in_any_line`. T125 — in the commit before this one — made
`AuditService.record` emit an `audit_recorded` line per action, and a sign-in's audit metadata is
`auth_factors: ["password"]`: the *name* of the factor used. The test's docstring says it forbids
credential-shaped **keys**; its body was a substring search for `"password"` anywhere in the output,
so it fired on a value. That commit's message records the API walk and the new tests, not a full
backend run, which is how the red got committed.

The value is correct and is the thing an operator reading a sign-in wants. The test now parses
each JSON line and collects keys at every depth, keeping the old substring check for any line that
is not JSON; a new self-test shows it catching a nested `Password` key and not firing on the value.
Nothing was weakened that the docstring promised — but the lesson is the one §Running it already
states in bold: **run all six**, and the backend suite is the slow one people skip.

### Scenario 6, by hand, with no DNS anywhere

Recorded a bug-bounty grant for `example.org` and `1.1.1.0/24`; added `example.org`, `example.net`
and `1.1.1.1`. The address target offered no challenge and said why. Attaching the grant made
`1.1.1.1` and `example.org` **Authorized / Scannable** with the grant named as the basis;
`example.net` was refused with the out-of-scope sentence. A reserved `10.0.0.0/24` in the scope was
refused with the target vocabulary. Revocation stated its cost first — *"2 attached targets
scan-ineligible immediately"* — and both targets were ineligible on the next read. The SC-013
invariant query returned `0`. Five things surfaced.

**The grant form's test proved one field of four.** It filled name, scope, link and expiry *in
that order* and asserted disabled-then-enabled. Every step before the last is disabled by the
expiry still missing, so a form that ignored the evidence link — FR-040's whole point — passed it
unchanged. Rewritten to remove each field from a complete form; deleting the `evidenceRef` check
from `complete` now fails exactly the artifact case and nothing else. Its comment had said "one
field at a time, so the assertion is about *that* field", which was the intent and not the
mechanism.

**"1 authorizations shown."** `Pager` and `Filter` took a plural noun and printed it after any
number, so every list read wrong at exactly one row — the first state every user's list is in, and
the state no fixture uses, because fixtures are built with two of everything. `noun` is now a
`[singular, plural]` pair resolved by `Intl.PluralRules` against the number the sentence is about:
the total when there is one, so *"1 of 40 targets"*. Forcing the helper to always pick the plural
fails the four singular cases and none of the plural ones.

**The contract had the wrong type for `attested_by`.** The detail screen read `attested_by.id`,
the API sent `{id}`, and `contracts/openapi.yaml` documented a bare UUID string — all three
consistent except the document. T127 reconciled routes both ways and every refusal rule; nobody had
compared the **bodies**. A new contract test reduces each documented success response and the app's
generated one to field names, nesting and kinds, and diffs them. Its first run found four drifts:
that one; `scope_statement` served on every grant but documented only on the detail; `total_count`
served on the grant list and undocumented; and `target_status` typed as a free string where the API
sends the status enum or null. All four were the contract lagging deliberate code, and the contract
is what changed. The same comparison over **Spec 001's** contract reports nineteen entries, mostly
enums the code serves as plain strings — carried below, not fixed here.

**The quickstart's own SQL did not run.** Every command said `docker compose exec db`; the service
is `postgres`. Once it ran, the RLS check matched **indexes** as well as tables, printing `f | f`
rows under an instruction that both columns must be `t` on every row; and the audit query used
`LIKE` on the `audit_action` enum, which PostgreSQL refuses. Fixed with `relkind = 'r'` and
`action::text`. The scenario checks nobody had executed were the ones that were wrong.

**A revoked grant is invisible on the target it authorized.** The resolver answers
`grant_revoked`, and an integration test pins it. The target detail says *"You hold no
authorization that is in force"* — word for word what a target that never had a grant says —
because the target response nulls `authorization_basis` once the grant is not live, leaving the
screen nothing to render the difference from. Scenario 6 says the target "reports ineligible … with
reason `grant_revoked`": the API's reader does, the screen does not. That is a response-shape
decision rather than a fix, so it is an open item rather than an edit made mid-walk. *(Closed the
same day — see the entry below.)*

### T128's measurements, and checking the instrument first

Contrast, target size and overflow were measured in the page rather than reasoned about: text
contrast against the composited background (4.5:1, 3:1 for large text), every interactive box
against WCAG 2.5.8's 24×24 with checkboxes and radios measured at their label, and horizontal
overflow of anything not inside a clipping container. Surfaces: the project screen with the
add-target form, the target list and a target detail open together; a range target; the ownership
method chooser; an **issued DNS challenge**, where an unbroken token would overflow if anything
did; the grants screen with a revoked grant's detail; and the delete dialog. Each in light and dark,
comfortable and compact, at 375px and desktop width.

**All clean** — 24 to 55 controls per surface. All-clean is the result that most needs its
instrument checked, so before trusting it a 12×12 button, a 1.13:1 span and a 3,000px div were
injected; the sweep reported all three. The axe coverage for these surfaces landed with the previous
commit.

### Spec 003, as a whole

**What was decided.** A target carries an affirmed claim, stored verbatim and *never* a basis. A
target becomes scannable through one of two bases: a proven ownership challenge (DNS TXT or an HTTP
file) for a domain, or a recorded **authorization grant** — scope, evidence artifact and expiry all
mandatory — for anything, including assets the tenant cannot control. Exclusions outrank
everything, organization-wide. Eligibility is computed by one resolver, never stored, and fails
closed.

**What the constitution amendment changed.** Principle II v1.0.0 required *ownership*, which the
product's two primary personas structurally cannot prove for the assets they are hired to test.
v1.1.0 replaced it with *authorization* and made the control stricter while doing so: an attestation
alone authorizes nothing (SC-013), a grant without evidence or an expiry cannot be recorded,
revocation and expiry bite with no grace period, and every authorized target must trace to a live
grant or a proof — the invariant the query above checks.

**What measurement contradicted.** The index named for the list's ordering could not order the
list (still open); the resolver authorized **retired** targets for three phases (Phase 8); a stored
range covered **none** of its addresses (Phase 9); the contract counted 22 operations when the code
served 23, and one documented refusal was returned by no endpoint (T127); and here, a form test
that proved one field of four, a count wrong at one, a body type the contract had wrong, and a
quickstart whose queries did not run. The pattern is the one Phases 8 and 9 named: **in every case
the visible product was right and a reader nobody looked at was wrong** — the resolver, the
contract, the scenario's SQL. Reconciliations caught what they were pointed at; running the thing
caught the rest.

## 2026-10-17 — A lapsed grant is named on the target it authorized

Closes the T129 open item. **The shape is a separate nullable `lapsed_grant` on `Target`** —
`{grant_id, grant_name, state: expired | revoked, expires_at, revoked_at}` — set while the attached
grant is not live and null otherwise.

The alternative was to keep `authorization_basis` populated and add the grant's `state` to it. It
was rejected because a non-null basis has meant *"something authorizes traffic"* since FR-046, and
readers rely on that without saying so: `TargetLifecycle`'s `hasBasis`, `AttachGrant`'s `attached`,
and eleven backend assertions that the basis is null once nothing authorizes. A revoked grant in
that field would turn each of them into a reader that treats it as authority — the
attestation-as-basis failure FR-046 exists to prevent, arriving through the response instead of the
resolver. An additive field changes nobody's meaning. And the basis is not the only thing that can
lapse, so naming it `lapsed_basis` would have promised an ownership case it does not carry: an
expired proof is already reported by `verification`.

`state` is read from `AuthorizationGrant.state`, the property the resolver uses, so revocation
outranks the window on the screen exactly as `grant_revoked` outranks `grant_expired` in eligibility
— the two cannot disagree about which. It is independent of ownership (a proof standing in for a
revoked grant does not un-revoke it), and detaching clears it, because the attachment is the only
link. The integration tests that pin `grant_revoked` and `grant_expired` now also read the target
detail and assert the same state, which is the agreement the open item asked for.

On screen: the eligibility pill says *Grant revoked* / *Grant expired* in both the list and the
detail, from one `describeEligibility` that replaced the two copies of that ternary; *Authorized by*
and the list's basis column name the grant and the date; the attach panel says the lapsed grant is
still attached and offers Detach. The server also calls a grant whose window has not opened
`expired`, so the UI says *"not yet in force"* when `expires_at` is still ahead rather than
announcing an expiry that has not happened.

**The browser found one thing the tests had not.** The first copy ended *"Attach one that is, or
prove ownership"* — on an address, which cannot hold an ownership proof (FR-026). It is now
kind-aware, with a test for each kind. Visible there and not new: an expired grant's target still
reads **Authorized** in the status column beside *Grant expired*, the lag
`test_an_expired_grant_leaves_the_status_lagging_and_nothing_eligible` pins until a maintenance sweep
exists; and a never-granted address still says *"prove ownership, or attach a grant"*, the same
kind-blindness in older copy.

The contract test was checked by breaking it: renaming `revoked_at` in the contract made
`test_spec_003_success_bodies_have_the_documented_shape` report the drift on the operations that
return a target, list and detail both, and the screen tests fail when `describeEligibility` ignores a
revocation. One process note: running prettier over `src/pages/targets/*.tsx` reflowed files this
change never touched, because the tree is **not** prettier-clean (`TargetDetail.tsx` and
`AttachGrant.tsx` were not at HEAD) and no gate checks it. The reflow was reverted and the edits
reapplied by hand; format only the files you changed.

**Numbers, local.** Backend coverage **95.94%**; frontend **836 tests in 32 files, coverage
94.92%** (829 and 94.86% before). ruff, ruff format, mypy, eslint (0 errors, the same 8 warnings)
and typecheck clean. The first full backend run reported 76 security-suite failures, every one a
refused connection: those tests use the compose Postgres, which was stopped mid-run to free the
machine. Rerun with it up, they pass. The first frontend run timed out 18 tests on a machine at
100% CPU; rerun quiet, all pass.

---

## 2026-10-17 — The nine-point coverage gap was the tracer, and the hour was 21-second connects

Three things the open items had carried, measured rather than guessed, plus a 500 found on the way.

### Local coverage did not overstate; CI's tracer under-counted

The item said local backend coverage "overstates CI's by ~9 points, and nobody knows why", and
named two suspects: the cross-tenant suite running as a separate CI step, and the local `.venv`
differing from a clean checkout. **Neither.** Both runs execute the same 1,498 tests with the same
`[tool.coverage]` block, and the per-file tables have identical statement and branch totals
(4,622 and 738). What differs is *missed* lines — 485 in CI, 147 locally — and they cluster in
service code that runs after a database call: `services/targets/lifecycle.py` 57% vs 92%,
`services/projects.py` 48% vs 98%.

CI runs **Python 3.12**, where coverage 7.15 traces with `sys.settrace`; the local venv is
**Python 3.14**, where it uses `sys.monitoring`. SQLAlchemy's asyncio layer runs every query
inside a **greenlet**, and the settrace tracer loses its place at each greenlet switch, so lines
that executed are recorded as missed. Measured on the same two test files under each tracer:
`lifecycle.py` missed **124** lines under `ctrace`, **79** under `ctrace` with
`concurrency = ["greenlet", "thread"]`, and **79** under `sys.monitoring` — and the lines only
`ctrace` missed are the ones CI lists. `pyproject.toml` now declares the concurrency. That is a
correction to the instrument, not to the tests or the floor: nothing is omitted, the 80% gate is
unchanged, and the local figure does not move. **Witnessed:** run `39035418333` on `31fe26d` read
**96.11%** on the same 1,500 tests (86.85% before), against 95.94% locally.

### The hour was mostly one number: 21 seconds

The local suite took over an hour where CI takes 3m14s. `--durations` on one file showed the
shape: three tests at **21.2s each** while their neighbours took under half a second, and 82.8s
of session setup. All three slow tests used `owner_session`, which builds a fresh engine per
test from testcontainers' URL — and that URL says `localhost`. Windows tries `::1` first, Docker
Desktop accepts on the IPv6 side and never answers, and Windows gives up on a TCP connect after
**21 seconds** (SYN retries at 3, 6 and 12). asyncpg *does* fall back to IPv4, which is why the
suite passed — but only after paying the timeout on every new connection. Pooled connections paid
it once; anything that built an engine paid it every time.

`tests/conftest.py` now maps `localhost` to `127.0.0.1` for every container URL, not just Redis.
The same file reran in **22s instead of 126s**: the three tests under half a second each, session
setup 82.8s → 20.7s. This also corrects the comment the Phase 10 Redis fix added, which said
asyncpg's fallback meant the database URLs "never needed it" — they needed it 21 seconds at a
time.

The full gate, run exactly as CI runs it with nothing overridden, then took **19m52s**, down from
over an hour: **1,500 passed, 95.94%**. That is still six times CI's 3m14s, and the remainder is
**not diagnosed** — Docker Desktop's VM, the OneDrive-synced working tree and per-test teardown
are the suspects, none of them measured. A slow local run is a slow local run, not a hang; read
its progress line before stopping it.

### Two organizations with the same name inside a minute: a 500

Registering twice in a row with one organization name returned **202 then 500** —
`organizations_slug_key`. The slug suffix was `str(org_id)[:8]`, and the first eight hex digits of
a UUIDv7 are the top of its millisecond timestamp, which changes about every 65 seconds. Names are
not unique by design; the suffix was supposed to make the slug unique and did so only across
minutes. The suffix now comes from the id's random tail (`org_id.hex[-12:]`).
`test_two_organizations_may_share_a_name` registers two "Same Name Security" organizations back to
back; it failed on the old code in two runs and passes on the new. A first run passed on the old
code too, which this entry cannot explain — the plausible cause is the two ids straddling a
timestamp boundary, unverified. Existing slugs are untouched; only new ones change shape.

### The `.env` change, verified

`REDIS_URL` and `SMTP_HOST` in the local `.env` now name `127.0.0.1` (the file is ignored; only
those two hosts changed). Measured before the change on the running stack: Redis on `localhost`
timed out at 4s and SMTP `EHLO` took 4.15s, against 0.01s each on `127.0.0.1`. After it, the API
started from `.env` alone reported `/ready` 200 with the cache healthy — the same check that read
`503, cache: failing` under `localhost` — and a registration's confirmation email arrived in
Mailpit and confirmed.

### A commit that carries another session's log entry

`c920210` was committed by path with `PROJECT-LOG.md` while the lapsed-grant session had already
written its entry into that file, so the commit holds that entry (57 changed lines where the T132
note was seven) ahead of the code it describes. It is unpushed and left as is rather than rewritten;
the feature commit that follows it makes the branch tip consistent again. The lesson is the one
the commit-by-path habit was meant to enforce and did not: a path is not a hunk, and a file two
sessions are writing to cannot be committed by path from one of them.

---

## 2026-10-17 — Spec 003 lands on master; Spec 004 is specified

PR #4 merged as `32f6b3a`, and master's run `39066292724` on the merge commit was green on all four
jobs: backend, frontend, scanning and the live-DOM sweep. Both Spec 003 lines are now on master,
and `004-scan-engine` branches from that commit.

`specs/004-scan-engine/spec.md` is written: seven stories, 40 FRs, 12 SCs, no clarification
markers. The decisions that shape it, and why:

- **It asks Spec 003's eligibility question and never answers it.** At creation, then again before
  every step a worker takes, so a grant that expires mid-scan stops the scan rather than being
  checked once at the door. Spec 003 left two obligations for this spec, and both are now
  requirements: the denylist re-applied at dispatch (FR-020/021), and the basis recorded *per scan*
  (FR-003), which the constitution requires and which outlives the grant it names.
- **The work in a scan is a real preflight step, not a no-op.** The scan resolves the target and
  checks every address against the denylist. That sends nothing to the target. It is the check
  Spec 003 deferred with *"a name that resolves into reserved space is caught at scan dispatch"*,
  and Spec 005's tools run after it. A literal no-op would have proved the state machine while
  shipping nothing a user could use, which is what Principle I rules out.
- **The outbox carries both scans and the account emails.** That closes the open item on emails
  sent before their token commits, by the mechanism R7 deferred to this spec, and it is what makes
  SC-006 (*zero scans lost or duplicated*) testable rather than hoped for.
- **A user retry is a new scan, not a reopened one.** Terminal states stay terminal (FR-012), and
  the retry passes a fresh eligibility check, because the grant that allowed the first attempt may
  have lapsed since.

`/speckit-clarify` then ruled four questions the same day. Three confirmed what the draft assumed:
deleting a target deletes its scans and keeps their audit entries; one active scan per target, with
a second request refused; and US6's email migration stays in this spec, with test-first and
security review because it touches the authentication path. **One changed the state machine**: a
scan stopped for lost eligibility, the denylist or a changed target now ends **Blocked**, a fifth
terminal state, not **Failed**. "Authorization stopped this" and "this broke" were different
answers sharing one state and told apart only by a reason code, which is how the more important of
the two gets lost in a failure count. An edit to a target's value blocks its active scan as *target
changed* rather than being refused. The numeric defaults (3 retries, 15-minute ceiling, 5 running
per organization) remain operator configuration and were left to the plan.

---

## 2026-10-17 — Spec 004 planned: the guard is the load-bearing piece, and the spec miscounted its emails

`/speckit-plan` wrote `plan.md`, `research.md` (R1–R10), `data-model.md`, `contracts/openapi.yaml`,
`contracts/component-states.md` and `quickstart.md`. The Constitution Check passes on six gates
(VII is N/A) with Complexity Tracking empty. **Gate V gets its first non-N/A verdict in this
project.** The decisions most likely to be questioned later:

- **The outbox is a Postgres table, and a separate relay publishes it to Celery (R1).** Delayed
  work also goes through it: retry backoff, capacity waits, and the 15-minute deadline. It does
  not use Celery's ETA, which on Redis holds the timing in worker memory where no query can see it.
- **The relay gets a new role, `recon_relay`, that can read one table (R4).** The rule `0007`
  documented for `recon_maint` applies again: cross-tenant work gets a narrow, policy-scoped role,
  never `BYPASSRLS`, and never a wider existing role. The worker gets **no** cross-tenant privilege.
  It binds the organization from its instruction, and a test runs a step with a session that raises
  on any unbound tenant read.
- **Resolved addresses clear the denylist, not the eligibility resolver (R5).** Asking eligibility
  about each address would refuse almost every domain scan, because a verified name does not
  authorize its hosting provider's IP. It would also quietly redefine Spec 003's answer, which this
  spec promised not to do.
- **Outbound messages are sealed and scrubbed (R7).** An outbox row holding a confirmation link
  holds a working credential. `one_time_tokens` was built to store only hashes, and a plaintext
  outbox column would have undone that design one table over.

**The spec was corrected at the plan gate.** FR-035 named three account emails. `api/v1/auth.py`
has five `_send` call sites. One of the two the spec missed is the duplicate-registration notice,
the branch Spec 001's anti-enumeration timing guarantee exists for. Moving only the new-account
branch onto the outbox would have created the timing difference FR-037 forbids. FR-035 and its
assumption now say five.

**Tasks generated the same day**: 95 tasks in ten phases (US1 17, US2 9, US3 6, US4 7, US5 8,
US6 7, US7 3, plus setup, foundational and polish). The MVP is **US1 and US2 together**, because a
scan engine that can launch before it can refuse has already sent traffic it should not have.
Two ordering choices are deliberate. The state tests are **generated from the transition table**
(T009), so a transition cannot exist without its test. US6, the email outbox, depends only on the
foundational queue, so a second developer can build it alongside the scan path.

**`/speckit-analyze` then found one critical and four high issues, all fixed in the artifacts on
2026-10-18 (97 tasks now).** The critical: constitution gate 7 requires a security review for
changes to scan dispatch, and only US6's review had a task; T093a adds it. The high issue worth
remembering is **H2: nothing re-ran a scan whose whole worker had died.** The plan leaned on
Celery's `acks_late` redelivery, which on Redis waits for `visibility_timeout` (an hour by default)
before returning the message. The lease would lapse, but nothing was watching it. A
`scan.lease_check` outbox instruction now re-arms itself with each lease (T041a). The other three:
lease takeover recorded a Running → Running edge that FR-010 does not have; terminal audit entries
had no task (they now live in `apply_transition`, so no path can skip them); and live status had no
test. The mediums fixed with them: target deletion used a non-existent Running → Cancelled edge;
the spec's *unresolvable* edge case contradicted R5; and "visible to an operator" is now defined
as a row plus a metric.

---

## 2026-10-18 — Spec 004 Phases 1–2: the venv finally ran CI's Python, and it found a bug

Setup and Foundational (T001–T032): the lifecycle table, migration `0013`, the relay role, the
outbox, the relay, the Celery app, and the preflight resolver. No user story yet; nothing a user
can see changed.

### The baseline is two numbers, and only one is clean

T005 asked for a pre-change baseline. Adding Celery re-synced the venv, and the sync moved it from
**Python 3.14 to 3.12**, as `backend/.python-version` has required since 2026-09-29 (the open item
said it would happen "on the next `uv sync`", and this was that sync). The baseline therefore ran
on CI's interpreter for the first time locally: **1,669 passed, 4 failed**. The coverage figure
from that run (85.69%) is **not** a clean baseline, because the new Spec 004 modules were already
in `src/` at 0% while it ran. The clean pre-change figure stays the merge entry's 95.94% (3.14).
The run also took about 55 minutes against 20 on 3.14. The settrace tracer, with greenlet
concurrency switched on, is much slower than `sys.monitoring`, which is the cost of measuring
what CI measures.

### The four failures were a real bug the precise clock had hidden

All four were `AuthThrottle`'s source tier, and none was flaky. `record_source_failure` added each
failure to a sorted set under the member `f"{time.time()}:{id(self)}"`. On Windows, Python 3.12's
`time.time()` advances in steps of about 15 ms (3.13 switched to the precise clock), so five
failures recorded inside one step were **one member**, and the throttle counted one. `id(self)`
does not help, because one throttle records all of them. The member is now a `uuid4`; the score
still carries the time. CI's Linux clock is precise, so CI never saw it. The venv on 3.14 never
saw it either. The interpreter pin existed to make local runs match CI, and this was the first run
where they did.

### `celery[redis]` and testcontainers cannot both have their redis extra

`kombu[redis]` caps redis-py below 6.5, while testcontainers 4.15's `redis` extra requires 7 or
newer. uv satisfied both by **silently downgrading testcontainers to 4.13.3**, which has no
`testcontainers.community`, and every integration test errored at setup. The extra existed only
to give `RedisContainer` a client for its readiness probe, so it is gone, and the suite starts
Redis as a generic container that waits on the server's own ready line. redis-py is 6.4 (from
8.0); the API's use of it is unchanged.

### Two defects the tests found in code written an hour earlier

- `workers/app.py` read settings **at import**, so importing the task module anywhere without a
  configured environment (pytest collection, or a CI step) crashed. Celery's `add_defaults` takes
  a callable it evaluates on first use, so the configuration now waits until it is needed.
- The first race test had no race. `asyncio.gather` let one cancel commit before the other read
  the scan, so the second asked for Cancelled → Cancelled and `apply_transition` rightly refused it
  as an illegal edge. A barrier now makes both sessions read before either writes.

### Measured at the end of Phase 2

Full backend gate on Python 3.12, run exactly as CI runs it: **1,751 passed, 0 failed, 94.91%**.
Then 6 more tests (the repositories at the index verdict, and the worker's per-process loop),
added because `repositories/scan.py` read 0%. FR-008's typed conflict should not wait for US2 to
be proven. Frontend unchanged at **848 passed, 93.35% lines**. Ruff passes both ways and mypy is
clean on 91 files. Migration `0013` round-trips through `downgrade base` with a row in each new
table, and `recon_relay` is gone at base.

**Witnessed on Linux:** CI run `39101392611` on `5e63daf` passed all four jobs. Backend
**1,757 passed, 0 skipped, 95.73%** in 4m05s, the cross-tenant suite 261 passed, and the frontend
848 passed. Local (94.91%) and CI (95.73%) now differ by under a point, on the same interpreter.

Three things recorded rather than resolved:

- **The test-first tasks were not watched failing.** T020, T021 and T029 were written before
  `0013` existed in the tree, but their first execution already had the migration, so nobody saw
  them red. They do assert the right things: the guard in T029 has a negative control that fails
  by name, and T021 removes the relay's policy to show the grants alone see nothing. But
  Principle IV asks for the failure to be *visible*, and it was not. Stated plainly so the
  security review (T093a) can weigh it.
- **Frontend timeouts under load are not failures, and look like them.** Run beside the backend
  suite, `grants.test.tsx` and the styleguide axe test timed out twice (5 s and 20 s). Idle, all
  848 pass. A red vitest run on a busy machine needs a rerun before anyone reads it.
- **One order-dependent failure did not reproduce.** A hand-assembled run (new integration files,
  then `tests/security`, then `tests/unit`) failed `test_target_log_context.py` twice. The log
  lines it reads from stdout were absent. Every narrower combination passed, and so did the full
  suite in its real order. Not explained. If it returns, its ordering is the clue.

---

## 2026-10-18 — Spec 004 MVP (US1 + US2): a scan runs only while it is authorized

Phases 3 and 4 (T033–T058). A user can start a scan of an eligible target and watch it reach
Succeeded; an ineligible target is refused before a scan exists; and a scan whose authority lapses
is **Blocked** before its next step. Not committed yet.

### What was built

- **Dispatch** (`services/scans/dispatch.py`): eligibility first, then the scan, its creation
  transition, its `scan.run` instruction and `scan.created` in one transaction. A refusal writes
  `scan.refused` through `durable_tenant_transaction`, because the request's own transaction rolls
  back. FR-007 and FR-008 are decided by the two unique indexes inside a savepoint, not by a
  pre-check.
- **Execution** (`services/scans/execution.py`): the take under an organization advisory lock and
  a row lock, the per-step guard (value comparison, then the resolver) at the take and again
  immediately before the step, lease renewal while the step runs, and `scan.lease_check`, which
  recovers a scan whose worker died as Running → Queued `worker_lost` → Running.
- **Preflight** (`services/scans/preflight.py`) imports `services/targets/denylist.py` and checks
  every resolved address. One reserved address among several blocks the scan, ownership basis or
  not.
- **API**: `POST /projects/{p}/targets/{t}/scans` and `GET /scans/{id}`. Targets gain
  `active_scan` and `last_scan`.
- **Frontend**: `ScanState` and `ScanTimeline` on `/_styleguide` first, then the scan page and the
  scan action on the target panel.

### What was measured rather than assumed

- **The ⚠️ tests were written after the code, not before it.** Principle IV asks for them to be
  seen failing first, and they were not. What stands in is mutation against the finished code:
  disabling the guard's eligibility check failed exactly the six eligibility-guard tests (the
  value-change test survived, correctly: it is a separate check); skipping the pre-step guard
  failed T052 by name; skipping the creation check failed all fifteen T050 cases. The security
  review (T093a) should weigh this alongside the same gap recorded for Phases 1–2.
- **FR-019 was observed, not inferred.** Six scans under a limit of two: a resolver counting
  overlapping lookups peaked at exactly 2, and a poller counting Running rows never saw more.
- **The real-worker test runs.** A `celery worker --pool=solo` subprocess on the test Redis took a
  scan from `POST` to Succeeded in about 40 s, including startup. Its resolver is the quickstart's
  `DEV_RESOLVER_OVERRIDES`, since a test cannot install a fake in another process.
- **The relay's cross-tenant read reaches into tests.** Two lease-check tests passed alone and
  failed in the full suite: a relay pass also claimed rows earlier tests left pending, and
  `[(...)] = await engine.relay_once()` unpacked three. The inline engine now delivers only the
  test's own organization, and the tests use `relay_mine()`. Re-run in an order that leaves
  pending rows, they pass.

### Decisions made while building

- **`/scans?id=…`, not `/scans/:id`.** `route-reachability.test.ts` matches links against declared
  paths by string, and no route in this app has a parameter. A query keeps the scan page one
  declared path.
- **No TanStack Query.** R8 names `refetchInterval`, but no page calls `useQuery` and
  `shell.test.tsx` renders the routes without a client. `useScan` is the service-module shape
  every page uses, with a 2 s timer cleared on unmount and on a terminal state.
- **Spec 004's contract joined `CONTRACT_PATHS` at T039, not T090**, with its four unbuilt
  operations in `NOT_YET_IMPLEMENTED`. Spec 003's body-shape gate accepts exactly `active_scan` and
  `last_scan` as served-not-documented on target bodies, citing Spec 004's contract footer, rather
  than Spec 003's contract being edited.
- **Pulled forward, partly tested.** The step must answer every preflight result, so the
  `unresolvable` → Failed branch, transient-error retry scheduling and dead-lettering (T066's
  code), and finishing a Cancelling scan (part of T062) are in `execution.py`. Three tests pin the
  unresolvable, retry-then-succeed and lease-renewal paths. Their full stories remain T060, T065
  and T067.
- **`useId()` cannot be used on the target panel.** The a11y suite asserts identical markup across
  presentations, and a generated id differs between renders. The scan action's ids derive from the
  target id.

### Numbers

Backend full run (Python 3.12, with coverage, about 55 minutes): **1,831 passed, 2 failed, 94.78%**.
The two failures are the order-dependent pair above, fixed after the run, which re-pass with 3 new
tests added. No backend source changed after it. `execution.py` was 68% in that run, before the
three outcome tests. Frontend: **884 passed** (848 → 884), **93.26% lines**. Ruff, ruff format and
mypy (96 files) are clean; `tsc` is clean and eslint has the same 8 pre-existing warnings.

Not done: CI has not run this; nothing is committed; quickstart scenarios 1–4 were not run by hand
against a database created empty; and the scan screens were checked on `/_styleguide` (no
horizontal overflow at 375 px, distinct tones and glyphs for Blocked and Failed) but not
end-to-end in a browser, because port 8000 is held by another project's container here.

---

## 2026-10-18 — Spec 004 US3: a scan can be stopped, and deletion stops it first

Phase 5 (T059–T064). A Queued scan is cancelled at once; a Running one goes Cancelling → Cancelled
at the worker's next check; deleting a target or project stops its active scans before the
cascade. The **Cancel** control asks for confirmation only when the scan is Running.

### Decisions made while building

- **One lock decides the race.** Cancel takes the scan's row lock, the lock the worker takes
  before recording an outcome. A cancellation racing a success is settled by whichever commits
  first, and the loser reads the winner's state: the request gets `409 scan_terminal` naming
  `succeeded`, or the worker finds Cancelling and completes it. No retry loop. The test runs the
  two truly concurrently and asserts exactly one terminal audit entry either way.
- **The lease renewal is the cancellation check, and it had to get faster.** A renewal succeeds
  only while the scan is Running, so a Cancelling scan's step stops at the next renewal. At the
  configured 15 s that could outlast SC-005's 10 s, so a held step now renews every
  `min(renewal interval, 2 s)`. One conditional `UPDATE` every 2 s per running scan.
- **Who cancelled is the actor even when the worker finishes it.** Running → Cancelling writes no
  audit entry (it is not terminal); the worker's Cancelling → Cancelled names
  `cancelled_by_user_id` as the actor of `scan.cancelled`. A deletion's stop is the system's,
  with the basis in metadata, which is what lets the audit log alone answer what authorized a
  scan whose row the cascade removed.
- **`Dialog` is extracted, as the open item asked when a second dialog arrived.** Focus in, trap,
  return, Escape-cancels and scroll lock moved out of `ConfirmDelete`; the typed-name gate stayed.
  `ConfirmDelete`'s existing tests pass unchanged (280). The mount-only focus effect reads
  `initialFocus` through a ref rather than suppressing `exhaustive-deps`.

### Numbers

Backend, every suite this phase touches (contract, security, unit, the scan, target, project and
audit integration files, and the real-worker test): **1,305 passed, 0 failed**. Not the full
55-minute run. Ruff, format and mypy clean. Frontend **894 passed** (884 → 894), 93.2% lines;
`tsc` clean, eslint at the same 8 warnings. Mutation-checked: removing the stop from target
deletion fails its test by name. Not run: CI, and the quickstart by hand.

---

## 2026-10-18 — Spec 004 US4: retries, a deadline, takeover, and a user's Retry

Phase 6 (T065–T071). Before it, CI run `39124219292` on `0fd7893` (MVP + US3) passed all four jobs
on Linux: backend **1,847 passed, 0 skipped, 95.75%**, the security suite 266 passed, frontend
894 passed. That was the first Linux run of the scan engine, the real-Celery-worker test included.

### Test-first, this time watched failing

Unlike Phases 3–5, the two ⚠️-shaped pieces of this phase were written before their code and run
red: the seven retry contract tests (six failed with `404`; the unknown-id one passed vacuously),
and the four deadline tests (no `scan.deadline` was ever armed). Then the code, then green.

### What was built and decided

- **`scan.deadline`** is armed once, at the first take, for `deadline_at`. It is deliberately not
  guarded on the lease: its job is to stop a worker that has not stopped itself. That worker's
  next renewal fails, and its late result is discarded. A Queued scan is left alone, because
  FR-010 has no Queued → Failed `timed_out` edge.
- **User retry** goes through `create_scan`, so eligibility is asked afresh and FR-008 still holds.
  A retried target that was retired since answers `422` with `target_retired`. `scan.retried` is
  written only when a new scan is created.
- **Retry and dead letters were already in the MVP**, and are now tested. Measured from the outbox
  rows, the waits are 0.02, 0.06 and 0.18 s at a 20 ms base, and the fourth failure dead-letters
  the instruction with `servfail`.

### A red frontend run that was the machine, not the change

The full vitest run failed ten tests, all timeouts unrelated to scans. Isolated, two `a11y`
"every surface … dark" tests still timed out at 60 s. **The control settled it**: with this
phase's changes stashed, the already-committed code (green in CI) failed the same two tests the
same way. CPU was at 100%, with OneDrive's sync service the top consumer. The repository lives in
a OneDrive folder and vitest's coverage writes many files. Recorded as an open hazard rather than
fixed: a red local frontend run here needs a load check before anyone reads it.

### Numbers

Backend, the suites this phase touches (contract, security, unit, the scan, worker, relay and audit
integration files, and the real-worker test): **1,271 passed, 0 failed, 0 skipped**. Ruff, format
and mypy clean. Frontend: the new `retry-scan` tests and every test outside the two load-bound
a11y cases pass; `tsc` clean, eslint at its 8 warnings. Not yet run: CI for this commit.

## 2026-10-19 — Spec 004 US5: history per target and per project, and a live scan panel

Phase 7 (T072–T079). Two list operations, the dashboard's scan area, and the screens for both.
`NOT_YET_IMPLEMENTED` is **empty again**: these were the last two of Spec 004's six operations.

### What was built and decided

- **Both lists share one query shape**, `ScanRepository._history`: one equality, then
  `(created_at DESC, id DESC)` with the row-value cursor on the same pair. That is the shape of
  `ix_scans_target_listing` and `ix_scans_project_listing`, and T077 pins it. At 10,000 rows over
  eight targets, on statistics `ANALYZE`d through the owner and with sequential scans allowed,
  the first page and a cursor page of both lists are index reads with **no Sort node**.
- **The project list keys on `scans.project_id` and never joins `targets`.** A retired target's
  scans stay in it (US5 AS2), and its own history stays readable: retirement takes a target out of
  scope for new scans, not out of the record. A join filtering on target status is the edit that
  would have quietly dropped them, so the docstring names it.
- **The owner is resolved before listing**, so a foreign or mismatched project or target is `404`,
  never an empty page. The generated matrix covers the random-id case; a new test in
  `test_cross_tenant.py` covers the mixed one, *my project with their target*.
- **The scans panel replaced Spec 001's `UnavailablePanel`.** Its zeros are now readings, so the
  FR-023 tests narrowed to Findings rather than being deleted, and a new test asserts the empty
  panel reads `0`s explicitly. The UI still does not draw a row of zeros for "nothing has been
  scanned": it says so and links to the projects list (`component-states.md` §5).
- **Blocked and Failed are two fields everywhere**: the schema, the service, the client's Zod
  schema (which refuses a merged count), and the screen. Both count by `finished_at` within 30
  days, so the window is about when a scan *ended*.
- **`render_scan` and `user_refs` moved** from `api/v1/scans.py` to `services/scans/views.py`,
  because the dashboard service needed them and a service importing a route module inverts the
  layering.
- **The history UI's filter lives in the address**, under a per-list parameter (`target_scans`,
  `project_scans`), because the target panel sits inside the project page and a shared `?state=`
  would make the two lists filter each other. "Active" is one option standing for the union of
  Queued, Running and Cancelling, which is what the repeatable `state` parameter is for.
- **A list holding a live scan re-reads its first page only**, and merges it in front of anything
  paged in after it. A live scan is that target's newest by FR-008, so it is almost always on page
  one; re-reading every loaded page would cost one request per page every two seconds.

### A formatting mistake, caught before commit

`prettier --write src` reformatted about thirty files this phase never touched. Lint does not
enforce prettier, and two files the phase *did* touch (`Projects.tsx`, `a11y.test.tsx`) were not
prettier-clean at `HEAD`. The untouched files were restored, those two were re-edited by hand, and
prettier ran only on files that were clean at `HEAD`. The diff is this phase's changes and nothing
else. Run the formatter per file in this repository, never per directory.

### Numbers

All six local gates are green. Backend: ruff check, ruff format and mypy clean. The full suite
collects **1,884** tests and exits 0 with no failure or error lines (this repo's `-q` addopts
hide the pass-count line, so the count is from `--collect-only`). Coverage is **95.92%**.
Frontend: eslint at its 8 standing warnings, `tsc` clean, vitest **917 passed in 41 files**,
statements 90.72%.

The first full frontend run had **33 failures, all this phase's own**, and none were load. The
target panel now holds a history that uses the router, so the two suites that mount
`TargetDetailPanel` without one threw `useLocation()`. `shell.test.tsx` still had the
`unavailable` scans fixture. `a11y.test.tsx` settled on "the column header named Target",
which the project history now also has. The fixes were a `MemoryRouter` wrapper, a `listScans`
stub (a11y's has one ended scan, so axe audits a populated history table), and a settle query
scoped to the targets table.

**Checked live** against the dev stack (migrated `0011` → `0013` on the way), with six seeded scans
across two targets. The dashboard showed active 1, Blocked 1 and Failed 1 apart, and the five
newest scans in order, with the cancelled sixth left out. `?project_scans=failed` loaded with
*failed* selected and one row. Choosing *active* rewrote the address and polled every two
seconds while the Running scan was listed. The target panel listed only its own three scans. At
375 px the history became three value cards with nothing past the viewport. The one 500 in the
console was `/auth/refresh` sent while uvicorn was still reloading.

One limit found doing that: the project section opens by a button, not by the address, so a
reload keeps `?project_scans=` but closes the section that reads it. The filter survives the
reload; the open project does not. That is the project page's existing state model, and changing
it is out of scope here.

Not yet run: CI for this commit, and the live-DOM sweep.

---

## 2026-10-19 — Spec 004 US6: account emails leave only after the commit that makes them true

Phase 8 (T080–T086). All five Spec 001 sends (confirmation, resend, reset, the duplicate-registration
notice, the password-changed notice) now write a sealed `outbound_messages` row and a
`message.deliver` instruction in the request's own transaction. Nothing is sent inside a request.
This closes the oldest Spec 004 debt: the open item *"Emails are dispatched before the transaction
that makes them true commits"* (see Open items).

### Red first, for the right reason

The ⚠️ tests were first run against a stub `enqueue_email` that still sent synchronously, the way
`_send` did. An import error would also have been red, but it proves nothing. Under the stub,
**all five** rolled-back sends arrived in the mailbox: the defect, reproduced per call site. Failure
is injected by wrapping `enqueue_email` to record and then raise, which is exactly where `_send`
sat: after the message exists, before the commit.

### Decisions

- **Sealed, bound to its row, scrubbed by the table.** AES-GCM with the message id as associated
  data, so a body moved onto another row does not open. `ck_outbound_messages_scrubbed` refuses a
  delivered or undelivered row that still holds ciphertext, so scrubbing is enforced by the schema,
  not just by the worker. An undelivered message is scrubbed when its retries run out, not only at
  expiry, since nothing will ever read it again.
- **The retry is scheduled before the attempt it backs up.** Delivery claims the instruction by
  compare-and-set (a second delivery of the same instruction stops there), schedules the next
  retry, and only then calls the provider, outside any transaction. A worker that dies mid-send
  leaves that retry behind, so a crash costs a delay and not the email. On success the spare
  retry is cancelled. This ordering creates a race: a retry could start while its own attempt is
  still waiting on SMTP. So settings now require `MESSAGE_RETRY_BASE_SECONDS` to exceed
  `EMAIL_TIMEOUT_SECONDS`, and the base is 15 s rather than the scan engine's 5 s.
- **`MESSAGE_SEALING_KEY` is required in production** and derived from `SECRET_KEY` elsewhere, so
  CI and laptops need no new secret. A derived key in production would tie every queued message to
  `SECRET_KEY`, and rotating one would strand the other's ciphertext.
- **The duplicate-registration branch binds the found organization** before writing, exactly as
  `request_password_reset` already did (research R7). It is the same kind of write as the
  new-account branch, and neither waits on a provider.
- **Privileges are narrow.** `recon_app` gets `SELECT`, `INSERT` and `UPDATE` on the table and no
  `DELETE`, because the row is the operator's record. `recon_relay` gets nothing. The auth-role and
  relay negative-privilege tests name the table too.

### Thirty test call sites changed, and why that was the honest fix

Every test that followed an emailed link read a recording sender synchronously. With delivery
after commit, the sender is empty until a worker runs. The alternative was a hook that delivers
after every test request, which would hide exactly the asynchrony this story introduces. Instead,
reading is now async and delivers first: `deliver_pending_messages()` in `conftest.py` runs due
`message.deliver` instructions through `tasks.execute`, tenant-bound as in a worker, and touches
nothing else. Two tests that cleared the sender between requests now deliver first, because the
first request's message would otherwise arrive after the clear.

### Numbers

Backend: ruff check, ruff format and mypy are clean. The full suite collects **1,915** tests
(1,884 at US5, so 31 more) and exits 0 with no failure or error lines. Coverage is **95.89%**
(95.92% at US5). The frontend is untouched by this phase, so its gates were not re-run.

### CI, and a claim in the US5 entry that was false

The first push (run `39245670880`) passed the backend job on Linux and failed two others.

- **Frontend typecheck, inherited from US5.** `tests/targets-verify.test.tsx:428` passed a second
  argument to `rerender`, which takes one; the wrapper carries over from the original `render`.
  US5's run `39195836210` had already failed on it. **The US5 entry above says `tsc` was clean.
  It was not**: the check reproduces locally on that commit. The likely cause is that the
  typecheck was read from a run that did not include the final edit to that file. The entry is
  left as written, and this correction stands beside it.
- **The live-DOM sweep, caused by this phase.** Its seed confirms an account by reading the
  confirmation email from disk. CI's sweep job started only the API, so after US6 nothing ever
  delivered the email. The job now starts the relay and a Celery worker, and waits for each
  before seeding: the relay's `relay_started` line, and a worker answering `inspect ping` over
  the broker, which proves it is consuming whatever its logging prints. This is T092's CI half,
  pulled forward because US6 made it necessary. `scripts/dev.ps1` is still T092's.

Run `39246424886` on `599469d` is **green on all four jobs**. Backend: 1,915 passed and **none
skipped**, so the integration suite really ran, at 95.89%. Frontend and security pass. The sweep
seeded its account through a worker-delivered email.

### Not done here

- **The constitution's security review of the authentication-path change** (Phase 8 requires it
  before merge, separately from T093a's). Not self-certifiable; recorded in Open items.
- FR-038's other message metrics and readiness (US7). Only `messages_undelivered_total` exists so
  far, because T083 asserts it.

---

## 2026-10-19 — Spec 004 US7: the engine reports on itself

Phase 9 (T087–T089). FR-038's metrics, the broker in `/ready`, and one request's ID followed
across a retry to its outcome.

### Decisions

- **Scan metrics come from `lifecycle.apply_transition`.** Every scan state change goes through
  it, so neither the worker nor the API can move a scan without moving the metrics: the
  test's cancel of a Queued scan, done by the API, counts the same as a worker's outcome.
  `scan_outcomes_total{state,reason}`, `scan_retries_total`, and the `scan_wait_ms` and
  `scan_run_ms` histograms live in the registry. Their labels are the closed state and reason
  sets.
- **`scans_running` is a gauge, log-only**, emitted whenever a scan enters or leaves Running,
  with the organization from structlog context. It follows T171's rule for every per-tenant
  level: a registry label would grow one key per customer.
- **`scan_wait_ms` is creation to first take only.** A retry also waits, but that wait is its
  backoff, which is configuration, not load. Folding it in would make "workers are behind"
  indistinguishable from "a resolver is failing".
- **`outbox_dead_total` is counted in `OutboxRepository.finish`**, the one place an instruction is
  dead-lettered, so the no-handler path is counted too.
- **The broker check pings `BROKER_URL` itself.** It defaults to the cache's Redis, but in a split
  deployment the cache answering says nothing about the queue. `/health` still touches nothing,
  and its test now spies on the broker check too. The readiness schema in Spec 001's contract
  keys dependencies with `additionalProperties`, so naming `broker` is within it.
- **T089 was mutation-checked, and the first mutation was the wrong one.** Removing the retry's
  explicit `correlation_id` left the test green. That is correct: inside the worker,
  `enqueue` defaults to the ID `execute` bound from the instruction. A fresh ID on the retry
  fails it, so the test is sensitive to the property it names.

Also corrected: `EMAIL_SEND_DURATION`'s comment still said email was sent on the request path.

### Numbers

Backend: ruff check, ruff format and mypy are clean. The full suite collects **1,927** tests (12
more than US6) and exits 0 with no failure or error lines, at **95.92%**. The frontend is untouched.
CI run `39255614011` on `b082420` is **green on all four jobs**: 1,927 passed with none skipped,
at 95.92%.

---

## 2026-10-19 — Spec 004 Phase 10: the quickstart run end to end, and two things it found

T090–T093. The contract reconciled down to the bodies, the scan screens in the a11y matrix and the
live-DOM sweep, the relay and worker in `scripts/dev.ps1`, and all nine quickstart scenarios run
against an empty database. T093a, the security review, is not done: it needs a reviewer.

### Found by doing it

- **The scan lists' contract was missing a field the API sends.** T090's body comparison reported
  `total_count` served and undocumented on both lists. The code is right (null by design, as Spec
  003's lists send it), so the contract was corrected. The same task added T127's rule check for
  Spec 004, which names its four refusal rules in prose and two problem schemas rather than one enum.
- **`dev.ps1` called an occupied port free.** Another project's Docker container published :8000
  through `[::]`, which `Get-NetTCPConnection` does not list. The preflight passed, the API window
  failed to bind, and the stranger answered every probe with 404 until a 120 s timeout. An HTTP probe
  was tried first and also passed, because that container's first reply was slower than any timeout
  worth waiting. A TCP connect is the check that works. It now refuses in seven seconds and names
  `-BackendPort`.
- **`.env.example` had no `RELAY_DATABASE_URL`**, so the relay could not start from a fresh copy.
  Added, with the note that migration 0013 takes the role's password from it.
- **Two a11y traps, both about mocks.** `useScan` calls `fetchScan` inside its own module, where a
  mocked export never reaches, so the scan detail is stubbed at `fetch`, as `scan-polling.test.tsx`
  does. The four-presentation loops also never reset mocks between surfaces, so a new surface
  inherited the retired surface's target until it set its own.

- **The sweep's first populated run failed SC 2.5.8, which is what T091 was for.** CI run
  `39302745607`: 160 findings, three defects. The history's state link was 15px tall (a badge's
  line box), the dashboard's scan rows 22px, and the scan page's "Back to projects" 23px. None had
  been measured because no sweep had ever seen a scan. `.rowLink`, used only by Spec 004, now
  carries the 24px floor that `WorkspaceShell`'s mark link does; the back link has a `.headLink`.

### The quickstart run (T093)

Run on `recon_quickstart`, a database created for the run, rather than by dropping the developer's
`recon`. Every account, target and grant went through the API; mail went through Mailpit; each
outcome came from a worker with the development switches each scenario names. All nine pass:

1. Queued → Running → Succeeded in 0.87 s; the page showed Succeeded 2.9 s after the click with no
   reload, with the user, basis, transitions, one attempt with its address, and the target's last scan.
2. Three refusals, three reasons (`no_authorization_basis`, `target_retired`, `project_archived`),
   each audited, no scan created.
3. Grant revoked while Queued: Blocked, `grant_revoked`, no attempt; dashboard Blocked 0 → 1, Failed 0.
4. A resolved RFC 1918 address: Blocked, `denied_by_denylist`, `10.0.0.1` recorded.
5. Cancelled at once while Queued and never run; Cancelling at once while Running, Cancelled in
   1.8 s (SC-005: 10 s). Two cancels while Cancelling returned the same scan, one audit entry.
6. Worker killed with `taskkill /F`: `worker_lost` **55.2 s** after Running, then Succeeded; two
   attempts, the first `lease_lost`; one Succeeded transition. Inside SC-006's minute, with little
   margin: a 45 s lease plus the check's grace. Worth knowing before anyone lengthens either.
7. `servfail` on every lookup: four attempts 5.5, 15.4 and 45.4 s apart, Failed `retries_exhausted`,
   the instruction `dead`. Retry with the switch off: a new scan Succeeded, the two link both ways,
   the failed one unchanged.
8. Each target's history holds only its own scans; the project's holds all nine; `blocked` filters
   to two rows, each with its own explanation.
9. Mailpit stopped, reset requested: attempts at 0.4, 15.6 and 61.1 s, the third after Mailpit
   returned. One email, the link worked, the spare retry was cancelled undispatched, and every
   finished row is scrubbed.

Definition of Done, on the same database: zero scans without a basis; the scenario 7 scan's nine
instructions and all its audit entries carry its request's ID; the cross-tenant suite already covers
a scan of another organization's target.

**Two deviations.** Scenarios 1 and 4 used a grant basis, not ownership: TXT verification has no
development override and needs a domain one controls. And in scenario 8 the filter survives a
reload in the address, but the project section closes, as the US5 entry recorded.

**One timing to watch.** The first confirmation email of the run took 23 s. Later sends dispatched
in 0.4 s, so this is the first database connection a fresh worker makes, the slow-connect behaviour
this log recorded on 2026-10-17, not the outbox.

### Numbers

Backend: ruff check, ruff format and mypy clean; **1,929** collected, exit 0, no failure or error
lines, **95.92%**. Frontend: lint clean, `tsc` clean, vitest **941 passed in 41 files**, statements
90.82%. The first backend run is not counted: Docker's VM stopped every container at 14:17:57 UTC,
mid-run, including another project's (`alhuda-app`, exit 137), and the suite spent hours on refused
connections. The re-run on a healthy engine is the number above. Why Docker stopped is not known.
It coincided with stopping this run's processes, none of which was a Docker process.

## 2026-10-19 — Spec 004 complete on its branch, short of the two security reviews

Every task in `specs/004-scan-engine/tasks.md` is done except **T093a**, the scan-dispatch security
review, and US6's review of the authentication path. Both need a reviewer, both are in Open items
with what to check, and both block the merge (constitution gates 5 and 7).

**Against the T005 baseline** (2026-10-18: 1,669 passed and 4 failed, the failures a real throttle
bug, at 85.69% with the new modules already in `src/` at 0%): the backend now collects **1,929**
tests, all pass with none skipped, at **95.92%**. Frontend: **941** tests in 41 files, statements
90.82%. CI run `39304502509` on `7a7d20a` is green on all four jobs. The live-DOM sweep ran 168
checks with zero findings over 14 surfaces, including the dashboard, a populated history and the
detail of a scan in each terminal state.

**What was measured rather than assumed**, from the quickstart run on an empty database: a
scan's full lifecycle in 0.87 s; a cancel of a Running scan landing in 1.8 s against SC-005's 10;
worker loss detected in 55.2 s against SC-006's 60, the narrowest margin in the spec; retry waits
of 5.5, 15.4 and 45.4 s against a configured 5 x 3^n; an account email delivered once after a
61 s provider outage, then scrubbed.

**Closed**: the open item *"Emails are dispatched before the transaction that makes them true
commits"*, carried since 2026-09-30.

**Not closed, and why it matters next**: the two reviews. Also on the record: TXT ownership has no
development override, so ownership-basis scans were exercised only by the test suite, never by
hand; and the 23 s first database connect on this Windows setup is still unexplained beyond
"the first connection of a fresh process".

---

## 2026-10-19 — Spec 004's two security reviews: two findings in US6, none in dispatch

Constitution gate 7, both reviews. **Reviewer: Claude (the agent that wrote the code), at the
product owner's direction.** Codex was asked for first, for independence, but is not installed on
this machine. To offset reviewing my own work, each item on the two checklists in Open items was
checked against the code as it stands, and where a test is the evidence, the test was
mutation-checked rather than trusted.

### US6, the authentication path: two findings, both fixed test-first

- **A crash on the last delivery attempt left a working link sealed in the database for good.**
  The backup instruction was scheduled only while retries remained. A worker that died during the
  final attempt, or an adapter raising anything but `EmailDeliveryError`, left the message
  `pending` with its ciphertext, and no instruction would read it again. That broke "NULL after
  `expires_at`". A follow-up is now scheduled before every attempt, the last included. If it finds
  the attempts used up, it records `attempt_lost` and scrubs. The new test failed on the old code
  with the ciphertext still in the row.
- **The `console` email adapter is the default and was allowed in production.** It logs each
  body, and every confirmation and reset body is a working link; the `filesystem` adapter writes
  the same to disk. Settings now refuse both in production. This predates Spec 004 (this log
  noted in T002 that no such guard existed), but US6's checklist is that no body reaches a log,
  and an unset variable was enough to break it.

Checked and holding: the duplicate-registration branch binds the found organization before its
one write and reads nothing; tracebacks render as text with no local variables, so an unsealed
message in a frame cannot reach a log; the provider's error text is never stored or logged;
AES-GCM uses a fresh 96-bit nonce per message with the row id as associated data, so ciphertext
moved to another row does not open; `MESSAGE_SEALING_KEY` is required in production;
`recon_app` has no `DELETE` and `recon_relay` and `recon_auth` no access; and the five endpoints'
bodies and codes are pinned by `TestOutboxParity`.

### Scan dispatch (T093a): no findings

- **Routes**: all six use `TenantSession`, and the generated cross-tenant matrix has all six,
  plus *my project with their target* and a real foreign scan id.
- **Worker binding**: the only raw sessionmaker in the scan services is `tenant_transaction`,
  which binds before its first statement; the relay connects as its own role.
- **`recon_relay`**: SELECT and four bookkeeping columns on `outbox_instructions`, nothing else.
  Positive and negative tests, including `outbound_messages`.
- **Audit**: the four terminal actions come from `apply_transition`, which every terminal move
  passes; created and retried from the dispatcher; refused on both eligibility and FR-008, in a
  transaction of its own that survives the request's rollback. A retry's refusals go through
  creation and are audited the same way.
- **The guard before every step**: it runs at the take and again in its own transaction
  immediately before the step, and retries and takeovers re-enter through `scan.run`. Removing
  the second call fails exactly one test, the one named for it.

One property to carry into Spec 005, not a defect here: the guard answers *at the moment before
a step*. Nothing holds eligibility for the step's duration. With one DNS step that is milliseconds.
With real tools, each tool invocation must be its own guarded step, or a long one must re-check.

CI run `39311718261` on `d776c71` is green on all four jobs: 1,933 passed with none skipped, at
95.92%, and the sweep's 168 checks found nothing. The run before it failed only `ruff format
--check`. A test appended through a shell heredoc had added LF lines to a CRLF file, and the
local check's output was cut off in a combined command, so the failure went unread. Read the
formatter's own last line, not the command's exit, before pushing.

## 2026-10-20 — Spec 001's contract corrected to the code, and the 21-second connect explained

Two open threads, both measured before anything was changed.

### Spec 001's contract described an API that does not exist in four places

The body comparison T129 wrote for Spec 003, pointed at Spec 001's contract, now reported **24**
differences (19 when the open item was written; Spec 004 added five on the dashboard). Most were the
comparison misreading its input, not drift. Pydantic writes a single-value `Literal` as `const`, which
`_shape` read as a bare string, so `token_type: Bearer`, `role: owner`, `status: accepted` and the
panels' `state` were reported as "documented enum, served string" while both sides said the same
value. Worse, two enums with different values compared equal. `_shape` now treats `const` as a
one-value enum and compares the values, and it follows a reference into another contract.

The real drift, corrected **in the contract, not the code**, as directed:

- **`confirm-email`, `password-reset/confirm` and `me/password`** documented `{status: "ok",
  message?}` and send `{message}`. A client written from the contract reads a required field that
  never arrives. Now `SimpleMessage`.
- **`auth/logout`** was documented as `204`, no body, idempotent. It returns `200` with
  `{"message": "You are signed out."}`, and a second call with the same token is `401`, because the
  first revoked it. The body comparison could not see this (the contract documented no body), and
  no test asserted logout's success at all, which is how it went unnoticed since Spec 001. A
  contract test now pins both calls.
- **The dashboard's `scans` area** was still Spec 001's `UnavailablePanel`. Spec 004 made it live
  and documented it nowhere. The contract now has a `ScansPanel`, whose `recent` items reference
  Spec 004's `Scan` schema instead of copying it.
- **`/ready`'s example** gained `broker`, which Spec 004 added.

Kept, with reasons in the test: `/health` and `/ready` are declared by the app only as open maps,
so there is no field to compare (their bodies are asserted by `test_health.py`), and `auth_factors`
is declared `list[str]` but only ever written as `["password"]`, which is what the contract says.
`test_spec_001_success_bodies_have_the_documented_shape` now runs beside the Spec 003 and 004 ones.
Run against the old contract it reports exactly the ten real differences and none of the `const`
noise.

### The 21-second connect: every new connection through `localhost`, consistently

Spec 004's quickstart saw a 23 s first email, recorded as unexplained. It is the cause this log
found for the test suite on 2026-10-17, still live in the development configuration. On this
machine `localhost` resolves to `::1` first, Docker Desktop publishes Postgres on `[::]` and never
answers there, and Windows abandons the connect after 21 s before asyncpg tries `127.0.0.1`.
The test containers were moved to `127.0.0.1` then; `.env.example` and the local `.env` were not,
and `.env.example` said asyncpg's fallback meant they "work either way".

Measured, five fresh connections each: **`localhost` 21.1 s every time; `127.0.0.1` 0.08 s every
time**; `::1` alone fails after 21 s. `alembic current` (one connection) took **30.4 s** against
**6 s**. So it is not a first-connection quirk and not intermittent. Every process pays it on its
first query and again on every new pooled connection: the API's two engines, each worker, the
relay, and every Alembic run.

`.env.example` now uses `127.0.0.1` in all five database URLs, with the measurement beside them.
**A local `.env` copied before today still says `localhost` and keeps paying until it is edited.**

## 2026-10-21 — The dashboard's scan reads are indexed by tenant, and T077 was a coin-flip

The open item from Spec 004 T076, measured first. A plan test seeded **20 organizations of 500 scans
each**, because the waste is other tenants' rows. T077's single-organization seed could never have
shown it. Asked as the application role with one tenant bound, the planner read the newest five
scans as a **sequential scan of every tenant's rows plus a sort**, and each 30-day Blocked and Failed
count as a sequential scan. Row-level security discarded the other 95% after reading them.

Migration `0015_dashboard_scan_indexes` adds `ix_scans_org_recent` `(organization_id, created_at
DESC, id DESC)`, the newest-five query's own order, and `ix_scans_org_state_finished`
`(organization_id, state, finished_at)` for the counts. `test_dashboard_scan_plan.py` now passes:
no sort and no sequential scan. The active count needed nothing. It already read
`uq_scans_active_target`, a partial index of active scans only, which grows with concurrent work
rather than history, so its test asserts only that no read touches the whole table.

**T077 had been asserting a planner tie, not a property.** Its seed puts all of one organization's
scans in one project over eight targets. With `ix_scans_org_recent` present, reading it in order
and skipping other rows costs about the same as the project or target index, and `ANALYZE`
sampling decided which won: on unchanged data the test passed, failed, then passed. A sibling
project to break the tie was tried and still left it close (and briefly polluted the target
history; reverted). Both of T077's assertions now accept either tenant-ordered index and still
forbid a sort, which was always the claim its docstring makes. Five consecutive runs of both
plan files passed.

**The sweep had a race, found on this PR's first run.** Run `39504045479` reported the register
form's fields at 1.29:1 contrast in dark/comfortable at 1280 px only: dark-palette text on the
light background, measured mid cross-fade. Fields animate their background over `--motion-fast`
(120 ms) and the sweep slept a fixed 150 ms after switching appearance. A transition starts only
at the next style recalculation, which a slow runner can delay past that margin. The same code
passed on PR #6 hours earlier. The sweep now waits two animation frames, then for every running
animation to finish (capped at 2 s), instead of sleeping.

## 2026-10-21 — The daily history scan: 22 false positives ignored by fingerprint, and proven narrow

The scheduled full-history gitleaks scan had failed every day since 2026-10-03. Allowlisting was a
change to a security gate and so the owner's call; the owner asked for it on 2026-10-21, narrowly,
with each finding documented and proof that nothing else is suppressed.

### What the 22 were

All 22 come from one commit, `89ae3d1`, and one rule, `generic-api-key`, under two fingerprints:

- **1** at `backend/tests/unit/test_log_redaction.py:72`: `abcdefghijklmnopqrstuvwxyz012345` in
  `https://app.local/confirm?token=…`, an input to the test proving the log filter scrubs
  credential-shaped strings. The alphabet, on a host that does not exist. The line is unchanged
  since, so only a full-history scan, which reads each commit's diff, ever sees it.
- **21** at `graphify-out/cache/stat-index.json:1`, a local indexing tool's cache committed by
  accident and untracked in `e0afb62`. Each record is `{size, mtime_ns, word_count, hashes: {path:
  <64 hex>}}`; the rule fired on the hash wherever the path held `auth`, `token` or `password`.
  All 21 are distinct lowercase-hex SHA-256 digests, each the `hashes` entry for exactly one
  path (listed in the ignore file). They could not be recomputed from the committed files,
  which fits a cache that hashed the working tree when it ran; nothing in a record is a
  credential.

### How they are ignored, and why that way

`.gitleaksignore` holds exactly those two fingerprints, with the evidence for every one of the 22
beside them. A fingerprint is `commit:file:rule:line`, so it can only match inside `89ae3d1`, whose
content cannot change. Every other commit, any future edit to those files, and any other rule on
those lines is still scanned. That is narrower than `.gitleaks.toml`'s value regexes, which apply to
every commit; the toml now points at the ignore file so the two are not separate surprises.

### Proof, with gitleaks 8.24.3 (CI's version, downloaded with the owner's permission, checksum-verified)

- **Before**: full history, 22 findings under those two fingerprints, exit 1, identical to CI's
  scheduled run `39595674120`.
- **After**: full history, 0 findings, exit 0.
- **Negative control**, in a throwaway local clone that was deleted afterwards and never pushed:
  freshly generated values planted in four new commits — line 72 of the test file, line 1 of a
  recreated `stat-index.json` (the same file, line and rule as the ignored fingerprints), an
  AWS-key-shaped and a GitHub-token-shaped value. **All four were detected**, exit 1, and nothing
  from `89ae3d1` was.

A filesystem scan (`--no-git`) still reports the line-72 fixture, because without commits its
fingerprints carry none, plus 18 hits in the untracked `.venv`. CI scans git history, never the
disk, so neither touches the gate; widening the allowlist for a mode nothing runs was declined.

## 2026-10-21 — The full-tree npm audit is clean again, and a test that only failed on Windows

The open item named one dev-only advisory, `source-map-js` 1.2.1. The audit run today showed two
highs: that one, and five newer advisories against `vite` 6.4.3. Three are Windows-specific
command-execution and file-check bypasses in `launch-editor`, and two concern the dev server
(cross-origin script execution through custom middleware; files outside `server.fs.allow`).
None ships to users, but this project is developed on Windows with that dev server, so the
"dev-only" label understated it.

Both fixes sat inside the declared ranges (`vite ^6.0.3`; `postcss` and `magicast` take
`source-map-js ^1.2.1`), so no override was needed: `npm update vite source-map-js` moved exactly
two packages, `vite` 6.4.3 → 6.4.5 and `source-map-js` 1.2.1 → 1.2.2, with no other version in
the lockfile changing. `npm audit` reports 0 vulnerabilities, the production gate is unchanged,
and `npm run build` succeeds on the new `vite`.

**A local-only red found on the way.** `tests/scan-reasons.test.ts` reads Spec 004's contract and
`eligibility.py` with regexes written for `\n`. With `core.autocrlf=true`, a Windows checkout gives
those files CRLF, both readers returned nothing, and two tests failed locally while CI's Linux
checkout passed. It had passed for me earlier only because the contract had just been written with
LF. The test now normalises line endings when it reads. Frontend: 941 passed, 90.82%.

## 2026-10-21 — A refused grant scope names the entry it is about

Every scope entry is validated exactly as a target is (FR-039), and a refusal reused the target's
sentence, which was written for one value. In a forty-line scope, "That address is private-use"
left the user to find the line.

**Server.** `GrantService._validate_entry`, the one place both recording and amending go through,
now raises with `entry`, the value trimmed and as typed, and starts the sentence with it: `Scope
entry “10.0.0.0/24”: …`. Spec 003's `ValidationProblem` documents `entry`. Contract tests on both
paths submit four entries with the private range third and assert the rule, the field, `entry`
and the sentence. They failed first on the missing field, with rule and field already right.

**Why a value and not a line number.** The screen drops blank lines before sending, so a
position counted by the server would not match the line the user sees. The value is what they
typed; it cannot drift from the textarea.

**UI.** Two changes, each with a failing test first. `describeGrantRefusal` prefixes its usual
sentence with the entry. And `problemSchema` had to declare `entry`, because it is a Zod object that
drops keys it does not name: without that, the server could send the entry and the screen would
never see it.

**Checked on screen** against the dev stack on the separate quickstart database. A grant with
`10.0.0.0/24` on line three of four was refused with "Scope entry “10.0.0.0/24”: That address is
private-use (RFC 1918) and is never reachable from here." No grant was recorded.

CI's first run failed `ruff format --check` on the new test, which passed locally only because the
local check was piped through `tail -1`, so the pipeline returned `tail`'s exit code and the chain
never stopped. The same slip as 2026-10-19's. Gates are now judged by their own exit code.

## 2026-10-22 — Six open items decided by the product owner, and the history scan confirmed by CI

The owner ruled on six open items in one pass. Two needed code, two needed only a word each, and
two needed nothing built: one was already done, and one was a decision not to build something.

### `password_changed_at` is compared, and the session that changed it is spared

It had been written on every password change and reset and read nowhere, while the reset module's
docstring said it "invalidates refresh tokens by comparison". The decision was to keep it as a
second line behind explicit revocation, not to delete it. Refresh (`SessionService.rotate`, and
`find_live` for sign-out) now refuses a session minted before the user's last password change,
and revokes it as `password_change`.

**What it is compared against.** Not the session's `issued_at`. That is the family's start and
survives rotation, so a session refreshed a minute after a change would still look older than the
change. `last_active_at` is written when each row is minted, so it is the right stamp. The pure
comparison is `session_policy.predates_password_change`, next to the idle and absolute limits.

**The caller's session.** FR-026 keeps the session that made a password change. Its row predates
the change, so a plain comparison would have signed the user out at their next refresh, about
fifteen minutes after a deliberate security action. `change_password` therefore re-stamps that
one row (`SessionService.restamp`) with the same instant it writes to `password_changed_at`, and
the comparison is strict: equal means "the session that made the change". A reset re-stamps
nothing, because it spares nobody.

**One clock.** `password_changed_at` defaulted to the database's `now()` at registration, while
session stamps come from the application's `utcnow()`. A database clock running slightly ahead,
which is normal for a Docker VM on Windows, would have refused a user's first refresh after
signing up. The column now defaults on the application clock (`default=utcnow`), keeping the
server default for rows written outside the ORM.

**Test-first.** Two new integration tests, one on the change path and one on the reset path,
undo the explicit revocation by hand to stand in for a session the bulk update never saw. Both
failed first with a 200 refresh. A third proves the caller's own refresh survives a change, so
the comparison cannot pass by signing everyone out. Four unit tests pin the boundary. The new
check also caught `test_session_idle_expiry.py`'s helper, which pushed sessions back in time
past their own account's password; it now ages `password_changed_at` with them.

Scope: refresh only. Access tokens are not checked against the column. They live fifteen
minutes, the revocation cache already ends them by session id, and the check would cost a
database read on every request.

### A reopened confirmation link says it has been used

Decided: **no single-use token goes into browser storage**, and tokens stay single-use. A
spent token kept in web storage is still a credential where any script on the origin can read
it, and keeping one would only tell the page something the server already knows.

The server deliberately answers spent, expired and unknown tokens with one `invalid_token`
refusal, so the page cannot tell them apart. It now leads with the case users actually hit, a
link reopened from the inbox: the heading is *"This link has already been used"*, a polite
`status` notice says the account is active if they confirmed with it, and the footer offers
**Sign in**. The resend form stays below for the expired case. Any other failure (no response,
a 429) keeps *"That link did not work"*, because the page knows nothing about the link then.
Two tests: the refusal shows the new heading, sign-in and resend; a transport failure does not
claim the link was used. **Checked in a browser** against the dev stack: one `POST
/confirm-email`, a 400 `invalid_token`, and the new screen.

### Two labels, ruled (D5)

The styleguide's `<h1>` is now "Styleguide", and the nav item that opens `/settings` is
"Settings", matching that page's title. `styleguide.test.tsx` asserts the heading;
`frames.test.tsx` asserts the nav label, and now also checks the Authorizations link it had left
out. `DESIGN-REVIEW.md` records the ruling.

### `Dialog` was already extracted, and the open item had not caught up

The item asked for the modal half of `ConfirmDelete` to be extracted when a second dialog
arrived. Spec 004 T064 did exactly that on 2026-10-18 (see *"Spec 004 US3"*):
`components/Dialog.tsx` holds the scrim, focus trap, focus restore, Escape and scroll lock, and
`ConfirmDelete` and `CancelScan` both render through it. Nothing was duplicated or changed. The
row is closed, and so is the matching recommendation in `DESIGN-REVIEW.md`.

### No lint rule for `useOncePerKey`

Decided: no rule. Recognising "this effect performs a single-use mutation" depends on what a
request does on the server, which nothing in the effect's syntax shows. A rule would either
miss real cases or flag every effect that calls the API, and neither can be trusted. Pointing
new single-use or rotating-token effects at the hook is a **code-review responsibility**.

### MFA is Spec 005, and the roadmap shifts by one

MFA gets its own specification, scheduled before the recon pipeline, which is what will bring
in real customer data. It takes **Spec 005**, and every later spec moves up by one, the same
way the roadmap shifted when Spec 002 was inserted: recon pipeline 006, results 007, AI analysis
008, reporting 009, continuous monitoring 010, team collaboration 011, integrations 012,
enterprise 013, plugin marketplace 014.

`plan.md` has a Phase 5 / Spec 005 section for MFA, with later phase headings and the
development-flow list shifted to match. `PRODUCT.md`, the four existing specs, and the code
comments that name a future spec were updated: 94 references in 37 files, by one scripted pass
so that nothing was bumped twice. Spec 001's assumption and its out-of-scope list now name
Spec 005 as MFA's owner. Dated entries in this log keep the numbers they were written with; the
note under *Current status* gives the mapping. No `specs/005-*` directory exists yet: writing
the specification is the next step, not part of this one.

Two phase references in Spec 001 were already wrong before today and were not touched: "Phase
9 (Spec 011)" for teams and "Phase 11 (Spec 013)" for SSO. `plan.md` has no phase for either.

### The history scan is confirmed by CI

The 2026-10-21 fix (`.gitleaksignore`) had been proven only locally. It was kept as
unconfirmed until a scheduled run, rather than counting earlier runs, because every scheduled
run before it had failed and none carried the ignore file. Today's scheduled run
**`39774652321`** (11:58 UTC, on `1c68734`) is green. Its *Secret scan* step ran gitleaks 8.24.3
on a full clone (`fetch-depth: 0`), loaded `.gitleaksignore`, scanned 158 commits and reported
*"no leaks found"*. 158 is not the local count of commits reachable from `1c68734` (160): CI's
clone fetches every remote branch, and gitleaks counts commits with a diff. Commit `89ae3d1`,
the source of the 22 findings, is an ancestor of the scanned head.

### Numbers

Backend: **1949 passed, 0 failed, 0 skipped** (pytest exit 0, counted from a JUnit report), ruff,
format and mypy clean. Frontend: **944 passed** in 41 files, `tsc` clean, ESLint and the direction check clean. Not pushed; CI has not seen this.

## 2026-10-23 — The dashboard refreshed from CI, two phase numbers traced, and Spec 005 drafted

### The header and verification table, from CI records

The header still described 2026-09-29, mid-Spec 003, and the verification table read 1584 backend
tests against a suite that is now 1942. Both now come from records, not memory. Every CI row cites
the push run on `master` `1c68734` (`39730229734`, all four jobs green) or the scheduled scan
(`39774652321`), and each figure was read from that run's log: 1942 backend tests and 95.92%
coverage, 275 in the separate security step, 943 frontend tests and 93.35% lines, 230 files
through ruff, 100 through mypy, the sweep's 168 checks with no findings.

Rows that CI does not measure say when they were last measured. The quickstarts were last run on
2026-10-19 (Spec 004) and 2026-10-17 (Spec 003). The production image row is marked **stale**: it
was recorded during Spec 001 and has not been rebuilt since Specs 003 and 004 added operations and
migrations. Two figures were not restated because nothing current supports them: the cross-tenant
matrix's route count (last given as 26, before Spec 004's routes) and the image's operation count.
The branch's own local figures (1949 and 944) are shown beside CI's and labelled as not yet seen
by CI.

### Spec 001's two phase references

Spec 001 said team management was "Phase 9" and SSO "Phase 11". Both were right when written: in
the first `plan.md` (`89ae3d1`), Team Collaboration was Phase 9 and Enterprise Features Phase 11.
Inserting Spec 002 shifted the spec numbers in that sentence but not the phase numbers, and
`c37d1ac` then rewrote `plan.md` and dropped the team, integrations, enterprise and plugin phases
entirely. They survive only in `PRODUCT.md`'s list. So there was no correct phase number to put
back. The assumptions now name Spec 011 (team collaboration) and Spec 013 (enterprise features) and
say that `plan.md` does not yet give either a phase. Spec 001's `tasks.md` carried neither
reference. `research.md` has a third reference of the same kind ("HA is Spec 013 per `plan.md`",
which `plan.md` no longer says) and was left for the owner, since it was not one of the two.

### A quotation the renumbering should not have touched

The 2026-10-22 renumbering also changed Spec 004's **Input** line, which quotes the description as
it was typed, from "Spec 005" to "Spec 006". A quotation records what was said, so the original
wording is restored; the rest of Spec 004 keeps the new numbers.

### Spec 005 drafted: `specs/005-mfa/spec.md`

Written with `/speckit-specify` against `.specify/templates/spec-template.md`, after reading the
constitution, `PRODUCT.md`, Spec 001's authentication requirements and research, and the session,
throttle, audit and email code. `.specify/feature.json` now points at it. No branch was created and
nothing was implemented.

Three stories: enroll a second factor and be asked for it at every sign-in (P1); recover with
single-use recovery codes (P2); replace or remove the factor and see it on sessions and in security
activity (P3). The requirements reuse what Spec 001 built for this purpose instead of adding
parallel mechanisms: FR-035's multi-step sign-in and per-session `auth_factors`, FR-010's
throttle terms, the session handling of a password change, and Spec 004's outbox for the security
emails. Three requirements carry the security model:

- **No session on the password alone for an enrolled account, on any path** (FR-009). Sign-in and
  refresh exist today; any later path inherits the rule.
- **A password reset does not remove the second factor** (FR-016). Otherwise anyone who controls
  the mailbox could remove it, which is the attack MFA exists to stop.
- **An accepted code is never accepted again** (FR-010), so an observed code cannot be replayed.

**Ten decisions were recorded rather than made** in the first draft. D1–D3 block planning and carry the spec's three
`[NEEDS CLARIFICATION]` markers: which factor kinds ship; whether MFA is optional or required; and
what happens to someone who has lost both the authenticator and every recovery code. D4–D10 are
proposed defaults the requirements are written against, each with its alternative: the email is
never a factor; other sessions end when factors change; no action beyond account security requires
a two-factor session yet; a recent re-confirmation before security changes; one authenticator per
account; a five-minute pending sign-in; ten recovery codes, with a warning at three. The quality
checklist passes except for the three markers, which are intended.

### The owner's rulings on D1–D3, the same day

- **D1: authenticator app, email codes, and SMS codes.** Security keys and passkeys are out. Two
  consequences went into the spec as requirements: sending codes is limited (FR-030), because a
  sent code costs money and can flood someone; and an enrolled phone number is personal data, shown
  only in part and never logged (FR-031). SMS adds a paid delivery provider as a new dependency.
- **D2: optional per user.** An account without a second factor signs in with the password alone,
  and no enrollment prompt may block sign-in (FR-026).
- **D3: recoverable, by delayed self-service.** The first answer was "unrecoverable"; the owner
  changed it the same day, and chose delayed self-service over a support process. Recovery starts
  from sign-in with the password, is announced at once and again before it takes effect, and takes
  effect only after a waiting period that nothing shortens (FR-033 to FR-037). Any sign-in with a
  second factor, or a cancel from a session or an announcement, stops it, and cancelling needs no
  password, so the owner can stop a recovery started by someone who has it. There is no operator
  path.

**What the rulings opened.** D1's email codes withdrew D4, the default that the email address is
never a factor, and raise **D11, now the one blocking decision**: the mailbox that receives the
email code can also reset the password, so for an account whose only second factor is email, the
two factors collapse into one. D3's recovery leans on the same mailbox: someone who controls it
can reset the password, start recovery, and delete the announcement, and only enrolled phones,
active sessions and the length of the wait still reach the owner. The spec records both
exposures and suggests deciding them together. **D12** is a new default: a 7-day wait, a second
announcement 24 hours before it ends, and a password change during the wait does not cancel it.
D8 was revised to one active factor *of each kind*.

**D11, ruled the same day: an email code is never the only second factor.** It may be enrolled only
alongside an authenticator or SMS (FR-032). That settles D11's exposure, and narrows D3's: every
enrolled account now has an authenticator or a phone, though an authenticator receives no
announcement, so an owner protected by one alone still hears of a recovery only by email and on
their sessions. It needed one more rule, FR-038: removing the last authenticator or SMS factor
removes the email factor with it, after a confirmation, so the account is never left on email
alone. How that removal behaves is a new default, **D13**.

No `[NEEDS CLARIFICATION]` marker remains and the checklist passes.

**`/speckit-clarify` confirmed the eight defaults unchanged**, in five questions (the skill's
limit), asked in order of impact: the 7-day recovery wait (D12), ending other sessions when factors
change (D5), no action outside account security requiring a two-factor session (D6), password plus
a current factor within 5 minutes before security changes (D7), and then D8, D9, D10 and D13
together. The answers are in the spec's *Clarifications* section, and every requirement that had
said "as D*n* decides" now states the value. The spec is ready for `/speckit-plan`.

### Numbers

Documentation only: no code changed, and no test was run for this entry. The figures above are
CI's, for `1c68734`.

## 2026-10-23 — Spec 005 planned: almost nothing in MFA is a new mechanism

`/speckit-plan` produced `plan.md`, `research.md` (R1–R10), `data-model.md`,
`contracts/openapi.yaml` (11 paths, 12 operations), `contracts/component-states.md` and
`quickstart.md`. Nothing was implemented, and no branch was created.

### What the design reuses, and why that was checked rather than assumed

Each piece was read in the code before it was relied on:

- **The pending sign-in** (the state between password and second factor) is a row reached through
  an `HttpOnly` cookie shaped `<organization_id>.<secret>`, the refresh token's shape. Spec 001
  needed that prefix because nothing tenant-scoped can be read before a session exists; a pending
  sign-in has the same problem, and so does the recovery-cancel link (R2).
- **The seven-day recovery** rides the outbox's `available_at`. The project has no scheduler
  process, and a seven-day Celery ETA on the Redis transport would be redelivered after
  `visibility_timeout`. Spec 004 built the outbox's timing column for exactly this (R6).
- **Secrets are sealed** with the AES-GCM already used for outbound messages, under a separate
  `FACTOR_SEALING_KEY`, because messages live a day and factors live for years (R3).
- **Codes and notices leave through the outbox**, which gains a `channel` column for SMS, so every
  property Spec 004 US6 proved for emails holds for texts (R7).
- **Session handling on factor changes** calls the password change's revoke-by-id path, keeping
  Spec 001's finding that a cutoff would also kill the caller's own token (R10).
- **The authenticator algorithm** is RFC 6238 on the standard library, pinned by the RFC's own
  test vectors before it is written, instead of a dependency on the authentication path (R1).

The only change to an existing operation is additive: `POST /auth/login` gains a second `200`
body for enrolled accounts, which cannot exist before this ships. Constitution Check: I, III, IV,
V and VI pass; II and VII are N/A; Complexity Tracking is empty.

### Two things that need the owner

- **SMS needs a provider account** (R8): Twilio's REST API is recommended, through a port, so any
  HTTPS provider fits. Until an account, a sender and a spending limit exist, SMS enrollment stays
  off in production; the rest of the feature does not depend on it.
- **A wording tension with FR-005** (R7): the spec says sent codes are stored only in an
  unrecoverable form. Their own record is an HMAC, but the outgoing message must contain the code,
  so the outbox holds it sealed for up to five minutes before delivery, as it already holds reset
  links. The plan reads FR-005 as covering the code's record. **Ruled the same day: accepted.**
  FR-005 now states the exception: a sent code may sit encrypted in its outgoing message for at
  most five minutes, and is erased then whether or not it was delivered. The ruling is in the
  spec's *Clarifications*. Checking how that bound is met found a dependency: the outbox erases an
  expired body only when a worker next runs, so during a worker outage the sealed body outlives
  five minutes, though the code in it is already useless because its own record has expired. The
  plan adds a `message.scrub` instruction at each code's expiry, which narrows the gap once
  workers are back but cannot close it while nothing runs. Raised with the owner, who qualified
  FR-005 to match: the code stops working after five minutes in all cases, and its encrypted
  message is erased at expiry while workers run, or at the first worker pass after an outage.

### Tasks generated

`/speckit-tasks` wrote `tasks.md`: **67 tasks** in seven phases. 4 setup, 14 foundational, 23 for
US1 (split into the authenticator MVP and then email and SMS), 10 for US2, 6 for US3, and 10 for
polish. **22 are test-first (⚠️)**, because the whole feature is authentication, which the
constitution makes test-first; 33 can run in parallel. Every requirement from FR-001 to FR-038 is
named by at least one task, checked by script after a first pass found four that were not.

Two ordering choices worth stating. The MVP stops after the authenticator (Phase 3), because that
alone is the protection the spec exists for. And recovery (Phase 5) comes after email and SMS
(Phase 4) rather than in parallel with them, because its test asserts the SMS announcement; the
alternative was a test that skips that half when SMS is missing, and a skip reads as a pass.

### Numbers

Documentation only. The contract was parsed with PyYAML (all `$ref`s resolve); no test was run.

## 2026-10-23 — Spec 005 implementation, MVP (Phases 1–3): authenticator sign-in

Branch `005-mfa`, cut from `9d74ba7` so it carries the day's spec work. Scope as agreed:
`tasks.md` T001–T034, the authenticator path end to end. Phases 4–7, T066's security
review, pushing and merging are out of scope. Each phase is committed separately. This
entry is updated as each phase lands, and ends with the exact stopping point.

### Baseline (T004)

Measured earlier today and unchanged in code since: **1949** backend and **944** frontend
tests locally. CI on `master` `1c68734` (run `39730229734`): 1942 backend, 943 frontend,
coverage 95.92% backend and 93.35% frontend lines.

### Phase 1: setup (T001–T004)

- **T001.** `segno` 1.6.6 added, with no transitive dependency. `pip-audit --strict` over
  the exported lockfile, as CI runs it: no known vulnerabilities.
- **T002, test-first.** `tests/unit/test_mfa_settings.py` was written first and failed on
  the missing settings; it passes with them (14 tests). The factor sealing key follows the message key's rules
  and adds one: it is refused when equal to the message key, compared as bytes, so `AB…`
  and `ab…` count as the same key. The console and filesystem SMS adapters are refused in
  production while SMS is on, for the reason email's are.
- **A default the tasks did not state.** `MFA_SMS_ENABLED` defaults to **off**. With it on,
  production would refuse to start until an SMS provider account existed, which
  contradicts the plan's "SMS stays off in production until the account exists".
  `.env.example` turns it on for development, with the filesystem adapter.
- **Two existing tests changed, for a stated reason.** `test_scan_settings.py` built a
  production configuration without `FACTOR_SEALING_KEY`, which production now requires.
  Both cases gained the key; nothing they assert changed.
- **T003.** `.env.example` documents the new variables; `.gitignore` ignores
  `backend/.sms/`, where the development SMS adapter writes texts that carry sign-in codes.

**Checkpoint, measured:** backend **1963 passed, 0 failed, 0 skipped**, coverage **95.91%**,
ruff, format and mypy clean. Frontend unchanged by this phase: **944 passed**, 93.36% lines,
ESLint 0 errors (the same 8 warnings), `tsc` clean. The backend run took about 30 minutes
with coverage on this machine, roughly twice the uncovered run, so later checkpoints run in
the background while the next phase is drafted, and nothing under `src/` is edited while
one runs (coverage reads source files from disk when it reports).

### Phase 2: foundation (T005–T018)

Each test below was written first and seen failing for the intended reason before its code
existed: a missing module, a missing setting, a missing table.

- **T005–T006, the authenticator algorithm.** `core/otp.py`, RFC 6238 on the standard
  library, pinned by the RFC's Appendix B vectors at both eight and six digits, plus drift
  (one step accepted, two refused) and the replay rule (any step at or below the last one
  accepted is refused). 32 tests; failed on the missing module, then passed.
- **T007–T008, sealing.** AES-GCM moved from the outbox to `core/sealing.py`. **A deviation
  from research R3's wording, on purpose:** the message format is unchanged (`nonce ||
  ciphertext`, the message id as associated data, no version byte). A message still queued
  at deploy time was sealed that way, and a new format would have stranded it as
  undeliverable. The version byte belongs to the new factor format only, whose associated
  data binds a value to its row id **and** field name. A test opens a body built by hand in
  the old format. 17 tests, and every existing outbox test passes unchanged.
- **T009, redaction.** Eight new key cases failed first: `code`, `recovery_code(s)`,
  `sent_code`, `phone`, `sealed_phone`, `pending_sign_in`. The rest (`otpauth_uri`,
  `totp_secret`, `cancel_token`) were already caught by the `otp`, `secret` and `token`
  fragments. `code` is matched **exactly**, not as a fragment, because as a fragment it
  would also drop `error_code` and `status_code`; a test pins that both survive.
- **T010, the throttle.** Separate counters for the second factor, keyed by user id, on
  the password's terms, so guessing codes cannot spend the owner's password budget. Send
  caps (3 per challenge, 10 per account per hour, 30 per source per hour) are settings.
  9 tests failed first; all pass, as do the 14 existing throttle tests.
- **T011.** `build_tenant_token` / `organization_from_tenant_token` in `core/security.py`;
  the refresh token now uses them. Existing refresh and rotation tests pass unchanged.
- **T012–T016, schema.** 31 schema tests failed first, then passed against migration
  `0016`. Two choices the data model did not spell out:
  - **Kinds and states are CHECK-constrained text, not PostgreSQL enums**, following
    Spec 004's tables: a CHECK can be narrowed again on downgrade and an enum label
    cannot. The two existing enums extended here (`audit_action`, `session_revoked_reason`)
    stay enums, and their downgrade keeps `0010`'s gate: it refuses once a row uses a new
    label.
  - **The retention role can delete pending enrollments and never an active factor.** Its
    policy on `second_factors` matches `status = 'pending'` only, so the limit is the
    database's, not the purge's. A test deletes both kinds as `recon_maint` and finds only
    the pending one gone.
  The fifteen audit actions are a group of their own (`FACTOR_ACTIONS`), not part of
  `IDENTITY_ACTIONS`, which `test_audit_auth.py` requires Spec 001's flows to produce in
  full. Three enumerating tests were extended to the new sets (model metadata, action
  groups, revoked reasons across `0003` and `0016`).
- **T017.** The SMS port with console, filesystem and Twilio adapters; Twilio is tested
  only through `httpx.MockTransport` and never surfaces provider text. 12 tests failed on
  the missing module, then passed.
- **T018.** The outbox gains a channel, and a `message.scrub` instruction is written beside
  every code-bearing message, due at its expiry, which erases the sealed body if it is
  still pending (FR-005 as qualified). The expiry and the scrub's due time come from **one
  read of the database clock**, so the scrub can never be due before the expiry. 5 of 6
  tests failed first; the sixth asserts a notice gets no scrub, which held trivially
  before.

**Checkpoint, measured.** Full backend run with coverage: **2108 passed, 2 failed, 1
skipped**, coverage **96.04%**; mypy, ruff and format clean. Neither the failures nor the
skip is hidden by the green re-run below; both are recorded:

- **The 2 failures** were `test_audit_completeness.py`, which checks the audit enum against
  each specification's data model and did not yet read Spec 005's. The run had started
  before that was fixed. The fix adds Spec 005's data model as a fourth authority, with
  its own guard that it parses fifteen actions (an empty parse would quietly weaken both
  assertions). The file re-run alone: 11 passed.
- **The skip** was the `0010` rollback test, which starts its own container and skips when
  `docker info` does not answer within 20 seconds. It did not, because I was running the
  Phase 3 red tests alongside, which start containers too. Re-run alone, it passed.

Frontend: no change in this phase; the Phase 1 figures stand (944 passed).

### Phase 3: User Story 1 with an authenticator (T019–T034)

**Red first, as a block.** T019–T025 were written before any route existed, against helpers
added to `tests/conftest.py` (`sign_in_password`, `enroll_totp`, `totp_now`, the
`enrolled_user` fixture). The first run collected 62: **22 failed and 34 errored, every one
on `404 Not Found`**, and 6 passed. The 6 assert behaviour that already held: an account
without a factor gets Spec 001's answer, an unknown body is a validation error, and the
like. Nothing failed for a reason other than the missing routes. On the frontend,
`second-factor.test.tsx` (7 tests) and `security-settings.test.tsx` (9) were written
first and failed to resolve the page modules they import.

**Green.** With T026–T031 in place: the 44 integration and security tests and the 38
contract tests pass (the contract run includes the existing suites' checks that every
operation in every contract is served, or listed in `NOT_YET_IMPLEMENTED`). Two tests
needed changing after they first went green or red, and both changes are recorded:

- **The throttle email test counted the wrong email.** `test_second_factor_throttle.py`
  asserted exactly one `second_factor_throttled` message per window, and found two
  messages. The second was the `factor_added` notice from enrolling the fixture's
  authenticator, still undelivered when the test cleared the captured mail. The fix
  delivers what is queued before clearing (`await outbox.delivered()`), so the count
  starts from zero; the assertion is unchanged and passes. The code was right; the test's
  setup was not.
- **The QR code did not render, found in the browser.** The contract test asserted only
  that `totp_qr_svg` starts with `<svg`. In the browser check the enrollment screen
  showed the alt text where the code should be: the page shows the SVG as an `<img>` from
  a `data:` URI, an image is parsed as its own document, and `segno`'s `svg_inline()`
  leaves out the SVG namespace, without which it does not render there. The assertion was
  **strengthened first** to require `xmlns="http://www.w3.org/2000/svg"`, seen failing on
  the inline output, then `_qr_svg` switched to `save(kind="svg", svgns=True,
  xmldecl=False)`, and it passes. Showing it as an image rather than injecting the markup
  keeps anything in it from running on the page.

`tests/factors-service.test.ts` (T032) was written **after** `services/factors.ts` and the
schemas, not before. It is not marked ⚠️ in `tasks.md`, but the order is recorded so the
log does not overstate the TDD.

**Decisions taken here, none of them reversing a ruling:**

- **Phase 3 offers the authenticator only.** `enrollable` lists `totp`; email and SMS are
  refused as `kind_not_enabled` until Phase 4 builds them. The challenge's `methods`
  likewise lists only the factors the account holds, which in Phase 3 is `totp`.
- **Recovery codes are issued but cannot yet sign anyone in.** Using one is Phase 5
  (T046). So the wrong-code sentence says "That code didn't work. Check the code and try
  again." and does **not** mention recovery codes: it must not offer what the screen does
  not. A comment at the sentence says it gains the mention with T046.
- **The login's contract tests live with the new contract tests.** T019 asked for the
  amended login to be asserted in `test_auth_session.py`; it is asserted in
  `test_second_factors_api.py` (`TestTheAmendedLogin`), beside the challenge it returns.
  `test_auth_session.py` is unchanged and still passes, which is the evidence that an
  account without a factor gets exactly the old answer.
- **T025's route discovery has nothing new to find.** Phase 3's routes address a factor
  by kind (`/me/second-factors/{kind}`), not by id, so `test_cross_tenant.py` correctly
  discovers no new route; it passes unedited. Isolation of the new routes is asserted in
  `test_pending_sign_in_isolation.py` directly.
- **Re-confirmation survives refresh.** `SessionService.rotate` copies
  `reauthenticated_at` to the new session row, so a refresh inside the five minutes does
  not make the user confirm again; it never extends the window.

**`last_login_at` records a completed sign-in: an owner's ruling, 2026-10-25.** It was set
when the password was accepted (`AuthenticationService.authenticate`), which for an
enrolled account is *before* the second step, so a password followed by an abandoned code
showed as "last signed in". Raised as an open question at the Phase 3 stopping point; the
owner ruled that it is set when the second step completes. Test-first:
`TestTheLastSignInTime` in `test_second_factor_sign_in.py` failed on the password-only
case (the time moved from 21:57:14.216 to 21:57:14.548 with no session issued), then
passed. Its two other cases, completing the second step sets it and an account without a
factor still gets it at the password, passed before and after, and pin what the change
must keep.

The stamp moved into `record_success`, which already ran exactly when a session was issued
on the password alone. `ChallengeService.complete` now calls it, with both factors, instead
of writing its own copy of the `auth.login_succeeded` entry, so one method records a
completed sign-in whichever path issued it. Verified with ruff, format and mypy, and the
540 tests whose names touch sign-in, sessions, factors, accounts, throttles or the audit
(contract, security, unit and integration): all passed. Not a phase checkpoint, so the full
suite was not re-run for this change.

**Checked in the browser against the dev stack** (API, worker, Postgres, Redis and Mailpit
in containers; Vite on 5173). Port 8000 was held by an unrelated container
(`alhuda-app`), so the API ran on 8010 through a temporary `launch.json` entry, since
restored. Registered and confirmed an account through Mailpit, then: Settings → Security
→ set up an authenticator → **Begin setup** showed the QR code and the secret (after the
fix above); a code computed with the project's own `core/otp.py` and the recovery
acknowledgement turned it on. The recovery-codes dialog could not be dismissed with Escape
and its **Done** stayed disabled until "I've saved these codes somewhere safe" was
ticked. Security then listed the authenticator with 10 of 10 codes. Signed out and in:
the password led to the second step, a wrong code got the sentence above, the right code
signed in and returned to `/settings/security`. `document.cookie` did not show
`pending_sign_in` (it is `HttpOnly`). The console showed only the 500s from restarting the
API and the expected 401s. The containers and preview servers were stopped afterwards.

**A gap the checkpoint found, closed before committing.** The frontend coverage report
showed `services/factors.ts` at **0%**, although `factors-service.test.ts` said in its
header that it exercised the module. It did not: it tests `login` and
`verifySecondFactor` under a mocked `fetch`, and every page test mocks `factors.ts`
whole, which is the hole `account-service.test.ts` describes from Spec 001. The new
`tests/factors-api.test.ts` (8 tests) runs it against a mocked `api` object, in its own
file because a module mock is hoisted over the whole file and would break the `fetch`
tests. To show the refusal tests can fail, parsing was removed from `getOverview` for one
run: the unknown-kind test failed, and the module was restored. The header of
`factors-service.test.ts` now says what it actually covers.

**Checkpoint, measured** (run on an idle machine; nothing under `src/` edited while the
backend ran):

| Gate | Result |
|---|---|
| Backend, full run with coverage | **2186 passed, 0 failed, 0 skipped**, 1 warning (existing: a sync test in `test_log_leakage.py` marked `asyncio`); **96.19%** |
| ruff check, ruff format, mypy (118 files) | clean |
| Frontend, full run with coverage | **977 passed** in 45 files; **92.96%** lines (93.36% before Phase 3, after the new pages; floor 80%) |
| ESLint | 0 errors, the same 8 warnings as the baseline |
| `tsc --noEmit`, direction check | clean |

One run is recorded rather than hidden: a frontend run made **while the backend suite was
running** failed 4 of `a11y.test.tsx`'s tests on timeouts (20 s and 60 s) under the load.
Run alone it passed 133 of 133, and the idle full run above passed everything. The
`useAuth must be used inside an AuthProvider` trace in that output comes from
`auth-service.test.tsx`, an existing test that checks exactly that error.

### Phase 4, T035: the sent codes' contract tests, red (owner's go-ahead, 2026-10-25)

The owner asked for T035 alone after Phase 3. T035 only writes tests; the code they test
is T038 (enrollment) and T039 (sending), so it is finished when the tests exist and fail
for the reason they should. Added to `tests/contract/test_second_factors_api.py`:

- `POST /auth/second-factor/send`: no pending sign-in is `401 pending_sign_in_invalid`;
  `totp` is not a method that sends (`400`); a method the account does not hold is
  `409 method_not_enrolled`; an enrolled one answers `202` with exactly `expires_in`
  (300) and `sends_remaining` (2 of 3), the code is not in the body, and the emailed code
  completes the sign-in.
- `POST /me/reauthenticate/send`: needs a session; a malformed method is `400`; a method
  not held is `409`; an enrolled one answers `202` and its code confirms the session.
- `POST /me/second-factors` with `email_code` and `sms_code`: email is offered only
  beside another factor and otherwise refused `409 email_needs_another_factor` (FR-032);
  beside an authenticator it answers `201` with `code_sent` and no secret or QR; SMS
  sends a code and never echoes the number; five numbers that are not E.164 are `422`;
  SMS is neither offered nor accepted (`422 kind_not_enabled`) while switched off.

Shared helpers in `tests/conftest.py`: `latest_emailed_code`, `latest_texted_code`, the
`sms_enabled` and `email_enrolled_user` fixtures, `enroll_email_code`, and `TEST_PHONE`,
a number from Ofcom's range reserved for drama, so no test can text a real phone. The
recording SMS sender moved there from `test_outbox_channels.py`, which now imports it;
its tests pass unchanged.

**Red, measured.** The contract suite: **367 passed, 16 failed, 3 errored**. Every
failure is the missing behaviour: the two send routes answer `404`; Phase 3 offers only
the authenticator, so `enrollable` lacks `email_code` and `sms_code` and starting either
is `422 kind_not_enabled`; and the 3 errors are `email_enrolled_user` failing to enroll
an emailed code for the same reason. Two new tests pass already and must keep passing:
email is not offered to an account without a factor, and SMS is not offered while off.

**A test tightened before it could pass wrongly.** With SMS enabled, the "missing number"
case first *passed*: it got `422`, but the `422` was `kind_not_enabled`. It now also
asserts that the error is not `kind_not_enabled`, and fails.

**Two questions found while writing them:**

1. **A malformed phone number is `422 invalid_phone_number`: the owner's ruling,
   2026-10-25.** The contract listed `422` for "Invalid phone number", but its
   `EnrollmentRequest` schema also carried the E.164 `pattern`, and everywhere in this API
   a body that breaks its schema is `400 validation_error`. My Phase 3 Pydantic schema
   carried the pattern too, so a malformed number was `400`. Ruled `422`, with the check
   in the service. Done now: the contract drops the `pattern` from the schema, keeps it in
   the description, and names `invalid_phone_number` beside `kind_not_enabled` (the name
   follows `invalid_credentials` and `invalid_token`); the T035 test asserts that code
   rather than only excluding `kind_not_enabled`; and T038 in `tasks.md` now says to move
   the check and remove the Pydantic `pattern`. Left for T038, because it is code: the
   change to `backend/src/schemas/factors.py` and the service check.
2. **What `sends_remaining` counts during re-confirmation (T039's to settle).** At sign-in
   it is clearly what is left of the 3 per pending sign-in. `POST /me/reauthenticate/send`
   has no pending sign-in, and T010's caps are per pending sign-in or enrollment, per
   account and per source. The test asserts only that it is a non-negative integer. The
   reading I would take in T039, unless the owner says otherwise: the account's hourly
   allowance that remains (10 per hour).

Ruff and format clean. **Not committed**: the branch would stop being green at its head
until T038 and T039 land, so whether to commit red tests on their own is the owner's
call.

### Phase 4, T036–T037: the sent codes' integration tests, red (2026-10-25)

Written before the behaviour, at the owner's request, and left uncommitted with T035
until T038–T039 make them pass.

**T036, `tests/integration/test_sent_codes.py` (10 tests).** Nothing is queued by a wrong
password, or by the right one until a send is asked for (FR-029); a second send voids the
first code; the caps answer `429` and write `mfa.code_send_limited` with
`{"channel": "email"}`: the 4th send for one pending sign-in; the 11th per account per
hour (four sign-ins from four sources, so neither other cap can be what trips); and the
31st per source per hour. A sent code's expiry is 5 minutes from sending by the database
clock, and with it moved into the past the code is refused while the pending sign-in is
still live, so the refusal is the code's. What is kept: the record is
`sealing.sent_code_digest(code)` and not a bare SHA-256; the message is sealed, its
`expires_at` **equals** the code's, and a `message.scrub` instruction is due at that same
moment; an undelivered message is erased by the scrub and never delivered afterwards.

**T037, `tests/integration/test_email_and_sms_factors.py` (12 tests).** Email without an
authenticator or SMS factor is `409 email_needs_another_factor` and leaves no row and no
message; email beside an SMS factor is allowed (D11 names both; the contract test covers
the authenticator). Five numbers outside E.164 are `422 invalid_phone_number`, by the
owner's ruling, with nothing stored and nothing texted. A valid number is sealed (no form
of it in the sealed bytes, and it opens under its row id and field `phone`), and only the
last two digits appear in the enrollment, proof, overview and challenge responses. No
form of it appears in captured log output or in any audit metadata; both checks first
assert they saw something, so an empty capture cannot pass them. SMS is neither offered
nor accepted while switched off, and nothing is texted. An enrolled SMS factor signs in
end to end, and its code is not also emailed.

**Choices these tests fix for T038–T039, stated so they are not mistaken for the spec's:**
the phone is sealed under the field name `phone`, as the secret is under `secret`; a code
message's `expires_at` is the same value as the pending sign-in's
`sent_code_expires_at`, from one read of the clock, as Phase 2 did for the scrub; and the
per-source test lifts the per-account cap to 1000 for itself only, so one account can
reach the source's real default of 30.

**Red, measured.** T036: **10 errors**, every one in setup, where `email_enrolled_user`
cannot enroll an emailed code (`422 kind_not_enabled`). Their own assertions therefore
have not run yet; they will once T038 lands, and should then fail on the missing send
route until T039. T037: **11 failed, 1 passed.** Five on `400` from the Pydantic pattern
that T038 removes; one on `422 kind_not_enabled` where `409` is due; the rest stop where
SMS cannot be enrolled. The one that passes is SMS-while-off, which must keep passing.
One test first failed obscurely ("no code was texted") because it did not check that
starting the enrollment succeeded; it now asserts `201` first, so it fails on the cause.

**A gap in Phase 3, found while writing these, and closed.** T023, ticked, asked that "the
source limit applies across accounts"; `test_second_factor_throttle.py` never asserted
it through the API (only `test_mfa_throttle.py` did, against the throttle directly). Now
`TestTheSourceLimit`: three wrong codes for one account and two for another, from one
source, then the second account's correct code from that source is `429`, and from
another source it signs in. It passes against the Phase 3 code. To show it can fail, it
was run once with `LOGIN_MAX_FAILURES_PER_SOURCE=100`: `200 == 429`, as it should. On
its first run it also showed a throttled attempt voids the pending sign-in (research R5),
so the test signs in again before trying the other source.

### Phase 4, T038 (and T040): email and SMS enrollment, green (2026-10-25)

At the owner's request, uncommitted with T035–T037.

**What changed.**
- `services/factors/sent_codes.py` (new): one place that makes a six-digit code
  (`secrets.randbelow`), keeps it as `sealing.sent_code_digest`, compares it in constant
  time, checks E.164 (`\+[1-9][0-9]{6,14}`, full match), applies FR-030's per-account and
  per-source caps with a durable `mfa.code_send_limited` audit, and sends it. T039 uses it
  for sign-in and re-confirmation.
- `services/email/outbox.py`: `enqueue_sent_code` sends a `second_factor_code` message by
  either channel and **returns its expiry**, so the code's record carries the same
  instant as the message and its scrub (`_enqueue` now returns the id and the expiry).
- `services/factors/enrollment.py`: SMS is offered while `mfa_sms_enabled` is on; email is
  in `enrollable` only beside an active authenticator or SMS factor. Starting checks, in
  this order: the kind is offered, the session re-confirmed in the last 5 minutes, the
  phone is E.164, email has a companion (FR-032, under `SELECT … FOR UPDATE`), the send
  caps; only then is a row written. The phone is sealed under its row id and the field
  `phone` and kept with its last two digits. Proving a sent code checks its expiry by the
  database clock and its digest, re-checks FR-032 for email under the same lock, and
  clears the code's record on activation.
- **The owner's 422 ruling, applied.** `EnrollmentRequest.phone` lost its Pydantic
  `pattern`, and has no length bound either: a bound would make a very long number a
  schema `400` again. A malformed number is `422 invalid_phone_number`; email without a
  companion is `409 email_needs_another_factor`; a reached send cap is `429`.
- **T040 was pulled forward, and is ticked.** Enrollment cannot send without the message
  bodies, so `second_factor_code_email` and `services/sms/templates.py` were written here:
  one line, the code and its 5-minute lifetime, no link, as T040 says.

**Green, measured.** T037: **11 of 12 pass**; T035's enrollment class: **all 12 pass**.
The one T037 test still failing is the SMS sign-in end to end, on `404` from
`POST /auth/second-factor/send`, which is T039's. Full backend suite: **2215 passed, 20
failed**, and the 20 are exactly T039's: 9 contract tests of the two send routes, that
SMS sign-in, and the 10 of T036. Ruff, format and mypy clean.

**A test that passed for the wrong reason, caught here.** With enrollment working, T036's
"an undelivered code is scrubbed at its expiry" *passed*, while sending still answered
`404`: the latest code message it found was the one that enrolled the fixture's email
factor, already delivered, so its body was already gone. Every T036 test that inspects a
sent code now first asserts the send answered `202`, and the scrub test asserts the body
is still there before the scrub runs. All 10 now fail on the missing route, as they should.

**Two notes on sending during enrollment.** The per-enrollment cap (3) is never reached:
there is no route to resend an enrollment code, and starting again replaces the pending
row, so each enrollment sends once; restarts are bounded by the per-account and per-source
caps, which do apply. And **proving an enrollment has no failure limit**: within a sent
code's 5 minutes, or the authenticator's 15-minute enrollment, wrong proofs can be retried
freely. Guessing needs the victim's own session with a confirmation in the last 5
minutes, and wins only the ability to add a factor of the attacker's to that account, so
the risk is low but real. It is not in T038's scope and is recorded for **T066's security
review** (Open items), not decided here.

### Phase 4, T039: sending and verifying email and SMS codes, green (2026-10-25)

At the owner's request, uncommitted with T035–T038 and T040. The owner was away for this
part; every decision below is recorded so it can be reviewed and overturned.

**What changed.**
- `POST /auth/second-factor/send` (`ChallengeService.send`): only for a live pending
  sign-in, so nothing is sent before the password (FR-029); `409 method_not_enrolled` for
  a method the account does not hold. The per-pending-sign-in cap is the row's
  `codes_sent`, claimed by `UPDATE … WHERE codes_sent < 3 RETURNING`, so concurrent sends
  cannot overshoot it; then the per-account and per-source caps; each cap reached is a
  `429` with a durable `mfa.code_send_limited`. Each send replaces the row's code, so
  only the newest works, and the row's `sent_code_expires_at` is the message's own expiry.
- **Verifying a sent code.** `verify_code` takes a `sent` check from its caller, because a
  sign-in code lives on the pending sign-in and a re-confirmation code does not. At sign-in
  it is one `UPDATE … WHERE kind, digest and expiry match RETURNING`, which spends the code
  and **takes no lock when it does not match**. A lock would have deadlocked: a wrong
  code's failure count is written to the same row from a separate, durable transaction.
  The throttle, the single-use rule and the one refusal for every failure (FR-012, FR-010,
  FR-014) apply unchanged, and the factor must still be active.
- `POST /me/reauthenticate/send` (`ReauthenticationService.send`), and `confirm` accepting
  an emailed or texted code. `sends_remaining` there is what is left of the account's
  hourly allowance, the reading proposed at T035 and not objected to.
- The two operations left `NOT_YET_IMPLEMENTED` in `tests/contract/conftest.py`, so the
  contract-coverage test now requires them served.

**A decision the design left open: where a re-confirmation code is kept.** The data model
keeps a sign-in code on its pending sign-in and an enrollment code on its factor row, and
research R9 covers only the timestamp. It is kept in **Redis**, keyed by the session, for
the code's 5 minutes, as `kind:digest` (a keyed digest only, FR-005), one per session (a
newer send replaces it), and spent once by a compare-and-delete script, so a wrong guess
spends nothing. No migration; losing Redis loses only an unexpired code, and the user asks
for another. The alternative was three columns on `sessions` in a new migration.
**Ruled by the owner, 2026-10-25: keep it in Redis, as implemented.**

**Green, measured.** T035 (the whole contract file), T036 and T037: **61 of 61 pass.** Full
backend suite with coverage: **2235 passed, 0 failed, 0 skipped**, coverage **96.28%** (96.19% at the Phase 3 checkpoint). Ruff, format and mypy clean.

**Two tests were wrong, and were corrected, not loosened:**
- *The eleventh send per account* came at the tenth. The fixture's enrollment had already
  sent one code, and research R5's 10 per account per hour counts enrollment sends too. The
  test now says so and expects nine sign-in sends before the cap, which also pins that an
  enrollment's code counts.
- *A code lives five minutes* measured 300.09 seconds. The test read the database clock
  with `now()`, which is the start of its own transaction, begun before the send; it now
  reads `clock_timestamp()`. The bound, 290 to 300 seconds, is unchanged.

### Phase 4, T041: the screens for email and SMS codes; Phase 4 complete (2026-10-25)

**Test-first.** `second-factor.test.tsx` gained 6 tests and `security-settings.test.tsx` 6;
11 failed first, each on a control the screens did not yet have. The twelfth, "no choice
when there is only one way", held already. `factors-api.test.ts` and
`factors-service.test.ts` gained tests for the three new service functions, so the
service layer is not left untested the way Phase 3's checkpoint found `factors.ts`.

**What changed.**
- **Second step** (`SecondFactor.tsx`): with more than one factor, a `ChoiceGroup` ("How
  do you want to get your code?"), the phone shown as `•• 23`. An emailed or texted code
  is sent only on "Send a code to …"; then the code field with its 5-minute lifetime, and
  "Send another (N left)", disabled at none with "No more codes can be sent for this
  sign-in. Use the last one, or sign in again to get more." A refused send disables
  sending only, since a code already sent may still work.
- **Security** (`Security.tsx`): an add link for each kind offered and not held; email
  shown disabled, "Email codes can't be your only second factor. Add an authenticator app
  or text message codes first.", until one of those is active (FR-032); an SMS factor's
  row shows `•• 23` only.
- **Enrollment** (`EnrollFactor.tsx`): SMS asks for the number in international form and
  stays on it when the server answers `422 invalid_phone_number`; email and SMS send on
  "Send code", then take the code, with "Send another", the acknowledgement and "Turn on".
- **The confirmation dialog** (`Reauthenticate.tsx`), **a change T041 did not name**: it
  asked only for an authenticator's code, so an account whose only factor sends codes
  could not have confirmed any security change. It now takes the account's factors,
  offers a choice when there are several, and sends a code on request.
- **A copy bug found in the browser, fixed test-first.** The recovery-codes dialog said
  "If you lose your authenticator", shown after an SMS enrollment. An assertion for "If you
  lose your second factor" failed, then passed with the wording changed.

**Not done, and recorded:** component-states.md wants the throttle notice to carry the
wait from `Retry-After`. The API client does not expose that header and Phase 3 did not
use it either; the notices show the server's sentence. Recovery codes as a sign-in method
are Phase 5.

**Checked in the browser against the dev stack** (Postgres, Redis and Mailpit in
containers; the API on 8010 with `MFA_SMS_ENABLED=true` and the filesystem SMS adapter set
in the launch command only, because `alhuda-app` still holds 8000; messages delivered with
the worker's own entry point). With a new account: Security offered the authenticator and
SMS, and showed email disabled with its reason. SMS setup refused `07700900123` with the
international-form sentence and stayed on the number; `+447700900123` got a one-line text
("Your AI Recon Engine code is …. It expires in 5 minutes."), which turned it on and showed
the recovery codes. Security then showed `•• 23` and offered email; an emailed code turned
that on, with no recovery codes the second time. Signing out and in: the choice of SMS or
email, nothing sent until asked, "Send another" counting 2 then 1 then 0 and disabled with
its reason; a fourth send made from the page itself was refused `429` with
`Retry-After: 300`; the oldest of the three texted codes was refused with the usual
sentence and the newest signed in, back to Security with "last used" set. With the
session's confirmation set ten minutes back in the database, starting a setup opened the
dialog offering both factors; confirming with an emailed code went ahead with the setup
once. The console showed only the 401, 403, 422 and 429 answers caused on purpose. The
temporary launch entries were removed and the containers stopped afterwards.

**Phase 4 checkpoint, measured.**

| Gate | Result |
|---|---|
| Backend, full run with coverage (after T039; no backend change since) | **2235 passed, 0 failed, 0 skipped**; **96.28%** |
| ruff check, ruff format, mypy (120 files) | clean |
| Frontend, full run with coverage | **993 passed** in 45 files; **93.03%** lines |
| ESLint, direction check | 0 errors, the same 8 warnings; 26 stylesheets clean |
| `tsc --noEmit` | clean |

### Phase 5 (T042-T051): in progress, uncommitted (2026-10-25, stopped at a usage limit)

**Done, test-first.** T042-T045's tests were written first and failed (35, each on a missing
route or behaviour). T046-T049 are built: recovery codes redeem once and notify; a new set
needs re-confirmation; delayed recovery starts from a pending sign-in, waits 7 days, is
announced by email and SMS, cancels by link, session or factor sign-in, and the
`recovery.remind` / `recovery.complete` workers act by compare-and-set. Those 74 backend
tests pass. Two tests were corrected, not loosened: Phase 3's `methods == ["totp"]` became
the contract's `["totp", "recovery_code"]`, and a redelivery test now delivers before
clearing the mail recorder. T050-T051's screens are built, with their tests red first:
recovery-code entry, the pending-recovery warning and "lost everything" link on the second
step, `/sign-in/recover`, `/recovery/cancel` (with its route-reachability exemption), and the
shell's recovery notices. ESLint 0 errors, `tsc` clean.

**Decisions to review.** The cancel token is derived (HMAC of the recovery id under a key
from the factor sealing key), so the 24-hour reminder can carry the same link with nothing
new stored. SMS announcements carry the cancel link (it can only keep factors). Any
successful second step, a recovery code included, cancels a pending recovery. The
Security page's "Generate new codes" button had no task; it was added, test-first.
Security does not repeat the shell's recovery notice.

**Pre-commit check, measured 2026-10-25.**

| Gate | Result |
|---|---|
| Backend, full run with coverage | **2271 passed, 0 failed, 0 skipped**; **96.28%** |
| ruff check, ruff format, mypy (121 files) | clean |
| ESLint, direction check, `tsc --noEmit` | 0 errors (the same 8 warnings); 26 stylesheets clean; clean |
| Frontend, full run | **1014 of 1014 passed** on an idle machine (2026-10-26); **92.8%** lines |

**The 3 frontend failures are timeouts, not assertions, and are left failing rather than
loosened.** Four full runs each failed a different 3-7 tests, nearly all in the heavy
accessibility sweeps and the styleguide (60 s and 20 s limits), once even two plain sort
tests at their 5 s limit. Every failing file passes on its own: `a11y.test.tsx` 133 of 133,
its four sweeps in 49 s; `styleguide.test.tsx` 6 of 6. Fewer workers made the run slower
(465 s against 266 s), which points at the machine being slow at the time, not at
contention or at Phase 5's code. Phase 4's checkpoint ran the same sweeps clean. **Redone on
2026-10-26 with the machine idle: 1014 of 1014 passed**, which settles it.

**Checked in the browser** (dev stack as before; the pane was hidden while the owner was
away, so the tab was given its own 1024x768 viewport and checked through its text, not
screenshots). A new account with an authenticator: the second step offered "Use a recovery
code" and the "lost everything" link; a code typed in lower case with a space for the dash
signed in, and the dashboard's shell said "9 recovery codes remain" with Generate new codes
and Dismiss. A recovery then started from a separate pending sign-in (as an attacker with
the password would) appeared on the signed-in screen with its date and "Cancel the
recovery"; cancelling replaced it with "The recovery was cancelled". Signed out and in
again, "I've lost my factor and my recovery codes" led to the explanation and "Start
recovery", which showed the date seven days out. The emailed cancel link opened
`/recovery/cancel`, made exactly one request, and showed the one sentence. The database
recorded the two recoveries as cancelled by `session` and by `link`. **One copy fix from
it:** the started page said "you cannot sign in" and "by text" unconditionally; it now says
what was announced where, and that signing in with a factor or a recovery code cancels it.

### Phase 6 (T052-T057): replacing and removing factors, and seeing them (2026-10-26)

The owner asked for the remaining work while away for four hours; this phase and the next
were done in that window, each committed separately, nothing pushed.

**Test-first.** T052 (4 contract tests) and T053 (`test_factor_management.py`, 9 tests)
failed on the missing `DELETE /me/second-factors/{kind}` route; the two replacement tests
passed already, since replacing is Phase 3's activation over an active factor. T054's
`TestEveryFactorActionIsEmitted` drives all fifteen Spec 005 actions through the API and the
worker and reads them back; it failed on the missing removal. T054's activity-scoping test
**passed at once**: Spec 001's scoping by `actor_user_id` already holds for the new entries,
so it pins that rather than proving a change. A first draft of it was wrong (its set
arithmetic also caught `user.registered` and the like, which every account has) and was
corrected to what it means: a second user sees none of the first user's `mfa.*` entries.
On the frontend, 11 of 12 new tests failed first; `mfa.recovery_code_used` already read
"Recovery code used" through the generic label.

**What changed.**
- `EnrollmentService.remove`, behind the five-minute confirmation and under `SELECT … FOR
  UPDATE` of the active factors: removing the last authenticator or SMS factor while email
  codes are on answers `409 email_would_be_alone` until repeated with
  `confirm_email_removal=true`, which removes both (FR-038, D13); removing email itself never
  asks. Every other session ends and waiting pending sign-ins are voided (FR-021); the audit
  entry carries `kind`, `sessions_revoked` and `cascaded`; a `factor_removed` email names
  what went.
- **A decision the tasks did not state:** when the last factor goes, the recovery codes go
  with it. They stood in for a factor that no longer exists, and `POST /me/recovery-codes`
  already refuses an account without one.
- `NOT_YET_IMPLEMENTED` in the contract tests is now **empty**: every operation in Spec 005's
  contract is served, which is T063's condition.
- Screens: Remove on each factor in Security, with a confirmation and then the
  email-would-be-alone dialog ("Remove email codes too?", Keep both / Remove both); the
  sessions table gains "Signed in with" ("Password + authenticator app", and a warning pill
  "Password only" on an account that has a factor, FR-022); the fifteen actions read plainly
  in the activity list (`recovery.started` had read only "Started").

**Checked in the browser** (dev stack, hidden pane, read through page text). An account with
an authenticator and email codes: the sessions table showed this session as "Password +
authenticator app" and the setup script's earlier password-only session as "Password only";
the activity rows read "Second-factor code accepted", "Second factor added" and so on.
Remove on the authenticator asked first, the server's `409` brought up "Remove email codes
too?", and Remove both left Security in its no-factor state with "Authenticator app and email
codes removed. Other devices were signed out."

**Checkpoint, measured.**

| Gate | Result |
|---|---|
| Backend, full run with coverage | **2287 passed, 0 failed, 0 skipped**; **96.30%** |
| ruff, ruff format, mypy | clean |
| Frontend, full run with coverage | **1047 passed** in 46 files (the count includes Phase 7's new accessibility surfaces, already written and passing); **92.67%** lines |
| ESLint, direction check, `tsc` | 0 errors (the same 8 warnings); clean; clean |

### Phase 7 (T058-T067): polish and the security review (2026-10-26)

**Done: T058-T063 and T066. Not done, and why: T064, T065, T067.**

- **T058, retention.** `purge_expired_pending_sign_ins` (a day past expiry, the data model's
  grace) and `purge_expired_enrollments` (unproved enrollments past their 15 minutes), both
  in `run_purge`, as `recon_maint`. Red first (the functions did not exist), then 14 of 14 in
  `test_retention_purge.py`. One test inserts an *active* factor with a past `expires_at`,
  which cannot occur, and the purge leaves it: the predicate says `pending`, and so does
  the role's policy in migration 0016. **The first full run failed one of these tests, and
  the test was at fault:** it placed an unexpired enrollment at the module's `NOW + 10
  minutes`, and `NOW` is set at import, twenty minutes before the test runs in a full
  suite, so the row had really expired and was rightly purged. The file's older tests use
  offsets of days, where that cannot bite; the two new ones now read the clock when they
  run. The checkpoint below is the run after that fix.
- **T059, accessibility.** Five Spec 005 surfaces (the second step with a choice and a
  pending recovery, start recovery, the cancel link, Security with two factors, SMS setup)
  are swept by axe in all four presentations, for one `h1` and for labelled inputs. **Their
  own list, not appended to `SURFACES`:** the four sweeps over `SURFACES` already run near
  their 60 s limit on a loaded machine (Phase 5's checkpoint saw them time out), and five
  more surfaces would make that routine. The live-DOM sweep gains a second-factor walk as a
  second seeded account with an authenticator (the first must keep signing in with its
  password alone); `scripts/sweep-totp.mjs` computes the codes, and was checked to give the
  same code as `core/otp.py` for the same secret and moment. CI masks the printed secret as
  it already masked the password. **The live-DOM sweep itself was not run here:** it needs
  Playwright's Chrome against the full stack, which CI provides.
- **T060, log leakage.** `TestSecondFactorFlows` drives enrollment of all three kinds,
  re-confirmation by authenticator and by text, a new set of recovery codes, sign-in by
  emailed code and by recovery code, and a delayed recovery cancelled by its link, collecting
  every secret value it handles (the authenticator secret and codes, the phone, sent codes,
  every recovery code, the pending sign-in cookie, the cancel token), and finds none in the
  rendered logs. It first asserts the capture saw the flow, so an empty capture cannot pass.
  It passed at once: it pins what Phases 2-6 built.
- **T061.** `docs/operations.md` section 8: the sealing key (required, distinct, and **not to
  be rotated without a re-sealing migration**, since every enrolled authenticator and phone
  depends on it), the two flags, Twilio setup with a provider spending limit as the backstop
  to the application's caps, and that delayed recovery's reminder and completion run late,
  not never, if the worker is down. It also says outright that no operator can remove a
  factor (FR-018).
- **T062.** With `MFA_ENROLLMENT_ENABLED=false` an enrolled account is still challenged and
  enrolling is refused `422 kind_not_enabled`. Passed at once, as Phase 3 built it.
- **T063.** `NOT_YET_IMPLEMENTED` became empty in Phase 6 and `test_contract_coverage.py`
  passes with it so: every operation in the contract is served.

**T066, the constitution's security review of the authentication changes.** Every ⚠️
task's property was re-read against the code as it now stands and its tests re-run (all
green in the checkpoint below). Checked in particular: the pending sign-in is single-use and
tenant-bound by its prefix; the throttle runs before every comparison, for TOTP, sent codes
and recovery codes; a sent or recovery code is spent by one conditional `UPDATE`, and a
re-confirmation code by compare-and-delete; the sealed secret and phone open only under
their row and field; no route issues a session on the password alone for an enrolled
account; delayed recovery cannot be shortened, is announced, and is cancellable without a
password; the cancel link answers every token alike and is bound to its tenant. **Two
findings, both fixed test-first:**

1. **A texted code could be logged in production.** Settings refuse the console and
   filesystem SMS adapters in production only while `MFA_SMS_ENABLED` is on. Turned off
   later, with users still holding SMS factors, a sign-in code would have gone to the console
   adapter, which logs the whole text under `body`, a key redaction does not catch. Now, in
   production, any provider but Twilio builds `UnconfiguredSmsSender`, which refuses to
   deliver and logs nothing of the message; the user signs in with another factor or a
   recovery code. Red first (the console adapter delivered, printing the code), then green.
2. **Proving an enrollment had no limit on wrong codes** (the Open item from T038). Ruled
   here as the reviewer: a proof now goes through the second step's throttle, checked before
   the comparison, five wrong per account in fifteen minutes, after which a correct proof is
   refused too. Red first (the fifth wrong proof was still answered `401`), then green. The
   Open item is closed.

**Not done:**
- **T064, the eight quickstart scenarios on a database created empty.** Not run as a
  sequence: doing it would mean dropping the dev database volume (not done; it is the
  owner's) or standing up a second database with its roles. What exists instead: every
  scenario's properties are integration tests, which run on a database created empty by the
  test containers each run, and the browser checks recorded under Phases 3-6 walked
  Scenarios 1, 2, 4, 5, 6 (start, both cancels) and 7 (the confirmation dialog) on the dev
  stack. Scenario 6's seven-day completion and Scenario 8's log search are covered by
  `test_delayed_recovery.py` and T060, not by a live run.
- **T065, measuring SC-001, SC-002, SC-006 and SC-009.** The first three time a person doing
  a task and need one. SC-009, delivery latency, needs the relay and worker running the new
  code; the containers' images predate Spec 005 and were not rebuilt.
- **T067, CI green and the verification table.** Needs a push, and nothing has been pushed.

**Checkpoint, measured.**

| Gate | Result |
|---|---|
| Backend, full run with coverage | **2294 passed, 0 failed, 0 skipped**; **96.34%** |
| ruff, ruff format, mypy | clean |
| Frontend, full run with coverage | **1047 passed** in 46 files; **92.67%** lines |
| ESLint, direction check, `tsc` | 0 errors (the same 8 warnings); clean; clean |

### PR #11's first CI run: two failing jobs, fixed (2026-10-26)

PR #11 (`005-mfa` into `master`) ran CI for the first time: backend and frontend green, two
jobs red. The owner chose both fixes below.

- **Live-DOM sweep, 40 findings, all mine.** Every one a footer link on the three new
  sign-in screens (the second step's "I've lost my factor and my recovery codes" and "Use a
  different account", `/sign-in/recover`'s "Back to sign in", `/recovery/cancel`'s "Sign
  in"), 15 px tall against the 24 px target-size floor. The existing auth screens put each
  footer link in a `<p>`, which the sweep treats as a link in text (WCAG 2.5.8's inline
  exception); mine left them bare. They now follow the convention. The jsdom suites cannot
  measure a target's size, which is why only the live sweep found it; CI's next run is the
  check.
- **Dependency scan: a new advisory, not from this branch.** GHSA-mrhx-c7xc-m3w5, high: Zod
  can exhaust memory validating oversized constrained collections, every version before
  4.6.6. `master` fails the same gate today. Upgraded to **zod 4.6.7**, a major version, with
  the full frontend suite as the check. The first run failed 56 tests in 9 files and ESLint
  28 errors, two causes: zod 4's `uuid()` is RFC-strict (version and variant digits), which
  the fixtures' `11111111-…` ids are not, and `z.string().uuid()` / `.email()` are deprecated.
  **`z.guid()` keeps zod 3's check exactly** (any 8-4-4-4-12 hex), which is right here: the
  server is the authority on ids and issues UUIDv7, and the client only checks shape.
  `.email()` became `z.email()`. Then: **1047 of 1047**, 92.67% lines, ESLint 0 errors,
  `tsc` and the build clean, and `npm run audit:ci` reports no blocking advisory.
  `projects.ts` is stored with CRLF line endings (git treats it as binary because its
  line-break check holds literal control characters); the first edit rewrote it with LF, so
  it was restored and edited byte for byte, and its diff is the one line.

### T067: CI green on PR #11 (2026-10-26)

After the two fixes above, every job passed on both the push and the pull-request run
(`40269925385`, `40269928039`, at `888a940`): backend 2294 passed at 96.34%, the security
suite 300, frontend 1047 at 92.67%, the dependency and secret scans clean, and the live-DOM
sweep 216 checks with 0 findings, the Spec 005 screens included. The verification table at
the top now reads from that run. T067 is ticked. Still open: T064 and T065, as the Phase 7
entry explains; merging is the owner's call.

### Stopping point

**Spec 005 is implemented: 65 of its 67 tasks are done and ticked in `tasks.md`.** On
`005-mfa`: Phases 1-3 `b26e79c`, `2982252`, `6587615`; the `last_login_at` ruling `caf221b`;
Phase 4 `9b4f856`; Phase 5 `b61be8a`; Phase 6 `c04c9f0`; Phase 7 `fc06eab`; the CI fixes
`54c96e9` (footer links) and `888a940` (zod 4.6.7). **Pushed as PR #11 against `master`,
green on every CI job (T067); not merged.** Open: T064 (the quickstart as one run on an
empty database) and T065 (the success-criteria timings), explained in the Phase 7 entry.
The owner's next decisions: reviewing and merging PR #11, and whether to rebuild the relay
and worker images so SC-009 can be measured.

## 2026-10-26 — Spec 005 quickstart on an empty database (T064), the timings (T065), and a phone number in the log

**T064 is done: Scenarios 1-8 pass on a database created empty, 72 of 72 checks, and the
logs of the run hold none of its 162 secret values.** Scenario 8 found one leak on the first
pass, fixed test-first below, and the whole run was repeated from an empty database after
the fix. T065 is partly done: SC-009 is measured; SC-001, SC-002 and SC-006 are measured for
the system's share only, because what they bound is a person's time.

### How it was run

`recon_quickstart` was dropped and created again (it was Spec 004's run database, not the
developer's `recon`), migrated to `0016`, and served by the API on port 8010, the outbox relay
and one worker, all from the branch's source with every database URL pointed at it and Redis
on db 5, so throttles and caches started empty too. The Phase 7 entry gave the relay and
worker images predating Spec 005 as the reason SC-009 could not be measured; that was wrong
about the cause. `scripts/dev.ps1` runs both from source, not from images, and so did this
run. Mail went through Mailpit, texts through `SMS_PROVIDER=filesystem`.

The scenarios were driven by a script, not by hand: HTTP against the API with cookies kept
per "browser", Mailpit's API for links and codes, the SMS outbox directory for texts, RFC 6238
codes computed from the secret the enrollment returned, and the owner connection to move time.
The script lives outside the repository; the quickstart says it is a validation guide, not a
test suite, and every property it checks already has an integration test. What a script cannot
see (the confirmation dialog, the QR code rendered, "Email codes" disabled with its reason, the
shell notice) are screens over these same answers, walked in a browser in the Phase 3-6 entries.

### Results (second run, after the fix)

| Scenario | Checks | Notes |
|---|---|---|
| 1 Enroll an authenticator, sign in with it | 12/12 | |
| 2 The password alone never yields a session | 8/8 | 2.4 checked through 1's `sessions_ended: 1` and a refused refresh |
| 3 Single-use, throttled, uniform | 6/6 | replay and wrong code: identical bodies, `second_factor_invalid` |
| 4 Email and SMS codes | 13/13 | `•• 23` only; fourth send `429`; `email_would_be_alone`, then both removed |
| 5 Recovery codes | 10/10 | 9 remaining; regenerated set voids the old; codes-only replacement |
| 6 Delayed recovery | 19/19 | date fixed on restart; survives a password change; `cancelled_by` `link`, then `second_factor_sign_in` |
| 7 Recent confirmation, isolation | 4/4 + suite | 7.3: `tests/security`, **300 passed**, exit 0 |
| 8 Nothing secret logged | 0 hits | 162 values (secrets, codes, recovery codes, the phone in both forms, cookies, tokens, cancel tokens, passwords) against 2,161 lines of API, relay and worker logs |

**Deviations, each changing when, never whether:**
- **Time was moved instead of waited** in 2.2 (the pending sign-in's expiry set to the past),
  6.5 (`recovery.remind` and `recovery.complete` set to now, as the quickstart says), and 1.1
  and 7.1 (the session's `reauthenticated_at` set 6 minutes back).
- **1.1 needed that move because the quickstart's text is wrong for a fresh session.** Signing
  in counts as a recent confirmation (research R9), so enrolling right after sign-in shows no
  dialog. The quickstart now says so.
- **The per-source factor counter was cleared before Scenarios 3.2 to 7.** Every scenario runs
  from 127.0.0.1, and that counter is five failures per address in fifteen minutes **across
  accounts**: on the first attempt, two failures from Scenario 3.1 on one account and three on
  another tripped it at the fourth wrong code, with no throttle email and no `mfa.throttled`
  entry, because those belong to the account tier. That is the design (research R5), not a
  defect, but it has a consequence worth knowing: people behind one office NAT share one
  budget of five wrong codes. Clearing the key moves its window forward; the account counter
  was never touched.
- **3.2 ran on its own account**, so 3.1's replay did not count toward the five.

### The finding: the filesystem SMS adapter logged the phone number

The first pass's log scan hit nine lines, all `sms_written_to_disk`: the adapter logged the
path of each text, and named each file after the recipient's number, so the full number was in
the worker log. FR-005 says no phone number in any log. T060's leak test drives every flow
through the console adapter, which logs only the last two digits, so it never saw this line.
The adapter is refused in production, but the quickstart runs on it and Scenario 8 checks the
real logs. Red first (`test_its_log_line_carries_no_phone_number` in
`tests/unit/test_sms_adapters.py` found the number in the output), then green: files are now
named by time and a random suffix, and the number stays inside the file beside the body. The
whole quickstart was then repeated from an empty database: 72 of 72, zero hits.

### T065: the timings

| Criterion | Bound | Measured | What it covers |
|---|---|---|---|
| SC-009, `second factor added` email | 60 s | 1.05 s | commit to Mailpit, through the relay and worker |
| SC-009, email enrollment code | 60 s | 1.98 s | the request to Mailpit |
| SC-009, SMS enrollment code | 60 s | 0.41 s | the request to the outbox file |
| SC-009, sign-in SMS | 60 s | 0.83 s | the slowest of three sends |
| SC-009, recovery started | 60 s | 1.53 s email, under 0.1 s for the text after it | |
| SC-001, enrollment | 3 min | 0.48 s | the system's share of steps 1-2 |
| SC-006, codes-only replacement | 5 min | 0.66 s | the system's share: sign in with a code, confirm with a code, enroll, prove |
| SC-002, the extra time of a second step | 20 s | not timed | the extra request costs a fraction of a second; the bound is about typing a code |

**SC-009 is measured, and on the development adapters every send arrived within 2.1 s**,
provider latency excluded as the criterion allows. The other three are bounds on a person:
the system's share is under a second, so they hold or fail on the screens and the person, and
nobody has timed a person doing them. Phases 3-6 walked them in a browser without a stopwatch.
That is the part of T065 still open.


## Open items

Carried deliberately. **The npm advisories no longer hold CI red** — the scan job is green
as of run `31952374710`, because `--audit-level=high` never tripped on them; the item stands
on its own merits, which is that the gate's threshold is miscalibrated rather than that it
is firing. Corrected 2026-08-16: the previous wording here said it blocked the Phase 8
release gate, which had been true of a run that never executed.

| Item | Note |
|---|---|
| ~~**Proving an enrollment has no failure limit**~~ — **closed 2026-10-26** by T066 | A proof now goes through the second step's throttle: five wrong per account in fifteen minutes, checked before the comparison. See the Phase 7 entry. |
| ~~**A revoked or expired grant is invisible on the target it authorized**~~ — **closed 2026-10-17** | Found at T129; closed by a separate `lapsed_grant` field on `Target` rather than a `state` on the basis. See the entry *"A lapsed grant is named on the target it authorized"* for why. |
| ~~**Spec 001's contract bodies have drifted from the code**~~ — **closed 2026-10-20**; see the entry of that date |
| ~~**A refused grant scope does not say which line**~~ — **closed 2026-10-21**; see the entry of that date |
| ~~**The daily history scan is red on 22 false positives**~~ — **closed 2026-10-21** by `.gitleaksignore`, at the owner's direction; see the entry of that date. **Confirmed by CI 2026-10-22**: scheduled run `39774652321` on `1c68734`, the first scheduled scan to carry the ignore file, scanned the full history (`fetch-depth: 0`), loaded `.gitleaksignore`, and found no leaks. Until that run, the fix had been proven only locally. |
| ~~**Full-tree `npm audit`: `source-map-js` 1.2.1, high, dev-only**~~ — **closed 2026-10-21**: `source-map-js` 1.2.2 and `vite` 6.4.5; see the entry of that date |
| ~~**Local backend coverage overstates CI's by ~9 points, and nobody knows why**~~ — **closed 2026-09-27** | It was the reverse: CI **under**-measured. coverage.py's 3.12 tracer loses every line run after an `await` through SQLAlchemy's greenlet bridge; the Windows venv is 3.14, where `sys.monitoring` sees them. `concurrency = ["greenlet", "thread"]` in `pyproject.toml` makes both runs measure the same set — 86.85% → 96.06% on one Linux checkout with nothing else changed. See the Phase 10 entry. |
| ~~**The target list index cannot order the target list**~~ — **closed 2026-09-29** | Migration `0012` adds `ix_targets_project_listing` on `(project_id, created_at DESC, id DESC)` partial on `status <> 'retired'`. At 10,000 rows on analyzed statistics, with sequential scans *allowed*, the first page, a cursor page and `order=asc` are all index reads with no Sort node. The pinned test failed on cue and was rewritten to assert the new plan. |
| ~~**`npm audit` (full tree): dev-only advisories**~~ — **closed 2026-09-30** | Eleven, then six, then one; now **0**. vitest 2 → 5 and `npm audit fix` cleared five (2026-09-29); a postcss-scoped `overrides` entry pins nanoid to `^3.3.18` for the last. The dependency scan also runs daily now, so the next feed-driven advisory surfaces on its own rather than on an unrelated push. The threshold question — a gate at `high` that once fired on test tooling while an auth-relevant moderate passed — is moot while the tree is clean, and should be reopened with the next advisory rather than argued in the abstract. |
| **D7 is ruled, and its two rules are now tests** — *mechanised 2026-09-29* | Containment goes through migration `0009`'s `SECURITY DEFINER` functions, a **trusted boundary**: `recon_resolver` reads four tables across every organization, and only the tenant-context check inside each function makes that safe. The two rules this row carried as prose are enforced. **New containment SQL goes in `repositories/resolution.py` or nowhere** — `tests/unit/test_containment_sql_placement.py` parses every module's string literals (docstrings excluded, since the services explain the operators in theirs) and fails on `>>=`, `<<=`, `&&` or a resolver-function call anywhere else. **A new resolver function copies the guard verbatim** — `test_resolver_boundary.py` now requires the set of definer functions in `public` (and everything `recon_resolver` owns) to equal `RESOLVER_FUNCTIONS`, so no new one escapes the file's other tests, and counts at least one verbatim guard per table read, so a `UNION` branch that drops it fails. Each was proven against a mutation: a `.op(">>=")` in `repositories/target.py`, a rogue definer function, a stripped guard. Kept as a row because the boundary itself stays a thing to read before touching. |
| ~~**Two migrations drop a contrib extension they may not have created**~~ — **closed 2026-09-29** | Took the first of the two fixes this row offered: `0001` and `0008` now **leave `citext` and `btree_gist` installed** on downgrade, with the reason in each. The alternative — recording at upgrade whether the extension was created — is more precise and needs somewhere to record it; leaving a contrib extension behind costs nothing, and the re-upgrade's `IF NOT EXISTS` adopts it. The round-trip test now asserts both are present at base, so a returning drop fails it. Reversible in two lines if a person prefers the other fix. |
| ~~**Emails are dispatched before the transaction that makes them true commits**~~ — **closed 2026-10-19** by Spec 004 US6 (T080–T086), CI green on `7a7d20a` (run `39304502509`) | Found beside the commit-ordering fix (2026-09-30). Registration, resend and reset send their message inside the handler; the commit follows. A failed commit now reaches the client as an error, but a confirmation or reset link already sent points at a token that was never stored. **Fix**: an outbox — insert the message in the same transaction and deliver it after commit — so a message exists if and only if what it refers to does. **Already planned**: `_send`'s docstring defers delivery to "a queue Spec 004 supplies (research.md R7)", so this belongs to that work rather than to a `BackgroundTasks` stopgap, which would also change the timing these endpoints are designed around (FR-006). Recorded so R7's queue is built as an outbox, not only as asynchrony. **Scheduled 2026-10-17**: Spec 004's US6 and FR-035–FR-037 take it; closes when that story ships. |
| ~~**Spec 004 US6 needs the constitution's security review before merge**~~ — **done 2026-10-19**, two findings fixed; see the entry of that date |
| ~~**Spec 004's scan-dispatch path needs the constitution's security review before merge (T093a)**~~ — **done 2026-10-19**, no findings; see the entry of that date |
| ~~**The dashboard's scan reads are not indexed by tenant**~~ — **closed 2026-10-21** by migration 0015; see the entry of that date |
| ~~**`password_changed_at` is written but never read**~~ — **closed 2026-10-22**: wired into refresh as the check behind explicit revocation; see the entry of that date |
| ~~**Two stale labels**~~ — **closed 2026-10-22** by the product owner's ruling on D5: "Styleguide" and "Settings" |
| ~~**`ConfirmDelete` is a dialog primitive under another name**~~ — **closed 2026-10-22, stale since 2026-10-18** | Done by Spec 004 T064, as the item asked: when `CancelScan` became the second dialog, the scrim, focus trap, focus restore, Escape and scroll lock moved out of `ConfirmDelete` into `components/Dialog.tsx`, and both render through it (see *"Spec 004 US3"*). Nothing was left to extract; the row had simply not been closed. |
| ~~**No lint rule points new effects at `useOncePerKey`**~~ — **closed 2026-10-22 by decision: no rule** | A rule would have to recognise "this effect performs a single-use or rotating-token mutation". That is a property of what the request does on the server, not of anything in the effect's syntax, so a rule would either miss real cases or flag every effect that calls the API. Neither can be trusted, so none is added. **This is code review's job**: a reviewer who sees a single-use token or a rotating credential redeemed inside an effect asks for `useOncePerKey`. The hook's header records the bug it exists for. |
| ~~**Gates cover screens, and this spec ships primitives before screens**~~ — **closed 2026-09-30** | Closed for axe on 2026-08-07 (`/_styleguide` as a surface); for the live-DOM checks on 2026-09-29 (`npm run sweep`); and now **run by CI** as its own job on every push and pull request. The job starts the real stack — Postgres and Redis services, the API on the `filesystem` mail adapter, vite — seeds an account through the real confirmation link (`scripts/sweep-seed.mjs`), and sweeps the styleguide, the public screens and the Spec 003 screens in the runner's Chrome. `contrast.test.ts` still computes from tokens, which is the right tool for what it checks. |
| ~~**No test asks whether a route is reachable**~~ — **closed 2026-09-29** | `tests/route-reachability.test.ts`: every path `routes.tsx` declares must be the target of a link somewhere else in `src/`, and every link must land on a declared path. Two exemptions carry stated reasons — `/confirm-email` (reached from the email, and the test asserts the backend template still links there) and `/_styleguide` (dev-only). Proven against the original bug: removing `Settings.tsx`'s one link to `/settings/sessions` fails it by name. |
| ~~**`auth.py` module docstring still carries the disproved pre-auth claim**~~ — **closed 2026-09-29** | Rewritten against the code: all five unscoped paths bind the tenant context themselves before touching a row, and the docstring now says why that binding is load-bearing (bug #1). |
| ~~**`Retry-After ≈ 900` in T064/T143 task text**~~ — **closed 2026-09-29** | Both now state the asserted bounds. |
| ~~**T016 describes grants that migration 0001 cannot make**~~ — **closed 2026-09-29** | The task text now says where each grant is actually made — `0001`, `0003_identity`, `0004_preauth_policies` — checked against the migrations rather than the old wording. |
| ~~**CI has not run green since 2026-08-04**~~ — **closed 2026-08-16** | Run `31952374710` is green on **all three jobs**, on a clean Linux checkout: *Backend* (1390 tests, lint, types, coverage), *Frontend* (777 tests, lint, types, coverage), *Dependency and secret scanning* (gitleaks, `pip-audit`, `npm audit`). The first fully green run since 2026-08-04, and the first ever to witness Spec 003's Phases 5–7. The preceding run `31951464397` failed the scan job on a Phase 5 test fixture — see the Phase 7 entry — which is what four days without CI costs and is the cheap version of it. Two cache-service warnings on the backend job (`Failed to save` / `Failed to restore: 400`) are GitHub-side and did not affect the result. |
| ~~**Revisiting a spent confirmation link still says "That link did not work"**~~ — **closed 2026-10-22** | Decided: **no single-use token goes into browser storage**, and the token stays single-use. The refused link now says *"This link has already been used"* and offers sign-in, keeping the resend for the expired case. See the entry of that date. |
| ~~**MFA has no owning specification**~~ — **closed 2026-10-22**: MFA is **Spec 005**, ahead of the recon pipeline (now Spec 006) and so before real customer data; see the entry of that date |
| ~~**CI pins no Python version, and the local venv is 3.14.2**~~ — **closed 2026-09-29** | `backend/.python-version` says `3.12`, which `uv` and `setup-uv` both read. The Dockerfile, ruff, mypy and the constitution already said 3.12; the interpreter was the one thing that did not. **The Windows venv moves from 3.14 to 3.12 on the next `uv sync`** — expected, and the point. |
| ~~**Quickstart Scenarios 3 and 4 not yet run by hand**~~ — *Spec 001's*, **closed 2026-09-29** | Driven request by request against a database created empty (`DROP DATABASE` then `alembic upgrade head` to `0012`), with both accounts confirmed through **Mailpit** rather than a database write: **18 / 18**. That is every expectation the two scenarios state, plus one they do not — that Mallory's security activity is *non-empty*, since an empty list would pass the isolation check vacuously. T138 was already checked as covering every scenario, so this item and that checkbox disagreed. Which one was wrong is not recoverable from the record; both are now true. |

**Closed 2026-08-12 by T057–T061**: *`ValueCard` has no production caller* — it is the target
list's narrow presentation now (FR-020), driven by the same `Column[]` array as the table beside
it, and exercised against real data in a browser at 375px. And *the vite proxy target is
hard-coded, so the UI cannot follow the API off :8000* — the proxy reads `RECON_API_PORT`,
`dev.ps1` exports it, and the end-to-end proxy check runs at every port rather than being skipped
on the non-default one. It closed because it **blocked** verifying US2's screens: an unrelated
container held :8000 on the day, which is the exact scenario the item described.

**Closed 2026-08-06 by building it**: *no checkbox / radio primitive, against a contract that
requires one*. `Choice` and `ChoiceGroup` exist, the three hand-rolled copies are gone, and the
target-size fix that had been applied twice and missed once is now in one place. Carried since the
T046 walkthrough with the note "build it before Spec 003 makes it four"; closed with Spec 003 not
yet started, which is the only time that note could still be acted on cheaply. See the entry above
for the two defects measuring it corrected.

**Closed 2026-08-06 by the product owner's rulings**: *SC-001, the five-user review* — carried
across many entries as the one criterion that could not be self-certified, and the last thing Spec
002 was waiting on. Also closed: *the accent hue chosen from ratios rather than the screen* (blue is
final, ruled the way indigo originally was, which is the ground the question was reopened on), and
*the confirmation dialog misreporting its own modality* (it is now a true modal — scrim, focus trap,
focus restore, Escape, scroll lock). The mobile masthead and the Projects hierarchy were ruled **no
change** and are not carried as items: a decision to leave something is a closed question, not an
open one.

**Closed 2026-08-06** by the interactive design review: *"the signed-in screens have not been seen
since the retune"*, carried since 2026-08-04. They have now been driven in a real browser with a real
session — registered, confirmed through Mailpit, signed in — at two widths, both appearances and both
densities. The masthead, counts readout and tenant marker are right. What the exercise found instead
was four defects none of them predicted: an unreachable route, a confirmation link that lied, a
dialog that never took focus, and eight controls under the target-size floor. **A screen nobody has
looked at is not a screen with nothing wrong with it — it is a screen with unknown defects**, and
that is the argument for this item having been carried rather than closed on the token math.

**Closed since the last entry**: SC-001 and SC-002 are **measured** (T169) — they had been carried
here across three entries as prose, and a note is a thing nobody is assigned to do. The quickstart
Definition-of-Done coverage wording is corrected (T172). Both went from warning to checkbox via
converge and from checkbox to code via implement, which is the whole loop working.

**Also closed**: *"no pipeline has ever run here"*, carried since the Phase 2–4 audit and repeated
in three entries. It closed by building the thing rather than by noting it again — which is the
same lesson SC-001 taught: a warning nobody owns stays a warning.

**Closed 2026-08-04** by the direction reversal's artifact reconciliation: the `design-brief.md` §3
guardrail that still said *"a violet accent"* (it now reads blue, and the sentence it sits in was
rewritten anyway), and `handoff-note.md`'s header asserting *"Completed at T046"* against an
unchecked T046 (it now says completion is pending, agreeing with its own footer). Both had been
carried across several entries as cosmetic; the reversal made the first one load-bearing, which is
the usual way a cosmetic drift stops being cosmetic.

---

## Running it

```powershell
./scripts/dev.ps1
```

Starts infrastructure, migrates, launches the API and the UI, and **verifies each stage** —
container health, schema revision, `/health` returning this service's payload, `/ready` at 200,
and `/health` through the vite proxy. It fails, loudly and non-zero, on anything it cannot prove;
see the 2026-08-10 entry for the three defects that shaped it. `-NoFrontend`, `-SkipMigrations`
and `-BackendPort <n>` are available, and a `-BackendPort` other than 8000 leaves the UI
unproxied until the open item above is closed.

The steps by hand, when the script's opinion is not wanted:

```bash
docker compose up -d
```
```bash
cd backend && .venv/Scripts/python.exe -m pytest tests -q
```
```bash
cd frontend && npx vitest run
```

Verification gates, in the order they catch things. **Run all six** — three were found red long
after the fact because a green `pytest` was mistaken for a green pipeline.

Since 2026-07-31 these are no longer the last word: pushing to
`github.com/Mazen-109/ai-recon-engine` runs all of them on a clean Linux checkout, plus three
the list below never covered — `pip-audit`, `npm audit`, and a gitleaks secret scan. Run them
locally for fast feedback; trust CI for the verdict. The local six missed eleven npm advisories.
They did not miss a coverage overstatement, as this line used to say: the backend figures
disagreed because CI's tracer lost lines inside SQLAlchemy's greenlets, fixed in `pyproject.toml`
on 2026-09-27. On Linux, a run with no Docker daemon **skips** the integration suite and still
exits 0 — check the skip count before trusting a number.

```bash
cd backend && .venv/Scripts/python.exe -m ruff check .
```
```bash
cd backend && .venv/Scripts/python.exe -m ruff format --check .
```
```bash
cd backend && .venv/Scripts/python.exe -m mypy src
```
```bash
cd backend && .venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80
```
```bash
cd frontend && npm run lint && npm run typecheck
```
```bash
cd frontend && npm run test:coverage
```

The live-DOM sweep is not one of the six and runs against the dev stack, not in CI:

```bash
cd frontend && npm run sweep
```

It covers the styleguide and public screens; set `RECON_SWEEP_EMAIL` and `RECON_SWEEP_PASSWORD`
to a confirmed account with a project and a target to include the Spec 003 screens.

Note `ruff check` and `ruff format --check` are **two** gates; CI runs both in one step and
the first passing says nothing about the second. Both coverage commands enforce the 80% floor
— plain `pytest` and plain `vitest run` do not.

`specs/001-project-foundation/quickstart.md` holds nine end-to-end scenarios and the
Definition of Done for Spec 001.

---

## Maintaining this file

Add an entry when a phase completes or a substantive change lands. Keep the status table
and verification numbers current — a stale dashboard is worse than none, because it gets
trusted.

What earns an entry: a decision and its rationale, a reversal and what forced it, a bug
that infrastructure revealed, a test that was wrong. What does not: routine task
completion already visible in `tasks.md`.

Record the reasoning, not just the change. Every entry above that has since proved useful
did so because it explained *why*.
