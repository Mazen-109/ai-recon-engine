"""T094 — project lifecycle (FR-016 to FR-021).

Two things are worth reading before changing anything here.

**The database arbitrates name collisions, not this module.** Every mutation checks for a
duplicate first, because that produces a clean 409 with a useful message. But the check
is advisory: two concurrent requests can both pass it. The partial unique index is what
actually guarantees one winner, so every write also catches `IntegrityError` and converts
it to the same 409. Checking without catching would surface a raw integrity error as a
500 (spec Edge Cases — two browser tabs).

**Audit entries share this transaction.** These are successful actions, so research R5
applies in its original form: a rolled-back rename must leave no record of renaming. That
is the opposite of the failure-path treatment in `durable_tenant_transaction`, and the
distinction is deliberate — an entry shares the fate of a successful action and outlives a
failed one.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, ValidationFailedError
from src.core.ids import new_id
from src.core.security import utcnow
from src.models.audit_entry import AuditAction
from src.models.project import Project, ProjectStatus
from src.repositories.base import OrganizationContext
from src.repositories.project import ProjectRepository, normalize_name
from src.services.audit import AuditService
from src.services.scans.dispatch import stop_for_deletion

log = structlog.get_logger(__name__)

_DUPLICATE = "A project with that name already exists."


class ProjectService:
    def __init__(
        self,
        session: AsyncSession,
        context: OrganizationContext,
        *,
        actor_user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self._db = session
        self._repo = ProjectRepository(session, context)
        self._audit = AuditService(session)
        self._organization_id = context.organization_id
        self._actor = actor_user_id
        self._ip = ip_address
        self._ua = user_agent

    # ── reads ─────────────────────────────────────────────────────────────────

    async def get(self, project_id: UUID) -> Project:
        """Missing and belonging-to-another-tenant are the same answer (FR-012).

        RLS already scopes the query to this organization, so a row in another tenant
        simply is not found. Raising `NotFoundError` rather than `ForbiddenError` keeps
        the two indistinguishable — a 403 would confirm the identifier is real.
        """
        row = await self._repo.get(project_id)
        if row is None:
            raise NotFoundError("That project does not exist.")
        return row

    async def list_page(
        self,
        *,
        status: str,
        search: str | None,
        limit: int,
        cursor: tuple[datetime, UUID] | None,
    ) -> list[Project]:
        updated_at, row_id = cursor if cursor else (None, None)
        return await self._repo.list_page(
            status=status,
            search=search,
            limit=limit,
            cursor_updated_at=updated_at,
            cursor_id=row_id,
        )

    # ── writes ────────────────────────────────────────────────────────────────

    async def create(self, *, name: str, description: str | None) -> Project:
        if await self._repo.find_by_name(name) is not None:
            raise ConflictError(_DUPLICATE)

        project = Project(
            id=new_id(),
            organization_id=self._organization_id,
            name=name,
            description=description,
            status=ProjectStatus.ACTIVE,
            created_by_user_id=self._actor,
        )
        self._repo.add(project)
        await self._flush_or_conflict()

        await self._record(AuditAction.PROJECT_CREATED, project, {"project_name": project.name})
        return project

    async def update(
        self,
        project_id: UUID,
        *,
        name: str | None,
        description: str | None,
        touch_description: bool,
    ) -> Project:
        project = await self.get(project_id)
        previous_name = project.name
        renamed = name is not None and normalize_name(name) != normalize_name(previous_name)

        if name is not None:
            # `exclude_id` so renaming a project to its own name is not a self-conflict.
            if await self._repo.find_by_name(name, exclude_id=project.id) is not None:
                raise ConflictError(_DUPLICATE)
            project.name = name

        if touch_description:
            project.description = description

        await self._flush_or_conflict(project)

        if renamed or name is not None:
            await self._record(
                AuditAction.PROJECT_RENAMED,
                project,
                {"previous_name": previous_name, "project_name": project.name},
            )
        return project

    async def archive(self, project_id: UUID) -> Project:
        project = await self.get(project_id)
        if project.is_archived:
            # Idempotent: the caller wanted it archived and it is.
            return project

        project.status = ProjectStatus.ARCHIVED
        project.archived_at = utcnow()
        await self._flush_or_conflict(project)

        await self._record(AuditAction.PROJECT_ARCHIVED, project, {"project_name": project.name})
        return project

    async def restore(self, project_id: UUID) -> Project:
        project = await self.get(project_id)
        if not project.is_archived:
            return project

        # Archiving freed the name, so someone may have taken it in the meantime. The
        # user has two reasonable resolutions and only they can choose, so refuse rather
        # than renaming on their behalf.
        if await self._repo.find_by_name(project.name, exclude_id=project.id) is not None:
            raise ConflictError(
                "Another active project now uses that name. Rename it, then restore this one."
            )

        project.status = ProjectStatus.ACTIVE
        project.archived_at = None
        await self._flush_or_conflict(project)

        await self._record(AuditAction.PROJECT_RESTORED, project, {"project_name": project.name})
        return project

    async def delete(self, project_id: UUID, *, confirm_name: str) -> None:
        project = await self.get(project_id)

        # Compared on the trimmed form: the stored name is trimmed, so a user who
        # double-clicks the name and copies a trailing space would otherwise be told
        # their correct answer is wrong, with nothing visible to explain it.
        if confirm_name.strip() != project.name.strip():
            raise ValidationFailedError(
                "The name you typed does not match this project. Nothing was deleted.",
                error_code="confirmation_mismatch",
            )

        # Conditional delete so the database decides who won. Two tabs both pass the
        # lookup above; an ORM delete of an already-removed row succeeds silently, which
        # would tell both callers they deleted it (spec Edge Cases — two browser tabs).
        # Spec 004, FR-034 — every active scan in the project stops first; see the target
        # service's delete for why.
        await stop_for_deletion(
            self._db, OrganizationContext(self._organization_id), project_id=project.id
        )
        removed = await self._repo.delete_if_present(project.id)
        if not removed:
            raise NotFoundError("That project does not exist.")

        # Audited after the delete is known to have happened, but referencing the row it
        # removed — this entry is the only remaining evidence the project existed.
        await self._record(AuditAction.PROJECT_DELETED, project, {"project_name": project.name})
        await self._db.flush()

    # ── internals ─────────────────────────────────────────────────────────────

    async def _flush_or_conflict(self, refresh: Project | None = None) -> None:
        """Convert a unique-index violation into the same 409 the pre-check gives.

        The pre-check is advisory — two concurrent writers can both pass it. This is
        where the database's verdict is honoured, and it keeps a raw `IntegrityError`
        from reaching the caller as a 500 (FR-034).
        """
        try:
            await self._db.flush()
            if refresh is not None:
                # `updated_at` carries `onupdate=now()`, which SQLAlchemy resolves
                # server-side and then marks expired. Reading it to render the response
                # would lazy-load, and a lazy load inside async is a MissingGreenlet
                # crash rather than a slow query.
                await self._db.refresh(refresh)
        except IntegrityError as exc:
            cause = getattr(exc.orig, "__cause__", None)
            constraint = getattr(cause, "constraint_name", None)
            if constraint == "uq_projects_org_active_name" or (
                "uq_projects_org_active_name" in str(exc.orig)
            ):
                log.info("project_name_conflict_at_database")
                raise ConflictError(_DUPLICATE) from exc
            raise

    async def _record(
        self, action: AuditAction, project: Project, metadata: dict[str, str]
    ) -> None:
        await self._audit.record(
            action=action,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="project",
            resource_id=project.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata=metadata,
        )
