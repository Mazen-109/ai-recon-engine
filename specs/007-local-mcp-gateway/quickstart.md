# Quickstart: Local AI tool gateway (gated MCP server)

Validates that a local MCP client can drive the catalogue **and** that the gate holds. No
live offensive host is contacted; the backend is the Spec 006 transport double.

## Prerequisites

- Spec 006 stack running (API, worker, isolated HexStrike backend or its double).
- A confirmed user in an organization with at least one target carrying a valid authorization
  basis, and one target with **no** valid basis.

## 1. Issue an MCP token (web API)

```bash
# As the signed-in user:
curl -sS -X POST "$API/api/v1/mcp-tokens" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -d '{"name":"Claude Desktop (laptop)","ttl_days":30}'
# → { "id": "...", "token": "mcp_live_...", "token_prefix": "mcp_live_ab", "expires_at": "..." }
# The token is shown once. Store it; the server keeps only its hash.
```

## 2. Point an MCP client at the server

Configure the client (e.g. Claude Desktop, or any MCP client) with the streamable-HTTP MCP
endpoint and the token as a bearer credential. Listing tools shows the set in
`contracts/mcp-tools.md` and **no** free-form command tool.

## 3. Gated recon against an authorized target

Ask the AI to run recon on the authorized target. Expected: `start_recon_scan` returns a scan
id; `get_scan` then shows it progressing; `list_observations` returns the stored, attributed
observations once it completes. The scan, its basis, and the audit entry are identical to one
started through the web API.

## 4. The gate refuses an unauthorized target

Ask the AI to run any traffic-generating tool against the no-basis target. Expected: a
structured `no_basis` refusal returned to the AI, **nothing dispatched**, and a refusal in the
audit log. The model cannot talk past the gate.

## 5. Tenancy

With a token for org A, call `get_scan`/`list_observations` for a scan id that exists only in
org B. Expected: the same `not_found` outcome as a nonexistent id — no cross-tenant
disclosure.

## 6. Revocation

Revoke the token (`DELETE /api/v1/mcp-tokens/{id}`). Expected: the next MCP tool call returns
`unauthenticated`.

## Automated coverage

- Gate-reuse matrix: every traffic-generating tool against a no-basis target → refused, nothing
  dispatched (SC-001).
- `test_mcp_no_command.py`: no tool constructs `/api/command` (SC-002).
- Tenancy: cross-org reference → not-found (SC-003).
- All MCP tests inject the Spec 006 HexStrike transport double; no live host (SC-005).
