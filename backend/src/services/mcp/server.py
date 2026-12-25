"""Spec 007 US1/US2 (T009) — the platform's own MCP server.

An authenticated streamable-HTTP MCP endpoint (research R2) that exposes exactly the
`tools.CATALOGUE` surface. Two things make it safe:

* **The token is the identity.** A request carries a bearer MCP access token; the verifier
  resolves it — on the pre-auth role, before any tenant context — to the user and
  organization it was issued for, and the session acts only as that principal. An invalid,
  revoked or expired token authenticates nothing.
* **The gate is unavoidable.** Each tool opens a session bound to the resolved tenant and
  calls the same gated Spec 006 service the web API calls (`tools.py`). This server adds no
  dispatch logic and no path to the backend except a gated scan — HexStrike's stock bridge
  is never mounted.

`build_mcp_server()` returns the configured `FastMCP`; `streamable_http_app()` on it is the
ASGI app the service mounts.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from src.core import db
from src.core.config import get_settings
from src.services.mcp import auth
from src.services.mcp import tools as mcp_tools
from src.services.mcp.tools import MCPPrincipal

_SERVER_NAME = "recon-engine"
#: Claims we stash on the verified token so each tool call recovers the principal without a
#: second lookup. Non-secret: the organization and user the token already named.
_ORG_CLAIM = "org"
_USER_CLAIM = "user"


class MCPTokenVerifier(TokenVerifier):
    """Resolves a presented bearer token to its tenant identity, or rejects it.

    Runs on the pre-authentication role (`db.auth_session`), because the token must resolve
    before any organization context exists — the same bootstrap sign-in uses. The resolved
    organization and user ride in the returned token's `claims`; the tools read them back.
    """

    async def verify_token(self, token: str) -> AccessToken | None:
        maker = db.get_auth_sessionmaker()
        async with maker() as session:
            resolved = await auth.authenticate(session, token)
        if resolved is None:
            return None
        return AccessToken(
            token=token,
            client_id=str(resolved.user_id),
            scopes=[],
            subject=str(resolved.user_id),
            claims={
                _ORG_CLAIM: str(resolved.organization_id),
                _USER_CLAIM: str(resolved.user_id),
            },
        )


def _uuid(value: str, field: str) -> UUID:
    """Parse a client-supplied id, with a clean message instead of the raw stdlib
    "badly formed hexadecimal UUID string". A model client reads this back and corrects the
    call, rather than seeing an internal error."""
    try:
        return UUID(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID, got {value!r}") from exc


def _principal() -> MCPPrincipal:
    """The principal of the authenticated request. Built from the verified token's claims,
    never from anything the tool call carries."""
    access = get_access_token()
    claims = access.claims if access is not None else None
    if not claims:  # pragma: no cover - auth is required, so this cannot be reached
        raise PermissionError("unauthenticated MCP request")
    return MCPPrincipal(
        organization_id=UUID(claims[_ORG_CLAIM]),
        user_id=UUID(claims[_USER_CLAIM]),
    )


async def _run_scan(fn: Any, project_id: str, target_id: str) -> dict[str, Any]:
    """Shared body for the three scan tools: a tenant-bound session, the gated dispatch, a
    commit. A gate refusal is returned as data (the dispatcher records it in its own
    transaction), so the commit is correct whether the scan was created or refused."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        result: dict[str, Any] = await fn(
            session,
            principal,
            project_id=_uuid(project_id, "project_id"),
            target_id=_uuid(target_id, "target_id"),
        )
        await session.commit()
        return result


async def _start_recon_scan(project_id: str, target_id: str) -> dict[str, Any]:
    """Start a reconnaissance scan of a target your organization owns."""
    return await _run_scan(mcp_tools.start_recon_scan, project_id, target_id)


async def _start_web_scan(project_id: str, target_id: str) -> dict[str, Any]:
    """Start a web scan of a target your organization owns."""
    return await _run_scan(mcp_tools.start_web_scan, project_id, target_id)


async def _start_exploit_scan(project_id: str, target_id: str) -> dict[str, Any]:
    """Start an exploit-profile scan of a target your organization owns."""
    return await _run_scan(mcp_tools.start_exploit_scan, project_id, target_id)


async def _generate_payload(
    engagement_target_id: str,
    payload: str,
    output_format: str,
    options: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Generate a payload for an engagement target your organization owns."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        result = await mcp_tools.generate_payload(
            session,
            principal,
            engagement_target_id=_uuid(engagement_target_id, "engagement_target_id"),
            payload=payload,
            output_format=output_format,
            options=options,
        )
        # On a refusal the service has already persisted `payload.failed` in its own
        # transaction and left the request transaction (the `payload.requested` entry) to be
        # discarded — so roll back rather than commit it, matching the web request's semantics.
        if result.get("status") == "refused":
            await session.rollback()
        else:
            await session.commit()
        return result


