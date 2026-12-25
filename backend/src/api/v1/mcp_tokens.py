"""Spec 007 US2 — issuing, listing and revoking MCP access tokens.

Mounted at `/api/v1`. A token authenticates an MCP client as the calling user, so issuance
is an ordinary authenticated action: the token is bound to the caller's user and
organization and grants nothing more (Principle III). Tokens are tenant-scoped — another
organization's token is simply **not found**, never forbidden — and the secret is returned
exactly once, on creation. Each operation is audited in `services.mcp.auth`.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, status

from src.api.dependencies import CurrentPrincipal, TenantSession
from src.api.errors import NotFoundError
from src.models.mcp_token import MCPAccessToken
from src.schemas.mcp_token import (
    MCPTokenCreatedResponse,
    MCPTokenCreateRequest,
    MCPTokenSummary,
)
from src.services.mcp import auth

router = APIRouter(tags=["mcp-tokens"])

_NOT_FOUND = "That MCP token does not exist."


def _summary(row: MCPAccessToken) -> MCPTokenSummary:
    return MCPTokenSummary(
        id=row.id,
        name=row.name,
        prefix=row.token_prefix,
        created_at=row.created_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        last_used_at=row.last_used_at,
    )


@router.post(
    "/mcp-tokens",
    response_model=MCPTokenCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_mcp_token(
    body: MCPTokenCreateRequest, principal: CurrentPrincipal, session: TenantSession
) -> MCPTokenCreatedResponse:
    ttl = auth.DEFAULT_TTL if body.expires_in_days is None else timedelta(days=body.expires_in_days)
    issued = await auth.issue_token(
        session,
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        name=body.name,
        ttl=ttl,
    )
    return MCPTokenCreatedResponse(**_summary(issued.record).model_dump(), secret=issued.secret)


@router.get("/mcp-tokens", response_model=list[MCPTokenSummary])
async def list_mcp_tokens(
    principal: CurrentPrincipal, session: TenantSession
) -> list[MCPTokenSummary]:
    return [_summary(row) for row in await auth.list_tokens(session)]


@router.delete("/mcp-tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_mcp_token(
    token_id: UUID, principal: CurrentPrincipal, session: TenantSession
) -> None:
    revoked = await auth.revoke_token(
        session,
        organization_id=principal.organization_id,
        token_id=token_id,
        actor_user_id=principal.user_id,
    )
    if not revoked:
        raise NotFoundError(_NOT_FOUND, error_code="mcp_token_not_found")
