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

## Notes

- Two Spec 002 design gaps are inherited and recorded in Assumptions: `Table` has no sort affordance
  (needed by FR-009) and no pattern exists for a collection larger than one screen (needed by
  FR-010). Both were deferred in Spec 002's handoff with the note that a target list would need
  them. They must be contracted at the plan gate rather than invented during implementation.
- `ValueCard`, built in Spec 002 and carried in the project log as having no production caller,
  gets its first one here (FR-013).
- Items marked incomplete require spec updates before `/speckit-clarify` or `/speckit-plan`.
