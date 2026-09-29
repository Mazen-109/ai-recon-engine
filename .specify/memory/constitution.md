<!--
SYNC IMPACT REPORT — v1.1.0 (2026-08-07)
========================================
Version change: 1.0.0 → 1.1.0 (MINOR — existing guidance materially expanded)

Principle amended: II. Authorized-Use Reconnaissance (NON-NEGOTIABLE)

What changed: v1.0.0 required *ownership verification* to gate traffic-generating scans.
It now requires a recorded **authorization basis**, of which ownership verification is one
form and an **authorization grant** (bug bounty scope, pentest engagement, written customer
authorization) is the other. A grant must name its scope, carry a retained evidence artifact,
and expire.

Why: PRODUCT.md defines both primary users as practitioners "working outward at infrastructure
they have been authorized to test" — pentesters and bug bounty hunters, authorized without
owning. v1.0.0 demanded a proof they are structurally unable to produce, making the principle
unsatisfiable for the primary personas. The load-bearing control is proof of authority to test;
ownership is its strongest form, not its only one. Surfaced by the Spec 003 plan gate, where
ruling D2 failed Gate II and the failure turned out to indict the principle rather than the spec.

Guardrails added in the same amendment, so that broadening does not weaken:
  - an attestation alone is explicitly NOT an authorization basis
  - a grant authorizes only targets falling inside its declared scope
  - every basis expires and is revocable; expiry revokes eligibility
  - the reserved/critical-infrastructure denylist applies REGARDLESS of basis
  - the basis and its evidence travel with the scan record and the audit entry

Why MINOR and not MAJOR: no compliant code is invalidated. The set of things that satisfy
Principle II is enlarged, not redefined; an ownership proof remains fully compliant. No scan
dispatch code exists yet (Spec 004), so nothing in the tree becomes non-compliant.

Migration plan for code made non-compliant: none required. Spec 003 is at the plan gate and its
artifacts are updated in this same change; Specs 001 and 002 dispatch no traffic.

