# Contract: the MCP tool surface

The platform's MCP server advertises the typed tools below. Each is a thin façade over an
existing gated service; none carries its own dispatch logic. Authentication is a bearer MCP
access token (see data-model). All tools operate only within the token's organization.

## Traffic-generating tools (gated)

Every tool here routes through Spec 006's `create_scan` / `generate_payload`, so the
authorization basis, the reserved-range denylist (regardless of basis), DNS resolution, and
rate/intensity limits all apply before any request reaches the backend. A target without a
valid basis is refused with a structured reason and audited; nothing is dispatched.

A target is named by its `project_id` and `target_id` (the ids the platform already assigns),
not a free-form host string — the gate resolves authority from the stored target, so the
tool addresses one. The discovery tools below let a client find those ids by itself.

| Tool | Maps to | Input | Returns |
|------|---------|-------|---------|
| `start_recon_scan` | `create_scan(profile=recon)` | `project_id`, `target_id` | scan id + initial state, or a structured refusal (`no_basis`, `denylisted`, `rate_limited`, `already_active`) |
| `start_web_scan` | `create_scan(profile=web)` | `project_id`, `target_id` | as above; selection is the backend's intelligence layer, recorded |
| `start_exploit_scan` | `create_scan(profile=exploit)` | `project_id`, `target_id` | as above |
| `generate_payload` | `generate_payload(...)` | `engagement_target_id`, `payload`, `format`, `options` | artifact summary, or `no_basis` / `backend_unavailable` |
| `set_scan_bridge` | the bridge config service | `scan_id`, `upstream_endpoint`, `enabled` | bridge config, or `bridge_endpoint_invalid` |

## Read tools (tenant-scoped, no dispatch)

| Tool | Maps to | Returns |
|------|---------|---------|
| `get_scan` | scan detail read | state, transitions, attempts for a scan **in the caller's org**; not-found otherwise |
| `list_observations` | observations read | the scan's normalized observations with provenance |
| `list_generated_artifacts` | artifacts read | payload artifact metadata (no bytes unless a detail tool is called) |

## Discovery tools (tenant-scoped, read, no dispatch)

So a client can walk from nothing to a `scan_id` without being told the ids in advance. Each is
tenant-scoped through its repository (RLS); a resource in another organization yields nothing,
never a cross-tenant confirmation.

| Tool | Input | Returns |
|------|-------|---------|
| `list_projects` | `limit` (≤200, default 100) | the caller's active projects — `id`, `name`, `status` |
| `list_targets` | `project_id`, `limit` (≤200, default 100) | the project's targets — `id`, `value`, `kind`, `status` |
| `list_scans` | `target_id`, `limit` (≤200, default 50) | the target's scans, newest first — `id`, `state`, `profile`, `created_at` |

## Explicitly absent

- **No** free-form command / arbitrary-tool tool. There is no MCP tool that constructs
  `/api/command`, and the stock HexStrike MCP bridge is not mounted. A client that asks for an
  arbitrary command is told the capability does not exist. A build-failing contract test
  (`test_mcp_no_command.py`) asserts no tool, and no reachable path from one, builds that path
  (SC-002, mirroring Spec 006's `test_hexstrike_client_no_command.py`).

## Errors

Every tool returns structured, model-readable errors, never a raw stack or a hang:
- `unauthenticated` — missing/expired/revoked token.
- `not_found` — the named resource is not in the caller's organization (never a cross-tenant
  confirmation).
- the domain refusals above (`no_basis`, `denylisted`, `rate_limited`, `already_active`,
  `bridge_endpoint_invalid`, `backend_unavailable`), carried from the reused services so the
  two paths report the same reasons.

## Token-management (web API, not MCP)

Issuing/listing/revoking MCP tokens is done by the user through the normal authenticated web
API (`/api/v1/mcp-tokens`), not through an MCP tool — a client cannot mint or widen its own
credential.
