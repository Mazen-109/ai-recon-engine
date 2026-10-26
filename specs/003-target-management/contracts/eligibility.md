# Contract: The Eligibility Answer

**FR-027 to FR-029.** This is the contract Spec 004's dispatcher and Spec 006's discovery consume.
It is written before either caller exists, deliberately — the last primitive this project built
ahead of its caller (`ValueCard`) shipped with an invalid ARIA attribute that no gate could see,
because nothing exercised it. A contract written now is what the Phase D truth table tests against.

## The question

> May traffic-generating reconnaissance be sent to **this host or address**, on behalf of **this
> organization**?

Not *"is this target scannable"*. Rulings D1, D3 and D4 mean the candidate may not be a stored row
in either direction, and its authority may come from a scope rather than a row: a host can be
authorized by inheritance from a verified parent it was never entered under, authorized by a grant
that names a scope it falls inside, and denied by an exclusion attached to a different target
entirely. A column lookup cannot answer it.

## Signature

```text
resolve(organization_id, candidate) -> Decision

candidate  : a hostname, an IPv4/IPv6 address, or a CIDR network
Decision   : {
               eligible          : bool,
               reason            : Reason,
               matched_target_id : uuid | null,
               basis             : "ownership" | "grant" | null,
               basis_grant_id    : uuid | null,
             }
```

`matched_target_id` is the target that **decided** the answer — the exclusion's target when denied
by exclusion, the including target when allowed.

`basis` and `basis_grant_id` are what Principle II v1.1.0 requires to travel with the scan record
and the audit entry: *what authorized this traffic* must be answerable per dispatch, not merely per
tenant. They are null when `eligible` is false, because nothing authorized anything.

## Reasons

`reason` is always present, including when `eligible` is true. FR-029 requires the refusal reason so
that a dispatcher records *why* it refused, not only that it did — an audit trail of bare denials
cannot be reviewed.

| `reason` | `eligible` | Meaning |
|---|---|---|
| `verified_domain` | ✅ | Matched a verified domain target, or inherits from one (D1) |
| `grant_authorized` | ✅ | Covered by a live authorization grant's declared scope (D4) |
| `excluded` | ❌ | An exclusion matched. Absolute precedence, evaluated organization-wide |
| `no_matching_target` | ❌ | Nothing in this organization's scope covers the candidate |
| `no_authorization_basis` | ❌ | Matched a target carrying only an attestation. **FR-046** — an attestation is never a basis |
| `target_unverified` | ❌ | Matched a domain target that has never been verified |
| `grant_expired` | ❌ | The authorizing grant's window has closed |
| `grant_revoked` | ❌ | The authorizing grant was revoked |
| `outside_grant_scope` | ❌ | The grant exists and is live, but does not cover this candidate |
| `verification_expired` | ❌ | Matched a domain target whose verification lapsed (FR-024) |
| `target_retired` | ❌ | Matched target is retired (FR-031) |
| `project_archived` | ❌ | Matched target's project is archived (FR-035) |
| `denylisted` | ❌ | Candidate is in reserved/critical-infrastructure space (R2/R3) |
| `resolution_failed` | ❌ | The resolver could not complete. The answer is unknown, and unknown is ineligible |

`resolution_failed` was added at T029, when implementing the guarantee below made the gap
visible: an unreadable state has to resolve to ineligible, and every other reason here is a
statement about the *tenant's* data. Reporting a database outage as `no_matching_target` would
put "this organization authorized nothing" into an audit trail that FR-029 exists to make
reviewable, which is a different — and false — fact. The two are fixed differently, so they are
named differently.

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
3. **Inclusion**: exact match → domain ancestry (D1) → address containment, over targets **and**
   over live grants' scope entries (D4).
4. **Basis** of whatever matched: an ownership verification that is current, or a grant that is
   live and whose scope covers this candidate. A target carrying only an attestation fails here —
   FR-046, and the single most important line in this contract.
5. **Status**: not retired, project not archived.

Steps 1 and 2 are denials; 3, 4 and 5 are the only paths to `eligible: true`. Note that step 4 is a
separate step from step 3 on purpose: *being in scope* and *being authorized* are different
questions, and collapsing them is how an attestation quietly becomes a basis.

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

## Grants authorize a scope, not a target

This is the structural difference between the two bases and the reason step 3 reads two sources.

An **ownership proof** attaches to one target: it says *this name is mine*. A **grant** attaches to
a scope: it says *I may test everything in here, until this date*. So a candidate can be authorized
by a grant whose scope entry it falls inside even when the target row it matched is not itself the
scope entry — the same way D1 lets a subdomain inherit from an apex.

Consequences the truth table must cover:

- A live grant covering `example.com` authorizes `admin.example.com` by ancestry, exactly as a
  verified apex does. The reason differs (`grant_authorized`, not `verified_domain`), and the
  distinction is what makes FR-044's "which basis authorized this" answerable.
- Narrowing a grant's scope removes eligibility from everything that fell outside the new scope,
  with no target row changing. That is why eligibility is computed, never stored.
- A target attached to a grant that later expires returns `grant_expired`, not
  `no_authorization_basis`. The reasons are different facts and a user fixes them differently — one
  needs a renewed engagement, the other needs any basis at all.

## Guarantees

- **Never optimistic.** Any error, ambiguity, or unreadable state resolves to ineligible, as
  `resolution_failed`. A resolver that fails open on a security product authorizes traffic it could
  not justify. It also **never raises**: a caller that has to remember a `try` around an
  authorization check is a caller that will eventually forget one, and that omission fails open in
  whichever direction its own error handling happens to point.
- **No caching across callers.** Spec 004's dispatcher runs in a worker; a stale cache would
  authorize traffic against a target retired or excluded seconds earlier. If caching is ever added
  it belongs behind an explicit, short, invalidated-on-write TTL and is a decision, not an
  optimization.
- **Pure with respect to the database.** The resolver reads; it never writes. The audit record of a
  refusal is written by the caller, which is the layer that knows what it was trying to do.