async def _set_scan_bridge(
    scan_id: str, upstream_endpoint: str, kind: str = "burp", enabled: bool = True
) -> dict[str, Any]:
    """Route a scan's proxy-aware traffic through a Burp upstream."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        result = await mcp_tools.set_scan_bridge(
            session,
            principal,
            scan_id=_uuid(scan_id, "scan_id"),
            upstream_endpoint=upstream_endpoint,
            kind=kind,
            enabled=enabled,
        )
        if result.get("status") == "refused":
            await session.rollback()
        else:
            await session.commit()
        return result


async def _list_generated_artifacts(
    engagement_target_id: str, limit: int = 100
) -> list[dict[str, Any]]:
    """The artifacts generated for an engagement target your organization owns."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.list_generated_artifacts(
            session,
            principal,
            engagement_target_id=_uuid(engagement_target_id, "engagement_target_id"),
            limit=limit,
        )


async def _list_projects(limit: int = 100) -> list[dict[str, Any]]:
    """List your organization's active projects, to find a project_id."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.list_projects(session, principal, limit=limit)


async def _list_targets(project_id: str, limit: int = 100) -> list[dict[str, Any]]:
    """List the targets in one of your organization's projects, to find a target_id."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.list_targets(
            session, principal, project_id=_uuid(project_id, "project_id"), limit=limit
        )


async def _list_scans(target_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """List a target's scans, newest first, to find a scan_id."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.list_scans(
            session, principal, target_id=_uuid(target_id, "target_id"), limit=limit
        )


async def _get_scan(scan_id: str) -> dict[str, Any]:
    """Read one scan your organization owns."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.get_scan(session, principal, scan_id=_uuid(scan_id, "scan_id"))


async def _list_observations(scan_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """The observations a scan of your organization's produced."""
    principal = _principal()
    maker = db.get_sessionmaker()
    async with maker() as session:
        await db.set_org_context(session, principal.organization_id)
        return await mcp_tools.list_observations(
            session, principal, scan_id=_uuid(scan_id, "scan_id"), limit=limit
        )


#: Each catalogue function paired with the thin transport wrapper that supplies it a
#: tenant-bound session. The names are the tool names the client sees.
_REGISTRY: tuple[tuple[str, Any], ...] = (
    ("list_projects", _list_projects),
    ("list_targets", _list_targets),
    ("list_scans", _list_scans),
    ("start_recon_scan", _start_recon_scan),
    ("start_web_scan", _start_web_scan),
    ("start_exploit_scan", _start_exploit_scan),
    ("get_scan", _get_scan),
    ("list_observations", _list_observations),
    ("generate_payload", _generate_payload),
    ("set_scan_bridge", _set_scan_bridge),
    ("list_generated_artifacts", _list_generated_artifacts),
)


def build_mcp_server() -> FastMCP:
    """The configured MCP server. `.streamable_http_app()` is the ASGI app to mount."""
    settings = get_settings()
    base_url = settings.public_app_url
    server = FastMCP(
        name=_SERVER_NAME,
        # The streamable-HTTP handler sits at the sub-app's root, so mounting the sub-app at
        # `/mcp` on the platform API serves the endpoint at exactly `POST /mcp` (the contract
        # path) rather than `/mcp/mcp`.
        streamable_http_path="/",
        # No per-session state, so every request is served independently. The shipped image runs
        # uvicorn with several workers, and a stateful session lives in one worker's memory: a
        # follow-up request load-balanced to another worker got 404 "Session terminated". Each of
        # our tools reads the principal from the request's verified token and opens its own DB
        # session (nothing is kept between requests), so statelessness costs us nothing and makes
        # the endpoint correct behind multiple workers.
        stateless_http=True,
        # DNS-rebinding protection stays ON, but the SDK's default allows only loopback Host
        # headers, so a valid token reached by any real hostname got a 421. Name the hosts and
        # origins the deployment is reached by (loopback + public_app_url + configured extras),
        # so a hosted instance works while the check still refuses a rebinding attempt.
        transport_security=TransportSecuritySettings(
            allowed_hosts=settings.mcp_allowed_hosts,
            allowed_origins=settings.mcp_allowed_origins,
        ),
        token_verifier=MCPTokenVerifier(),
        auth=AuthSettings(
            issuer_url=base_url,
            resource_server_url=base_url,
            required_scopes=[],
            # Our verifier resolves the presented secret against our own token table and is
            # the sole authority on validity; there is no external OAuth audience to check,
            # so the framework's resource-audience check is explicitly off.
            validate_token_resource=False,
        ),
    )
    # One registered tool per catalogue entry — no more, no less, so the surface is exactly
    # what the contract test asserts and no free-form path can be added unseen.
    assert len(_REGISTRY) == len(mcp_tools.CATALOGUE)
    for name, fn in _REGISTRY:
        server.add_tool(fn, name=name)
    return server
