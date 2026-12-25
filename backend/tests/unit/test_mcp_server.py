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


@pytest.mark.asyncio
async def test_the_discovery_tools_take_the_ids_that_scope_them(settings_env: None) -> None:
    """A client finds ids top-down: projects need nothing, targets take a project_id, scans take
    a target_id — so a client can walk to a scan_id without knowing one in advance."""
    from src.services.mcp.server import build_mcp_server

    server = build_mcp_server()
    by_name = {tool.name: tool for tool in await server.list_tools()}

    def props(name: str) -> set[str]:
        return set((by_name[name].inputSchema or {}).get("properties", {}))

    assert props("list_projects") == {"limit"}
    assert props("list_targets") == {"project_id", "limit"}
    assert props("list_scans") == {"target_id", "limit"}


def test_the_server_authenticates_with_our_verifier() -> None:
    """Not an anonymous endpoint: the verifier is ours, resolving tokens through the pre-auth,
    fail-closed `auth.authenticate` rather than trusting anything the client sends."""
    from mcp.server.auth.provider import TokenVerifier

    assert TokenVerifier in MCPTokenVerifier.__mro__
    assert authenticate.__module__ == "src.services.mcp.auth"


def test_the_mcp_server_is_mounted_at_slash_mcp(settings_env: None) -> None:
    """T019a — the server is actually mounted on the platform API at `/mcp`. Before this, the
    server was built but never mounted, so `POST /mcp` was a 404 and no client could reach the
    gateway. Assert the mount at the route level, so this needs no app lifespan (and so no
    database or redis)."""
    from starlette.routing import Mount

    from src.main import create_app

    app = create_app(run_startup_checks=False)
    mounts = [route for route in app.routes if isinstance(route, Mount) and route.path == "/mcp"]
    assert len(mounts) == 1, "the MCP server must be mounted at exactly /mcp"
    assert getattr(app.state, "mcp_app", None) is mounts[0].app


@pytest.mark.asyncio
async def test_slash_mcp_is_served_directly_and_gated_without_a_redirect(
    settings_env: None,
) -> None:
    """`POST /mcp` is answered directly (a 401 for an unauthenticated call), with no redirect.

    A slash-less `/mcp` would otherwise 307 to `/mcp/` — an absolute URL built from the request,
    which behind a TLS-terminating proxy can point at `http://`, and which a client that does not
    follow a redirect on POST never reaches. So this asserts the status is the gate's 401 and is
    *not* a redirect. The auth wrapper rejects before any tool opens a session, so this drives
    the ASGI app through a transport without the session-manager lifespan — no redis or database,
    and none of the full-app teardown that is loop-fragile under a sync test client.
    """
    from httpx import ASGITransport, AsyncClient

    from src.main import create_app

    app = create_app(run_startup_checks=False)
    transport = ASGITransport(app=app)
    # follow_redirects stays False (httpx's default) so a 307 would surface as the status.
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
    assert not response.is_redirect, f"/mcp must be served directly, got {response.status_code}"
    assert response.status_code == 401, response.text


def test_the_server_is_stateless_so_any_worker_can_serve_any_request(
    settings_env: None,
) -> None:
    """The shipped image runs uvicorn with several workers. A stateful MCP session lives in one
    worker's memory, so a follow-up request load-balanced to another worker got 404 'Session
    terminated'. `stateless_http=True` removes the per-session state, so every worker serves
    every request. This is the construction-time guarantee that makes that true."""
    from src.services.mcp.server import build_mcp_server

    assert build_mcp_server().settings.stateless_http is True


@pytest.mark.asyncio
async def test_two_separate_app_instances_each_serve_the_endpoint(
    settings_env: None,
) -> None:
    """Two independent `create_app()` instances stand in for two uvicorn workers: a request to
    one, then a follow-up to the other, are each answered the same way (the gate's 401) — never a
    404 'Session terminated' from a session the second instance never held. Driven without the
    session-manager lifespan, so no redis or database."""
    from httpx import ASGITransport, AsyncClient

    from src.main import create_app

    worker_a = create_app(run_startup_checks=False)
    worker_b = create_app(run_startup_checks=False)
    request = {
        "json": {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        "headers": {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            # A session id a stateful second worker would reject as unknown; a stateless one
            # ignores it.
            "mcp-session-id": "00000000000000000000000000000000",
        },
    }
    for app in (worker_a, worker_b):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.post("/mcp", **request)
        assert response.status_code == 401, response.text
        assert response.status_code != 404, "a worker must not 404 a session it never held"


def test_the_server_allows_the_public_host_but_keeps_rebinding_protection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DNS-rebinding protection stays on, but the public host is allowed. The SDK's default
    allowed only loopback, so a valid token reached by any real hostname got a 421; a hosted
    deployment names its host through `public_app_url`."""
    from src.core.config import get_settings
    from src.services.mcp.server import build_mcp_server

    for key, value in _REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("PUBLIC_APP_URL", "https://platform.example.com")
    get_settings.cache_clear()
    try:
        security = build_mcp_server().settings.transport_security
        assert security is not None
        assert security.enable_dns_rebinding_protection is True
        assert "platform.example.com" in security.allowed_hosts
        assert "127.0.0.1" in security.allowed_hosts  # a local client still works
    finally:
        get_settings.cache_clear()


def test_a_malformed_id_is_a_clean_message_not_the_raw_uuid_error() -> None:
    """A client that passes a non-UUID id reads back a correctable message, not the stdlib
    'badly formed hexadecimal UUID string'."""
    from src.services.mcp.server import _uuid

    assert _uuid("00000000-0000-0000-0000-000000000000", "scan_id")
    with pytest.raises(ValueError, match="scan_id must be a UUID") as caught:
        _uuid("not-a-uuid", "scan_id")
    assert "hexadecimal" not in str(caught.value)
