"""T018 — request-scoped dependencies, including the tenant boundary.

``tenant_session`` is the *only* place in the codebase that binds the organization
context. Everything that reaches tenant data goes through it, so there is exactly one
line to audit for the `SET LOCAL` versus `SET` distinction that the whole isolation
model rests on (research.md R2).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import UnauthenticatedError
from src.core import metrics
from src.core.correlation import bind_request_context
from src.core.db import get_sessionmaker, set_org_context
from src.core.revocation import get_revocation_cache
from src.core.security import AccessTokenError, decode_access_token

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated actor. Carries the tenant boundary, never inferred later."""

    user_id: UUID
    organization_id: UUID
    session_id: UUID
    auth_factors: tuple[str, ...]
    issued_at: int


def _bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthenticatedError("Authentication is required.")
    return token


async def current_principal(request: Request) -> Principal:
    token = _bearer_token(request)
    try:
        claims = decode_access_token(token)
    except AccessTokenError as exc:
        raise UnauthenticatedError("Your session has expired. Please sign in again.") from exc

    try:
        principal = Principal(
            user_id=UUID(claims["sub"]),
            organization_id=UUID(claims["org"]),
            session_id=UUID(claims["sid"]),
            auth_factors=tuple(claims.get("amr", ())),
            issued_at=int(claims["iat"]),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise UnauthenticatedError("Your session is no longer valid.") from exc

    # See core/revocation.py: this is what makes FR-009 immediate rather than
    # "within one access-token lifetime".
    revoked = await get_revocation_cache().is_revoked(
        organization_id=principal.organization_id,
        session_id=principal.session_id,
        user_id=principal.user_id,
        issued_at=principal.issued_at,
    )
    if revoked:
        raise UnauthenticatedError("Your session has ended. Please sign in again.")

    bind_request_context(
        correlation_id=getattr(request.state, "correlation_id", "") or "",
        organization_id=str(principal.organization_id),
        user_id=str(principal.user_id),
    )
    # T171 — must follow the bind above, not precede it: the tenant dimension rides on
    # the contextvars this call puts in place, so emitting earlier would produce a
    # record with no organization on it.
    metrics.increment(metrics.TENANT_REQUESTS)
    request.state.principal = principal
    return principal


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


async def tenant_session(principal: CurrentPrincipal) -> AsyncIterator[AsyncSession]:
    """A database session with the tenant context bound for the whole transaction.

    The context is set *inside* the transaction via ``set_config(..., true)``. Because
    it is transaction-local, returning the connection to the pool discards it — a
    plain ``SET`` would persist and hand this tenant's context to whoever gets the
    connection next. ``tests/integration/test_connection_isolation.py`` pins that.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, principal.organization_id)
        yield session


TenantSession = Annotated[AsyncSession, Depends(tenant_session)]


async def unscoped_session() -> AsyncIterator[AsyncSession]:
    """Session with **no** tenant context bound.

    Every RLS policy compares against a NULL GUC and therefore matches nothing, so
    this yields zero rows on tenant tables. That is intentional: it exists for
    registration, which creates the organization that a context could refer to, and
    for readiness probes. It is not a way around isolation.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        yield session


UnscopedSession = Annotated[AsyncSession, Depends(unscoped_session)]


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


ClientIP = Annotated[str, Depends(client_ip)]


def user_agent(request: Request) -> str | None:
    ua = request.headers.get("User-Agent")
    return ua[:512] if ua else None


UserAgent = Annotated[str | None, Depends(user_agent)]
