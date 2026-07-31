"""T095 — the seven project operations (FR-016 to FR-021).

Every route is tenant-scoped through `TenantSession`, which binds
`app.current_org_id` for the transaction, and every lookup goes through
`ProjectRepository`. A project belonging to another organization is therefore not
"forbidden" — it is *not found*, and that is the response the caller gets (FR-012). A 403
would confirm the identifier is real and hand an attacker an enumeration oracle.

`DELETE` carries a request body, which is unusual but deliberate: FR-020 requires the
user to reproduce the project name, and a body is the only place to put it that does not
end up in a URL, an access log, and a browser history.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, TenantSession, UserAgent
from src.api.pagination import Cursor, Page, normalize_limit
from src.models.project import Project
from src.repositories.base import OrganizationContext
from src.schemas.project import (
    ProjectActor,
    ProjectCreateRequest,
    ProjectDeleteRequest,
    ProjectResponse,
    ProjectUpdateRequest,
)
from src.services.projects import ProjectService

log = structlog.get_logger(__name__)

# No prefix here: `main._include_v1_routers` mounts this module at `/api/v1/projects`.
router = APIRouter(tags=["projects"])


def _service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> ProjectService:
    return ProjectService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=ua,
    )


def _render(project: Project) -> ProjectResponse:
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


@router.get("", response_model=Page[ProjectResponse], summary="List projects")
async def list_projects(
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
    status_filter: Annotated[
        Literal["active", "archived", "all"], Query(alias="status")
    ] = "active",
    q: Annotated[str | None, Query(max_length=64)] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> Page[ProjectResponse]:
    """Active projects by default; archived only when asked for (FR-019).

    One row beyond the page is fetched to decide whether a next cursor exists — cheaper
    and more accurate than a second `COUNT`, which can disagree with the page it
    describes under concurrent writes.
    """
    page_size = normalize_limit(limit)
    decoded = Cursor.decode(cursor) if cursor else None

    rows = await _service(session, principal, ip, ua).list_page(
        status=status_filter,
        search=q,
        limit=page_size + 1,
        cursor=(decoded.occurred_at, decoded.row_id) if decoded else None,
    )

    has_more = len(rows) > page_size
    visible = rows[:page_size]
    next_cursor = (
        Cursor(occurred_at=visible[-1].updated_at, row_id=visible[-1].id).encode()
        if has_more and visible
        else None
    )
    return Page(items=[_render(p) for p in visible], next_cursor=next_cursor)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ProjectResponse,
    summary="Create a project",
)
async def create_project(
    payload: ProjectCreateRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ProjectResponse:
    project = await _service(session, principal, ip, ua).create(
        name=payload.name, description=payload.description
    )
    return _render(project)


@router.get("/{project_id}", response_model=ProjectResponse, summary="Get a project")
async def get_project(
    project_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ProjectResponse:
    return _render(await _service(session, principal, ip, ua).get(project_id))


@router.patch(
    "/{project_id}", response_model=ProjectResponse, summary="Rename or re-describe a project"
)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdateRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ProjectResponse:
    project = await _service(session, principal, ip, ua).update(
        project_id,
        name=payload.name,
        description=payload.description,
        # Distinguishes "clear the description" from "leave it alone" — both arrive as
        # `None` on the model, and only the field set tells them apart.
        touch_description="description" in payload.model_fields_set,
    )
    return _render(project)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a project permanently",
)
async def delete_project(
    project_id: UUID,
    payload: ProjectDeleteRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> Response:
    await _service(session, principal, ip, ua).delete(project_id, confirm_name=payload.confirm_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/archive", response_model=ProjectResponse, summary="Archive a project")
async def archive_project(
    project_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ProjectResponse:
    return _render(await _service(session, principal, ip, ua).archive(project_id))


@router.post(
    "/{project_id}/restore",
    response_model=ProjectResponse,
    summary="Restore an archived project",
)
async def restore_project(
    project_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ProjectResponse:
    return _render(await _service(session, principal, ip, ua).restore(project_id))
