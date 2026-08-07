# Quickstart: Target Management

**Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md) · **Data model**: [data-model.md](./data-model.md)

How to run and validate Spec 003 by hand. Ten scenarios, then the Definition of Done.

Spec 001's quickstart holds nine scenarios for the foundation and is still the prerequisite — these
assume a confirmed account with an active project.

## Prerequisites

```bash
docker compose up -d
```

```bash
cd backend && .venv/Scripts/python.exe -m alembic upgrade head
```

Confirm migration `0008_targets` applied and RLS is **forced** on all six new tables — not merely
enabled. `relrowsecurity` reporting true while the owner bypasses the policy is the failure mode
`migrations/helpers/rls.py` documents, and it looks identical to success from the application.

```bash
docker compose exec db psql -U postgres -d recon -c "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname LIKE 'target%' OR relname LIKE 'verification%' OR relname LIKE 'derived%';"
```

Both boolean columns must be `t` on every row.

---

## Scenario 1 — Add a domain, and fail to add one without attesting

Sign in, open a project, add `example.com`.

- Submitting with the affirmation **unchecked** is refused, and the affirmation is identified as the
  blocking field — not a generic "check the form".
- Submitting with it checked creates the target with status **Unverified**.
- The detail screen shows the attesting user, the timestamp, and the statement **as it was worded
  when shown**.

Then confirm the claim is not optional anywhere, which is SC-003 and is a query, not a form check:

```bash
docker compose exec db psql -U postgres -d recon -c "SELECT count(*) FROM targets t LEFT JOIN target_attestations a ON a.target_id = t.id WHERE a.id IS NULL;"
```

Must be `0`.

---

## Scenario 2 — Validation names the rule it broke

Try each of these. Every one is refused, and each message names its **own** category — a single
generic "invalid target" fails this scenario even though every input was correctly rejected.

| Input | Expected `rule` |
|---|---|
| `192.168.1.1` | `address_private` |
| `127.0.0.1` | `address_loopback` |
| `169.254.1.1` | `address_link_local` |
| `100.64.0.1` | `address_cgnat` |
| `224.0.0.1` | `address_multicast` |
| `203.0.113.9` | `address_documentation` |
| `localhost` | `domain_single_label` |
| `test.local` | `domain_reserved_use` |
| `co.uk` | `domain_public_suffix` |
| `https://example.com:8443/admin?x=1` | stripped to `example.com`, or `value_carries_scheme_or_path` |

**Two of these are the ones that catch a wrong implementation** (research R2): `100.64.0.1` passes
`is_private` and `224.0.0.1` passes `is_global`. An implementation using either flag alone accepts
one of them.

---

## Scenario 3 — Normalization and duplicates

Add `EXAMPLE.COM.` — it stores as `example.com`. Add `Example.Com` — refused as a duplicate.

Add `münchen.example`, then `xn--mnchen-3ya.example` — the second is refused as a duplicate. If it
is accepted, the A-label normalization in R1 is not being applied and two rows now represent one
name.

---

## Scenario 4 — Ranges, including the one that looks fine

Add a range within the size cap from **globally routable** space — it is stored as one target
reporting its address count.

Then try each of these:

| Input | Expected |
|---|---|
| `203.0.113.0/24` | Refused — `address_documentation`. **The spec's own User Story 6 uses this as its example; it is TEST-NET-3 and must be refused** (research R9) |
| A block above the cap | Refused — `range_too_large`, naming the cap and the submitted size |
| `203.0.112.0/23` | Refused — `range_overlaps_reserved` |

**The last one is the scenario that matters.** `203.0.112.0/23` reports `is_global=True` and
`is_private=False` because those flags describe the network's own address, not its contents — yet it
contains the whole of TEST-NET-3. An implementation checking network flags instead of `overlaps()`
accepts it (research R3), and no test using fully-reserved or fully-public ranges would notice.

---

## Scenario 5 — Verify a domain

Open an unverified domain, request a **DNS TXT** challenge.

- The exact record name and value are shown with a copy affordance.
- Publish it in a zone you control, then **Check now** → status becomes **Verified**, and the
  method, time, and observed evidence are recorded.
- Check again rapidly → refused with `Retry-After`, recorded as outcome `refused_rate_limit`, and
  **no outbound lookup performed**. Confirm in the server log: a refused check that still resolves
  DNS fails this scenario.
- Remove the record and check again after expiry → returns to unverified.
- Edit the target's value → verification is discarded (FR-025).

Automated tests must **fake** DNS and HTTP — Principle IV forbids a test touching a real
third-party host. This scenario is the manual counterpart run against a zone you own.

---

## Scenario 6 — An address target offers no verification

Open an IP or range target.