Templates brought into alignment in this change (required by Governance):
  ✅ .specify/templates/plan-template.md   — Gate II wording: basis, not ownership
  ✅ .specify/templates/spec-template.md   — CR-Scanning prompt: basis, not ownership
  ✅ specs/003-target-management/*         — spec, plan, data-model, contracts, quickstart

--------------------------------------------------------------------
SYNC IMPACT REPORT — v1.0.0 (superseded, retained for history)
==================
Version change: TEMPLATE (unversioned) → 1.0.0
Rationale: Initial ratification. Template placeholders replaced with concrete,
enforceable governance for the AI Recon Engine SaaS platform.

Principles defined (7; template provided 5 slots — expanded to cover the
security, multi-tenancy, and AI-grounding concerns this domain requires):
  - [PRINCIPLE_1_NAME] → I. Spec-Driven Incremental Delivery
  - [PRINCIPLE_2_NAME] → II. Authorized-Use Reconnaissance
  - [PRINCIPLE_3_NAME] → III. Tenant Isolation by Default
  - [PRINCIPLE_4_NAME] → IV. Risk-Tiered Test Discipline
  - [PRINCIPLE_5_NAME] → V. Resilient Asynchronous Execution
  - (added)            → VI. Observability & Auditability
  - (added)            → VII. Grounded, Bounded AI

Sections defined:
  - [SECTION_2_NAME] → Technology & Security Constraints
  - [SECTION_3_NAME] → Development Workflow & Quality Gates
  - [GOVERNANCE_RULES] → Governance

Templates updated:
  ✅ .specify/templates/plan-template.md   — Constitution Check gates + pinned stack
  ✅ .specify/templates/spec-template.md   — tenancy/authorization requirement prompts
  ✅ .specify/templates/tasks-template.md  — tests reclassified OPTIONAL → risk-tiered required
  ✅ plan.md                               — roadmap unchanged; principles now enforced here

Follow-up TODOs: none. No deferred placeholders remain.
-->

# AI Recon Engine Constitution

## Core Principles

### I. Spec-Driven Incremental Delivery

Every feature MUST originate as a numbered specification under `specs/` and pass through
`/speckit-specify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement` before merge.
One specification is completed, tested, and deployable before the next begins. Each
specification MUST produce a working increment that a user can exercise end to end; work that
only makes sense once a *future* specification lands does not belong in the current one.
Backward compatibility MUST be preserved across increments unless a MAJOR version bump is
declared in the specification itself.

**Rationale**: The roadmap in `plan.md` spans twelve phases. Without a hard "finish before you
start" rule, later phases leak into earlier ones and nothing ships.

### II. Authorized-Use Reconnaissance (NON-NEGOTIABLE)

This platform executes active reconnaissance against third-party infrastructure. Therefore:

- No scan MAY be dispatched against a target the tenant has not affirmatively claimed. Target
  creation MUST record an explicit authorization attestation (who attested, when, scope).
- **Every target MUST resolve to exactly one recorded authorization basis before any scan type
  that generates traffic to it may be dispatched.** Passive-only enrichment MAY proceed without
  one. Two forms of basis are acceptable, and they are not ranked by convenience:
  - **Ownership verification** — the tenant proves control of the asset itself, by DNS TXT, an
    HTTP file challenge, a reverse-DNS PTR record, an RDAP/WHOIS contact challenge, or an
    equivalent proof.
  - **Authorization grant** — the tenant records an external grant to test an asset it does not
    own or administratively control: a bug bounty program's published scope, a penetration-test
    engagement, or a written customer authorization. A grant MUST name the scope it covers and
    MUST carry a retained evidence artifact. A target is authorized by a grant only if it falls
    **within that grant's declared scope**.
- **An attestation alone is never an authorization basis.** The affirmation recorded at creation
  states intent; it does not establish authority, and a target carrying only an attestation MUST
  NOT be scan-eligible. This sentence exists because the cheapest way to defeat this principle is
  to rename a checkbox.
- An authorization basis MUST have an expiry, MUST be revocable, and MUST render its targets
  scan-ineligible once expired or revoked. An engagement that has ended does not authorize
  traffic.
- The basis, its form, and its evidence MUST travel with the scan record and the audit entry, so
  that "what authorized this traffic" is answerable per scan and not merely per tenant.
- A denylist of reserved, government, and critical-infrastructure ranges MUST be enforced at
  the scan-dispatch layer, MUST NOT be overridable by tenant configuration, and **MUST apply
  regardless of authorization basis**. A grant that names such a range does not unlock it.
- Per-tenant and per-target rate limits MUST be enforced by the worker, not merely suggested by
  tool flags. Scan intensity is capped by policy, not by user preference.
- Every dispatched scan MUST be attributable in the audit log to a user, a tenant, and an
  authorization basis.

**Rationale**: Unauthorized scanning is unlawful in most jurisdictions and is the single
largest existential risk to this product. These controls are enforcement points in code, not
terms-of-service prose.

The ownership/grant distinction was added in v1.1.0 because v1.0.0 required *ownership*
verification, and `PRODUCT.md` has always defined this product's users as practitioners
"working outward at infrastructure they have been **authorized to test**" — penetration testers
and bug bounty hunters, who are by definition authorized without owning. Requiring an ownership
proof they are structurally incapable of producing did not make the platform safer; it made the
principle unsatisfiable for the primary personas, which is the condition under which a
non-negotiable control gets quietly worked around. The control that actually bears weight is
**proof of authority to test**, of which ownership is the strongest form and not the only one.

What keeps the grant form from collapsing back into an attestation is the three requirements
above that a checkbox cannot satisfy: a named scope that the target must fall inside, a retained
artifact that can be produced later, and an expiry.

### III. Tenant Isolation by Default

Multi-tenancy is designed in from Spec 001, not retrofitted at Phase 11.

- Every persisted domain row MUST carry a non-nullable `organization_id`. Tables without one
  MUST be justified in Complexity Tracking.
- Data access MUST go through a tenant-scoped repository or session layer that injects the
  tenant filter. Raw, unscoped queries against tenant-owned tables are rejected in review.
- PostgreSQL Row-Level Security MUST be enabled on tenant-owned tables as a defense-in-depth
  backstop; application-layer scoping alone is insufficient.
- Object storage keys, queue payloads, cache keys, and log records MUST be tenant-namespaced.
- Every API endpoint MUST authorize on `(actor, organization, resource)` — never on resource ID
  alone. An IDOR is a release blocker, not a bug ticket.

**Rationale**: Cross-tenant leakage in a product holding customers' attack-surface data is a
breach of their security posture as well as ours. Retrofitting isolation is not feasible.

### IV. Risk-Tiered Test Discipline

Tests are mandatory and proportionate to risk.

- **Test-first (NON-NEGOTIABLE)** for authentication, authorization, tenant scoping, and the
  authorization-basis path — attestation, ownership verification, and grants alike. The failing
  test MUST precede the implementation and MUST be visible in review.
- **Required before merge**: a contract test per HTTP endpoint (request/response schema, status
  codes, authz failure modes); an integration test per tenant-isolation boundary; a state
  test per scan-lifecycle transition, including failure and cancellation paths.
- **Required where logic is non-trivial**: unit tests for parsers, normalizers, schedulers, and
  anything that transforms tool output.
- CI MUST enforce ≥80% line coverage on `src/`. A drop below the gate fails the build.
- External tools and the Claude API MUST be faked or recorded in tests. No test may touch a
  real third-party host.

**Rationale**: A security product that ships regressions in its own auth or isolation logic has
no claim on customer trust. Blanket TDD everywhere would throttle a twelve-phase roadmap;
risk-tiering puts the rigor where the blast radius is.

### V. Resilient Asynchronous Execution

Recon work is long-running, untrusted, and failure-prone; the execution layer MUST treat it so.

- The API layer MUST NOT execute scan tooling in-process. Scans are enqueued and executed by
  workers.
- Every scan job MUST be idempotent and safely re-runnable. Job handlers MUST tolerate
  at-least-once delivery.
- Scan tooling MUST run in a container as a non-root user with a read-only root filesystem, a
  wall-clock timeout, and CPU/memory limits.
- Tool output is untrusted input. It MUST be parsed into validated models before it touches the
  database. Tool stdout MUST NOT be interpolated into shell commands, SQL, or HTML.
- Every scan MUST expose an explicit state machine, be cancellable, and record a terminal state
  with a machine-readable failure reason. Retries use bounded exponential backoff and terminate
  in a dead-letter state — never an infinite loop.

**Rationale**: Workers execute third-party binaries against hostile targets. Containment,
idempotency, and bounded retries are what keep a bad target from taking down the platform.

### VI. Observability & Auditability

- All logs MUST be structured JSON carrying `request_id`, `organization_id`, `user_id`, and —
  where applicable — `scan_id`. Free-text-only logging is rejected in review.
- Secrets, credentials, session tokens, API keys, and raw scan payloads MUST NOT be logged.
- Every request MUST carry a correlation ID that propagates from the API through the queue into
  the worker and back into scan records.
- `GET /health` (liveness) and `GET /ready` (dependency readiness) MUST exist from Spec 001.
- Security-relevant events — authentication, authorization changes, target creation, scan
  dispatch, data export, role changes — MUST be written to an append-only audit log that is
  never mutated or deleted by application code.
- Every phase MUST ship with the metrics needed to operate it (queue depth, job latency, error
  rate, per-tenant usage). "Add monitoring later" is not an acceptable plan entry.

**Rationale**: Audit trails are a compliance requirement for Phase 11 and an incident-response
requirement from day one. Both are cheap to build in and expensive to backfill.

### VII. Grounded, Bounded AI

AI analysis augments findings; it never invents them.

- Every AI-generated claim MUST cite the stored finding, asset, or scan record it derives from.
  Output that cannot be traced to persisted evidence MUST NOT be surfaced.
- AI MUST NOT be the sole writer of a finding's severity, status, or existence. It MAY propose;
  a deterministic rule or a human MUST dispose.
- All model interactions MUST be bounded: explicit token ceilings, per-tenant cost budgets, and
  a circuit breaker that degrades to non-AI output rather than failing the request.
- Prompts MUST be versioned in the repository and evaluated against a fixture set before
  changes ship. Prompt edits are code changes and follow the same review path.
- Tenant scan data MUST NOT cross tenant boundaries in a prompt, and MUST NOT be used to train
  or fine-tune any model.
- `stop_reason` MUST be checked before reading response content. Because this is a security
  product, a policy refusal is an expected outcome and MUST be handled as a degraded-but-valid
  path, never as a crash.

**Rationale**: A recon platform that hallucinates a vulnerability is worse than one with no AI
at all — it destroys the trust the findings depend on.

## Technology & Security Constraints

The stack below is binding on every specification. Deviating requires a Complexity Tracking
entry in the plan justifying why the mandated choice is insufficient.

| Layer | Mandated choice |
| --- | --- |
| Backend | Python 3.12+ / FastAPI (async), Pydantic v2 for all boundary models |
| Database | PostgreSQL 16, schema changes only via Alembic migrations |
| Queue & workers | Redis + Celery, workers in Docker as non-root |
| Frontend | React + TypeScript (strict mode) |
| Recon tooling | ProjectDiscovery CLIs (`subfinder`, `httpx`, `dnsx`, `naabu`, `katana`, `nuclei`), version-pinned in the worker image |
| AI provider | Anthropic Claude API via the official `anthropic` Python SDK |
| Packaging | Docker; every service runs identically in dev, CI, and production |

Additional non-negotiable constraints:

- **Secrets**: loaded from environment or a secret manager. No credential, key, or token is
  ever committed. A secret-scanning check runs in CI.
- **Passwords**: hashed with Argon2id. Sessions use short-lived access tokens plus rotating,
  revocable refresh tokens. Sessions MUST be invalidatable server-side.
- **Transport & storage**: TLS everywhere. Tenant scan data and credentials encrypted at rest.
- **Schema changes**: forward-only, reversible migrations. No destructive migration ships
  without an explicit, reviewed data-retention decision.
- **API surface**: versioned under `/api/v1`. Breaking a published contract requires a new
  version path and a documented deprecation window.
- **AI model selection**: `claude-opus-5` for deep-reasoning workloads (executive summaries,
  risk prioritization, report narrative); `claude-sonnet-5` for high-volume, cost-sensitive
  workloads (normalization, deduplication, classification). Model IDs are used verbatim — never
  with an appended date suffix. Long-running or high-`max_tokens` calls MUST stream.
- **AI cost controls**: prompt caching MUST be used for the stable system-prompt prefix.
  Per-tenant token budgets MUST be enforced before dispatch, not reconciled after.
- **Dependencies**: pinned via lockfile. A vulnerability scan runs in CI; known-exploitable
  criticals block the merge.

## Development Workflow & Quality Gates

1. **Specification gate** — no implementation begins without an approved `spec.md` containing
   testable acceptance criteria and measurable success criteria.
2. **Plan gate** — `/speckit-plan` MUST complete the Constitution Check before Phase 0 research
   and re-check it after Phase 1 design. Violations are either resolved or recorded in
   Complexity Tracking with the rejected simpler alternative named.
3. **Implementation gate** — tasks are executed in dependency order. Test-first tasks for
   auth, authorization, and tenant scoping MUST land before their implementation tasks.
4. **CI gate** — every pull request MUST pass: lint, type check, the full test suite, the 80%
   coverage threshold on `src/`, dependency vulnerability scan, and secret scanning. A red
   pipeline is never merged, and hooks are never bypassed.
5. **Review gate** — every pull request MUST be reviewed against this constitution. Reviewers
   explicitly verify tenant scoping, authorization checks, audit-log coverage, and — for any
   AI-touching change — evidence grounding. Any of these missing is a blocking comment.
6. **Deployment gate** — migrations run before application rollout. Every phase deploys as a
   working increment behind a feature flag where user-visible behavior changes.
7. **Security review** — mandatory for changes touching authentication, authorization, tenant
   boundaries, scan dispatch, or the authorization-basis path (attestation, ownership
   verification, or grants).

## Governance

This constitution supersedes all other development practices, conventions, and preferences. Where
this document and any other guidance conflict, this document governs.

**Amendment procedure**: Amendments MUST be proposed as a pull request modifying this file. The
proposal MUST state the principle changed, the rationale, and the migration plan for any code
that becomes non-compliant. Amendments require review and approval by the project maintainer.
On merge, the Sync Impact Report at the top of this file MUST be updated and dependent templates
under `.specify/templates/` MUST be brought into alignment in the same pull request.

**Versioning policy** (semantic):

- **MAJOR** — a principle is removed, or redefined in a way that invalidates existing compliant
  code.
- **MINOR** — a new principle or section is added, or existing guidance is materially expanded.
- **PATCH** — clarification, wording, or typo fixes that do not change what is required.

**Compliance review**: Constitution compliance is verified at the plan gate, at code review, and
at the close of each specification. Complexity that violates a principle MUST be justified in the
plan's Complexity Tracking table — an unjustified violation blocks the merge. Principles marked
NON-NEGOTIABLE admit no Complexity Tracking exception; they are resolved, not justified.

**Runtime guidance**: `plan.md` at the repository root is the authoritative development roadmap
and phase ordering. This constitution governs *how* each phase is built; `plan.md` governs *what*
is built and in what order.

**Version**: 1.1.0 | **Ratified**: 2026-07-29 | **Last Amended**: 2026-08-07
