"""T038 — the target operations (FR-001 to FR-008).

Mounted at `/api/v1` with full paths, rather than under the project prefix: this module
also serves `/attestation-statement`, which belongs to targets by subject and to no project
by URL. A separate module from `projects.py` rather than more handlers in it — the two
resources have different services, different rules, and different specs.

Tenant scoping is `TenantSession` binding `app.current_org_id` for the transaction, exactly
as the project routes do. A target under another organization's project is **not found**,
never forbidden — a 403 confirms the identifier is real (FR-012).
"""

from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import APIRouter, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, TenantSession, UserAgent
from src.core.config import get_settings
from src.models.target import Target
from src.repositories.base import OrganizationContext
from src.repositories.target import canonical_value
from src.schemas.target import (
    AttestationStatementResponse,
    TargetCreateRequest,
    TargetResponse,
)
from src.services.targets.lifecycle import TargetService, scan_eligible

log = structlog.get_logger(__name__)

router = APIRouter(tags=["targets"])


def _service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> TargetService:
    return TargetService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=ua,
    )


def _render(target: Target) -> TargetResponse:
    return TargetResponse(
        id=target.id,
        project_id=target.project_id,
        kind=target.kind.value,
        value=canonical_value(
            target.kind,
            normalized=target.normalized_value,
            address=target.address,
            network=target.network,
        ),
        status=target.status.value,
        # Null by construction in this phase: an attestation is never a basis (FR-046),
        # and nothing else can supply one until US3 verifies ownership or US4 attaches a
        # grant. Both stories populate this, each with the rows that prove it.
        authorization_basis=None,
        scan_eligible=scan_eligible(target),
        # No exclusion can exist before US5 builds the endpoint that creates one.
        exclusion_count=0,
        labels=list(target.labels),
        version=target.version,
        created_at=target.created_at,
        updated_at=target.updated_at,
    )


@router.get(
    "/attestation-statement",
    response_model=AttestationStatementResponse,
    summary="The authorization statement a user must affirm",
)
async def attestation_statement(principal: CurrentPrincipal) -> AttestationStatementResponse:
    """One source for the wording, because FR-002 stores it verbatim *as shown*.

    A client carrying its own copy would drift from the deployed setting on the first
    wording change, and nothing could detect it: the stored text would still be right, and
    only the claim about what the user read would be false. Authenticated like every other
    versioned route — the statement is not a secret, but an anonymous surface is one more
    thing to defend for no gain.
    """
    settings = get_settings()
    return AttestationStatementResponse(
        text=settings.attestation_statement_text,
        version=settings.attestation_statement_version,
    )


@router.post(
    "/projects/{project_id}/targets",
    status_code=status.HTTP_201_CREATED,
    response_model=TargetResponse,
    summary="Add a target",
)
async def create_target(
    project_id: UUID,
    payload: TargetCreateRequest,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> TargetResponse:
    """Create a target under an explicit, recorded authorization claim (FR-002).

    The attestation arrives optional at the boundary and required here — see
    `schemas/target.py`. An absent one and an unaffirmed one are the same refusal, because
    to a user they are the same mistake.
    """
    attestation = payload.attestation
    target = await _service(session, principal, ip, ua).create(
        project_id=project_id,
        kind=payload.kind,
        raw_value=payload.value,
        attestation_affirmed=attestation is not None and attestation.affirmed,
        attestation_statement_version=(
            attestation.statement_version if attestation is not None else None
        ),
        note=payload.note,
        labels=payload.labels,
    )
    response.headers["Location"] = f"/api/v1/projects/{project_id}/targets/{target.id}"
    return _render(target)
