# Contract: HexStrike Backend (the subset we depend on)

The platform depends only on the endpoints listed here, called by the worker's typed client over
the isolated network. The backend is HexStrike's Flask server (`hexstrike_server.py`). This
contract fixes **which** endpoints we call and the shape we rely on; it deliberately does not
re-specify HexStrike internals.

## Hard exclusions (never called)

- `POST /api/command` — free-form arbitrary command. **Never called by the platform.** A
  contract test asserts the client exposes no method that reaches it.
- Any file-management route (`/api/files/*`) and any process-control route (`/api/processes/*`)
  beyond read-only health — not used in v1.
- Any fully-unattended/autonomous driver that would issue calls without a per-dispatch gate.

## Called endpoints (v1)

| Purpose | Endpoint (HexStrike) | Platform use |
|---------|----------------------|--------------|
| Liveness | `GET /health` | readiness check before dispatch; backend-down ⇒ retry/fail per lifecycle |
| Intelligent tool selection | `POST /api/intelligence/select-tools`, `POST /api/intelligence/analyze-target` | choose named tools for a `web`/`recon` profile; selection recorded |
| Reconnaissance / web workflows | the recon and web workflow/tool routes bound into a profile | run the profile's named tools against the gated target |
| Payload generation | `POST /api/payloads/generate` (MSFVenom) | generate an artifact for an authorized engagement |

> The exact route list per profile is enumerated at implementation time against the deployed
> HexStrike version. The invariant this contract fixes: profiles contain only **named-tool**
> routes that take a resolvable target, and never the free-form command path.

## Request invariants (platform → backend)

- Every tool request carries a single, already-gated target (the scan's resolved target) — the
  worker never forwards a user-supplied free-form target string unchecked.
- When a `bridge_config` is enabled, the proxy parameter is set to its `upstream_endpoint`.
- Each call carries a per-tool timeout; the worker renews the scan lease while awaiting.

## Response handling (backend → platform)

- Responses are parsed into Pydantic models before any storage; unparseable or over-cap responses
  are rejected/truncated (see data-model `evidence_blobs`).
- Per-tool success/failure is recorded on the scan attempt; a partial workflow failure still stores
  the successful tools' observations.
- No backend response is treated as an authorization decision — authority is decided only by our
  gate, upstream of the call.

## Test double

CI uses a contract double implementing the called endpoints with canned responses (including
failure, timeout, oversized, and malformed cases). The live HexStrike offensive host is never
contacted from CI.
