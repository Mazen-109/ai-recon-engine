"""T086 — the authorization-grant operations (FR-038 to FR-045).

Mounted at `/api/v1` and addressed as `/authorization-grants`, **not** under a project.
That is the resource's defining property rather than a URL preference: one bug bounty
program's scope routinely covers targets in several projects, and a grant filed under one
of them would be invisible from the others and duplicated into each — which is how a
tenant ends up with four copies of one engagement and no way to revoke it once.

`DELETE` is **revocation**. There is no hard delete of a grant with attachments —
`ON DELETE RESTRICT` on `targets.authorization_grant_id` makes that structural — and
revocation is the operation a user actually wants: the record of what authorized traffic
already sent has to survive the engagement ending (FR-041).

The attach and detach routes are **not here**, though they carry the `grants` tag. They
are addressed under a project and a target, they answer with `TargetDetail`, and their
rendering is `targets.py`'s. A route whose response model lives in another module is a
route that produces an import cycle or a second copy of the renderer, and the second copy
is how two surfaces start disagreeing about what a target's basis is.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, TenantSession, UserAgent
from src.api.pagination import Cursor, Page, normalize_limit
from src.api.v1.targets import render_exclusion
from src.models.authorization_grant import AuthorizationGrant
from src.models.target_exclusion import TargetExclusion
from src.repositories.base import OrganizationContext
from src.repositories.exclusion import ExclusionRepository
from src.schemas.exclusion import ExclusionCreateRequest, ExclusionListResponse
from src.schemas.grant import (
    EvidenceResponse,
    GrantAmendRequest,
    GrantAmendResponse,
    GrantCreateRequest,
    GrantDetailResponse,
    GrantResponse,
    ScopeEntryResponse,
)
from src.schemas.target import ExclusionResponse
from src.services.targets.exclusions import ExclusionService
from src.services.targets.grants import GrantService, GrantView

log = structlog.get_logger(__name__)

router = APIRouter(tags=["grants"])


def _service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> GrantService:
    return GrantService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=ua,
    )


def _exclusion_service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> ExclusionService:
    return ExclusionService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=ua,
    )


def _exclusions(session: TenantSession, principal: CurrentPrincipal) -> ExclusionRepository:
    """The repository for the read paths, as `targets.py` does for the same reason."""
    return ExclusionRepository(
        session, OrganizationContext(organization_id=principal.organization_id)
    )


def _base(grant: AuthorizationGrant, *, scope_count: int, attached: int) -> dict[str, object]:
    return {
        "id": grant.id,
        "kind": grant.kind.value,
        "name": grant.name,
        "evidence": EvidenceResponse(kind=grant.evidence_kind.value, ref=grant.evidence_ref),
        "scope_statement": grant.scope_statement,
        "effective_from": grant.effective_from,
        "expires_at": grant.expires_at,
        "revoked_at": grant.revoked_at,
        # Derived on every read. The one field here that must never become a column.
        "state": grant.state.value,
        "scope_count": scope_count,
        "attached_target_count": attached,
    }


def _render(view: GrantView, *, scope_count: int | None = None) -> GrantResponse:
    return GrantResponse(
        **_base(
            view.grant,
            scope_count=view.scope_count if scope_count is None else scope_count,
            attached=view.attached_target_count,
        )
    )


def _render_detail(
    view: GrantView, exclusions: list[TargetExclusion] | None = None
) -> GrantDetailResponse:
    return GrantDetailResponse(
        **_base(view.grant, scope_count=view.scope_count, attached=view.attached_target_count),
        scope=[
            ScopeEntryResponse(id=entry.id, kind=entry.kind.value, value=entry.value)
            for entry in view.scope
        ],
        # The program's published out-of-scope list (FR-043), rendered by `targets.py`'s
        # renderer rather than a second copy of it.
        exclusions=[render_exclusion(row) for row in exclusions or []],
    )


@router.get(
    "/authorization-grants",
    response_model=Page[GrantResponse],
    summary="List authorization grants",
)
async def list_grants(
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
    state: Annotated[Literal["live", "expired", "revoked", "all"], Query()] = "live",
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> Page[GrantResponse]:
    """Live grants by default, newest first.

    **The default is `live` rather than `all`**, and it is the same judgment FR-031 makes
    about retired targets: the list answers "what authorizes us right now", and an
    expired engagement from two years ago is history rather than inventory. The other
    three values are one query parameter away, so nothing is hidden — only ordered by how
    often it is the question.

    `total_count` stays null for the reason the target list gives: a count taken in a
    second query describes a different instant from the page beside it.
    """
    page_size = normalize_limit(limit)
    decoded = Cursor.decode(cursor) if cursor else None

    views, scope_counts = await _service(session, principal, ip, ua).list_page(
        state=state,
        limit=page_size + 1,
        cursor_key=decoded.occurred_at if decoded is not None else None,
        cursor_id=decoded.row_id if decoded is not None else None,
    )

    has_more = len(views) > page_size
    visible = views[:page_size]
    next_cursor = (
        Cursor(occurred_at=visible[-1].grant.created_at, row_id=visible[-1].grant.id).encode()
        if has_more and visible
        else None
    )
    return Page(
        items=[_render(view, scope_count=scope_counts.get(view.grant.id, 0)) for view in visible],
        next_cursor=next_cursor,
    )


@router.post(
    "/authorization-grants",
    status_code=status.HTTP_201_CREATED,
    response_model=GrantResponse,
    summary="Record an authorization grant",
)
async def record_grant(
    payload: GrantCreateRequest,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> GrantResponse:
    """Record an external right to test assets this tenant does not control (FR-038).

    The evidence object arrives optional at the boundary and required in the service, so
    an absent one and an empty `ref` produce the same named refusal — to a user they are
    the same mistake, and `grant_evidence_missing` is the sentence that names the field
    they have to fill in.
    """
    view = await _service(session, principal, ip, ua).record(
        kind=payload.kind,
        name=payload.name,
        evidence_kind=payload.evidence.kind if payload.evidence is not None else "url",
        evidence_ref=payload.evidence.ref if payload.evidence is not None else "",
        scope=payload.scope,
        scope_statement=payload.scope_statement,
        effective_from=payload.effective_from,
        expires_at=payload.expires_at,
    )
    response.headers["Location"] = f"/api/v1/authorization-grants/{view.grant.id}"
    return _render(view)


@router.get(
    "/authorization-grants/{grant_id}",
    response_model=GrantDetailResponse,
    summary="Get a grant",
)
async def get_grant(
    grant_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> GrantDetailResponse:
    """One grant, with the scope that is actually enforced beside the statement that is not."""
    view = await _service(session, principal, ip, ua).get_detail(grant_id)
    return _render_detail(view, await _exclusions(session, principal).for_grant(grant_id))


@router.patch(
    "/authorization-grants/{grant_id}",
    response_model=GrantAmendResponse,
    summary="Amend a grant",
)
async def amend_grant(
    grant_id: UUID,
    payload: GrantAmendRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> GrantAmendResponse:
    """Amend, and report what the amendment orphaned (T088).

    A narrowed scope takes effect at commit with no target row changing, so the response
    is the only place a user will ever be told which of their attachments just stopped
    authorizing anything.
    """
    view = await _service(session, principal, ip, ua).amend(
        grant_id,
        name=payload.name,
        scope=payload.scope,
        scope_statement=payload.scope_statement,
        scope_statement_set="scope_statement" in payload.model_fields_set,
        expires_at=payload.expires_at,
    )
    # Read after the amendment, not before: narrowing a scope can leave an exclusion
    # outside it, and the response has to show the set as it now stands.
    carved = await _exclusions(session, principal).for_grant(grant_id)
    return GrantAmendResponse(
        **_render_detail(view, carved).model_dump(),
        orphaned_target_ids=view.orphaned_target_ids,
    )


@router.delete(
    "/authorization-grants/{grant_id}",
    response_model=GrantResponse,
    summary="Revoke a grant",
)
async def revoke_grant(
    grant_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> GrantResponse:
    """Withdraw the authorization. **Not a deletion**, and `200` rather than `204`.

    The body is the point: the caller needs to see `state: "revoked"` and the count of
    targets that just lost their basis. A `204` would be the conventional answer for
    `DELETE` and would make a client re-fetch to discover what its own request did.
    """
    return _render(await _service(session, principal, ip, ua).revoke(grant_id))


# ── T100 — the program's published out-of-scope list (FR-043) ────────────────────────
#
# The grant-side three, and they were absent from the contract until the scope was
# reconciled. They are not a mirror of the target-side three for symmetry's sake: one
# grant covers targets in several projects, and an out-of-scope list transcribed onto each
# of them is a list that drifts the moment the program edits it.


@router.get(
    "/authorization-grants/{grant_id}/exclusions",
    response_model=ExclusionListResponse,
    tags=["exclusions"],
    summary="List a grant's exclusions",
)
async def list_grant_exclusions(
    grant_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ExclusionListResponse:
    rows = await _exclusion_service(session, principal, ip, ua).list_for_grant(grant_id)
    return ExclusionListResponse(items=[render_exclusion(row) for row in rows])


@router.post(
    "/authorization-grants/{grant_id}/exclusions",
    status_code=status.HTTP_201_CREATED,
    response_model=ExclusionResponse,
    tags=["exclusions"],
    summary="Exclude a host, address, or subnet from a grant",
)
async def add_grant_exclusion(
    grant_id: UUID,
    payload: ExclusionCreateRequest,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ExclusionResponse:
    """Carve a host out of what this grant declares.

    Precedence is identical to a target exclusion's — absolute, organization-wide,
    independent of creation order (FR-013) — and it beats the grant's own scope. Refused
    with `exclusion_outside_grant_scope` when the value falls outside that scope entirely,
    the grant-side counterpart of `exclusion_outside_target` (FR-014).
    """
    exclusion = await _exclusion_service(session, principal, ip, ua).add_to_grant(
        grant_id, payload.value
    )
    response.headers["Location"] = (
        f"/api/v1/authorization-grants/{grant_id}/exclusions/{exclusion.id}"
    )
    return render_exclusion(exclusion)


@router.delete(
    "/authorization-grants/{grant_id}/exclusions/{exclusion_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["exclusions"],
    summary="Remove a grant exclusion",
)
async def remove_grant_exclusion(
    grant_id: UUID,
    exclusion_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> None:
    """Every host it was suppressing becomes eligible again, if the scope still covers it."""
    await _exclusion_service(session, principal, ip, ua).remove_from_grant(grant_id, exclusion_id)
