# Specification Quality Checklist: Target Management

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-08-07
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Constitution Alignment

Checked because Principle II (Authorized-Use Reconnaissance) is NON-NEGOTIABLE and this is the
specification that first records what a tenant may scan.

- [x] **CR-Tenancy** answered — every new entity carries `organization_id`, reachable only via an
      organization-scoped project, RLS on all new tables
- [x] **CR-Authorization** answered — authorization on `(actor, organization, target)`; cross-tenant
      requests return not-found, not forbidden
- [x] **CR-Scanning** answered — attestation at creation, an authorization **basis** before traffic
      (ownership proof or scoped, evidenced, expiring grant), an explicit statement that
      creation-time denylisting is *not* the enforcement point, and the denylist applying
      regardless of basis
- [x] **CR-Audit** answered — creation, attestation, edit, retirement, deletion, exclusion changes,
      and every verification attempt are audited
- [x] **CR-AI** answered — N/A with a reason (no inference in this specification)
- [x] **Principle II satisfied under constitution v1.1.0** — every target resolves to an ownership proof or a scoped, evidenced, expiring grant; an attestation is never a basis (FR-046)

## Blocking Item — RESOLVED 2026-08-07 by constitution v1.1.0

**Was**: ruling D2 made address targets scannable without proof of control, violating Principle II,
which is NON-NEGOTIABLE and admits no Complexity Tracking exception. Recorded here as a knowing
non-compliance that a reviewer was obliged to stop on.

**Resolved by amending the principle, not the spec.** The gate failure was examined rather than
worked around, and it turned out to indict a **product assumption inside the constitution**:
Principle II v1.0.0 required *ownership* verification, while `PRODUCT.md` has always defined this
product's users as practitioners "working outward at infrastructure they have been **authorized to
test**" — pentesters and bug bounty hunters, authorized precisely without owning.

Constitution **v1.1.0** (ruling D4) separates ownership verification from an **authorization
grant**. The amendment followed the constitution's own procedure: principle changed, rationale,
migration plan, maintainer approval, Sync Impact Report updated, dependent templates realigned in
the same change.

**Complexity Tracking stayed empty throughout.** The violation was never laundered into a
justification row; it was carried as a failure until the underlying assumption was fixed. That is
the distinction this checklist existed to enforce, and it held.

**The amendment made the control stricter, not looser** — four clauses that v1.0.0 did not have:
an attestation is explicitly never a basis; a grant authorizes only targets inside its declared
scope; every basis expires and is revocable; the denylist applies regardless of basis.

**It also unblocked something the D2 debate never surfaced**: a bug bounty *domain* could not
previously be added at all, because the hunter cannot publish DNS for a domain they do not own.
Every prior revision made the primary persona's most common target unusable.

## Validation Results

**Iteration 1 — 2026-08-07.** All content and completeness items pass.

Three [NEEDS CLARIFICATION] markers were kept out of the requirement text and raised as explicit
questions with option tables. All three were ruled by the product owner the same day and folded into
the requirements as **D1**, **D2**, and **D3**:

| Ruling | Decision | Effect on requirements |
|---|---|---|
| **D1** | Apex verification covers subdomains; discovered hosts recorded as derived targets | New FR-009 to FR-011; new Derived Target entity |
| ~~**D2**~~ | ~~IP and range targets scannable on attestation alone~~ | **Superseded by D4.** Was a recorded constitutional exception |
| **D3** | Exclusions built now | New FR-012 to FR-015; new User Story 5; new Exclusion entity |
| **D4** | Authorization, not ownership, is the requirement; minimum is a named scope + retained artifact | New FR-038 to FR-046; new User Story 4; new Authorization Grant entity; **constitution amended to v1.1.0** |

**D1 and D3 together reshaped the eligibility answer.** It was originally a per-target flag; it is
now FR-027 to FR-029 — resolving an arbitrary candidate host against the organization's stored
scope (inclusions, inheritance, exclusions) and stating the reason when the answer is no. That shape
is what Spec 004 dispatches against and what Spec 005's discovery output is evaluated by.

