"""T039, T076 — a scan as the API renders it, shared by the scan routes and the dashboard.

Here rather than in `api/v1/scans.py` because the dashboard service renders scans too,
and a service importing from a route module would invert the layering every other
service keeps.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.scan import Scan
from src.models.user import User
from src.repositories.base import OrganizationContext
from src.schemas.scan import ScanBasisResponse, ScanResponse, UserRef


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
        profile=scan.profile,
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


async def render_scans(
    session: AsyncSession, context: OrganizationContext, scans: Sequence[Scan]
) -> list[ScanResponse]:
    """A page of scans, with every user it names read in one query rather than one each."""
    users = await user_refs(
        session,
        context,
        [user for scan in scans for user in (scan.created_by_user_id, scan.cancelled_by_user_id)],
    )
    return [render_scan(scan, users) for scan in scans]
