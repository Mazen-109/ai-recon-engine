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
- [x] **CR-Scanning** answered — attestation at creation, ownership verification before traffic for
      domains, an explicit statement that creation-time denylisting is *not* the enforcement point,
      and the D2 exception recorded rather than glossed
- [x] **CR-Audit** answered — creation, attestation, edit, retirement, deletion, exclusion changes,
      and every verification attempt are audited
- [x] **CR-AI** answered — N/A with a reason (no inference in this specification)
- [ ] ⛔ **Principle II is not satisfied for IP and range targets** — see Blocking Item below

## Blocking Item — carry into the plan gate

**Ruling D2 makes address targets scannable without proof of control.** Principle II requires
ownership verification to gate traffic-generating scans and is marked NON-NEGOTIABLE; the
constitution states such principles "are resolved, not justified" and admit no Complexity Tracking
exception. This specification is therefore **knowingly non-compliant** on that point and records it
as an exception rather than as a design choice.

Two ways to close it, both outside this specification:

1. An amendment PR to `.specify/memory/constitution.md` naming the exception, per the constitution's
   own amendment procedure (proposal must state the principle changed, the rationale, and the
   migration plan).
2. A later ruling supplying an equivalent proof for address targets — RDAP/WHOIS abuse-contact
   challenge, reverse-DNS PTR challenge, or manual operator review were the alternatives considered.

**This item must not pass the plan gate silently.** It is the one thing in this specification a
reviewer is obliged to stop on.

## Validation Results

**Iteration 1 — 2026-08-07.** All content and completeness items pass.

Three [NEEDS CLARIFICATION] markers were kept out of the requirement text and raised as explicit
questions with option tables. All three were ruled by the product owner the same day and folded into
the requirements as **D1**, **D2**, and **D3**:

| Ruling | Decision | Effect on requirements |
|---|---|---|
| **D1** | Apex verification covers subdomains; discovered hosts recorded as derived targets | New FR-009 to FR-011; new Derived Target entity |
| **D2** | IP and range targets scannable on attestation alone | New FR-026; **recorded constitutional exception** — see Blocking Item |
| **D3** | Exclusions built now | New FR-012 to FR-015; new User Story 4; new Exclusion entity |

**D1 and D3 together reshaped the eligibility answer.** It was originally a per-target flag; it is
now FR-027 to FR-029 — resolving an arbitrary candidate host against the organization's stored
scope (inclusions, inheritance, exclusions) and stating the reason when the answer is no. That shape
is what Spec 004 dispatches against and what Spec 005's discovery output is evaluated by.

Requirement count grew from 27 to 37, user stories from 5 to 6, success criteria from 10 to 12.

## Plan-Gate Outcome — 2026-08-07

`/speckit-plan` ran. Artifacts: [plan.md](../plan.md), [research.md](../research.md),
[data-model.md](../data-model.md), [contracts/](../contracts/), [quickstart.md](../quickstart.md).

**Constitution Check: 5 PASS, 2 N/A, 1 ⛔ FAIL.** Gate II failed on D2, as this checklist predicted.
The plan does **not** enter it in Complexity Tracking — that table is left empty and says why:
recording a NON-NEGOTIABLE violation as a justified complexity is the laundering the gate exists to
prevent.

What the failure blocks turned out to be narrower than "the spec": domain targets, exclusions, the
list, lifecycle, audit, and the resolver itself are all unblocked. Only *address targets reporting
scan-eligible* is blocked, and the plan builds that path returning `address_target_unverifiable`
behind a single branch so closing the gate is a reviewable one-line change with a test on each side.

**Research R7 changed the economics of closing it.** The challenge/attempt model designed for
domains is method-agnostic, so a reverse-DNS PTR proof is nearly free once Phase E ships, and an
RDAP abuse-contact proof reuses everything but the RDAP client. That suggests an option D2 did not
have available: PTR where the provider delegates reverse DNS, attestation-only where it does not —
shrinking the exception from *all* address targets to *some*. Worth reading before amending the
constitution.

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
  (needed by FR-009) and no pattern exists for a collection larger than one screen (needed by
  FR-010). Both were deferred in Spec 002's handoff with the note that a target list would need
  them. They must be contracted at the plan gate rather than invented during implementation.
- `ValueCard`, built in Spec 002 and carried in the project log as having no production caller,
  gets its first one here (FR-013).
- Items marked incomplete require spec updates before `/speckit-clarify` or `/speckit-plan`.
