"""T118 — the six account operations (FR-025 to FR-028).

Mounted by `main._include_v1_routers` at `/api/v1`, so the paths here are `/me/...`.

Every route is scoped to the **calling user**, not merely the calling organization. RLS
confines these tables to the tenant and stops there; Spec 001 puts one user in each
organization, so the difference is invisible today and becomes every colleague reading
each other's sessions and sign-in history the moment Spec 011 adds team members. The
`user_id` predicate lives in the service queries for that reason, and
`tests/security/test_session_isolation.py` and `test_activity_scoping.py` assert it
against a second user rather than a second tenant.

`DELETE /me/sessions/{id}` answers **404 for a session that is not the caller's**, never
403 — a 403 confirms the identifier is real and turns the endpoint into an oracle for
enumerating live sessions (FR-012).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, TenantSession, UserAgent
from src.api.errors import NotFoundError, UnauthenticatedError
from src.api.factor_errors import factor_errors
from src.api.pagination import Cursor, normalize_limit
from src.models.organization import Organization
from src.models.recovery_request import CancelledBy
from src.models.second_factor import FactorKind
from src.models.session import Session
from src.models.user import User
from src.schemas.account import (
    AccountUpdateRequest,
    CurrentUser,
    OrganizationSummary,
    PasswordChangeRequest,
    SecurityActivityPage,
    SessionList,
    SessionSummary,
)
from src.schemas.auth import SimpleMessage
from src.schemas.dashboard import SecurityActivityEntry
from src.schemas.factors import (
    CodeSent,
    EnrollmentRequest,
    FactorActivated,
    PendingEnrollmentResponse,
    ProofRequest,
    ReauthenticateRequest,
    RecoveryCodesResponse,
    SecondFactorOverview,
    SendCodeRequest,
)
from src.services.audit import AuditService
from src.services.factors import delayed_recovery
from src.services.factors.enrollment import EnrollmentService, Overview
from src.services.factors.reauthentication import ReauthenticationService
from src.services.profile import CurrentPasswordIncorrectError, ProfileService
from src.services.sessions import SessionService, describe_device

log = structlog.get_logger(__name__)

# No prefix here: `main._include_v1_routers` mounts this module at `/api/v1`.
router = APIRouter(tags=["account"])


def _service(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> ProfileService:
    return ProfileService(
        session,
        organization_id=principal.organization_id,
        actor_user_id=principal.user_id,
        session_id=principal.session_id,
        ip_address=ip,
        user_agent=ua,
    )


def _render_user(user: User, organization: Organization) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        status=user.status.value,
        timezone=user.timezone,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        organization=OrganizationSummary(
            id=organization.id, name=organization.name, slug=organization.slug
        ),
    )


def _render_session(row: Session, *, current_session_id: UUID) -> SessionSummary:
    return SessionSummary(
        id=row.id,
        is_current=row.id == current_session_id,
        device_description=describe_device(row.user_agent),
        # Coarse geolocation needs a provider this specification does not introduce.
        # Reported as unknown rather than derived from the raw IP, which would put a
        # network address on screen and call it a location.
        approximate_location=None,
        auth_factors=list(row.auth_factors),
        issued_at=row.issued_at,
        last_active_at=row.last_active_at,
        expires_at=row.expires_at,
    )


@router.get("/me", response_model=CurrentUser, summary="Get the current user")
async def get_me(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> CurrentUser:
    user, organization = await _service(session, principal, ip, ua).load()
    return _render_user(user, organization)


@router.patch("/me", response_model=CurrentUser, summary="Update display name or time zone")
async def update_me(
    payload: AccountUpdateRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> CurrentUser:
    user, organization = await _service(session, principal, ip, ua).update(
        display_name=payload.display_name,
        timezone=payload.timezone,
        fields_set=set(payload.model_fields_set),
    )
    return _render_user(user, organization)


@router.post("/me/password", response_model=SimpleMessage, summary="Change password")
async def change_password(
    payload: PasswordChangeRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> SimpleMessage:
    try:
        await _service(session, principal, ip, ua).change_password(
            current_password=payload.current_password,
            new_password=payload.new_password,
        )
    except CurrentPasswordIncorrectError as exc:
        # The failed attempt is already audited durably — this 401 rolls the request
        # transaction back, so a same-transaction write would have vanished with it.
        raise UnauthenticatedError(
            "That current password is incorrect.", error_code="invalid_credentials"
        ) from exc

    return SimpleMessage(message="Your password has been changed. Other sessions were signed out.")


@router.get("/me/sessions", response_model=SessionList, summary="List active sessions")
async def list_sessions(session: TenantSession, principal: CurrentPrincipal) -> SessionList:
    rows = await SessionService(session).list_active_for_user(principal.user_id)
    return SessionList(
        items=[_render_session(row, current_session_id=principal.session_id) for row in rows]
    )


@router.delete(
    "/me/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke one session",
)
async def revoke_session(
    session_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> Response:
    revoked = await _service(session, principal, ip, ua).revoke_session(session_id)
    if not revoked:
        # Not found, already revoked, or someone else's — one answer for all three.
        raise NotFoundError("That session does not exist.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/me/security-activity",
    response_model=SecurityActivityPage,
    summary="List recent security activity",
)
async def security_activity(
    session: TenantSession,
    principal: CurrentPrincipal,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> SecurityActivityPage:
    page_size = normalize_limit(limit)
    decoded = Cursor.decode(cursor) if cursor else None

    # One extra row decides whether there is a next page, without a second count query.
    rows = await AuditService(session).list_for_user(
        user_id=principal.user_id,
        limit=page_size + 1,
        cursor=(decoded.occurred_at, decoded.row_id) if decoded else None,
    )

    has_more = len(rows) > page_size
    page = rows[:page_size]
    next_cursor = (
        Cursor(occurred_at=page[-1].occurred_at, row_id=page[-1].id).encode()
        if has_more and page
        else None
    )

    return SecurityActivityPage(
        items=[
            SecurityActivityEntry(
                id=row.id,
                action=row.action.value,
                outcome=row.outcome.value,
                occurred_at=row.occurred_at,
            )
            for row in page
        ],
        next_cursor=next_cursor,
    )


# ── Spec 005 — second factors (contracts/openapi.yaml) ─────────────────────────


def _enrollment(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> EnrollmentService:
    return EnrollmentService(
        session,
        user_id=principal.user_id,
        organization_id=principal.organization_id,
        session_id=principal.session_id,
        ip_address=ip,
        user_agent=ua,
    )


def _render_overview(overview: Overview) -> SecondFactorOverview:
    return SecondFactorOverview.model_validate(
        {
            "factors": [
                {
                    "kind": f.kind,
                    "proved_at": f.proved_at,
                    "last_used_at": f.last_used_at,
                    "phone_last_digits": f.phone_last_digits,
                }
                for f in overview.factors
            ],
            "recovery_codes_remaining": overview.recovery_codes_remaining,
            "recovery": overview.recovery,
            "enrollable": overview.enrollable,
        }
    )


@router.post(
    "/me/reauthenticate",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Confirm the password and a second factor for this session",
)
async def reauthenticate(
    payload: ReauthenticateRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> Response:
    with factor_errors():
        await ReauthenticationService(
            session,
            user_id=principal.user_id,
            organization_id=principal.organization_id,
            session_id=principal.session_id,
            ip_address=ip,
            user_agent=ua,
        ).confirm(password=payload.password, method=payload.method, code=payload.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/me/reauthenticate/send",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=CodeSent,
    summary="Send a confirmation code by email or SMS",
)
async def send_reauthentication_code(
    payload: SendCodeRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> CodeSent:
    with factor_errors():
        sent = await ReauthenticationService(
            session,
            user_id=principal.user_id,
            organization_id=principal.organization_id,
            session_id=principal.session_id,
            ip_address=ip,
            user_agent=ua,
        ).send(payload.method)
    return CodeSent(expires_in=sent.expires_in, sends_remaining=sent.sends_remaining)


@router.delete(
    "/me/second-factors/{kind}",
    response_model=SecondFactorOverview,
    summary="Remove an active factor",
)
async def remove_second_factor(
    kind: FactorKind,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
    confirm_email_removal: Annotated[bool, Query()] = False,
) -> SecondFactorOverview:
    """Spec 005 FR-021, FR-038. Removing the last authenticator or SMS factor while email
    codes are on answers `409 email_would_be_alone` until repeated with the confirmation."""
    with factor_errors():
        overview = await _enrollment(session, principal, ip, ua).remove(
            kind, confirm_email_removal=confirm_email_removal
        )
    return _render_overview(overview)


@router.post(
    "/me/recovery-codes",
    status_code=status.HTTP_201_CREATED,
    response_model=RecoveryCodesResponse,
    summary="Replace every recovery code with a new set",
)
async def regenerate_recovery_codes(
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> RecoveryCodesResponse:
    with factor_errors():
        codes = await _enrollment(session, principal, ip, ua).regenerate_recovery_codes()
    return RecoveryCodesResponse(codes=codes)


@router.delete(
    "/me/recovery",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Cancel a pending delayed recovery from a signed-in session",
)
async def cancel_my_recovery(session: TenantSession, principal: CurrentPrincipal) -> Response:
    """Spec 005 FR-036: no recent confirmation needed, since it can only keep factors."""
    await delayed_recovery.cancel_for(session, principal.user_id, CancelledBy.SESSION)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/me/second-factors",
    response_model=SecondFactorOverview,
    summary="The signed-in user's factors, recovery codes and any pending recovery",
)
async def second_factor_overview(
    session: TenantSession, principal: CurrentPrincipal, ip: ClientIP, ua: UserAgent
) -> SecondFactorOverview:
    return _render_overview(await _enrollment(session, principal, ip, ua).overview())


@router.post(
    "/me/second-factors",
    status_code=status.HTTP_201_CREATED,
    response_model=PendingEnrollmentResponse,
    summary="Start enrolling a factor, or a replacement for an active one",
)
async def start_enrollment(
    payload: EnrollmentRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> PendingEnrollmentResponse:
    with factor_errors():
        pending = await _enrollment(session, principal, ip, ua).start(
            FactorKind(payload.kind), payload.phone
        )
    return PendingEnrollmentResponse.model_validate(pending, from_attributes=True)


@router.post(
    "/me/second-factors/{kind}/proof",
    response_model=FactorActivated,
    summary="Prove a pending enrollment and activate it",
)
async def prove_enrollment(
    kind: FactorKind,
    payload: ProofRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
    ip: ClientIP,
    ua: UserAgent,
) -> FactorActivated:
    with factor_errors():
        activation = await _enrollment(session, principal, ip, ua).prove(kind, payload.code)
    return FactorActivated(
        overview=_render_overview(activation.overview),
        sessions_ended=activation.sessions_ended,
        recovery_codes=activation.recovery_codes,
    )
