"""T105 — the workspace summary endpoint (FR-022).

One operation. Mounted by `main._include_v1_routers` at `/api/v1/dashboard`, so the path
here is `/summary`.

Read-only, and therefore **writes no audit entry**. Worth stating, because every other
router in this package audits: CR-Audit lists the security-relevant *actions*, and
loading one's own dashboard is not one of them. Auditing it would add a row per page view
to an append-only table that nothing prunes, and bury the sixteen actions an incident
responder actually searches for under thousands of reads.

Tenant-scoped through `TenantSession`, which binds `app.current_org_id` for the
transaction, exactly as the project routes are.
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter

from src.api.dependencies import CurrentPrincipal, TenantSession
from src.repositories.base import OrganizationContext
from src.schemas.dashboard import DashboardSummary
from src.services.dashboard import DashboardService

log = structlog.get_logger(__name__)

# No prefix here: `main._include_v1_routers` mounts this module at `/api/v1/dashboard`.
router = APIRouter(tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary, summary="Workspace summary")
async def summary(
    session: TenantSession,
    principal: CurrentPrincipal,
) -> DashboardSummary:
    service = DashboardService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
    )
    return await service.summary()
