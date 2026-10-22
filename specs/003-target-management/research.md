# Phase 0 Research: Target Management

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Date**: 2026-08-07

Everything below was resolved before Phase 1 design. Four findings were established by **running
Python 3.14.2 in the project's own venv**, not by recollection, and three of them contradict the
obvious implementation. Those are marked ✅ **measured**.

---

## R1 — Domain normalization: which form is stored

**Decision**: Store the **A-label (punycode/ASCII) form**, lowercased, trailing dot stripped, as the
canonical value. Keep the user's raw input in a separate column. Normalize with the `idna` package
using **UTS-46** processing, not Python's built-in `str.encode("idna")`.

**Rationale**: The built-in codec implements IDNA2003, which differs from IDNA2008 in cases that
matter — it maps `ß` to `ss` and strips zero-width joiners that are significant in several scripts,
so two distinct names can normalize to one, and one name can fail to round-trip. The `idna` package
implements IDNA2008 + UTS-46, which is what browsers and DNS resolvers actually use. Storing the
A-label is what makes FR-006's duplicate check meaningful: `münchen-fixture.com` and
`xn--mnchen-fixture-gsb.com` collide only if both reduce to the same stored string, and the A-label is
the form the DNS lookup in verification will use anyway.

Keeping the raw input is not sentiment — the edge case list requires displaying confusable names in
a form that reveals the difference, and that needs the original.

**Alternatives considered**: Store the U-label (Unicode) form — rejected because every consumer
(DNS lookup, HTTP fetch, later scan tooling) needs the A-label, so storing U-labels means converting
at every read instead of once at write. Store both and compare on either — rejected as two sources
of truth for one identity.

---

## R2 — Address classification: the obvious check is wrong twice ✅ measured

**Decision**: Refuse an address unless it passes **an explicit category table**, not a single
stdlib flag. The gate is `is_global AND NOT is_multicast`, plus explicit category detection to
produce FR-007's specific reason.

**This was measured, because both single-flag shortcuts fail:**

| Address | `is_global` | `is_private` | What it is |
|---|---|---|---|
| `100.64.0.1` | `False` | **`False`** | CGNAT (RFC 6598) — **`is_private` misses it** |
| `224.0.0.1` | **`True`** | `False` | IPv4 multicast — **`is_global` accepts it** |
| `ff02::1` | **`True`** | `False` | IPv6 multicast — same |
| `198.18.0.1` | `False` | `True` | Benchmarking (RFC 2544) |
| `0.0.0.0` | `False` | `True` | Unspecified |

So `if addr.is_private: reject` lets carrier-grade NAT space through, and `if not addr.is_global:
reject` **accepts multicast** — a target that would make a scanner emit traffic to every host on a
segment. Neither flag is the gate on its own, and the combination still cannot name *which* rule
fired, which FR-007 requires.

**Rationale**: One boolean cannot serve two jobs. The gate decides; the category table explains.
`validation.py` therefore holds an ordered list of `(network, category, message)` and reports the
first match, with `is_global`/`is_multicast` as the backstop for anything the table misses.

**Alternatives considered**: Trusting `ipaddress` flags alone — rejected, measured wrong twice.
A hand-rolled range table with no stdlib backstop — rejected because the stdlib tracks IANA special
registries across Python releases and a frozen local table would silently age.

---

## R3 — Range validation: network flags miss partial overlap ✅ measured

**Decision**: Refuse a range if it **overlaps** any reserved network, tested with
`ip_network.overlaps()` against the explicit table from R2. Do **not** rely on the range's own
`is_global` / `is_private` flags.

**Measured**:

```text
203.0.112.0/23   is_global=True   is_private=False   ← looks clean
203.0.112.0/23 overlaps 203.0.113.0/24 (TEST-NET-3): True
```

A `/23` that contains the whole of TEST-NET-3 reports itself as global and non-private, because
those properties are computed from the network's *own* address, not from its contents. FR-005
requires refusing a range that "wholly or partly" covers reserved space, and the flag check silently
passes exactly the partial case the requirement names.

**Rationale**: This is the single most likely defect in this feature, and it is invisible to a test
suite that only tries fully-reserved and fully-public ranges. The Phase A truth table therefore
includes a **straddling** case as a named test.

**Alternatives considered**: Checking first and last address of the range — rejected; it catches
straddling at the edges but not a reserved block sitting strictly inside a larger range.

---

## R4 — The eligibility resolver: shape, scoping, and the query

**Decision**: A single organization-scoped query per candidate, in three steps:

1. **Exclusions first, organization-wide.** If any exclusion matches, the answer is ineligible —
   no further work. Precedence is absolute (FR-013).
2. **Inclusion by exact match**, then **by domain ancestry** for hostnames, then **by containment**
   for addresses.
3. **Status check** on whatever matched: verified (domains), not retired, project not archived.

