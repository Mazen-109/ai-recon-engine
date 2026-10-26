"""T077 — the eight authentication operations.

Cross-cutting rules applied throughout:

* Registration, resend, and reset-request always return the same 202 body. Whether the
  address exists is decided *inside*, and only changes which email is sent (FR-006).
* The refresh token travels as an `HttpOnly`, `Secure`, `SameSite=Strict` cookie and
  never appears in a response body — a token readable by JavaScript is a token
  stealable by any XSS on the page.
* Registration, confirmation, resend, sign-in and reset use the unscoped session, because
  no principal exists yet to derive a tenant from. Each binds the tenant context itself
  before touching a row: registration to the organization id it is about to create, the
  others to the organization the pre-authentication lookup resolves for the address or
  token (an unresolved one binds nothing, and finds nothing).
  That binding is load-bearing, not a formality — `WITH CHECK` on a `FORCE`d table
  refuses an insert made with no context at all (the first real test run's bug #1), so
  an unscoped path that skipped it would fail, not see "zero rows".
"""

from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import APIRouter, Request, Response, status

from src.api.dependencies import ClientIP, CurrentPrincipal, UnscopedSession, UserAgent
from src.api.errors import RateLimitedError, UnauthenticatedError, ValidationFailedError
from src.api.factor_errors import PENDING_SIGN_IN_INVALID, factor_errors
from src.core import metrics
from src.core.config import get_settings
from src.core.db import durable_tenant_transaction, set_org_context
from src.core.ids import new_id
from src.core.rate_limit import get_throttle
from src.core.revocation import get_revocation_cache
from src.core.security import organization_from_tenant_token
from src.models.audit_entry import AuditAction
from src.models.one_time_token import TokenPurpose
from src.models.outbound_message import MessageKind
from src.models.session import RevokedReason
from src.models.user import normalize_email
from src.schemas.auth import (
    AcceptedResponse,
    ConfirmEmailRequest,
    EmailRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    RegisterRequest,
    SimpleMessage,
    TokenResponse,
)
from src.schemas.factors import (
    CancelRecoveryRequest,
    CodeSent,
    RecoveryStatusResponse,
    SecondFactorChallenge,
    SendCodeRequest,
    SignedIn,
    VerifyRequest,
)
from src.services.audit import AuditService
from src.services.authentication import AuthenticationService, AuthFailure, AuthResult
from src.services.email.outbox import enqueue_email
from src.services.email.templates import (
    confirmation_email,
    duplicate_registration_email,
    password_changed_email,
    password_reset_email,
)
from src.services.factors import delayed_recovery
from src.services.factors.challenge import COOKIE as PENDING_COOKIE
from src.services.factors.challenge import PENDING_LIFETIME, ChallengeService
from src.services.factors.reauthentication import stamp
from src.services.password_policy import assert_password_acceptable
from src.services.password_reset import PasswordResetService
from src.services.preauth import (
    find_organization_for_email,
    find_organization_for_token,
)
from src.services.registration import RegistrationService
from src.services.sessions import (
    ReuseDetectedError,
    SessionService,
    organization_from_refresh_token,
)

log = structlog.get_logger(__name__)

# No prefix here: `main._include_v1_routers` mounts this module at `/api/v1/auth`.
router = APIRouter(tags=["auth"])

REFRESH_COOKIE = "refresh_token"

#: One sentence, used for every address. Any variation reintroduces the oracle.
_ACCEPTED = "If that address is eligible, we have sent a message to it."
_BAD_TOKEN = "That link is invalid, expired, or has already been used."  # noqa: S105


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        httponly=True,
        secure=not s.public_app_url.startswith("http://localhost"),
        samesite="strict",
        max_age=s.refresh_token_absolute_ttl_seconds,
        path="/api/v1/auth",
    )


def _set_pending_cookie(response: Response, token: str) -> None:
    """Spec 005 research R2: the pending sign-in, as the refresh token is set, for five
    minutes, on the same path, so it reaches the second step and nothing else."""
    response.set_cookie(
        PENDING_COOKIE,
        token,
        httponly=True,
        secure=not get_settings().public_app_url.startswith("http://localhost"),
        samesite="strict",
        max_age=int(PENDING_LIFETIME.total_seconds()),
        path="/api/v1/auth",
    )


