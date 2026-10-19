"""T104 — the workspace summary (FR-022, FR-023). The scans panel is Spec 004 T076.

**This service owns no table.** It is a read model over `projects`, `scans` and
`audit_entries`,
which is why there is no `0006` migration and no dashboard entity in `data-model.md`.
Confirmed at the Phase 5 plan gate: if something here starts wanting a table, the design
has drifted.

Everything it reads, it reads through code that already enforces the tenant boundary —
`ProjectRepository` and `ScanRepository` require an `OrganizationContext` to construct, and
`AuditService.list_for_user` runs under the same RLS-scoped session. There is no query
written here, so there is no new place for a forgotten tenant predicate to hide. That is
deliberate: an aggregate is the one shape where a missing filter leaks a *number* rather
than a row, and a number slips past the generated cross-tenant matrix (see T101).

Three queries, not four: two `count(*)` and one indexed page for projects, plus the
audit read. `total` is derived by addition rather than a third count — the two statuses
partition the table by a `CHECK` constraint, so a separate query could only ever
disagree with them, and disagreeing counts on a dashboard are worse than slightly stale
ones. The scans panel adds four reads of its own: the five newest, the active count,
and the 30-day Blocked and Failed counts, kept apart (FR-031).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.project import Project, ProjectStatus
from src.models.scan import ScanState
from src.repositories.base import OrganizationContext
from src.repositories.project import ProjectRepository
from src.repositories.scan import ScanRepository
from src.schemas.dashboard import (
    FINDINGS_AVAILABLE_IN,
    DashboardSummary,
    ProjectsPanel,
    ScansPanel,
    SecurityActivityEntry,
    UnavailablePanel,
)
from src.schemas.project import ProjectActor, ProjectResponse
from src.services.audit import AuditService
from src.services.scans.views import render_scans

log = structlog.get_logger(__name__)

#: `maxItems` in the contract. A summary, not a listing — `GET /projects` is the
#: paginated surface, and duplicating pagination here would give the user two
#: differently-ordered views of the same data.
RECENT_PROJECT_LIMIT = 5
RECENT_ACTIVITY_LIMIT = 10
RECENT_SCAN_LIMIT = 5
#: FR-031's window for the Blocked and Failed counts.
SCAN_OUTCOME_WINDOW = timedelta(days=30)


class DashboardService:
    def __init__(
        self,
        session: AsyncSession,
        context: OrganizationContext,
        *,
        actor_user_id: UUID,
    ) -> None:
        self._db = session
        self._context = context
        self._projects = ProjectRepository(session, context)
        self._scans = ScanRepository(session, context)
        self._audit = AuditService(session)
        self._actor = actor_user_id

    async def summary(self) -> DashboardSummary:
        active = await self._projects.count(Project.status == ProjectStatus.ACTIVE)
        archived = await self._projects.count(Project.status == ProjectStatus.ARCHIVED)

        recent = await self._projects.list_page(status="active", limit=RECENT_PROJECT_LIMIT)

        # Scoped to the acting user, not merely the organization. The panel is headed
        # "your recent activity", and in a multi-user organization another member's
        # sign-ins are not this user's to read (US4 scenario 5 asserts the same rule on
        # the endpoint US4 adds).
        activity = await self._audit.list_for_user(user_id=self._actor, limit=RECENT_ACTIVITY_LIMIT)

        return DashboardSummary(
            projects=ProjectsPanel(
                total=active + archived,
                active=active,
                archived=archived,
                recent=[_render_project(p) for p in recent],
            ),
            recent_activity=[
                SecurityActivityEntry(
                    id=entry.id,
                    action=entry.action.value,
                    outcome=entry.outcome.value,
                    occurred_at=entry.occurred_at,
                )
                for entry in activity
            ],
            scans=await self._scans_panel(),
            # No counts. See `UnavailablePanel` — a zero here would read as
            # "we looked and found none", which is false rather than merely incomplete.
            findings=UnavailablePanel(available_in=FINDINGS_AVAILABLE_IN),
        )

    async def _scans_panel(self) -> ScansPanel:
        since = datetime.now(UTC) - SCAN_OUTCOME_WINDOW
        recent = await self._scans.recent(RECENT_SCAN_LIMIT)
        return ScansPanel(
            active_count=await self._scans.count_active(),
            recent=await render_scans(self._db, self._context, recent),
            blocked_count_30d=await self._scans.count_ended_since(ScanState.BLOCKED, since),
            failed_count_30d=await self._scans.count_ended_since(ScanState.FAILED, since),
        )


def _render_project(project: Project) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        status=project.status.value,
        archived_at=project.archived_at,
        created_by=ProjectActor(id=project.created_by_user_id),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )
