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
from src.models.authorization_grant import AuthorizationGrant
from src.models.target import Target, TargetAttestation
from src.models.target_verification import VerificationMethod
from src.repositories.base import OrganizationContext
from src.repositories.grant import GrantRepository
from src.repositories.target import canonical_value, sort_key
from src.schemas.grant import AttachGrantRequest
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
from src.services.targets.grants import GrantService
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


def _grants(session: TenantSession, principal: CurrentPrincipal) -> GrantRepository:
    """The repository, not the service — these routes only *read* grants.

    Rendering a target's basis needs the grant's name, expiry and liveness and nothing
    else. Reaching for `GrantService` to get them would put the record/amend/revoke
    surface one attribute access away from a read path, which is the shape that ends with
    a list endpoint writing an audit entry.
    """
    return GrantRepository(session, OrganizationContext(organization_id=principal.organization_id))


def _grant_service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> GrantService:
    return GrantService(
        session,
        OrganizationContext(organization_id=principal.organization_id),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=ua,
    )


def _basis(target: Target, grant: AuthorizationGrant | None) -> AuthorizationBasis | None:
    """FR-044 — what authorizes this target, named on the row itself.

    **Null is the answer for everything creation can produce**, because an attestation is
    never a basis (FR-046). Two things can fill it in: a current ownership proof, and a
    grant that is live *now*.

    Ownership wins when both are present, and the tie-break is
    `ck_targets_verified_at_consistent`'s rather than a preference — a verified target
    cannot be written as `authorized` at all, so a row holding both has already been
    decided by the schema. It is also the right way round: an ownership proof is the
    stronger claim and does not end when somebody else's engagement does.

    The grant is asked for `is_live` rather than read off `target.status`, for the reason
    `eligibility.py` spells out about `has_current_verification`: a grant expires by time
    passing, nothing acts when it does, and a status column would keep reporting a basis
    that stopped existing months ago.
    """
    if target.has_current_verification:
        return AuthorizationBasis(form="ownership", expires_at=target.verification_expires_at)
    if grant is not None and grant.is_live:
        return AuthorizationBasis(
            form="grant", grant_id=grant.id, grant_name=grant.name, expires_at=grant.expires_at
        )
    return None


def _render(target: Target, grant: AuthorizationGrant | None = None) -> TargetResponse:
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
        authorization_basis=_basis(target, grant),
        scan_eligible=scan_eligible(target, grant),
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
    target: Target,
    attestation: TargetAttestation,
    attempts: list[CheckResult],
    grant: AuthorizationGrant | None = None,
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
        **_render(target, grant).model_dump(),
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

    # One query for the whole page's grants, never one per row. FR-044 puts the grant's
    # name on every row that has one, and a relationship traversal here would be a lazy
    # load inside async — a `MissingGreenlet` crash rather than the N+1 it looks like.
    grants = await _grants(session, principal).get_many(
        [target.authorization_grant_id for target in visible if target.authorization_grant_id]
    )
    return Page(
        items=[
            _render(target, grants.get(target.authorization_grant_id))
            if target.authorization_grant_id is not None
            else _render(target)
            for target in visible
        ],
        next_cursor=next_cursor,
    )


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
    return _render_detail(
        target, attestation, attempts, await _attached_grant(session, principal, target)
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


# ── T087 — the grant basis, attached to one target ───────────────────────────────────
#
# Tagged `grants` and served from this module, because the path is a target's and the
# response is a `TargetDetail`. See the note at the top of `api/v1/grants.py`.


async def _attached_grant(
    session: TenantSession, principal: CurrentPrincipal, target: Target
) -> AuthorizationGrant | None:
    if target.authorization_grant_id is None:
        return None
    return await _grants(session, principal).get(target.authorization_grant_id)


async def _detail_for(
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
    target: Target,
) -> TargetDetailResponse:
    """Re-read the target's detail after a write that changed its basis.

    The attestation and the attempt history are re-fetched rather than carried through
    the service, because both are what the *detail* response promises and neither is
    something an attach knows about. One extra read on a write path, in exchange for one
    renderer that every surface goes through.
    """
    _, attestation = await _service(session, principal, ip, ua).get_detail(
        project_id=target.project_id, target_id=target.id
    )
    attempts = await _verification(session, principal, ip, ua).recent_attempts(target.id)
    return _render_detail(
        target, attestation, attempts, await _attached_grant(session, principal, target)
    )


@router.put(
    "/projects/{project_id}/targets/{target_id}/authorization",
    response_model=TargetDetailResponse,
    summary="Attach a target to a grant",
)
async def attach_authorization(
    project_id: UUID,
    target_id: UUID,
    payload: AttachGrantRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> TargetDetailResponse:
    """Make a grant the basis of record for this target (FR-042).

    Refused with `outside_grant_scope` unless the target falls inside what the grant
    declares — which is the check that stops a grant being a checkbox with a date on it.
    A grant that is revoked or expired is refused too, and by two different names,
    because a user fixes those differently.

    **`If-Match` is documented on this route and not yet enforced.** The precondition
    machinery is T106's, and honouring the header on one route while the other five
    mutations ignore it would be worse than not honouring it anywhere: a client that saw
    a `428` here would reasonably conclude the whole resource is guarded.
    """
    target = await _grant_service(session, principal, ip, ua).attach(
        project_id=project_id, target_id=target_id, grant_id=payload.grant_id
    )
    return await _detail_for(session, principal, ip, ua, target)


@router.delete(
    "/projects/{project_id}/targets/{target_id}/authorization",
    response_model=TargetDetailResponse,
    summary="Detach a target from its grant",
)
async def detach_authorization(
    project_id: UUID,
    target_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> TargetDetailResponse:
    """Remove the grant basis. The target becomes scan-ineligible immediately.

    `200` with the target rather than `204`: the caller needs to see the status it landed
    in and that `authorization_basis` is now null, and a bodiless answer would make every
    client re-fetch to learn what its own request did.
    """
    target = await _grant_service(session, principal, ip, ua).detach(
        project_id=project_id, target_id=target_id
    )
    return await _detail_for(session, principal, ip, ua, target)
