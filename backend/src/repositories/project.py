"""T093 — project data access, tenant-scoped by construction.

Every query starts from `TenantRepository._scoped()`, so there is no path to a project
row that does not carry the organization predicate. RLS is still the backstop; this is
the layer that makes the requirement visible in the signature.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, func, literal, select, tuple_
from sqlalchemy.engine import CursorResult

from src.models.project import Project, ProjectStatus
from src.repositories.base import TenantRepository


def normalize_name(name: str) -> str:
    """The comparison form used by the partial unique index.

    Must stay identical to `lower(btrim(name))` in migration 0005. If the two ever
    diverge, the application would allow a name the database then rejects — surfacing as
    an unexplained 500 on an operation the user was told was fine.
    """
    return name.strip().lower()


class ProjectRepository(TenantRepository[Project]):
    model = Project

    async def get_active(self, project_id: UUID) -> Project | None:
        row = await self.get(project_id)
        return row if row is not None and not row.is_archived else None

    async def archived_ids(self, project_ids: Sequence[UUID]) -> set[UUID]:
        """T113 — which of these projects are archived (FR-035, eligibility step 5).

        One query for a whole match set rather than one per matched target: the resolver
        runs per dispatched candidate, and a lookup inside its loop would be an N+1 on the
        hottest path in the product — a `MissingGreenlet` crash inside async rather than
        merely a slow answer.

        Returns the **archived** subset rather than a status map, because the caller has
        exactly one question and a map would let it ask a different one. Only the ids
        asked about come back, so an absent id means "not archived here", never "unknown".
        """
        if not project_ids:
            return set()
        stmt = self._scoped().where(
            Project.id.in_(list(project_ids)), Project.status == ProjectStatus.ARCHIVED
        )
        return {row.id for row in (await self._session.execute(stmt)).scalars().all()}

    async def find_by_name(
        self, name: str, *, active_only: bool = True, exclude_id: UUID | None = None
    ) -> Project | None:
        """Locate a name collision the way the unique index would see it.

        Checked in the application as well as the database so the common case returns a
        clean 409 instead of an integrity error. The database remains the arbiter — see
        the concurrent-create path in the service.
        """
        stmt = self._scoped().where(func.lower(func.btrim(Project.name)) == normalize_name(name))
        if active_only:
            stmt = stmt.where(Project.status == ProjectStatus.ACTIVE)
        if exclude_id is not None:
            stmt = stmt.where(Project.id != exclude_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_page(
        self,
        *,
        status: str = "active",
        search: str | None = None,
        limit: int = 25,
        cursor_updated_at: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[Project]:
        """Ordered `(updated_at DESC, id DESC)` — the index order, and stable.

        Ordering on `updated_at` alone is not stable: projects touched in the same
        transaction share a timestamp, so a page boundary falling between them can repeat
        or skip rows (FR-024). The id is the tiebreak.
        """
        stmt = self._scoped()
        if status != "all":
            stmt = stmt.where(Project.status == ProjectStatus(status))
        if search:
            stmt = stmt.where(Project.name.ilike(f"%{search.strip()}%"))
        if cursor_updated_at is not None and cursor_id is not None:
            # A row-value comparison, not two ANDed predicates: `tuple_()` emits
            # `(updated_at, id) < (:ts, :id)`, which is exactly the ordering the index
            # provides. Expressing it as `updated_at < :ts OR (updated_at = :ts AND
            # id < :id)` is equivalent but hides the correspondence, and it is the form
            # people get subtly wrong when they later add a third sort key.
            stmt = stmt.where(
                tuple_(Project.updated_at, Project.id)
                < tuple_(literal(cursor_updated_at), literal(cursor_id))
            )

        stmt = stmt.order_by(Project.updated_at.desc(), Project.id.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def delete_if_present(self, project_id: UUID) -> bool:
        """Delete by id, reporting whether this call was the one that removed it.

        Still tenant-scoped: the predicate carries `organization_id`, and RLS is the
        backstop. Returning a boolean lets the caller distinguish "I deleted it" from
        "it was already gone", which two concurrent tabs need and an ORM delete cannot
        express.
        """
        result = cast(
            "CursorResult[Any]",
            await self._session.execute(
                delete(Project).where(
                    Project.id == project_id,
                    Project.organization_id == self.organization_id,
                )
            ),
        )
        return bool(result.rowcount)

    async def count_by_status(self) -> dict[str, int]:
        """Used by the dashboard summary in US3."""
        stmt = (
            select(Project.status, func.count())
            .where(Project.organization_id == self.organization_id)
            .group_by(Project.status)
        )
        rows = (await self._session.execute(stmt)).all()
        return {str(status): int(count) for status, count in rows}