Requirement count grew from 27 to 46, user stories from 5 to 7, success criteria from 10 to 15.

## Plan-Gate Outcome — 2026-08-07

`/speckit-plan` ran. Artifacts: [plan.md](../plan.md), [research.md](../research.md),
[data-model.md](../data-model.md), [contracts/](../contracts/), [quickstart.md](../quickstart.md).

**Constitution Check at the gate: 5 PASS, 2 N/A, 1 ⛔ FAIL.** Gate II failed on D2, as this
checklist predicted. The plan did **not** enter it in Complexity Tracking — that table was left
empty and said why: recording a NON-NEGOTIABLE violation as a justified complexity is the laundering
the gate exists to prevent.

What the failure blocked turned out to be narrower than "the spec": domain targets, exclusions, the
list, lifecycle, audit, and the resolver itself were all unblocked. Only *address targets reporting
scan-eligible* was blocked.

**Then the failure was examined instead of worked around, and it indicted the principle.** See the
resolved Blocking Item above: the gate now passes under constitution v1.1.0, which distinguishes
ownership verification from an authorization grant. **Final: 6 PASS, 2 N/A, 0 FAIL.**

**Research R7 remains useful but is no longer load-bearing.** The challenge/attempt model designed
for domains is method-agnostic, so a reverse-DNS PTR proof is nearly free once Phase E ships. Under
v1.1.0 that is an optional *additional* basis for tenants who do control their reverse DNS, rather
than the only route out of a failed gate.

### Four measured findings that contradict the obvious implementation

Established by running Python in the project venv, not from recollection:

| Finding | Why it matters |
|---|---|
| `100.64.0.1` (CGNAT) has `is_private=False` | `if addr.is_private: reject` lets carrier-grade NAT through |
| `224.0.0.1` / `ff02::1` (multicast) have `is_global=True` | `if not addr.is_global: reject` **accepts multicast** |
| `203.0.112.0/23` reports `is_global=True` yet contains all of TEST-NET-3 | Network flags describe the network's own address, not its contents — the partial-overlap case FR-005 names is exactly the one the flag check passes |
| 1,024 IPv6 addresses is a `/118` | The spec's IPv6 cap excluded every real netblock |

### Two spec corrections applied

Both were errors, not preferences, so they were fixed rather than raised:

1. **User Story 6's example** was `203.0.113.0/24` — TEST-NET-3, which this feature must refuse.
   Replaced with a non-literal, plus a note that no documentation range can serve as a valid-target
   example because they are all non-routable by definition.
2. **The IPv6 size cap** now caps by prefix length and states that IPv6 ranges are containment
   tests, never enumerations.

### Two Spec 002 gaps contracted, as this gate required

[contracts/component-states.md](../contracts/component-states.md) settles both before any screen
consumes them, and Phase F reviews them on `/_styleguide` first. The large-collection pattern turned
out to be decided by the backend: opaque cursors expose no offset and no total, so numbered pages
are not implementable without giving up the no-repeat guarantee — the component follows the
contract rather than the contract bending to a familiar component.

## Notes

- Two Spec 002 design gaps are inherited and recorded in Assumptions: `Table` has no sort affordance
  (needed by FR-016) and no pattern exists for a collection larger than one screen (needed by
  FR-017). Both were deferred in Spec 002's handoff with the note that a target list would need
  them. They must be contracted at the plan gate rather than invented during implementation.
  *(These three references read FR-009, FR-010 and FR-013 until 2026-08-08. Those numbers were
  correct before D1, D3 and D4 renumbered the requirements, and by then pointed at inheritance,
  derived targets and exclusion precedence instead — a stale cross-reference that still resolves is
  worse than a broken one.)*
- `ValueCard`, built in Spec 002 and carried in the project log as having no production caller,
  gets its first one here (FR-020).
- Items marked incomplete require spec updates before `/speckit-clarify` or `/speckit-plan`.
