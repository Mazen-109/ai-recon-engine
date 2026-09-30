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

from src.api.errors import ConflictError, PreconditionRequiredError, UnauthenticatedError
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


#: `scope="function"` so the exit code — the `COMMIT` — runs **before** the response is sent.
#: FastAPI's default runs it after, which answered 2xx for writes not yet committed, and for
#: ones whose commit then failed. See `tests/integration/test_commit_before_response.py`.
TenantSession = Annotated[AsyncSession, Depends(tenant_session, scope="function")]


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


#: Committed before the response for the same reason as `TenantSession`. Registration is where
#: this was found: a 202 whose emailed link pointed at a token not yet committed.
UnscopedSession = Annotated[AsyncSession, Depends(unscoped_session, scope="function")]


#: The refusal a malformed, wildcard, or stale precondition all share. One message rather
#: than three, because the user's next action is the same in every case — re-read the row —
#: and three wordings would be three chances to describe a race in a way that sounds like a
#: validation error.
_STALE_PRECONDITION = (
    "This target changed since you loaded it. Reload to see the current state, then try again."
)


def if_match_version(request: Request) -> int:
    """T112 — the precondition every target mutation carries (FR-034, research R10).

    **Judged here, before any tenant table is read.** The header is a property of the
    request rather than of the resource, so a missing one answers `428` identically for a
    target that exists, one that does not, and one belonging to somebody else — which is
    what keeps this check from becoming an existence oracle. The scoping underneath is
    unaffected: `tests/security/test_cross_tenant.py` sends a plausible version precisely
    so its 404s are about who is asking rather than about this line.

    Three inputs are refused as `version_conflict` rather than as a bad request, and they
    are the same refusal for one reason: none of them can be the current version, so each
    one *is* a failed precondition.

    * **`*`** would be RFC 9110's "if the resource exists at all", and honouring it would
      publish a way for any client to opt out of FR-034. A requirement that concurrent
      modification be detected cannot have a documented wildcard that detects nothing.
    * **Anything unparseable** — including a weak validator like `W/"3"`, which RFC 9110
      forbids for `If-Match` anyway. Ignoring it would turn a typo in a header into a
      silent last-write-wins, which is the exact failure this guard exists to prevent.
    * **A version that is simply not the current one**, which the service decides, because
      only it has the row.

    Quotes are stripped first. `If-Match` is an entity-tag field and entity-tags are
    quoted, so a client written against HTTP rather than against this contract sends
    `"3"` — refusing the correct spelling would be a refusal of the more careful client.
    """
    raw = request.headers.get("If-Match")
    if raw is None:
        raise PreconditionRequiredError(
            "This change needs the version you are editing. Reload the target and try again.",
        )

    candidate = raw.strip()
    if len(candidate) >= 2 and candidate.startswith('"') and candidate.endswith('"'):
        candidate = candidate[1:-1]
    if not (candidate.isascii() and candidate.isdigit()):
        log.info("if_match_unusable", supplied=candidate[:16])
        raise ConflictError(_STALE_PRECONDITION, rule="version_conflict")
    return int(candidate)


IfMatchVersion = Annotated[int, Depends(if_match_version)]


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
