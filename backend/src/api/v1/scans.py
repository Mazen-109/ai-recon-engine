"""T039 — the scan operations (Spec 004 `contracts/openapi.yaml`).

Mounted at `/api/v1` with full paths, like the target routes: creation is addressed under
the target it scans, and everything after that by the scan's own id, which belongs to no
project by URL.

Tenant scoping is `TenantSession` binding `app.current_org_id` for the transaction. A scan
of another organization is **not found**, never forbidden (FR-012), and so is a target of
another organization named under one's own project — `ScanDispatcher` resolves the pair
together, so a foreign target id cannot be smuggled in beside a valid project id.

**`202` means committed and queued, not done** (FR-005). The `COMMIT` runs before the
response is sent (`TenantSession` is function-scoped), so a client that reads the scan
straight after the `202` finds it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import CurrentPrincipal, TenantSession
from src.api.errors import NotFoundError
from src.models.scan import Scan, ScanAttempt, ScanTransition
from src.models.user import User
from src.repositories.base import OrganizationContext
from src.repositories.scan import ScanRepository
from src.schemas.scan import (
    ScanAttemptResponse,
    ScanBasisResponse,
    ScanDetailResponse,
    ScanResponse,
    ScanTransitionResponse,
    UserRef,
)
from src.services.scans.dispatch import ScanDispatcher

router = APIRouter(tags=["scans"])

_NO_SCAN = "That scan does not exist."


def _context(principal: CurrentPrincipal) -> OrganizationContext:
    return OrganizationContext(organization_id=principal.organization_id)


async def user_refs(
    session: AsyncSession, context: OrganizationContext, user_ids: Iterable[UUID | None]
) -> dict[UUID, UserRef]:
    """Every user a page of scans names, in one query.

    The display name falls back to the address because `display_name` is optional, and a
    `UserRef` with an empty name would render a scan as started by nobody.
    """
    wanted = {user_id for user_id in user_ids if user_id is not None}
    if not wanted:
        return {}
    rows = await session.execute(
        select(User.id, User.display_name, User.email).where(
            User.organization_id == context.organization_id, User.id.in_(wanted)
        )
    )
    return {row.id: UserRef(id=row.id, display_name=row.display_name or row.email) for row in rows}


def _unknown(user_id: UUID) -> UserRef:
    return UserRef(id=user_id, display_name="Unknown user")


def render_scan(scan: Scan, users: dict[UUID, UserRef]) -> ScanResponse:
    return ScanResponse(
        id=scan.id,
        project_id=scan.project_id,
        target_id=scan.target_id,
        target_value=scan.target_value,
        state=scan.state,  # CHECK-constrained to the literal set
        reason=scan.reason,
        eligibility_reason=scan.eligibility_reason,
        basis=ScanBasisResponse(form=scan.basis, grant_id=scan.basis_grant_id),
        created_by=users.get(scan.created_by_user_id) or _unknown(scan.created_by_user_id),
        cancelled_by=(
            users.get(scan.cancelled_by_user_id) or _unknown(scan.cancelled_by_user_id)
            if scan.cancelled_by_user_id is not None
            else None
        ),
        retry_of_scan_id=scan.retry_of_scan_id,
        attempt_count=scan.attempt_count,
        correlation_id=scan.correlation_id,
        created_at=scan.created_at,
        started_at=scan.started_at,
        finished_at=scan.finished_at,
    )


def _render_transition(row: ScanTransition) -> ScanTransitionResponse:
    return ScanTransitionResponse(
        from_state=row.from_state,
        to_state=row.to_state,
        reason=row.reason,
        attempt=row.attempt,
        occurred_at=row.occurred_at,
    )


def _render_attempt(row: ScanAttempt) -> ScanAttemptResponse:
    return ScanAttemptResponse(
        number=row.number,
        started_at=row.started_at,
        ended_at=row.ended_at,
        outcome=row.outcome,
        error_code=row.error_code,
        resolved_addresses=[str(address) for address in row.resolved_addresses],
    )


@router.post(
    "/projects/{project_id}/targets/{target_id}/scans",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ScanResponse,
    summary="Start a scan of a target",
    responses={200: {"model": ScanResponse, "description": "Idempotency-Key matched"}},
)
async def create_scan(
    project_id: UUID,
    target_id: UUID,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> ScanResponse:
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).create_scan(
        project_id=project_id, target_id=target_id, idempotency_key=idempotency_key
    )
    scan = result.scan
    if not result.created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/api/v1/scans/{scan.id}"
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)


@router.get(
    "/scans/{scan_id}",
    response_model=ScanDetailResponse,
    summary="View a scan, its transitions and its attempts",
)
async def get_scan(
    scan_id: UUID, session: TenantSession, principal: CurrentPrincipal
) -> ScanDetailResponse:
    context = _context(principal)
    scans = ScanRepository(session, context)
    scan = await scans.get(scan_id)
    if scan is None:
        raise NotFoundError(_NO_SCAN)
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return ScanDetailResponse(
        **render_scan(scan, users).model_dump(),
        retried_by_scan_id=await scans.retried_by(scan.id),
        transitions=[_render_transition(row) for row in await scans.transitions_for(scan.id)],
        attempts=[_render_attempt(row) for row in await scans.attempts_for(scan.id)],
    )


@router.post(
    "/scans/{scan_id}/cancellation",
    response_model=ScanResponse,
    summary="Cancel a scan",
    responses={202: {"model": ScanResponse, "description": "Cancelling"}},
)
async def cancel_scan(
    scan_id: UUID, response: Response, session: TenantSession, principal: CurrentPrincipal
) -> ScanResponse:
    """`200` Cancelled at once (it was Queued); `202` Cancelling, a worker will stop it."""
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).cancel_scan(
        scan_id
    )
    if not result.finished:
        response.status_code = status.HTTP_202_ACCEPTED
    scan = result.scan
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)


@router.post(
    "/scans/{scan_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ScanResponse,
    summary="Retry a Failed or Blocked scan as a new linked scan",
)
async def retry_scan(
    scan_id: UUID,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> ScanResponse:
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).retry_scan(
        scan_id, idempotency_key=idempotency_key
    )
    scan = result.scan
    response.headers["Location"] = f"/api/v1/scans/{scan.id}"
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)
