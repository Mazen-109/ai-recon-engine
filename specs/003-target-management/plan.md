# Implementation Plan: Target Management

**Branch**: `003-target-management` | **Date**: 2026-08-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-target-management/spec.md`

## Summary

Build the record of what a tenant may scan, and the answer Spec 004 asks before it sends traffic.

Seven user stories, 46 functional requirements. The backend gains a `targets` table with its
attestation, **authorization grants**, exclusions, verification challenges and attempts, and
derived-target storage; the API gains a target resource under an existing project plus a grants
resource; the frontend gains a list, a detail screen, an add flow, a verification flow, and a grants
flow — plus the two component patterns Spec 002 deferred and named this spec as the one that would
need them.

The load-bearing piece is not CRUD. It is **the eligibility resolver** (FR-027 to FR-029): given an
arbitrary candidate host or address, decide whether traffic may be sent to it, by combining
inclusions, inheritance from a verified parent domain, grants, and exclusions — and say why when the
answer is no. Rulings D1, D3 and D4 mean the candidate may not be a stored row in either direction
and its authority may come from a scope rather than a row, so this cannot be a column lookup. It is
a query, and it is the one piece of this spec that two later specs depend on.

**This plan's Constitution Check passes — after the gate failed and the failure was acted on.**
Gate II failed on ruling D2, and what it caught was a product assumption inside the constitution
rather than a defect in this spec. Principle II was amended to v1.1.0 (ruling D4), separating
ownership verification from an authorization grant. See Gate II below; the sequence is the point.

## Technical Context

**Language/Version**: Python 3.12+ (backend), TypeScript strict (frontend) — per constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, React — per constitution.
**New**: `idna` (UTS-46 normalization), a bundled Public Suffix List, `dnspython` (async resolver).
`httpx` is already present. No Celery work in this spec — nothing here is long-running.

**Storage**: PostgreSQL 16, RLS forced on every new table via `migrations/helpers/rls.py`.
New migration **0008** (0001–0007 exist; projects landed in 0005). PostgreSQL `inet`/`cidr` column
types with GiST indexes carry address containment — the containment operators are the reason this
is a database question and not an application one.

**Testing**: pytest + pytest-asyncio, httpx test client; Vitest + Testing Library frontend.
Test-first is mandatory here for attestation, tenant scoping, and authorization (Principle IV).

**Target Platform**: Linux containers; identical image across dev, CI, production

**Project Type**: Multi-tenant SaaS web service + React dashboard. No worker in this spec.

**Performance Goals**: The eligibility resolver answers in a single round trip and is indexed for
both containment (GiST over `cidr`) and domain-ancestor lookup (btree over the normalized name).
It will be called once per candidate host by Spec 005's discovery output, so it is sized for
per-host calls, not per-page.

**Constraints**: Verification checks are rate-limited per target and per organization and perform no
outbound lookup when refused (FR-023). The HTTP file challenge is an outbound fetch to a
user-supplied host — it is treated as an SSRF sink and hardened as one (research R6).

**Scale/Scope**: Designed against a project holding 500 targets (SC-004) and an organization scope
set in the low thousands. Bulk import is out of scope, so growth is human-paced in this spec;
Spec 005's discovery is what will make derived targets numerous, which is why their storage is
defined here and their rows are not.

**Deviations from the mandated stack**: none. The three new libraries sit inside the mandated
Python/FastAPI layer; the constitution's table binds layer choices, not every dependency. Each is
pinned via the lockfile and passes the CI vulnerability scan like any other.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Mark each gate PASS / FAIL / N/A. Any FAIL must be resolved, or — where the principle permits —
justified in Complexity Tracking. Principles marked NON-NEGOTIABLE admit no justification.

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces an authorization **basis** — ownership verification **or** a scoped, evidenced, expiring grant (attestation alone is never one) — plus the reserved-range denylist regardless of basis, and rate limits; every dispatch is attributable to a basis | **PASS** *(was ⛔ FAIL; see below)* |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **PASS** |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **N/A** |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **PASS** |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | **N/A** |

### Gate II — resolved 2026-08-07 by amending the principle, not the spec

**This gate failed, and the failure was correct.** What it caught was not a defect in the spec but a
**product assumption inside the constitution**: Principle II v1.0.0 required *ownership*
verification, while `PRODUCT.md` has always defined this product's users as practitioners "working
outward at infrastructure they have been **authorized to test**" — penetration testers and bug
bounty hunters, authorized precisely without owning.

Ruling **D4** and **constitution v1.1.0** separate the two ideas. A target now needs an
**authorization basis**, which is either an ownership proof *or* a recorded grant with a named
scope, a retained evidence artifact, and an expiry. The gate passes because the requirement changed
to the one the product always had, not because the spec was bent to fit an unsatisfiable rule.

**Why this is a resolution and not a laundering.** The distinction matters, since the previous
revision of this section argued at length that a NON-NEGOTIABLE violation must never become a
Complexity Tracking row. It did not. Complexity Tracking is still empty. The principle was amended
through the constitution's own procedure — proposal, rationale, migration plan, maintainer approval,
Sync Impact Report, dependent templates realigned in the same change — and the amendment made the
control *stronger* in three specific places:

| Added in v1.1.0 | What it closes |
|---|---|
| An attestation is **explicitly never** a basis | The rename this amendment could have been |
| A grant authorizes only targets inside its **declared scope** | A grant that authorizes everything |
| Every basis **expires and is revocable** | An engagement that authorizes traffic forever |
| The denylist applies **regardless of basis** | A published scope unlocking reserved space |

The old D2 exception is gone entirely: address targets are no longer scan-eligible on attestation,
they are eligible when a grant covers them. `address_target_unverifiable` is removed from the
resolver's reason set — it existed only to hold the gate closed, and the gate is open by resolution.

**What the amendment also unblocked**, which the D2 debate never surfaced because it was framed
around IP ranges: a bug bounty **domain** could not previously be added at all, since the hunter
cannot publish DNS for a domain they do not own. Every prior revision of this spec made the primary
persona's most common target unusable.

Research R7's estimate stands and is now optional rather than load-bearing — a reverse-DNS PTR proof
remains nearly free once Phase E ships, and is worth adding as a *second* basis for tenants who do
control their reverse DNS. It is no longer the only route out.

### Design notes for the other gates

- **I — PASS.** Every story is exercisable on delivery: a user adds, sees, bounds, proves, and
  retires targets with no later spec present. The one concession to the future is deliberate and
  bounded — FR-010/FR-011 define derived-target storage and the inheritance rule while creating no
  derived rows, because Spec 005 produces them. The *rule* cannot wait: FR-027 must already answer
  for hosts that are not stored targets, so deferring it would mean shipping a resolver that gives
  the wrong answer. Defining a table that stays empty is the smaller compromise, and it is named as
  one.

- **III — PASS.** Eight new tables, every one carrying non-nullable `organization_id` with
  `enable_tenant_rls` forced, per `data-model.md`. Reads and writes go through a
  `TargetRepository` bound to `OrganizationContext`, matching `ProjectRepository`. Every
  id-addressed route joins the existing cross-tenant matrix, and cross-tenant requests return
  not-found rather than forbidden so the endpoints cannot be used to probe for another tenant's
  data. **The resolver needed its own decision here**: it answers about hosts, not rows, so it
  could have been written as an unscoped query over all organizations. It is organization-scoped
  like everything else, and RLS backstops it — see R4.

- **IV — PASS.** Attestation, tenant scoping, and authorization are all in the test-first set.
  The validation core (Phase A) is pure functions with no I/O, which is the cheapest place in this
  spec to be exhaustive, and it is written test-first as well — not because the principle compels
  it there, but because a validation rule with no failing test is indistinguishable from a comment.

- **V — N/A.** No scan tooling, no worker, no queue. The two outbound calls are the DNS lookup and
  the HTTP file fetch for verification; both run in the request process because both are bounded to
  a few seconds and neither is scan traffic. R6 sets the timeout, size, and redirect limits that
  keep that true.

- **VI — PASS.** Fourteen new audit actions (`data-model.md`), covering creation with attestation,
  edit, retirement, restoration, deletion, exclusion add/remove, challenge issuance, every
  verification attempt with its outcome, and the five grant actions D4 added — recorded, amended,
  revoked, target attached, target detached. Verification challenge tokens are secrets and are
  **not** logged; the attempt record stores the outcome and the observed evidence, not the token.

- **VII — N/A.** No model inference in this spec.

**Post-Phase-1 re-check**: see [Constitution Re-Check](#constitution-re-check-post-design).

## Project Structure

### Documentation (this feature)

```text
specs/003-target-management/
├── plan.md                      # This file
├── spec.md                      # Seven stories, 46 FRs, rulings D1–D4
├── research.md                  # Phase 0 output — R1–R10
├── data-model.md                # Phase 1 output — eight tables, RLS, state machine
├── quickstart.md                # Phase 1 output — validation scenarios
├── contracts/
│   ├── openapi.yaml             #   HTTP contract — 22 operations, 20 of them id-addressed
│   ├── eligibility.md           #   the FR-027 answer — the contract Spec 004 consumes
│   └── component-states.md      #   the two Spec 002 gaps, contracted here
└── checklists/
    └── requirements.md          # Records the Gate II failure and its resolution