- No challenge is offered.
- Status reads **Attested**, not "unverified" — a deliberate terminal state, not an incomplete one.
- Requesting a challenge via the API returns `409` with rule `verification_not_applicable`.

⛔ **While the Gate II failure stands**, this target must also report **not scan-eligible**, with
reason `address_target_unverifiable`. If it reports eligible, the D2 exception has been shipped
without the constitution amendment that authorizes it — see [plan.md](./plan.md) Gate II.

---

## Scenario 7 — Exclusions, and their precedence

On a **verified** domain target `example.com`:

1. Ask eligibility for `admin.example.com` → **eligible**, reason `verified_domain`, by inheritance
   (D1). Note it is not a stored target.
2. Add exclusion `legacy.example.com`. Ask again for `legacy.example.com` → **ineligible**, reason
   `excluded`, and the exclusion is named.
3. Ask for `admin.example.com` again → still eligible. An exclusion narrows, it does not blanket.
4. **The one that proves precedence is org-wide**: add a second target in another project that
   would include `legacy.example.com`. Ask again → still **ineligible**. If it flips to eligible,
   precedence is being evaluated per-target and the narrowing can be defeated by adding a target.
5. Remove the exclusion → eligible again. Both add and remove appear in the audit log.

---

## Scenario 8 — The list at scale

Seed a project with more targets than one page holds (the 500-target figure in SC-004 is the design
point).

- Sort by value and by created date. The sorted column reports its direction to assistive technology
  (`aria-sort` on the `<th>`), and equal values keep a stable order.
- Filter by kind, status, and label. The active filter is visible and clearable.
- Page to the end **while adding a target from a second browser tab**. No target is repeated and
  none is skipped — the cursor guarantee.
- Confirm eligibility is readable from the list alone (SC-012), without opening rows.

---

## Scenario 9 — Lifecycle

- Edit a value → validation and duplicate rules re-run; verification discarded.
- **Two tabs, one target**: edit in both. The second is refused `409` with rule `version_conflict`,
  not silently applied over the first (FR-034).
- Retire → leaves the default list, retrievable under a filter, restorable, and its value is free
  for re-creation.
- Restore → returns to its prior status; a lapsed proof comes back unverified.
- Delete → confirmed through the modal, target gone, **audit entries remain**:

```bash
docker compose exec db psql -U postgres -d recon -c "SELECT action, occurred_at FROM audit_entries WHERE action LIKE 'target.%' ORDER BY occurred_at;"
```

---

## Scenario 10 — The design contract holds

At **375px** and at desktop width, in **both appearances** and **both densities**:

- The target list collapses to `ValueCard`s and the page does not scroll horizontally.
- The sort control and the pager are keyboard-reachable, meet the target-size floor, and carry a
  non-colour cue for their state.
- The empty state explains what a target is rather than showing an empty table.
- The pager disappears when exhausted rather than sitting permanently disabled, and an unknown
  total renders as absent rather than as `0`.

Run the gates:

```bash
cd frontend && npm run lint && npm run typecheck
```

```bash
cd frontend && npm run test:coverage
```

---

## Definition of Done

| # | Criterion | How it is checked |
|---|---|---|
| 1 | Every stored target has an attestation | The Scenario 1 query returns `0` |
| 2 | Every category in Scenario 2 refused with its own reason | Scenario 2 table, all ten |
| 3 | CGNAT and multicast both refused | Scenario 2 — the two that defeat single-flag checks |
| 4 | A straddling range refused | Scenario 4 — `203.0.112.0/23` |
| 5 | Verification succeeds, expires, rate-limits, and discards on edit | Scenario 5 |
| 6 | Address targets offer no challenge and report the D2 state honestly | Scenario 6 |
| 7 | Exclusion precedence is absolute and organization-wide | Scenario 7 step 4 |
| 8 | Eligibility answers for hosts that are not stored rows, both directions | Scenario 7 steps 1 and 2 |
| 9 | Paging repeats nothing and skips nothing under concurrent writes | Scenario 8 |
| 10 | Optimistic locking refuses the second writer | Scenario 9 |
| 11 | Audit entries survive target deletion | Scenario 9 query |
| 12 | RLS forced, and the cross-tenant test fails when `FORCE` is removed | Prerequisites query + Phase B gate |
| 13 | Design contract met at both widths, appearances, densities | Scenario 10 |
| 14 | All six local gates green | `plan.md` Phase G |
| 15 | ⛔ **Gate II resolved, or explicitly still open** | Constitution amendment linked, or the item still visible in `checklists/requirements.md` |

**Item 15 cannot be satisfied by silence.** If the Gate II failure is still open at the close of
this spec, the honest outcome is that it is recorded as open — not that the checklist is quietly
complete. A blocking item that disappears without a resolution is the failure mode this project's
log already records for a skipped test nobody re-read.