Domain ancestry is resolved by **generating the candidate's ancestor set in the application** —
`a.b.example.com` → `{a.b.example.com, b.example.com, example.com}` — and issuing one `IN` lookup
against the normalized-name btree index. A hostname has at most ~10 labels, so the set is tiny and
bounded.

Address containment uses PostgreSQL `inet`/`cidr` columns with the `>>=` operator and a **GiST**
index.

**Rationale**: The ancestor-set approach is exact, uses an ordinary btree, and needs no extension
or reversed-string trickery. It is also trivially testable: the ancestor set is a pure function.
The public suffix boundary matters here — the set stops before a public suffix, so a target
`example.com` can never be matched by a candidate that only shares `com`.

**The scoping decision changed during design.** The resolver answers about *hosts*, and hosts are
not tenant-owned, so it was first sketched as a global function. That is wrong: two organizations
may legitimately claim the same domain, and a global answer would either leak that fact or apply
the wrong tenant's exclusions. It is organization-scoped like every other read, with RLS as the
backstop. Recorded because the mistake was natural and the fix is not visible in the finished code.

**Alternatives considered**: `ltree` over reversed labels — rejected, an extension and an index type
for a problem that fits a bounded `IN`. Materializing every subdomain — rejected, unbounded.
Application-side caching of the org's scope — rejected because Spec 004's dispatcher runs in a
worker and a stale cache would authorize traffic.

---

## R5 — Exclusion storage: why it cannot be a JSON column

**Decision**: A first-class `target_exclusions` table with a typed value — hostname text or
`cidr` — mirroring the target's own type split.

**Rationale**: The resolver tests exclusions by **containment** (`>>=`) and by **domain ancestry**.
Neither is indexable inside a JSON array, so a JSON column would force loading every exclusion in
the organization into the application on every eligibility call — the exact per-host call path
Spec 006 will hammer. This is the reason the plan's Complexity Tracking names five tables and does
not treat the count as complexity.

---

## R6 — The HTTP file challenge is an SSRF sink, and is treated as one

**Decision**: Fetch the challenge file with all of the following, each verified by test:

- **Resolve first, then connect to the resolved address**, and refuse if the resolved address is not
  global by R2's rules. Passing a hostname straight to the HTTP client is what makes an SSRF.
- **Refuse all redirects.** Not "follow up to N" — a redirect is how a public host hands the fetch
  to `169.254.169.254`.
- **Cap the response** at a few kilobytes and the whole operation at a few seconds; the challenge
  token is short and a large body is never legitimate.
- **Plain HTTP and HTTPS only.** No other scheme reaches the client.
- **Never surface the response body** to the user — only match/no-match. A body echoed into the UI
  turns the fetch into a content-proxy for internal pages.

**Rationale**: The user supplies the host, the server makes the request. That is the definition of
the vulnerability, and this is a security product. The DNS TXT method has none of this exposure,
which is a reason to present it as the default in the UI even though both are supported.

**Alternatives considered**: DNS-only verification — genuinely safer and was close to being chosen;
rejected because the constitution names the HTTP file method explicitly, and some tenants cannot
publish DNS records for a domain they nonetheless control. The hardening above is the price.

---

## R7 — What an address-target proof would now cost (input to the Gate II decision)

**Not a decision — an estimate**, recorded because the plan's Gate II failure asks for it and
because the cost changed once the domain verification model was designed.

The challenge/attempt model built for domains is **method-agnostic**: `verification_challenges`
stores a method, an expected value, and an expiry; `verification_attempts` stores a method, an
outcome, and observed evidence. Three of the D2 alternatives reuse it almost entirely:

| Option | Reuses | Genuinely new work |
|---|---|---|
| **RDAP abuse-contact challenge** | Challenge issue, attempt record, rate limit, status machine, UI flow | An RDAP client and bootstrap lookup; an email send (the mail path already exists from Spec 001) |
| **Reverse-DNS PTR challenge** | All of the above **and** the DNS resolver from R6 | Almost nothing — a different record type and a different name to query |
| **Manual operator review** | Challenge and attempt records | Evidence upload, an operator queue and an operator role — neither exists in any spec |

**The reverse-DNS PTR option is nearly free** once the DNS checker exists, which it will after Phase
E. Its weakness is real — many providers do not delegate reverse DNS to the customer — but it is a
*coverage* limit, not a soundness limit: a tenant who can publish the PTR has genuinely proven
control, and one who cannot is no worse off than under D2.

That suggests a fourth path the D2 ruling did not have available: **PTR where it works, and the D2
attestation-only fallback only where it does not**, which shrinks the constitutional exception from
"all address targets" to "address targets whose provider withholds reverse DNS". This is not a
decision to make here — it is the option the plan recommends reading before amending the
constitution.

---

## R8 — IPv6 ranges: the address-count cap is incoherent ✅ measured

