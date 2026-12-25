# Research: Local AI tool gateway (gated MCP server)

## R1 — Why our own MCP server, not HexStrike's stock bridge

**Decision**: Ship a platform-owned MCP server; do not wire HexStrike's `hexstrike_mcp.py`.

**Rationale**: Upstream's MCP bridge is a stdio translator that turns MCP tool calls directly
into HTTP against the HexStrike Flask server on :8888 — it does not pass through the
platform's authorization gate (basis + denylist + DNS + rate limits). Exposing it would put
ungated offensive tooling one model-decision from any target, failing constitution Principle
II. Our server instead calls the already-gated Spec 006 services, so the gate is unavoidable.

**Alternatives considered**: (a) wire the stock bridge and "trust the operator" — rejected,
it voids Principle II for the whole MCP path; (b) duplicate the gate inside an MCP-specific
dispatcher — rejected, two copies drift (SC-004 forbids it).

## R2 — Transport: authenticated streamable-HTTP, not stdio

**Decision**: Serve the MCP endpoint as streamable-HTTP, mounted in the existing service,
authenticated by a bearer **MCP access token**.

**Rationale**: The platform is a multi-tenant web service; a networked MCP endpoint with a
per-user token fits its identity and tenancy model and keeps one running service. The
community HexStrike Docker image follows the same shape (streamable-HTTP MCP + bearer token).
stdio is Claude Desktop's native local transport, but a stdio server still has to authenticate
to a tenant and call our gated services — it would be a thin local shim over the same HTTP
tools. We can add a stdio shim later without changing the gate; the authority boundary is the
token + the gated services, not the transport.

**Alternatives considered**: stdio-only (rejected: no clean multi-tenant identity; forces a
local process per user); unauthenticated local HTTP (rejected: no tenant binding, Principle
III).

## R3 — Credential: a hashed, revocable, expiring MCP access token

**Decision**: A new `mcp_access_tokens` table. The token is shown once at issuance, stored
only as a hash, bound to one user + organization, carries an expiry, and is revocable. On a
call it resolves to that user's `OrganizationContext` and role — granting **no** authority the
user does not already have.

**Rationale**: MCP clients cannot run the browser refresh-cookie flow (`api.ts` R11), so they
need a presentable long-lived secret. Hashing + expiry + revoke mirrors how the platform
already treats sensitive secrets and satisfies FR-005. Reusing the user's own role keeps
authorization identical to the API path.

**Alternatives considered**: reuse short-lived JWT access tokens (rejected: expire in minutes,
unusable for a standing MCP session); a tenant-wide key (rejected: not attributable to a user,
fails Principle VI attribution).

## R4 — A tool that starts work, not one that blocks on it

**Decision**: An MCP tool that generates traffic (recon/web) calls `create_scan` and returns
the scan id immediately; companion read tools (`get_scan`, `list_observations`) let the AI
retrieve progress and results. Payload generation stays synchronous, mirroring
`services/payloads.py`.

**Rationale**: Principle V forbids running tools in the API process; `create_scan` already
enqueues through the outbox and the Spec 006 worker runs the tools. A blocking MCP call would
either run tools in-process (forbidden) or hold a connection for minutes. The start/poll shape
is what the existing API already does and what MCP clients handle well.

**Alternatives considered**: synchronous run-to-completion (rejected: Principle V, and long
holds); server-side streaming of progress (deferred: nice-to-have, not needed for the gate).

## R5 — No free-form command tool, proven by a test

**Decision**: The MCP tool set is enumerated and typed; none maps to `/api/command`. A
build-failing contract test asserts no MCP tool, and no reachable path from one, constructs
the forbidden path — mirroring Spec 006's `test_hexstrike_client_no_command.py`.

**Rationale**: FR-003 / SC-002. The exclusion must be mechanical, not a review promise.