```

### Source Code (repository root)

```text
backend/
├── migrations/versions/
│   └── 0008_targets.py              # NEW — eight tables, RLS via helpers/rls.py
├── src/
│   ├── models/
│   │   ├── target.py                # NEW — Target, TargetKind, TargetStatus
│   │   ├── authorization_grant.py   # NEW — Grant + GrantScopeEntry (D4)
│   │   ├── target_exclusion.py      # NEW — target-owned and grant-owned
│   │   ├── target_verification.py   # NEW — Challenge + Attempt
│   │   ├── derived_target.py        # NEW — defined here, populated by Spec 005
│   │   └── audit_entry.py           #   + fourteen AuditAction members
│   ├── repositories/
│   │   └── target.py                # NEW — org-scoped, mirrors project.py
│   ├── services/targets/            # NEW package (email/ is the precedent)
│   │   ├── validation.py            #   normalize + categorize. Pure, no I/O
│   │   ├── denylist.py              #   reserved/critical ranges. Applies regardless of basis
│   │   ├── lifecycle.py             #   create/edit/retire/delete + attestation + audit
│   │   ├── grants.py                #   NEW basis (D4) — scope, evidence, expiry, revocation
│   │   ├── exclusions.py            #   add/remove, precedence rules
│   │   ├── eligibility.py           #   FR-027–029. What Spec 004 calls
│   │   └── verification.py          #   challenge issue + DNS/HTTP check + attempts
│   └── api/v1/
│       ├── targets.py               # NEW — router under /api/v1/projects/{id}/targets
│       └── grants.py                # NEW — router under /api/v1/authorization-grants
└── tests/
    ├── unit/test_target_validation.py       # NEW — the exhaustive table
    ├── contract/test_targets_api.py         # NEW — per-endpoint schema + authz
    ├── contract/test_grants_api.py          # NEW — the three things a checkbox cannot supply
    ├── integration/test_target_lifecycle.py # NEW
    ├── integration/test_eligibility.py      # NEW — the resolver's truth table
    ├── integration/test_verification.py     # NEW — faked DNS/HTTP, never a real host
    ├── integration/test_audit_targets.py    # NEW — audit survives deletion
    └── security/test_cross_tenant.py        #   + every new id-addressed route

