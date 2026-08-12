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

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, TenantSession, UserAgent
from src.api.pagination import Page, SortCursor, normalize_limit
from src.core.config import get_settings
from src.models.target import Target, TargetAttestation
from src.models.target_verification import VerificationMethod
from src.repositories.base import OrganizationContext
from src.repositories.target import canonical_value, sort_key
from src.schemas.target import (
    AttestationActor,
    AttestationResponse,
    AttestationStatementResponse,
    AuthorizationBasis,
    ChallengeRequest,
    ChallengeResponse,
    TargetCreateRequest,
    TargetDetailResponse,
    TargetKindLiteral,
    TargetResponse,
    TargetStatusLiteral,
    VerificationResultResponse,
    VerificationState,
)
from src.services.targets.lifecycle import TargetService, scan_eligible
from src.services.targets.verification import CheckResult, VerificationService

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


def _verification(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> VerificationService:
    return VerificationService(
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
        # An attestation is never a basis (FR-046), so this stays null for everything
        # creation can produce. An ownership proof fills it in from T073; a live grant
        # will fill it in from US4 with `form="grant"` and the grant it names.
        authorization_basis=(
            AuthorizationBasis(form="ownership", expires_at=target.verification_expires_at)
            if target.has_current_verification
            else None
        ),
        scan_eligible=scan_eligible(target),
        # No exclusion can exist before US5 builds the endpoint that creates one.
        exclusion_count=0,
        labels=list(target.labels),
        version=target.version,
        created_at=target.created_at,
        updated_at=target.updated_at,
    )


def _render_result(result: CheckResult) -> VerificationResultResponse:
    return VerificationResultResponse(
        method=result.method.value,
        outcome=result.outcome.value,
        observed_evidence=result.observed_evidence,
        attempted_at=result.attempted_at,
        target_status=result.target_status.value if result.target_status is not None else None,
    )


def _render_detail(
    target: Target, attestation: TargetAttestation, attempts: list[CheckResult]
) -> TargetDetailResponse:
    """The list row, plus what FR-018 requires a reader to see without leaving the page.

    `statement_text` is the copy stored at creation, never the setting's current value:
    the record exists to be able to disagree with today's wording, and re-reading the
    setting would make every historical attestation agree with it.

    `verification` is null rather than an object of nulls — "not verified" and "verified at
    no time" are different facts, and the second is a claim about an attempt that never
    happened. **Attempts alone are enough to populate it**, not only a successful proof: a
    domain that has been checked four times and failed four times has a verification
    *state*, and it is the state its owner most needs to read.
    """
    return TargetDetailResponse(
        **_render(target).model_dump(),
        raw_value=target.raw_value,
        note=target.note,
        attestation=AttestationResponse(
            attested_by=AttestationActor(id=attestation.attested_by_user_id),
            attested_at=attestation.attested_at,
            statement_text=attestation.statement_text,
            statement_version=attestation.statement_version,
        ),
        verification=(
            VerificationState(
                verified_at=target.verified_at,
                expires_at=target.verification_expires_at,
                recent_attempts=[_render_result(attempt) for attempt in attempts],
            )
            if target.verified_at is not None or attempts
            else None
        ),
        # US5 builds the endpoint that creates one. An empty list rather than an omitted
        # key: a client cannot tell "none" from "this version does not report them".
        exclusions=[],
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


@router.get(
    "/projects/{project_id}/targets",
    response_model=Page[TargetResponse],
    summary="List a project's targets",
)
async def list_targets(
    project_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
    status_filter: Annotated[list[TargetStatusLiteral] | None, Query(alias="status")] = None,
    kind: Annotated[TargetKindLiteral | None, Query()] = None,
    label: Annotated[str | None, Query(max_length=32)] = None,
    sort: Annotated[Literal["value", "created_at"], Query()] = "created_at",
    order: Annotated[Literal["asc", "desc"], Query()] = "desc",
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> Page[TargetResponse]:
    """Everything but retired, newest first, unless asked otherwise (FR-016, FR-031).

    One row beyond the page is fetched to decide whether a next cursor exists — cheaper
    and more accurate than a second `COUNT`, which can disagree with the page it describes
    under concurrent writes.

    **`total_count` stays null**, and that is the same reasoning one step further: a count
    taken in a second query describes a different instant from the page beside it, and the
    contract makes the field nullable so a client can render its absence rather than be
    handed a number that is wrong in a way it cannot detect.
    """
    page_size = normalize_limit(limit)
    decoded = SortCursor.decode(cursor, sort=sort, order=order) if cursor else None
    # The key is text in the cursor and typed here, because the comparison it feeds is
    # against a timestamp column for one sort and a text expression for the other.
    cursor_key: str | datetime | None = None
    if decoded is not None:
        cursor_key = decoded.as_datetime() if sort == "created_at" else decoded.key

    rows = await _service(session, principal, ip, ua).list_page(
        project_id=project_id,
        statuses=list(status_filter) if status_filter else None,
        kind=kind,
        label=label,
        sort=sort,
        order=order,
        limit=page_size + 1,
        cursor_key=cursor_key,
        cursor_id=decoded.row_id if decoded is not None else None,
    )

    has_more = len(rows) > page_size
    visible = rows[:page_size]
    next_cursor = (
        SortCursor(
            sort=sort, order=order, key=sort_key(visible[-1], sort), row_id=visible[-1].id
        ).encode()
        if has_more and visible
        else None
    )
    return Page(items=[_render(target) for target in visible], next_cursor=next_cursor)


@router.get(
    "/projects/{project_id}/targets/{target_id}",
    response_model=TargetDetailResponse,
    summary="Get a target",
)
async def get_target(
    project_id: UUID,
    target_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> TargetDetailResponse:
    """One target, with the claim that admitted it and the state of its proof (FR-018)."""
    target, attestation = await _service(session, principal, ip, ua).get_detail(
        project_id=project_id, target_id=target_id
    )
    attempts = await _verification(session, principal, ip, ua).recent_attempts(target.id)
    return _render_detail(target, attestation, attempts)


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


@router.post(
    "/projects/{project_id}/targets/{target_id}/verification",
    status_code=status.HTTP_201_CREATED,
    response_model=ChallengeResponse,
    summary="Issue an ownership challenge",
)
async def issue_challenge(
    project_id: UUID,
    target_id: UUID,
    payload: ChallengeRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> ChallengeResponse:
    """Mint a challenge and hand back the exact record to publish (FR-021).

    `201` rather than `200`: a challenge is a resource with a lifetime and an identity,
    and this is the only response that will ever contain its token — a client that
    retried a `200` expecting idempotence would get a `409` and be right to be confused
    about which of the two records it should publish.
    """
    challenge = await _verification(session, principal, ip, ua).issue(
        project_id=project_id,
        target_id=target_id,
        method=VerificationMethod(payload.method),
    )
    return ChallengeResponse(
        id=challenge.id,
        method=challenge.method.value,
        expected_record=challenge.expected_record,
        record_name=challenge.record_name,
        expires_at=challenge.expires_at,
    )


@router.put(
    "/projects/{project_id}/targets/{target_id}/verification",
    response_model=VerificationResultResponse,
    summary="Check the published challenge",
)
async def check_challenge(
    project_id: UUID,
    target_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> VerificationResultResponse:
    """Run the lookup and report what it found (FR-022, FR-023).

    `PUT` rather than `POST` because the request carries no body and creates nothing the
    caller names — it asks for the challenge's state to be brought up to date against the
    world. Rate-limited per target and per organization; a refused check performs **no**
    outbound lookup and answers `429` with `Retry-After`, having still recorded the
    refusal.
    """
    result = await _verification(session, principal, ip, ua).check(
        project_id=project_id, target_id=target_id
    )
    return _render_result(result)
