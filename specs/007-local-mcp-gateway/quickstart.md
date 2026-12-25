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
  -d '{"name":"Claude Desktop (laptop)","expires_in_days":30}'
# → { "id": "...", "name": "...", "secret": "mcp_...", "prefix": "mcp_...",
#     "created_at": "...", "expires_at": "...", "revoked_at": null, "last_used_at": null }
# The secret is shown once (field `secret`). Store it; the server keeps only its hash.
# The request field is `expires_in_days` (1–365); unknown fields are rejected with a 400, so a
# misspelled lifetime cannot be silently dropped to the default.
```

## 2. Point an MCP client at the server

The server speaks **streamable HTTP** and takes the token as an `Authorization: Bearer`
credential. How a given client reaches that endpoint depends on the client:

- **Any MCP client that connects over HTTP** — point it at the endpoint (`$API/mcp`) and set
  the bearer token. Listing tools shows the set in `contracts/mcp-tools.md` and **no** free-form
  command tool.
- **Claude Desktop** — per the official docs, the desktop config file
  (`claude_desktop_config.json`, the `mcpServers` block) supports only **local stdio** servers
  (`command`/`args`/`env`); it has no HTTP transport and no Authorization-header field.
  ([modelcontextprotocol.io](https://modelcontextprotocol.io/docs/develop/connect-local-servers))
  Remote HTTP MCP servers are instead added through Claude's **custom-connector** settings
  (API-key sign-in, "Authorization: Bearer"), but that connection originates from Anthropic's
  cloud, so the server must be publicly reachable on HTTPS port 443 — it cannot reach a
  localhost / private-network instance.
  ([support.claude.com](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp))

  So for a **local** deployment (this spec's whole premise), Claude Desktop needs a small
  stdio↔HTTP **bridge** run as a local `command` (e.g. a tool such as `mcp-remote`) that forwards
  stdio to `$API/mcp` and adds the bearer header. That bridge is a client-side convenience and is
  **not** part of this product — do not build or ship one here; document it and let the operator
  choose. A truly local stdio alternative (running the gateway as a stdio MCP server) is a
  possible future option, not built yet.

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
