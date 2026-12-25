# Tasks: Local AI tool gateway (gated MCP server)

**Feature**: `007-local-mcp-gateway` · stacks on Spec 006 (`006-hexstrike-integration`).

Format: `- [ ] Tnnn [P?] [US?] description + path`. `[P]` = parallelizable (different files,
no incomplete dependency). Test-first for auth/authorization/tenancy (Principle IV).

## Phase 1: Setup

- [x] T001 Pin an MCP server library in `backend/pyproject.toml` (and lock), and add an empty
  `backend/src/services/mcp/__init__.py` package.

## Phase 2: Foundational (blocking prerequisites)

- [x] T002 [P] `MCPAccessToken` model in `backend/src/models/mcp_token.py` (columns per
  data-model.md: org, user, name, token_hash unique, token_prefix, created/expires/revoked/
  last_used).
- [x] T003 [P] Add `mcp_token.issued`, `mcp_token.revoked`, `mcp.session.authenticated` to
  `AuditAction` in `backend/src/models/audit_entry.py`, register their metadata keys in
  `backend/src/services/audit.py` (allowlist), and group them.
- [x] T004 Migration `backend/migrations/versions/0021_mcp_tokens.py` (revision id ≤32 chars):
  create `mcp_access_tokens` with non-null `organization_id` + forced RLS, and
  `ALTER TYPE audit_action ADD VALUE` for the three labels.
- [x] T005 [test] `backend/tests/unit/test_mcp_token_auth.py` — issue mints a hash+prefix with
  expiry; verify accepts a live token and resolves user+org+role; rejects missing/expired/
  revoked. (Before T006.)
- [ ] T006 Token service `backend/src/services/mcp/auth.py` — `issue`, `verify` →
  `OrganizationContext`, `revoke`; secret shown once, stored hashed; lifecycle audited.

## Phase 3: User Story 1 — the gate on every tool (Priority: P1)

- [x] T007 [test] [US1] `backend/tests/contract/test_mcp_no_command.py` — no MCP tool, and no
  reachable path from one, constructs `/api/command`; the stock bridge is not mounted. (Before
  T009.)
- [x] T008 [test] [US1] `backend/tests/integration/test_mcp_recon_gate.py` — `start_recon_scan`
  against a no-basis target → structured `no_basis` refusal, nothing dispatched, refusal
  audited; against an authorized target → scan created, basis-attributed, enqueued. Uses the
  Spec 006 HexStrike transport double.
- [x] T009 [US1] MCP server `backend/src/services/mcp/server.py` (mount authenticated
  streamable-HTTP; bearer token → `auth.verify` → context) and `backend/src/services/mcp/
  tools.py` with `start_recon_scan` delegating to `services/scans/dispatch.create_scan`
  (no new dispatch logic).
- [x] T010 [US1] Read tools `get_scan` and `list_observations` in `tools.py`, tenant-scoped
  through the existing repositories under the session context.

## Phase 4: User Story 2 — tenant-bound session (Priority: P2)

- [x] T011 [test] [US2] `backend/tests/integration/test_mcp_token_tenancy.py` — a token for
  org A is bound to org A: it authenticates as its owning user, and another tenant can
  neither list nor revoke it (RLS makes the row not-found); a revoked token no longer
  authenticates.
- [x] T012 [US2] Web API `backend/src/api/v1/mcp_tokens.py` — `POST` issue (returns secret
  once), `GET` list (prefixes only), `DELETE` revoke (idempotent, 404 for another tenant's
  token); registered in `main.py`. Service ops `issue_token`/`revoke_token`/`list_tokens`
  in `services/mcp/auth.py`; schemas in `schemas/mcp_token.py`. Expiry is mandatory (FR-005):
  default 90 days, client-requestable 1–365.
- [x] T013 [test] [US2] `backend/tests/contract/test_mcp_tokens_api.py` (as
  `test_mcp_tokens.py`) — issue/list/revoke shapes; the secret is returned once and never in
  a listing; revoke is idempotent; issuing requires authentication.

## Phase 5: User Story 3 — catalogue parity (Priority: P3)

- [x] T014 [P] [US3] `start_web_scan` and `start_exploit_scan` tools in `tools.py` (via the
  shared `_start_scan` → `create_scan` with the web/exploit profiles); server wrappers added.
- [x] T015 [P] [US3] `generate_payload` tool in `tools.py` (synchronous, via
  `services/payloads.generate_payload`); server wrapper rolls back on refusal (web semantics).
- [x] T016 [P] [US3] `set_scan_bridge` (via a new shared `services/scans/bridge.py` the web
  API now also calls) and `list_generated_artifacts` tools in `tools.py`.
- [x] T017 [test] [US3] `backend/tests/integration/test_mcp_catalogue.py` — the advertised tool
  set equals the gated capabilities and contains no free-form command tool; recon/web/exploit
  each refuse a no-basis target (backend double untouched); payload/artifact tools refuse a
  missing engagement. The no-command contract test (`test_mcp_no_command.py`) updated to the
  8-tool surface.

## Phase 6: Polish & cross-cutting

- [ ] T018 [P] MCP metrics (tool-call outcomes) in `backend/src/core/metrics.py` with emission
  in `tools.py`; confirm the MCP token is never logged.
- [ ] T019 [P] `docs/operations.md` — the MCP endpoint, token issuance/revocation, and the
  gate guarantee (the stock bridge is not exposed; `/api/command` cannot be constructed).
- [ ] T019a Mount `build_mcp_server().streamable_http_app()` into `create_app` (stateless-HTTP,
  its session-manager lifespan combined into the app lifespan). Deferred here from T009 so the
  ASGI mount lands with the e2e test that exercises the running endpoint, not before it.
- [ ] T020 Run the quickstart against the transport double; confirm coverage ≥80% on changed
  code and the no-command assertion is green.

## Dependencies & order

- Phase 1 → Phase 2 → Phase 3 (US1, MVP) → Phase 4 (US2) → Phase 5 (US3) → Phase 6.
- Test-first gates: T005 before T006; T007 before T009; T008 before T009; T011 before T012;
  T013 before/with T012; T017 after T014–T016.

## MVP scope

US1 + US2 (a tenant-bound MCP session where every tool is gated) is the shippable MVP; US3
grows catalogue parity tool by tool.
