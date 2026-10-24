"""Spec 005 — the one place a second-factor code is checked (FR-010 to FR-014).

The second step of sign-in and the five-minute re-confirmation both come here, so the
rules hold for both or for neither:

1. **The throttle is checked before the code** (FR-012). A correct code must not get
   through a tripped throttle, or the throttle is only a delay for whoever guesses right.
2. **A code is single-use** (FR-010). The authenticator's accepted step is stored on the
   factor row, under `SELECT … FOR UPDATE`, so two requests with the same code cannot both
   read the old step; the second waits for the first to commit, then sees it.
3. **Every refusal looks the same** (FR-014): wrong, expired, replayed and missing all raise
   `SecondFactorInvalidError`, and the router has one sentence for it.

**Failures are recorded durably.** The caller answers 401 or 429, which rolls the request
transaction back; the audit entries, and the throttle notice email, are the record an owner
and an incident responder need, so they commit in their own transaction (as failed sign-ins
do, `services/authentication.py`).
"""

from __future__ import annotations

import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics, otp, sealing
from src.core.config import get_settings
from src.core.db import durable_tenant_transaction
from src.core.rate_limit import get_throttle
from src.core.security import utcnow
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.outbound_message import MessageKind
from src.models.second_factor import FactorKind, FactorStatus, SecondFactor
from src.models.user import User
from src.services.audit import AuditService
from src.services.email.outbox import enqueue_email
from src.services.email.templates import second_factor_throttled_email
from src.services.factors.errors import FactorThrottledError, SecondFactorInvalidError


async def _check_totp(db: AsyncSession, user: User, code: str) -> bool:
    factor = (
        await db.execute(
            select(SecondFactor)
            .where(
                SecondFactor.user_id == user.id,
                SecondFactor.kind == FactorKind.TOTP.value,
                SecondFactor.status == FactorStatus.ACTIVE.value,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if factor is None or factor.sealed_secret is None:
        return False
    secret = sealing.unseal_factor_value(factor.id, "secret", bytes(factor.sealed_secret))
    step = otp.verify(secret, code, now=time.time(), last_accepted_step=factor.last_accepted_step)
    if step is None:
        return False
    factor.last_accepted_step = step
    factor.last_used_at = utcnow()
    await db.flush()
    return True


async def verify_code(
    db: AsyncSession,
    *,
    user: User,
    method: str | None,
    code: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> str:
    """Check `code` against the user's active factor of kind `method`. Returns `method`.

    Raises `FactorThrottledError` when the throttle is (or, with this failure, becomes)
    tripped, and `SecondFactorInvalidError` for every other refusal.
    """
    # The label is the request's method, already validated to a closed set by the schema.
    label = method or "none"
    throttle = get_throttle()
    state = await throttle.check_factor(user_id=user.id, ip=ip_address)
    if not state.allowed:
        metrics.increment(metrics.MFA_OUTCOMES, labels={"method": label, "outcome": "throttled"})
        raise FactorThrottledError(state.retry_after_seconds)

    ok = False
    if method == FactorKind.TOTP.value and code is not None:
        ok = await _check_totp(db, user, code)
    if ok:
        await throttle.clear_factor(user_id=user.id)
        metrics.increment(metrics.MFA_OUTCOMES, labels={"method": label, "outcome": "success"})
        return method  # type: ignore[return-value]

    metrics.increment(metrics.MFA_OUTCOMES, labels={"method": label, "outcome": "failure"})
    failures = await throttle.record_factor_failure(user_id=user.id, ip=ip_address)
    tripped = failures == get_settings().login_max_failures_per_account
    async with durable_tenant_transaction(user.organization_id) as durable:
        audit = AuditService(durable)
        await audit.record(
            action=AuditAction.MFA_CHALLENGE_FAILED,
            organization_id=user.organization_id,
            outcome=AuditOutcome.FAILURE,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"method": method or "none"},
        )
        if tripped:
            await audit.record(
                action=AuditAction.MFA_THROTTLED,
                organization_id=user.organization_id,
                outcome=AuditOutcome.FAILURE,
                actor_user_id=user.id,
                resource_type="user",
                resource_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"scope": "account"},
            )
            # FR-013. Once per trip: blocked attempts after this never reach the
            # comparison, so they never record a failure and never reach here.
            await enqueue_email(
                durable,
                user.organization_id,
                MessageKind.SECOND_FACTOR_THROTTLED,
                second_factor_throttled_email(to=user.email),
            )
    if tripped:
        raise FactorThrottledError(get_settings().login_throttle_duration_seconds)
    raise SecondFactorInvalidError