**Decision**: Cap IPv4 ranges by **address count** (default 1,024 → `/22` and narrower). Cap IPv6
ranges by **prefix length**, and treat an IPv6 range as a **membership test, not an enumeration**.

**Measured**:

```text
2606:4700::/64  → 18,446,744,073,709,551,616 addresses
2606:4700::/118 → 1,024 addresses
```

The spec's Assumptions carried "IPv6 ranges are capped by the same address count". Applied
literally, a 1,024-address IPv6 range is a `/118` — a prefix no registry allocates and no tenant
would ever enter. Real allocations are `/48`, `/56`, `/64`. So the cap as written does not restrict
IPv6 ranges; it **excludes them entirely**.

**Rationale**: The cap exists to bound scan volume, and volume comes from enumeration. IPv4 `/22`
means "sweep these 1,024 hosts" and the cap is doing real work. IPv6 `/64` cannot be swept by
anybody — that is the well-known property that makes IPv6 host discovery a different problem — so an
IPv6 range target is only ever meaningful as *"is this discovered address inside my allocation?"*.
That is a containment test, which the resolver already performs, and it costs nothing regardless of
prefix size.

**This needs a one-line spec correction**, flagged rather than made silently: the Assumptions bullet
should say IPv6 ranges are accepted by prefix length (`/32` or longer is proposed) and are never
enumerated. Left as-is, Phase A would implement a rule that rejects every real IPv6 netblock.

**Alternatives considered**: Refusing IPv6 ranges outright — rejected; containment is genuinely
useful and free, and refusing them would push tenants to enter individual addresses, which is worse.

---

## R9 — Test fixtures cannot use the documentation ranges ✅ measured

**Decision**: Happy-path fixtures use a **globally routable** range. Reserve the documentation
ranges for the *refusal* tests, where they belong.

**Measured**: every RFC 5737 / RFC 3849 documentation range is non-global.

```text
192.0.2.0/24     is_global=False    198.51.100.0/24  is_global=False
203.0.113.0/24   is_global=False    2001:db8::/32    is_global=False
```

**This contradicts the spec's own example.** User Story 6 narrates a user adding `203.0.113.0/24` as
a valid range — and FR-005 requires refusing exactly that, because it is TEST-NET-3. Both are right
in isolation: the spec used the documentation range because that is what documentation ranges are
for, and the validator refuses it because that is what the validator is for.

The consequence is a trap for Phase A: the obvious fixture for "a valid CIDR" is the one every
example uses, and it will fail — or worse, someone will "fix" the validator to accept it. The
example in the spec should change to a routable block, and the truth table gets
`203.0.113.0/24 → refused (documentation range)` as a named test.

**Alternatives considered**: Special-casing documentation ranges as acceptable in non-production
environments — rejected outright. A validation rule that differs between environments is a rule that
was never tested where it matters.

---

## R10 — Concurrent modification (FR-034)

**Decision**: An integer `version` column on `targets`, incremented on every mutation, supplied by
the client as an `If-Match` precondition. A mismatch returns **409 Conflict**.

**Rationale**: Projects have no such control, and their spec's edge case ("two browser tabs") is
handled by the unique index producing a clean 409 on the one field that collides. Targets have
mutable fields with no uniqueness — labels, notes, exclusion sets — so there is nothing for the
database to arbitrate and a last-write-wins silently discards the other user's edit. An explicit
version is the smallest thing that makes FR-034 testable.

`updated_at` as the precondition was considered and rejected: timestamp precision makes two edits
inside the same tick indistinguishable, and it couples an optimistic-locking guarantee to clock
behavior.

---

## Summary of decisions

| # | Decision | Consequence |
|---|---|---|
| R1 | Store A-label, normalize with `idna` UTS-46; keep raw input | Duplicate detection works across IDN forms |
| R2 | Category table, gate is `is_global AND NOT is_multicast` | ✅ CGNAT and multicast both handled; FR-007 reasons available |
| R3 | Range refusal by `overlaps()`, not network flags | ✅ Straddling ranges caught; named test required |
| R4 | Org-scoped resolver; ancestor-set `IN` + GiST containment | One round trip per candidate; no extension needed |
| R5 | Exclusions are a table, not JSON | Containment is indexable |
| R6 | HTTP challenge hardened as an SSRF sink | Resolve-then-connect, no redirects, capped, body never shown |
| R7 | *(estimate)* PTR proof is nearly free after Phase E | Offers a smaller constitutional exception than D2 |
| R8 | IPv6 capped by prefix, never enumerated | ✅ Spec Assumptions need a one-line correction |
| R9 | Doc ranges are refusal fixtures, not happy-path | ✅ Spec's User Story 6 example needs correcting |
| R10 | `version` column + `If-Match` → 409 | FR-034 becomes testable |

**Two of these ask for a spec edit** (R8, R9). Both are one-line corrections of examples and
assumptions, neither changes a requirement, and both are flagged rather than applied so the change
is the product owner's.
