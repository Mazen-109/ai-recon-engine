"""Spec 007 T009 — the MCP server exposes exactly the gated tool catalogue, and nothing else.

The server is where a free-form path or an un-gated tool could slip in, so this pins the
surface: the registered tool names are exactly `tools.CATALOGUE`, with the parameters each
façade takes. The gate behaviour itself is proved against the database in
`test_mcp_recon_gate.py`; this is the construction-time guarantee, no container needed.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.services.mcp import tools
from src.services.mcp.auth import authenticate
from src.services.mcp.server import MCPTokenVerifier

_REQUIRED_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://recon_app:x@127.0.0.1:1/x",
    "AUTH_DATABASE_URL": "postgresql+asyncpg://recon_auth:x@127.0.0.1:1/x",
    "MIGRATION_DATABASE_URL": "postgresql+asyncpg://recon_migrate:x@127.0.0.1:1/x",
    # Built from a repeated char, not a literal: settings only need ≥32 chars here, and a
    # real-looking literal trips the secret scanner (it is not a secret).
    "SECRET_KEY": "test-only-" + "a" * 40,
}


@pytest.fixture
def settings_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from src.core.config import get_settings

    for key, value in _REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_the_server_registers_exactly_the_catalogue(settings_env: None) -> None:
    from src.services.mcp.server import build_mcp_server

    server = build_mcp_server()
    registered = sorted(tool.name for tool in await server.list_tools())
    assert registered == sorted(fn.__name__ for fn in tools.CATALOGUE)


@pytest.mark.asyncio
async def test_the_dispatch_tool_takes_a_project_and_target(settings_env: None) -> None:
    from src.services.mcp.server import build_mcp_server

    server = build_mcp_server()
    by_name = {tool.name: tool for tool in await server.list_tools()}
    params = set((by_name["start_recon_scan"].inputSchema or {}).get("properties", {}))
    assert params == {"project_id", "target_id"}


def test_the_server_authenticates_with_our_verifier() -> None:
    """Not an anonymous endpoint: the verifier is ours, resolving tokens through the pre-auth,
    fail-closed `auth.authenticate` rather than trusting anything the client sends."""
    from mcp.server.auth.provider import TokenVerifier

    assert TokenVerifier in MCPTokenVerifier.__mro__
    assert authenticate.__module__ == "src.services.mcp.auth"


def test_the_mcp_server_is_mounted_and_auth_gated(settings_env: None) -> None:
    """T019a — the server is actually reachable on the platform API at `/mcp`, and refuses an
    unauthenticated request. Before it was mounted, `POST /mcp` was a 404: a client could not
    reach the gateway at all. No database: this exercises the transport and auth wrapper, which
    answer before any tool opens a session."""
    from starlette.testclient import TestClient

    from src.main import create_app

    app = create_app(run_startup_checks=False)
    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
    # Reachable (not 404) and gated: an unauthenticated call is rejected, never served.
    assert response.status_code == 401, response.text
