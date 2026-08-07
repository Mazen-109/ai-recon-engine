# Contract: The Eligibility Answer

**FR-027 to FR-029.** This is the contract Spec 004's dispatcher and Spec 005's discovery consume.
It is written before either caller exists, deliberately — the last primitive this project built
ahead of its caller (`ValueCard`) shipped with an invalid ARIA attribute that no gate could see,
because nothing exercised it. A contract written now is what the Phase D truth table tests against.

## The question

> May traffic-generating reconnaissance be sent to **this host or address**, on behalf of **this
> organization**?

Not *"is this target scannable"*. Rulings D1 and D3 mean the candidate may not be a stored row in
either direction: a host can be authorized by inheritance from a verified parent it was never
entered under, and denied by an exclusion attached to a different target. A column lookup cannot
answer it.

## Signature

```text
resolve(organization_id, candidate) -> Decision

candidate  : a hostname, an IPv4/IPv6 address, or a CIDR network
Decision   : { eligible: bool, reason: Reason, matched_target_id: uuid | null }
```

`matched_target_id` is the target that **decided** the answer — the exclusion's target when denied
by exclusion, the including target when allowed. It is what the audit entry and the scan record
reference.

## Reasons

`reason` is always present, including when `eligible` is true. FR-029 requires the refusal reason so
that a dispatcher records *why* it refused, not only that it did — an audit trail of bare denials
cannot be reviewed.

| `reason` | `eligible` | Meaning |
|---|---|---|
| `verified_domain` | ✅ | Matched a verified domain target, or inherits from one (D1) |
| `attested_address` | ✅ | Matched an address/range target in `attested` state (**D2 — see below**) |
| `excluded` | ❌ | An exclusion matched. Absolute precedence, evaluated organization-wide |
| `no_matching_target` | ❌ | Nothing in this organization's scope covers the candidate |
| `target_unverified` | ❌ | Matched a domain target that has never been verified |
| `verification_expired` | ❌ | Matched a domain target whose verification lapsed (FR-024) |
| `target_retired` | ❌ | Matched target is retired (FR-031) |
| `project_archived` | ❌ | Matched target's project is archived (FR-035) |
| `address_target_unverifiable` | ❌ | **Gate II placeholder — see below** |
| `denylisted` | ❌ | Candidate is in reserved/critical-infrastructure space (R2/R3) |

## Evaluation order

Order is part of the contract, because two rules can both match and the answer differs by which
runs first.

1. **Denylist** (R2/R3). Non-overridable, checked before anything tenant-owned. A tenant cannot
   authorize reserved space by adding it as a target — creation refuses it, and this is the second
   line for a name that has since started resolving into reserved space.
2. **Exclusions**, organization-wide. FR-013's precedence is absolute; it does not depend on
   creation order, and it is **not** scoped to the target that would otherwise include the
   candidate. A host excluded on target A and included by target B's inheritance is **ineligible** —
   otherwise the narrowing could be defeated by adding a second target.
3. **Inclusion**: exact match → domain ancestry (D1) → address containment.
4. **Status** of whatever matched: verified/attested, not retired, project not archived.

Steps 1 and 2 are denials; 3 and 4 are the only paths to `eligible: true`.

## Domain ancestry (D1)

A hostname candidate is matched against the ancestor set of its own name, stopping **before the
public suffix**:

```text
candidate  a.b.example.com
ancestors  { a.b.example.com, b.example.com, example.com }     ← never "com"
```

The set is generated in the application (bounded, ~10 labels max) and resolved with one indexed
`IN` lookup (research R4). Stopping before the public suffix is what prevents a target `example.com`
from being matched by an unrelated candidate that merely shares a TLD.

## Scoping

**Organization-scoped, always.** Two organizations may legitimately claim the same domain. A global
resolver would either leak that fact or apply the wrong tenant's exclusions. RLS backstops the
query like every other read — the resolver is not exempt because its subject is a host rather than
a row.

## ⛔ The D2 placeholder

Until the Gate II failure is closed, **address and range targets must return
`eligible: false, reason: "address_target_unverifiable"`**, not `attested_address`.

The `attested_address` reason is defined above and implemented, and the truth table tests both
behaviours. Flipping between them is a single branch in `eligibility.py`, and that branch is the
whole of what the constitution amendment (or an equivalent proof per R7) unblocks. It is deliberately
one line, in one place, with a test on each side — so that closing the gate is a reviewable change
rather than an archaeology exercise.

## Guarantees

- **Never optimistic.** Any error, ambiguity, or unreadable state resolves to ineligible. A resolver
  that fails open on a security product authorizes traffic it could not justify.
- **No caching across callers.** Spec 004's dispatcher runs in a worker; a stale cache would
  authorize traffic against a target retired or excluded seconds earlier. If caching is ever added
  it belongs behind an explicit, short, invalidated-on-write TTL and is a decision, not an
  optimization.
- **Pure with respect to the database.** The resolver reads; it never writes. The audit record of a
  refusal is written by the caller, which is the layer that knows what it was trying to do.
