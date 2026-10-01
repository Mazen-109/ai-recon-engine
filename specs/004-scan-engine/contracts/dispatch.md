# Contract: The Dispatch Check

**FR-008 to FR-012, Clarification Q2, SC-006.** This is the enforcement point that Principle II
names: the last code that runs before a socket is opened to someone else's infrastructure. It
consumes [Spec 003's eligibility answer](../../003-target-management/contracts/eligibility.md) and
does not redefine it. What it adds is the question Spec 003 could not ask, because Spec 003 never
resolved a name: **where does this name point right now, and may we go there?**

## Signature

```text
check(organization_id, job) -> Dispatch

Dispatch : {
  host_decision : Decision,                # Spec 003's, for the host as entered
  outcome       : "proceed" | "refuse" | "retry",
  reason        : JobReason | null,        # set when outcome != "proceed"
  addresses     : [ AddressDecision ],      # empty unless the host is a name and outcome = proceed
}

AddressDecision : {
  address  : IP literal,
  decision : Decision | null,              # the resolver's answer for this address
  verdict  : "probe" | "skip" | "not_probed",
  reason   : SkipReason | null,
}
```

`check` is called once per **claim** (each attempt, including automatic retries, FR-026). Its
result is used once. It is never cached and never carried from the launch check (FR-008).

## Order

1. `host_decision = resolver.resolve(job.host)`, fresh.
2. If `host_decision.reason = resolution_failed`, the outcome is **retry** (`resolution_failed`).
   No DNS query is made.
3. If `host_decision.eligible` is false, the outcome is **refuse** with `host_decision.reason`. No
   DNS query is made.
4. If `job.host_kind = address`, the outcome is **proceed**, with the address itself as the only
   address. (The resolver has already applied the denylist and exclusions to it.)
5. Resolve the name **once** (A and AAAA). The outcome depends on what comes back:
   - `NXDOMAIN`, or no A/AAAA records: **proceed** with zero addresses. The job succeeds with
     "did not resolve" (FR-022).
   - timeout or `SERVFAIL`: **retry** (`dns_unavailable`).
6. Order the addresses: IPv4 before IPv6, each ascending numerically. Mark everything after the
   first 8 as `not_probed` (`address_limit`).
7. For each of the first 8 addresses, call `resolver.resolve(address)` and apply the
   [address table](#address-table).
8. If any address's decision is `resolution_failed`, the outcome is **retry**
   (`resolution_failed`) and nothing is probed.
9. If no address has the verdict `probe`, the outcome is **refuse** with the most restrictive
   skip reason (`denylisted` > `excluded` > `no_authorization_basis`). Otherwise **proceed**.

Steps 1 to 9 make **no connection**. The probe then connects only to addresses with the verdict
`probe`, by literal (FR-010). A test asserts that the transport's `connect` is never called with a
hostname.

## Address table

| `host_decision.basis` | address `decision` | verdict | `reason` |
|---|---|---|---|
| any | `denylisted` | skip | `denylisted` |
| any | `excluded` | skip | `excluded` |
| any | `resolution_failed` | (whole job retries; step 8) | — |
| `ownership` | eligible, or any other ineligible reason | **probe** | — |
| `grant` | eligible (`grant_authorized` or `verified_domain`) | **probe** | — |
| `grant` | any other ineligible reason | skip | `no_authorization_basis` |

Row 4 is Clarification Q2's ownership clause: ownership of a name covers where it points. Row 6
is its grant clause: a program that names a domain has not consented on behalf of the hosting
provider.

## Job reasons

`scan_jobs.terminal_reason` (and `last_failure` for transient faults). These are machine-readable,
stable, and shown to users through `contracts/openapi.yaml`'s `JobReason`.

| Reason | Job state | Source |
|---|---|---|
| `observed` | `succeeded` | Probe completed; the observation is stored |
| `did_not_resolve` | `succeeded` | Step 5, NXDOMAIN/NODATA (FR-022) |
| every Spec 003 refusal reason except `resolution_failed`: `excluded`, `no_matching_target`, `no_authorization_basis`, `target_unverified`, `grant_expired`, `grant_revoked`, `outside_grant_scope`, `verification_expired`, `target_retired`, `project_archived`, `denylisted` | `refused` | Step 3, carried verbatim from Spec 003 |
| `denylisted`, `excluded`, `no_authorization_basis` | `refused` | Step 9, every resolved address skipped |
| `cancelled` | `cancelled` | Scan cancelled before or during the job |
| `resolution_failed` | `retrying` → `dead_lettered` | Steps 2 and 8 |
| `dns_unavailable` | `retrying` → `dead_lettered` | Step 5 |
| `rate_limiter_unavailable` | `retrying` → `dead_lettered` | Limiter could not be reached; fails closed (R7) |
| `job_timeout` | `retrying` → `dead_lettered` | Wall-clock limit (R6) |
| `lease_expired` | `retrying` → `dead_lettered` | Worker lost (FR-025) |
| `internal_error` | `retrying` → `dead_lettered` | Unexpected exception; the detail goes to logs, not to the row |
| `observation_invalid` | `failed` | Probe output rejected by `ProbeObservation`. Non-retryable (data-model) |

## Skip reasons (per address, inside the observation)

`denylisted`, `excluded`, `no_authorization_basis`, `address_limit`.

## Recording (FR-011, FR-012)

- Every outcome writes `decision_*` on the job from `host_decision`. A `proceed` also writes
  `dispatched_at`.
- **proceed** writes the audit entry `scan.job_dispatched` (basis, grant, deciding target, number
  of addresses to probe) **before** the first connection, in its own committed transaction. If the
  worker dies mid-probe, the record of what authorized the traffic already exists.
- **refuse** writes `scan.job_refused`, in the same transaction as the job's `refused` transition.
- **retry** writes no audit entry. A transient engine failure is an operational fact (metrics,
  logs), not a tenant authorization fact. This is FR-011's distinction, and Spec 003's
  `resolution_failed` note makes the same one.

## The truth table SC-006 requires

`tests/integration/test_dispatch_truth_table.py`: one row per line below. Every row asserts the
outcome, the reason, **and the exact list of `(address, port)` pairs the fake transport was asked
to connect to**. For every row that must not connect, that list is empty, which is SC-006's
"zero connections".

| # | Setup | Change between launch and dispatch | Expected |
|---|---|---|---|
| 1 | verified domain | — | proceed, ownership |
| 2 | grant-covered address | — | proceed, grant |
| 3 | grant-covered domain | — | proceed, grant |
| 4–13 | each Spec 003 refusal reason as the host's state at dispatch | — | refuse with that reason, 0 connections, 0 DNS queries |
| 14 | grant-covered | grant revoked | refuse `grant_revoked` |
| 15 | grant-covered | grant expires (boundary instant) | refuse `grant_expired` |
| 16 | grant-covered | scope narrowed to exclude the host | refuse `outside_grant_scope` |
| 17 | verified domain | verification lapses | refuse `verification_expired` |
| 18 | any eligible | exclusion added on another target, covering the host | refuse `excluded` |
| 19 | any eligible | target retired | refuse `target_retired` |
| 20 | any eligible | project archived | refuse `project_archived` |
| 21 | verified domain | name now resolves only to `10.0.0.5` | refuse `denylisted` |
| 22 | verified domain | resolves to a public address and a denylisted one | probe only the public one; the other is skipped `denylisted` |
| 23 | verified domain | resolves to an address the org excluded | skipped `excluded`; the rest are probed |
| 24 | grant-covered domain | resolves to one in-scope and one out-of-scope address (CDN) | probe the in-scope one only; the other is skipped `no_authorization_basis` |
| 25 | verified domain | resolves to addresses no target or grant covers | probe all of them (ownership covers) |
| 26 | grant-covered domain | resolves only outside scope | refuse `no_authorization_basis` |
| 27 | any | resolver raises (DB fault injected) | retry `resolution_failed`; 0 connections; no audit refusal |
| 28 | verified domain | DNS times out | retry `dns_unavailable` |
| 29 | verified domain | NXDOMAIN | succeed `did_not_resolve`, 0 connections |
| 30 | verified domain | resolves to 12 addresses | probe the first 8 in stable order; 4 are `not_probed` `address_limit` |
| 31 | verified domain | DNS answer changes between check and connect | connections go to the **checked** addresses only (FR-010) |
| 32 | grant-covered domain | resolved address is excluded **and** out of scope | skipped `excluded`, because exclusion precedes basis |
