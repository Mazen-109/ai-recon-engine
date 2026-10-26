"""T074 — credential verification and the throttle (FR-007, FR-010, FR-004).

Three behaviours here are security properties rather than features:

* An unknown address costs the same as a known one with a wrong password — the dummy
  hash keeps timing from leaking what the response body carefully does not (R4).
* The throttle is consulted *before* verification and enforced even when the password
  is correct. A throttle that a correct guess walks through is not a throttle.
* ``email_not_confirmed`` is only reachable by someone who already supplied the right
  password, so FR-004's specific message does not reopen FR-006's oracle.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import durable_tenant_transaction
from src.core.rate_limit import AuthThrottle, get_throttle
from src.core.security import get_password_service, utcnow
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.user import User, UserStatus, normalize_email
from src.services.audit import AuditService

log = structlog.get_logger(__name__)


class AuthFailure(enum.StrEnum):
    INVALID_CREDENTIALS = "invalid_credentials"
    EMAIL_NOT_CONFIRMED = "email_not_confirmed"
    THROTTLED = "throttled"


@dataclass(frozen=True, slots=True)
class AuthResult:
    user: User | None
    failure: AuthFailure | None = None
    retry_after_seconds: int = 0

    @property
    def ok(self) -> bool:
        return self.user is not None and self.failure is None


class AuthenticationService:
    def __init__(self, session: AsyncSession, throttle: AuthThrottle | None = None) -> None:
        self._db = session
        self._audit = AuditService(session)
        self._throttle = throttle or get_throttle()

    async def authenticate(
        self,
        *,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthResult:
        normalized = normalize_email(email)

        account_state = await self._throttle.check_account(normalized)
        source_state = await self._throttle.check_source(ip_address) if ip_address else None
        for state in (account_state, source_state):
            if state is not None and not state.allowed:
                return AuthResult(
                    user=None,
                    failure=AuthFailure.THROTTLED,
                    retry_after_seconds=state.retry_after_seconds,
                )

        user = (
            await self._db.execute(select(User).where(User.email_normalized == normalized))
        ).scalar_one_or_none()

        if user is None:
            # Burn equivalent work so an unregistered address is not measurably faster.
            await get_password_service().verify_dummy(password)
            await self._record_failure(normalized, ip_address, user_agent, reason="unknown_address")
            return AuthResult(user=None, failure=AuthFailure.INVALID_CREDENTIALS)

        verification = await get_password_service().verify(user.password_hash, password)
        if not verification.ok:
            await self._record_failure(
                normalized, ip_address, user_agent, reason="bad_credentials", user=user
            )
            return AuthResult(user=None, failure=AuthFailure.INVALID_CREDENTIALS)

        if verification.rehashed is not None:
            user.password_hash = verification.rehashed

        if user.status is not UserStatus.ACTIVE:
            # Reached only with the correct password, so this does not leak existence.
            await self._record_failure(
                normalized, ip_address, user_agent, reason="unconfirmed_address", user=user
            )
            return AuthResult(user=None, failure=AuthFailure.EMAIL_NOT_CONFIRMED)

        await self._throttle.clear_account(normalized)
        await self._db.flush()
        return AuthResult(user=user)

    async def record_success(
        self,
        user: User,
        *,
        ip_address: str | None,
        user_agent: str | None,
        auth_factors: list[str] | None = None,
    ) -> None:
        """A sign-in that issued a session: after the password alone for an account without
        a second factor, after the second step for one with (Spec 005).

        `last_login_at` is set here, not when the password is accepted, because it is shown
        as "last signed in": a password followed by an abandoned second step is not one.
        """
        factors = auth_factors if auth_factors is not None else ["password"]
        user.last_login_at = utcnow()
        await self._db.flush()
        await self._audit.record(
            action=AuditAction.AUTH_LOGIN_SUCCEEDED,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"auth_factors": factors},
        )

    async def _record_failure(
        self,
        normalized_email: str,
        ip_address: str | None,
        user_agent: str | None,
        *,
        reason: str,
        user: User | None = None,
    ) -> None:
        failures = await self._throttle.record_account_failure(normalized_email)
        if ip_address:
            await self._throttle.record_source_failure(ip_address)

        if user is not None:
            # Own transaction: the caller raises 401 immediately after this returns,
            # which would roll back the request transaction and discard the very entry
            # the failure exists to produce (see db.durable_tenant_transaction).
            async with durable_tenant_transaction(user.organization_id) as audit_db:
                audit = AuditService(audit_db)
                await audit.record(
                    action=AuditAction.AUTH_LOGIN_FAILED,
                    organization_id=user.organization_id,
                    actor_user_id=user.id,
                    outcome=AuditOutcome.FAILURE,
                    resource_type="user",
                    resource_id=user.id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    metadata={"reason": reason},
                )

                # **Both tiers, not just the account.** This originally checked only
                # `check_account`, which meant a source-tier lockout produced no
                # `auth.throttled` entry at all — and the source tier is the one that
                # trips under credential stuffing, where an attacker spreads a few
                # attempts across many accounts and no single account ever reaches its
                # own threshold. CR-Audit item 6 is bolded in spec.md precisely because
                # "a throttle trip is the signature of a credential-stuffing attempt",
                # so the tier that detects that attack was the tier not being recorded.
                #
                # Missed by T066 and T132 because both walk one account and therefore
                # trip the account tier, which was always audited correctly. Found by
                # running quickstart Scenario 2 against a real service (T138).
                #
                # Account first: when both have tripped, the narrower scope is the more
                # useful attribution, and `scope` carries which one fired.
                tripped = await self._throttle.check_account(normalized_email)
                if tripped.allowed and ip_address:
                    tripped = await self._throttle.check_source(ip_address)

                if not tripped.allowed:
                    await audit.record(
                        action=AuditAction.AUTH_THROTTLED,
                        organization_id=user.organization_id,
                        actor_user_id=user.id,
                        outcome=AuditOutcome.FAILURE,
                        ip_address=ip_address,
                        user_agent=user_agent,
                        metadata={
                            "scope": tripped.scope,
                            "retry_after_seconds": tripped.retry_after_seconds,
                        },
                    )
        else:
            # No user, so no organization to attribute the entry to. The failure is
            # still counted by the throttle and recorded in the structured log.
            log.info("login_failed_unknown_user", failures=failures, reason=reason)