frontend/
├── src/
│   ├── components/
│   │   ├── Table.tsx                #   + sort affordance (Spec 002 gap 2)
│   │   └── Pager.tsx                # NEW — large-collection pattern (Spec 002 gap 3)
│   ├── pages/targets/               # NEW — List, Detail, Add, Verify
│   ├── pages/grants/                # NEW — List, Record, Detail (D4)
│   └── services/targets.ts          # NEW — API client
└── tests/
    ├── targets.test.tsx             # NEW
    ├── targets-verify.test.tsx      # NEW
    ├── grants.test.tsx              # NEW
    ├── table-sort.test.tsx          # NEW
    ├── pager.test.tsx               # NEW
    └── a11y.test.tsx                #   + the new screens
```

**Structure Decision — `services/targets/` is a package, and the split inside it is the plan.**
Existing services are flat modules; `email/` is the precedent for a package, and this feature has
six separable concerns where projects had one. The split is not organizational tidiness:

- `validation.py` and `denylist.py` are **pure functions with no database and no network**. That is
  what lets Phase A be exhaustive cheaply, and what lets Spec 004's worker re-apply the denylist at
  dispatch — the constitution's actual enforcement point — by importing the same module rather than
  calling the API. A denylist that lives behind an HTTP endpoint cannot be the non-overridable
  control.
- `eligibility.py` is separate from `lifecycle.py` because Spec 004 and Spec 005 consume it and
  nothing else. Its contract is written down in `contracts/eligibility.md` before it has a caller,
  which is the mistake this project already made once — `ValueCard` shipped without a caller and
  carried an invalid ARIA attribute no gate could see, because nothing exercised it.

## Phase Breakdown

Sequenced so each phase is reviewable before the next depends on it. **The gate is what makes the
phase real** — a phase whose gate has not been met does not unblock the next.

| Phase | Output | Gate to proceed |
|---|---|---|
| **A — Validation core** | `validation.py`, `denylist.py`, the unit truth table. Pure functions, test-first | Every category in R1/R2 refused **with its own reason**, not a generic failure; the table includes IDN, trailing dot, public suffix, CGNAT, IPv6 forms; mutation-checked — a weakened rule must fail a named test |
| **B — Schema** | Migration `0008` — eight tables across five model modules — plus `TargetRepository` | Applies from empty **and** round-trips through `downgrade base`; RLS forced on all **eight**, proven by a cross-tenant test that fails when `FORCE` is removed; the label bounds shown refusing a 33rd character and a 17th label |
| **C — Targets CRUD + attestation** | `lifecycle.py`, `api/v1/targets.py`, audit actions | Test-first authz/tenancy tests written and failing before implementation; every id-addressed route in the cross-tenant matrix; **zero targets storable without an attestation**, proven by a query, not by a form |
| **D — Grants, exclusions + the resolver** | `grants.py`, `exclusions.py`, `eligibility.py`, `contracts/eligibility.md` | The resolver's truth table passes, including candidates that are **not** stored rows in both directions; exclusion precedence proven org-wide, not per-target; **a target with no authorization basis returns ineligible, including one carrying only an attestation** (FR-046, SC-013) |
| **E — Verification** | `verification.py`, challenge issuance, DNS + HTTP checkers | No test touches a real third-party host; SSRF hardening from R6 verified by test (redirect refused, non-global resolved address refused, size and time capped); rate limit refuses **before** any outbound call |
| **F — Frontend patterns, then screens** | `Table` sort, `Pager`, then List/Detail/Add/Verify | **Patterns contracted in `contracts/component-states.md` and reviewed on `/_styleguide` before any screen consumes them**; then a11y matrix extended to the new screens, contrast/target-size/overflow sweeps green |
| **G — Verification & handoff** | Quickstart run by hand, PROJECT-LOG entry | Full quickstart passes against a database created empty; all six local gates green; SC-013 proven by query — zero targets scan-eligible on an attestation alone |

**Phase F's ordering is the point.** Spec 002 recorded that `Table` has no sort affordance and the
component set has no large-collection pattern, and predicted a target list would need both. Building
the screens first would produce a third hand-rolled answer — which is exactly the drift that
`Choice` was extracted to end, after three copies. The patterns are contracted and reviewed on the
styleguide **before** a screen consumes them.

**Phase A before Phase B is deliberate.** The validation rules are the part of this feature most
likely to be wrong and cheapest to test — no database, no fixtures, no async. Writing them after the
schema would mean discovering a normalization decision (R1: which IDN form is stored) after a column
already holds the other one.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| *(empty)* | — | — |

**The Gate II failure was deliberately never entered in this table.** Principle II is
NON-NEGOTIABLE; the constitution states such principles "are resolved, not justified" and admit no
Complexity Tracking exception. Entering it here would have converted a blocking violation into a
recorded justification, which is precisely the laundering this table must not perform. It was
carried instead in the Constitution Check above and in `checklists/requirements.md` as an **open
blocking item, until constitution v1.1.0 resolved it** — and this table stayed empty through the
whole of that, which is the part worth keeping.

Eight new tables is the only other thing that might look like complexity. It is not a deviation —
each is a distinct entity with a distinct lifetime (`data-model.md` §Why eight), and the alternative
of JSON columns on `targets` was rejected because exclusions and grant scopes must be **queryable by
containment** for the resolver, which is the one thing a JSON blob cannot be indexed for.

Three of the eight — `targets`, `grant_scope_entries`, `target_exclusions` — deliberately share one
column shape and one set of operators, so the resolver's containment and ancestry logic is written
once and pointed at all three. That is what keeps ruling D4's grant model from becoming a second
scope system running alongside the first.

## Constitution Re-Check (post-design)

Re-evaluated after `research.md`, `data-model.md`, and the contracts were written.

| # | Pre-design | Post-design | What changed |
|---|---|---|---|
| I | PASS | **PASS** | Derived-target storage is defined and empty, as planned. Nothing else leaked forward. |
| II | ⛔ FAIL | **PASS** | Resolved by amending the principle, not the spec. v1.1.0 distinguishes ownership verification from an authorization grant, and adds four constraints that make the broadened rule stricter than the one it replaced. Complexity Tracking stayed empty throughout. |
| III | PASS | **PASS** | Design added a decision the gate did not anticipate — the resolver is organization-scoped rather than global (R4). |
| IV | PASS | **PASS** | Test-first set confirmed: attestation, tenancy, authorization, plus the validation core by choice. |
| V | N/A | **N/A** | R6 confirms both outbound calls stay bounded and in-process; nothing became worker work. |
| VI | PASS | **PASS** | Fourteen audit actions enumerated in `data-model.md` — nine at the pre-design gate, plus the five D4 added. Challenge tokens excluded from logs and from attempt records. |
| VII | N/A | **N/A** | Unchanged. |

**One design decision changed a gate's reasoning rather than its verdict.** The resolver was
initially sketched as a global function — it answers about hosts, and hosts are not tenant-owned.
Writing `contracts/eligibility.md` made the flaw visible: two organizations may legitimately claim
the same domain, and a global answer would either leak that fact or return the wrong tenant's
exclusions. It is organization-scoped, and RLS backstops it like every other read.