def _login_outcome(result: AuthResult) -> str:
    """T167 — the label on `auth_login_attempts_total`.

    Low, fixed cardinality: `success` plus the three `AuthFailure` members. Deriving
    it from the enum rather than a literal per call site means a new failure mode
    gets its own series automatically instead of being silently folded into another.
    """
    if result.failure is not None:
        return result.failure.value
    return "success" if result.ok else AuthFailure.INVALID_CREDENTIALS.value


async def _guard_email_dispatch(email: str, source_ip: str | None) -> None:
    """Bound how much mail one address can be made to receive, and one source can send.

    Every endpoint below causes a message to go to an address the *caller* names, so
    without this the platform is a way to mail a stranger repeatedly — the spec's
    "requests confirmation or reset emails repeatedly in a short window" edge case, and
    the 429 these operations document in the contract.

    The per-address budget is shared across registration, resend, and reset-request.
    Per-endpoint budgets would just mean the attacker alternates. It is keyed on the
    normalized address so case variants cannot multiply the allowance, and it is
    applied *before* any lookup so a registered and an unregistered address throttle
    identically — a limit that only applies to real accounts is an existence oracle.
    """
    s = get_settings()
    throttle = get_throttle()

    per_address = await throttle.check_fixed_window(
        f"email-dispatch:{normalize_email(email)}",
        limit=s.email_dispatch_max_per_address_per_hour,
        window_seconds=3600,
    )
    if not per_address.allowed:
        raise RateLimitedError(
            "Too many requests for that address. Please try again later.",
            retry_after=per_address.retry_after_seconds,
        )

    if source_ip:
        per_source = await throttle.check_fixed_window(
            f"email-source:{source_ip}",
            limit=s.registration_max_per_source_per_minute,
            window_seconds=60,
        )
        if not per_source.allowed:
            raise RateLimitedError(
                "Too many requests. Please wait a moment and try again.",
                retry_after=per_source.retry_after_seconds,
            )


@router.post(
    "/register",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Register a new account",
)
async def register(
    payload: RegisterRequest, session: UnscopedSession, ip: ClientIP, ua: UserAgent
) -> AcceptedResponse:
    await _guard_email_dispatch(payload.email, ip)

    # Resolved on the pre-authentication role: RLS makes this address invisible to the
    # application role until a context exists, and the context is what we are about to
    # create. The answer only chooses which email to send (FR-006).
    existing_organization_id = await find_organization_for_email(payload.email)
    if existing_organization_id is not None:
        # The notice belongs to the account it addresses, so it is written in that
        # account's organization — bound exactly as `request_password_reset` binds it
        # (research R7). Recording it is the same kind of work as the new-account branch
        # below does, and neither waits on a provider (FR-037).
        await set_org_context(session, existing_organization_id)
        await enqueue_email(
            session,
            existing_organization_id,
            MessageKind.DUPLICATE_REGISTRATION,
            duplicate_registration_email(to=payload.email),
        )
        return AcceptedResponse(message=_ACCEPTED)

    # Bind the organization being created *before* inserting into it. WITH CHECK on a
    # FORCE-RLS table applies to inserts, so an unbound session cannot write its first
    # row. This is not a bypass: the context is the tenant this request creates.
    # The breach screen, which the Pydantic composition validator cannot run because it
    # is synchronous and this is a network call. Before US4 added it, nothing called
    # `PasswordPolicy.validate` on any request path and `Password123!` was accepted here
    # — composition-compliant and one of the most breached passwords there is (FR-002
    # says "breach-screened"). Placed after the duplicate-address check so an existing
    # address costs no outbound request.
    await assert_password_acceptable(payload.password)

    organization_id = new_id()
    await set_org_context(session, organization_id)

    outcome = await RegistrationService(session).register(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        organization_name=payload.organization_name,
        organization_id=organization_id,
        ip_address=ip,
        user_agent=ua,
    )
    assert outcome.confirmation_token is not None
    await enqueue_email(
        session,
        organization_id,
        MessageKind.CONFIRMATION,
        confirmation_email(to=outcome.email, token=outcome.confirmation_token),
    )
    return AcceptedResponse(message=_ACCEPTED)


