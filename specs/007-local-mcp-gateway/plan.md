# Implementation Plan: Local AI tool gateway (gated MCP server)

**Branch**: `007-local-mcp-gateway` | **Date**: 2026-12-24 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/007-local-mcp-gateway/spec.md`

## Summary

Expose the platform's tool catalogue to a local AI client (e.g. Claude Desktop) over an MCP
server **that the platform owns**, whose every tool is a thin typed façade over Spec 006's
already-gated services — `create_scan` (eligibility + denylist + rate limits + audit +
outbox), the observations read path, `generate_payload`, and the bridge config — so the
MCP path and the API path share one gated-dispatch implementation and cannot drift. The
model picks the tool and the target; the platform's gate stays the sole authority on whether
traffic is allowed. HexStrike's stock MCP bridge is **not** wired in, and no MCP tool can
construct `/api/command`.

Two genuinely new pieces beyond reuse: (1) a revocable, expiring **MCP access token** bound
to one user + organization, and (2) the **MCP server transport** (an authenticated
streamable-HTTP MCP endpoint mounted in the existing service).

## Technical Context

**Language/Version**: Python 3.12+ (backend) — per constitution.

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, Celery — per
constitution. **New:** an MCP server library (`mcp` Python SDK / FastMCP) — see Deviations.

**Storage**: PostgreSQL 16 (RLS on tenant tables). One new tenant-owned table:
`mcp_access_tokens`. No new offensive-result store — scans/observations/artifacts/audit are
the existing Spec 004/006 tables.

**Testing**: pytest + pytest-asyncio, httpx client, testcontainers. The MCP tools are tested
through the server with the same HexStrike **transport double** Spec 006 uses — no live
offensive host (Principle IV).

**Target Platform**: Linux containers; the MCP endpoint is served by the existing API
service (it does **not** run tools in-process — it enqueues through the outbox exactly like
the web API, Principle V).

**Performance Goals**: MCP tool call that *starts* a scan returns within the API's normal
p95 (<200 ms) — it enqueues, it does not run the tool inline. Result-retrieval tools read
existing rows.

**Constraints**: Same per-tenant/per-target rate and intensity caps as the API, enforced at
dispatch, not by anything the model passes.

**Scale/Scope**: One MCP token per user per issuance; unchanged tenant/target scale.

**Deviations from the mandated stack**:
- **New dependency: an MCP server library.** The constitution pins the API stack and does
  not list an MCP library, because no prior feature spoke MCP. Adding the MCP path is the
  feature, so the library is intrinsic, not incidental. Mitigation: it is mounted as one
  transport in front of existing services; no business logic lives in it; it is pinned and
  its surface is a thin tool-definition layer. Recorded in Complexity Tracking.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Single, independently deliverable increment; no later-spec work; no unversioned breaking change | PASS — stacks on Spec 006; adds a new access path and one table; changes no existing contract. |
| II | **(NON-NEGOTIABLE)** Authorization basis + reserved-range denylist regardless of basis + rate limits; every dispatch attributable to a basis | PASS — every traffic-generating MCP tool routes through `create_scan`/`generate_payload`, which already enforce basis, denylist, limits, and basis-attributed audit. The MCP layer adds **no** new dispatch path and **cannot** bypass the gate (FR-002, FR-007). |
| III | New tenant-owned table has non-nullable `organization_id` + RLS; all access tenant-scoped; every endpoint authorizes on (actor, org, resource) | PASS — `mcp_access_tokens` is tenant-owned with RLS; every MCP tool runs under the token's `OrganizationContext`; cross-tenant reference returns not-found (FR-004). |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first for auth/authorization/tenant scoping; contract/integration/state tests; coverage ≥80% | PASS (planned) — token auth, the gate-reuse matrix, tenancy not-found, and the no-`/api/command` contract are written test-first. |
| V | No scan tooling in the API process; jobs idempotent; workers sandboxed; output parsed into validated models | PASS — the MCP tool enqueues a scan through the outbox exactly like the web API; tools run only on the Spec 006 isolated worker/backend; results are the normalized models. |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation propagates; security events audited; metrics ship | PASS — reuses the existing audit actions and structured logging; adds an MCP-session auth event and token lifecycle audit; the MCP token is never logged (FR-010). |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token/cost bounded; prompts versioned; refusal handled | N/A for server-side grounding — the AI is the **client**, not a platform Claude API call. The feature's whole point is that the model cannot authorize its own traffic; the gate decides. No server-side model call is made. |

**Design notes**: Gate II is the crux and is satisfied by *reuse, not re-implementation* —
the MCP tool has no code path to the backend except through `create_scan`/`generate_payload`.
SC-004 and a contract test enforce that there is no second dispatch implementation.

## Project Structure

### Documentation (this feature)

```text
specs/007-local-mcp-gateway/
├── plan.md            # this file
├── research.md        # Phase 0 — transport, credential, SDK decisions
├── data-model.md      # Phase 1 — mcp_access_tokens + audit actions
├── quickstart.md      # Phase 1 — connect a client, run gated recon, see the refusal
└── contracts/
    └── mcp-tools.md    # Phase 1 — the typed MCP tool surface (and what is absent)
```

### Source (backend), additive

```text
backend/src/
├── models/mcp_token.py                     # MCPAccessToken (new tenant table)
├── services/mcp/
│   ├── server.py                           # the MCP server + transport mounting
│   ├── tools.py                            # typed tools → existing gated services
│   └── auth.py                             # token issue/verify/revoke, → OrganizationContext
├── api/v1/mcp_tokens.py                    # issue/list/revoke a token (web API, for the user)
└── migrations/versions/0021_mcp_tokens.py  # table + any audit actions
```

## Complexity Tracking

| Deviation | Why needed | Mitigation |
|-----------|------------|------------|
| New MCP server library | The feature *is* speaking MCP; no library = no feature. | Thin transport only; no business logic; pinned; all authorization/dispatch stays in reused Spec 006 services. |
| New long-lived credential (`mcp_access_tokens`) | MCP clients cannot do the browser refresh-cookie flow; they need a presentable, revocable, expiring secret. | Stored hashed; bound to one user+org; expiry + revoke mandatory; grants no authority beyond the user's own role; lifecycle audited. |

## Phase sequencing

US1 (the gate on every tool) and US2 (tenant-bound session) are the MVP; US3 (full catalogue
parity) grows tool by tool afterward. Implementation order: token model + auth (test-first) →
MCP server with the recon tool end-to-end through `create_scan` → tenancy + no-command
contract tests → remaining tools (web, payload, bridge, result-read) → metrics/docs.
