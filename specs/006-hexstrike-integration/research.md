# Phase 0 Research: HexStrike Execution Backend

All decisions below resolve the "NEEDS CLARIFICATION" items implied by the Technical Context.

## R1 — How HexStrike is deployed and isolated

- **Decision**: Run HexStrike as its own container (`deploy/hexstrike/`) on a dedicated internal
  Docker network. No published ports / no ingress. Only the worker service is attached to that
  network. The container runs as a non-root user with CPU/memory/pids limits and a restart policy;
  egress is allowed only to scan targets (and is itself still gated upstream by our denylist, which
  decides whether a dispatch happens at all).
- **Rationale**: Constitution V requires scan tooling to run outside our API process and in a
  sandbox. HexStrike *is* the tool sandbox; making it a separate, ingress-less container is the
  cleanest boundary and keeps its heavy, risky dependency stack (angr, pwntools, mitmproxy,
  selenium) out of our application image.
- **Alternatives considered**: (a) Import/vendor HexStrike into the worker image — rejected: pulls
  its entire dependency stack into our process and breaks the sandbox boundary. (b) Expose it on a
  host port behind auth — rejected: it ships with no authentication and an arbitrary-command
  endpoint; the only safe posture is "not reachable except by the worker."

## R2 — How the platform talks to HexStrike

- **Decision**: A typed `httpx` client in the worker calls HexStrike's **Flask REST endpoints**
  directly. We do **not** use HexStrike's MCP bridge (`hexstrike_mcp.py`).
- **Rationale**: The MCP bridge exists to let an LLM agent drive HexStrike autonomously; we drive
  it programmatically from deterministic worker code, where every call is already chosen and gated
  by our scan profile. A direct REST client is simpler, testable with a contract double, and gives
  us an explicit, auditable call surface.
- **Alternatives considered**: MCP bridge — rejected: adds an autonomous layer we would then have
  to constrain, and obscures which concrete endpoint ran.

## R3 — Where the authorization gate sits

- **Decision**: Reuse the existing `execution.py` flow unchanged in shape: `_take` → `guard`
  (re-check eligibility basis via the Spec 003 resolver) → **step**. The HexStrike call becomes the
  step that runs only when `preflight(...)` returns `Clear`. `preflight` already enforces the
  denylist and DNS resolution; the HexStrike call is dispatched against the same resolved target.
- **Rationale**: The gate is already correct and tested for the current (preflight-only) step.
  Slotting HexStrike in *after* it means no new bypass path is created, and the basis/denylist
  decision already recorded on the scan travels onto the resulting observations.
- **Alternatives considered**: A separate gate inside the HexStrike client — rejected: duplicates
  the authority check and risks drift; the single gate in the worker step is the invariant.

## R4 — Scan profile → HexStrike endpoint mapping

- **Decision**: Introduce a small set of **scan profiles** (e.g. `recon`, `web`, and later
  `exploit`), each mapping to a fixed list of HexStrike workflow/tool endpoints (e.g.
  `/api/intelligence/smart-scan` and specific tool routes under `/api/tools/*`, the recon and
  web workflow routes). The profile is chosen at scan creation. The `/api/command` route is never
  in any profile.
- **Rationale**: A profile makes "what will run" explicit, auditable, and testable, and keeps the
  intelligence layer's tool choice bounded to named tools. The full named-tool catalog is reachable
  by adding profiles/routes, never by opening the free-form command path.
- **Alternatives considered**: Pass the user's raw tool request straight through — rejected:
  unbounded and unauditable, and tempts use of `/api/command`.

## R5 — Result normalization and storage

- **Decision**: Add a minimal, org-scoped store: `observations` (normalized, typed rows: asset,
  host, dns_record, technology, port, web_finding, …) + `evidence_blobs` (bounded raw tool output,
  referenced, size-capped and truncated with a marker if exceeded). Every row carries `scan_id`,
  the producing tool, and the authorization basis. This schema is intentionally the seed that the
  **Spec 007** results workspace will read and extend; this feature does not build search/UI.
- **Rationale**: The spec requires storing evidence and observations now; Spec 007 owns the
  workspace. A small, forward-compatible schema avoids both under- and over-building.
- **Alternatives considered**: Store raw HexStrike JSON only — rejected: not queryable and leaks
  backend shape into later specs. Build the full Spec 007 model now — rejected: out of scope.

## R6 — Burp Suite bridge

- **Decision**: Model a per-scan (optionally per-tenant default) `bridge_config` holding an
  upstream proxy endpoint. When enabled, the worker passes that proxy to HexStrike's proxy-aware
  tool parameters for the scan. If the proxy is unreachable, the scan surfaces a clear status
  rather than silently running direct.
- **Rationale**: HexStrike already supports routing web tools through an upstream proxy; this is a
  configuration pass-through, not a new integration protocol.
- **Alternatives considered**: Run Burp inside our stack — rejected: Burp Pro is a licensed desktop
  tool the operator supplies; we only point tools at it.

## R7 — MSFVenom payload generation

- **Decision**: A payload request names an authorized engagement (a target/grant basis) and
  parameters (platform, format, options). The worker calls HexStrike's payload-generation route and
  stores the result as a `generated_artifact` attributed to the org and engagement. Generation is
  refused if no valid basis exists.
- **Rationale**: Payloads are offensive artifacts; the same authorization basis that gates traffic
  gates their generation, keeping "what authorized this" answerable.
- **Alternatives considered**: Allow ad-hoc payloads without a basis — rejected: violates the
  authorized-use principle and leaves an unattributable artifact.

## R8 — Rate / intensity limiting

- **Decision**: Keep the existing per-org concurrent-scan cap (FR-019) and add a per-target
  intensity cap enforced in the worker before dispatch (not via tool flags). Profiles carry a
  conservative default intensity.
- **Rationale**: Constitution II requires worker-enforced rate limits; tool flags are advisory and
  can be overridden inside HexStrike.

## R9 — Secrets, config, failure handling

- **Decision**: The HexStrike base URL (and a shared token if configured on the backend) live in
  settings/secret, read by the worker only, never logged. Per-tool timeouts bound each call;
  backend errors and timeouts map to the existing `AttemptOutcome` + retry/lifecycle, so a backend
  failure retries or fails the scan without losing the job. Oversized or unparseable responses are
  rejected at the normalize step.
- **Rationale**: Reuses the proven lifecycle and keeps the new surface observable and bounded.

## Open items deferred by decision (not blockers)

- Exact object-store vs. DB-large-object choice for `evidence_blobs` — pinned at data-model/impl
  time; both satisfy the contract (bounded, referenced, org-scoped).
- The precise per-profile tool lists — enumerated during `/speckit-tasks`/implementation against
  the deployed HexStrike version; the contract only fixes that profiles are explicit and exclude
  `/api/command`.