@router.post("/confirm-email", response_model=SimpleMessage, summary="Confirm email ownership")
async def confirm_email(
    payload: ConfirmEmailRequest, session: UnscopedSession, ip: ClientIP, ua: UserAgent
) -> SimpleMessage:
    organization_id = await find_organization_for_token(
        payload.token, TokenPurpose.EMAIL_CONFIRMATION
    )
    if organization_id is None:
        # Unknown, expired, or already consumed - indistinguishable by design (R8).
        raise ValidationFailedError(_BAD_TOKEN, error_code="invalid_token")
    await set_org_context(session, organization_id)

    user = await RegistrationService(session).confirm_email(
        token=payload.token, ip_address=ip, user_agent=ua
    )
    if user is None:
        raise ValidationFailedError(_BAD_TOKEN, error_code="invalid_token")
    return SimpleMessage(message="Your email address is confirmed. You can now sign in.")


@router.post(
    "/resend-confirmation",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Request a fresh confirmation link",
)
async def resend_confirmation(
    payload: EmailRequest, session: UnscopedSession, ip: ClientIP
) -> AcceptedResponse:
    await _guard_email_dispatch(payload.email, ip)
    organization_id = await find_organization_for_email(payload.email)
    if organization_id is None:
        return AcceptedResponse(message=_ACCEPTED)
    await set_org_context(session, organization_id)

    result = await RegistrationService(session).issue_confirmation(email=payload.email)
    if result is not None:
        user, token = result
        await enqueue_email(
            session,
            organization_id,
            MessageKind.CONFIRMATION_RESEND,
            confirmation_email(to=user.email, token=token),
        )
    return AcceptedResponse(message=_ACCEPTED)


