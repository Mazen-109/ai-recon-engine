"""T075, T076 — the scan history listings (US5, FR-029).

The owner is resolved before anything is listed, for the reason `TargetService.list_page`
gives: a project or target of another organization must be **not found**, and an empty
page instead would confirm the id is real while looking harmless.

A **retired** target's history is still readable. Retirement takes a target out of scope
for new scans, not out of the record of what was scanned while it was in scope.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import NotFoundError
from src.models.scan import Scan, ScanState
from src.repositories.base import OrganizationContext
from src.repositories.project import ProjectRepository
from src.repositories.scan import ScanRepository
from src.repositories.target import TargetRepository


class ScanHistory:
    def __init__(self, session: AsyncSession, context: OrganizationContext) -> None:
        self._scans = ScanRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._targets = TargetRepository(session, context)

    async def for_target(
        self,
        project_id: UUID,
        target_id: UUID,
        *,
        states: Sequence[ScanState] | None,
        limit: int,
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
    ) -> list[Scan]:
        await self._require_project(project_id)
        target = await self._targets.get(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError("That target does not exist.")
        return await self._scans.list_for_target(
            target_id,
            states=states,
            limit=limit,
            cursor_created_at=cursor_created_at,
            cursor_id=cursor_id,
        )

    async def for_project(
        self,
        project_id: UUID,
        *,
        states: Sequence[ScanState] | None,
        limit: int,
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
    ) -> list[Scan]:
        await self._require_project(project_id)
        return await self._scans.list_for_project(
            project_id,
            states=states,
            limit=limit,
            cursor_created_at=cursor_created_at,
            cursor_id=cursor_id,
        )

    async def _require_project(self, project_id: UUID) -> None:
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")
