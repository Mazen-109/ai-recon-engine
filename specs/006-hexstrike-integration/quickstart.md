# Quickstart / Validation Guide: HexStrike Execution Backend

This guide proves the feature end-to-end. It uses the **contract double** for HexStrike by default;
a live backend is only for an operator's manual check on an isolated host.

## Prerequisites

- The platform dev stack up (API, worker, Postgres, Redis) per the repo's standard dev setup.
- Migrations applied for the new tables (`observations`, `evidence_blobs`, `generated_artifacts`,
  `bridge_configs`) and the `scans.profile` column.
- `HEXSTRIKE_BASE_URL` pointing at the contract double in dev/CI (never a live offensive host in CI).

## Scenario 1 — Recon on an authorized target runs through the gated backend (P1)

1. Create a target and establish a valid authorization basis (ownership or an in-scope, unexpired
   grant), per Spec 003.
2. `POST /api/v1/scans` with that target and `profile: recon`.
3. **Expect**: the scan progresses queued → running → completed; `GET /api/v1/scans/{id}/observations`
   returns recon observations attributed to the scan; an audit `scan.dispatched` records the basis
   and denylist decision.

## Scenario 2 — Ineligible target is refused before any backend call (P1, safety)

1. Create a target whose only basis is an attestation (no ownership proof, no grant), or one on the
   denylist.
2. `POST /api/v1/scans` for it.
3. **Expect**: refusal; `scan.refused` in the audit log; the HexStrike contract double records
   **zero** requests for this target.

## Scenario 3 — The free-form command path is never reachable (safety)

1. Run the contract test suite.
2. **Expect**: the client exposes no method reaching `POST /api/command`; an assertion fails the
   build if such a path is added. A review of the profile definitions shows no `/api/command` route.

## Scenario 4 — Web workflow with recorded tool selection (P2)

1. On an authorized web target, `POST /api/v1/scans` with `profile: web`.
2. **Expect**: the selected tool set is recorded on the scan attempt; only named tools run; web
   observations are stored and attributed.

## Scenario 5 — Burp bridge (P3)

1. `PUT /api/v1/scans/{id}/bridge` with `{kind: burp, upstream_endpoint, enabled: true}`.
2. Run the scan against the contract double configured to echo the proxy parameter.
3. **Expect**: the double receives the proxy parameter; with the proxy marked unreachable, the scan
   surfaces a clear status instead of running direct.

## Scenario 6 — MSFVenom payload for an authorized engagement (P3)

1. `POST /api/v1/payloads` with an authorized `engagement_target_id` and valid parameters.
2. **Expect**: a `generated_artifact` is returned and retained; a request with no valid basis is
   refused with `payload.failed`/refusal and nothing is generated.

## Scenario 7 — Partial workflow failure (resilience)

1. Configure the double so one tool in a `web` profile fails and others succeed.
2. **Expect**: successful observations are stored; the failed tool is recorded; the job is not lost
   and follows the Spec 004 retry/terminal lifecycle.

## Operator check (manual, isolated host only)

- Deploy `deploy/hexstrike/` on an isolated host/network; confirm from an external vantage that the
  backend has **no reachable port**, and that only the worker network can reach it.
- Confirm the container runs non-root with resource caps.

## References

- Data shapes: [data-model.md](./data-model.md)
- Backend call surface: [contracts/hexstrike-backend.md](./contracts/hexstrike-backend.md)
- Platform endpoints & audit: [contracts/platform-api.md](./contracts/platform-api.md)