@router.post("/login", response_model=TokenResponse | SecondFactorChallenge, summary="Sign in")
async def login(
    payload: LoginRequest,
    response: Response,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> TokenResponse | SecondFactorChallenge:
    # An unknown address yields no context; `authenticate` then finds no user, burns an
    # equivalent Argon2 verification, and returns the same generic failure (R4).
    organization_id = await find_organization_for_email(payload.email)
    if organization_id is not None:
        await set_org_context(session, organization_id)

    auth = AuthenticationService(session)
    result = await auth.authenticate(
        email=payload.email, password=payload.password, ip_address=ip, user_agent=ua
    )

    # T167 — one increment covering every outcome, placed after `authenticate` returns
    # rather than at each of the four exits below, so a future branch cannot be added
    # without being counted.
    metrics.increment(metrics.AUTH_LOGIN_ATTEMPTS, labels={"outcome": _login_outcome(result)})

    if result.failure is AuthFailure.THROTTLED:
        raise RateLimitedError(
            "Too many sign-in attempts. Please wait before trying again.",
            retry_after=result.retry_after_seconds,
        )
    if result.failure is AuthFailure.EMAIL_NOT_CONFIRMED:
        raise UnauthenticatedError(
            "Confirm your email address before signing in. We can send a new link.",
            error_code="email_not_confirmed",
        )
    if not result.ok or result.user is None:
        raise UnauthenticatedError("That email address or password is incorrect.")

    user = result.user
    # Spec 005 FR-006: with an active factor, the password yields a pending sign-in and
    # no session. Not gated on MFA_ENROLLMENT_ENABLED: switching enrollment off must never
    # switch anyone's protection off.
    challenge = await ChallengeService(session).begin(user, ip_address=ip, user_agent=ua)
    if challenge is not None:
        _set_pending_cookie(response, challenge.token)
        return SecondFactorChallenge(
            methods=challenge.methods,
            phone_last_digits=challenge.phone_last_digits,
            expires_in=challenge.expires_in,
            recovery_pending=challenge.recovery_pending,
        )

    issued = await SessionService(session).issue(
        user_id=user.id, organization_id=user.organization_id, user_agent=ua, ip_address=ip
    )
    # Signing in is a recent confirmation of the password (Spec 005 research R9).
    await stamp(session, issued.session.id)
    await auth.record_success(user, ip_address=ip, user_agent=ua)

    from src.core.security import issue_access_token

    access_token, expires_in = issue_access_token(
        user_id=str(user.id),
        organization_id=str(user.organization_id),
        session_id=str(issued.session.id),
        auth_factors=list(issued.session.auth_factors),
    )
    _set_refresh_cookie(response, issued.refresh_token)
    return TokenResponse(access_token=access_token, expires_in=expires_in)


def _pending_organization(request: Request) -> tuple[str, UUID]:
    """The pending sign-in cookie, and the tenant its prefix names; `401` without one."""
    presented = request.cookies.get(PENDING_COOKIE)
    organization_id = organization_from_tenant_token(presented) if presented else None
    if presented is None or organization_id is None:
        raise UnauthenticatedError(PENDING_SIGN_IN_INVALID, error_code="pending_sign_in_invalid")
    return presented, organization_id


@router.post(
    "/second-factor/send",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=CodeSent,
    summary="Send a sign-in code by email or SMS",
)
async def send_second_factor_code(
    payload: SendCodeRequest,
    request: Request,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> CodeSent:
    """Spec 005 FR-029, FR-030. Only for a live pending sign-in, so nothing is sent before
    the password is accepted; the tenant is bound from the cookie's prefix, as for verify."""
    presented, organization_id = _pending_organization(request)
    await set_org_context(session, organization_id)
    with factor_errors():
        sent = await ChallengeService(session).send(
            presented, method=payload.method, ip_address=ip, user_agent=ua
        )
    return CodeSent(expires_in=sent.expires_in, sends_remaining=sent.sends_remaining)


@router.post(
    "/second-factor/verify",
    response_model=SignedIn,
    summary="Complete sign-in with a second factor or a recovery code",
)
async def verify_second_factor(
    payload: VerifyRequest,
    request: Request,
    response: Response,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> SignedIn:
    """Spec 005 FR-007, FR-008. The pending sign-in names its tenant in its prefix, which
    is bound before the row is read, exactly as refresh does (research R2)."""
    presented, organization_id = _pending_organization(request)
    await set_org_context(session, organization_id)

    with factor_errors():
        completed = await ChallengeService(session).complete(
            presented,
            method=payload.method,
            code=payload.code,
            ip_address=ip,
            user_agent=ua,
        )

    from src.core.security import issue_access_token

    issued = completed.issued
    access_token, expires_in = issue_access_token(
        user_id=str(issued.session.user_id),
        organization_id=str(issued.session.organization_id),
        session_id=str(issued.session.id),
        auth_factors=list(issued.session.auth_factors),
    )
    _set_refresh_cookie(response, issued.refresh_token)
    response.delete_cookie(PENDING_COOKIE, path="/api/v1/auth")
    return SignedIn(
        access_token=access_token,
        expires_in=expires_in,
        recovery_codes_remaining=completed.recovery_codes_remaining,
        recovery_cancelled=completed.recovery_cancelled,
    )


@router.post(
    "/recovery",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RecoveryStatusResponse,
    summary="Start a delayed recovery",
)
async def start_recovery(
    request: Request,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> RecoveryStatusResponse:
    """Spec 005 FR-033, FR-034. The password is proved by the live pending sign-in; nothing
    is issued and no factor changes. A second start returns the first, unchanged."""
    presented, organization_id = _pending_organization(request)
    await set_org_context(session, organization_id)
    with factor_errors():
        user = await ChallengeService(session).user_of(presented)
        started = await delayed_recovery.start(session, user=user, ip_address=ip, user_agent=ua)
    return RecoveryStatusResponse(started_at=started.started_at, effective_at=started.effective_at)


@router.post(
    "/recovery/cancel",
    response_model=SimpleMessage,
    summary="Cancel a delayed recovery from the announcement link",
)
async def cancel_recovery_by_link(
    payload: CancelRecoveryRequest, session: UnscopedSession
) -> SimpleMessage:
    """Spec 005 FR-036. No password and no session: it can only keep factors. Every token,
    valid or not, gets this one answer, so the route says nothing about recoveries; the
    tenant is bound from the token's prefix before anything is read (research R2)."""
    organization_id = organization_from_tenant_token(payload.token)
    if organization_id is not None:
        await set_org_context(session, organization_id)
        await delayed_recovery.cancel_by_link(session, payload.token)
    return SimpleMessage(
        message=(
            "If a recovery was pending for this link, it is cancelled. "
            "Your second factor is unchanged."
        )
    )


@router.post("/refresh", response_model=TokenResponse, summary="Rotate the session")
async def refresh(
    request: Request,
    response: Response,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> TokenResponse:
    presented = request.cookies.get(REFRESH_COOKIE)
    if not presented:
        raise UnauthenticatedError("Your session has ended. Please sign in again.")

    # The token carries its own tenant hint because `sessions` is unreadable by the
    # pre-authentication role and the access token may already have expired.
    organization_id = organization_from_refresh_token(presented)
    if organization_id is None:
        raise UnauthenticatedError("Your session has ended. Please sign in again.")
    await set_org_context(session, organization_id)

    service = SessionService(session)
    try:
        issued = await service.rotate(refresh_token=presented, user_agent=ua, ip_address=ip)
    except ReuseDetectedError as exc:
        # The family is already revoked. Audit it and refuse, identically to any
        # other invalid token — the holder learns nothing about what they triggered.
        # Durable for the same reason the revocation is: this 401 rolls the request
        # back, and CR-Audit item 11 is the one entry an incident responder needs most.
        #
        # T167 — the counter is the live signal for the same event: the audit row makes
        # the incident reconstructable afterward, this makes it visible while it is
        # happening. Emitted before the durable write so a failure there still counts.
        metrics.increment(metrics.SESSION_REUSE_DETECTED)
        async with durable_tenant_transaction(exc.organization_id) as audit_db:
            await AuditService(audit_db).record(
                action=AuditAction.SESSION_REUSE_DETECTED,
                organization_id=exc.organization_id,
                actor_user_id=exc.user_id,
                resource_type="session",
                ip_address=ip,
                user_agent=ua,
                metadata={"family_sessions_revoked": exc.revoked},
            )
        response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
        raise UnauthenticatedError("Your session has ended. Please sign in again.") from exc
    except LookupError as exc:
        raise UnauthenticatedError("Your session has ended. Please sign in again.") from exc

    from src.core.security import issue_access_token

    access_token, expires_in = issue_access_token(
        user_id=str(issued.session.user_id),
        organization_id=str(issued.session.organization_id),
        session_id=str(issued.session.id),
        auth_factors=list(issued.session.auth_factors),
    )
    _set_refresh_cookie(response, issued.refresh_token)
    return TokenResponse(access_token=access_token, expires_in=expires_in)


@router.post("/logout", response_model=SimpleMessage, summary="Sign out")
async def logout(
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> SimpleMessage:
    await set_org_context(session, principal.organization_id)
    service = SessionService(session)
    presented = request.cookies.get(REFRESH_COOKIE)
    if presented:
        row = await service.find_live(presented)
        if row is not None:
            await service.revoke(row, RevokedReason.LOGOUT)

    # Kill the access token too, so sign-out is immediate rather than eventual.
    await get_revocation_cache().revoke_session(
        organization_id=principal.organization_id, session_id=principal.session_id
    )

    audit = AuditService(session)
    for action in (AuditAction.AUTH_LOGOUT, AuditAction.SESSION_REVOKED):
        await audit.record(
            action=action,
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="session",
            resource_id=principal.session_id,
            ip_address=ip,
            user_agent=ua,
            metadata={"reason": RevokedReason.LOGOUT.value},
        )

    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    return SimpleMessage(message="You are signed out.")


@router.post(
    "/password-reset/request",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Request a password reset link",
)
async def request_password_reset(
    payload: EmailRequest, session: UnscopedSession, ip: ClientIP, ua: UserAgent
) -> AcceptedResponse:
    await _guard_email_dispatch(payload.email, ip)
    organization_id = await find_organization_for_email(payload.email)
    if organization_id is None:
        return AcceptedResponse(message=_ACCEPTED)
    await set_org_context(session, organization_id)

    result = await PasswordResetService(session).request(
        email=payload.email, ip_address=ip, user_agent=ua
    )
    if result is not None:
        user, token = result
        await enqueue_email(
            session,
            organization_id,
            MessageKind.PASSWORD_RESET,
            password_reset_email(to=user.email, token=token),
        )
    return AcceptedResponse(message=_ACCEPTED)


@router.post(
    "/password-reset/confirm",
    response_model=SimpleMessage,
    summary="Set a new password using a reset token",
)
async def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    response: Response,
    session: UnscopedSession,
    ip: ClientIP,
    ua: UserAgent,
) -> SimpleMessage:
    organization_id = await find_organization_for_token(payload.token, TokenPurpose.PASSWORD_RESET)
    if organization_id is None:
        raise ValidationFailedError(_BAD_TOKEN, error_code="invalid_token")
    await set_org_context(session, organization_id)

    # Same full policy as registration and change (FR-002). A reset that accepted a
    # breached password would be the way around the other two.
    await assert_password_acceptable(payload.new_password)

    user = await PasswordResetService(session).complete(
        token=payload.token,
        new_password=payload.new_password,
        ip_address=ip,
        user_agent=ua,
    )
    if user is None:
        raise ValidationFailedError(_BAD_TOKEN, error_code="invalid_token")

    await enqueue_email(
        session,
        organization_id,
        MessageKind.PASSWORD_CHANGED,
        password_changed_email(to=user.email),
    )
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    return SimpleMessage(message="Your password is updated and every session has been signed out.")
