"""Spec 005 T029 — the pending sign-in and its completion (FR-006 to FR-009, research R2).

For an account with an active factor, a correct password produces **no session**: only a
pending sign-in, a five-minute row reached through an `HttpOnly` cookie shaped
`<organization_id>.<secret>`. The cookie is the binding to the client that started it
(FR-008): it is never in a body, so script on the page cannot read or forward it.

**Completion happens once** (FR-008). It is an `UPDATE … WHERE completed_at IS NULL AND
voided_at IS NULL AND expires_at > now() RETURNING id`, in the transaction that issues the
session, so two concurrent completions cannot both win: the loser updates nothing and is
refused, and its transaction (with whatever step it consumed) rolls back.

**Failure bookkeeping is durable.** A wrong code answers 401, which rolls the request back,
so the attempt count and the void at five are written in their own transaction, as the
audit entries are in `verification.py`. Otherwise five wrong codes would void nothing.

**A sent code is asked for, never sent unasked** (FR-029): `send` is the only way one is
made, and only for a live pending sign-in, so nothing is sent before the password is
accepted. Each send replaces the previous code on the row, so only the newest works. The
per-pending-sign-in cap is that row's `codes_sent`, claimed by a conditional `UPDATE` so
concurrent sends cannot overshoot it; the per-account and per-source caps are
`sent_codes.check_caps` (FR-030).

**A sent code is spent by one conditional `UPDATE`**, matching kind, digest and expiry.
It takes no lock when it does not match: a wrong code's durable failure bookkeeping
updates the same row from another transaction, and a lock held here would deadlock it.

**A recovery code is a method like any factor** (FR-015): offered while unused codes
remain, and spent by `verify_code`. **A completed second step cancels a pending delayed
recovery** (FR-036), and the answer says so, and says how many recovery codes remain
when one was used or 3 or fewer are left (D10).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics, sealing
from src.core.config import get_settings
from src.core.db import durable_tenant_transaction
from src.core.security import build_tenant_token, hash_token, utcnow
from src.models.audit_entry import AuditAction
from src.models.pending_sign_in import PendingSignIn
from src.models.recovery_request import CancelledBy
from src.models.second_factor import FactorKind, FactorStatus, SecondFactor
from src.models.user import User
from src.services.audit import AuditService
from src.services.authentication import AuthenticationService
from src.services.factors import delayed_recovery, recovery_codes, sent_codes
from src.services.factors.enrollment import active_factors
from src.services.factors.errors import (
    CodeSendLimitedError,
    FactorThrottledError,
    MethodNotEnrolledError,
    PendingSignInInvalidError,
    SecondFactorInvalidError,
)
from src.services.factors.reauthentication import stamp
from src.services.factors.verification import verify_code
from src.services.sessions import IssuedSession, SessionService

PENDING_LIFETIME = timedelta(minutes=5)
COOKIE = "pending_sign_in"
#: Five failures void the pending sign-in, so continuing needs the password again (R5).
MAX_FAILED_ATTEMPTS = 5


@dataclass(frozen=True, slots=True)
class Challenge:
    token: str
    methods: list[str]
    phone_last_digits: str | None
    expires_in: int
    recovery_pending: bool = False


@dataclass(frozen=True, slots=True)
class Completed:
    issued: IssuedSession
    user: User
    method: str
    #: Set when a recovery code was used, or when 3 or fewer remain (D10).
    recovery_codes_remaining: int | None = None
    recovery_cancelled: bool = False


#: At or below this many unused codes, every sign-in says how many remain (D10).
LOW_RECOVERY_CODES = 3


class ChallengeService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def begin(
        self, user: User, *, ip_address: str | None, user_agent: str | None
    ) -> Challenge | None:
        """A pending sign-in for `user`, or ``None`` when no factor is active."""
        factors = await active_factors(self._db, user.id)
        if not factors:
            return None
        token = build_tenant_token(user.organization_id)
        self._db.add(
            PendingSignIn(
                organization_id=user.organization_id,
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=func.now() + PENDING_LIFETIME,
                user_agent=user_agent,
                ip_address=ip_address,
            )
        )
        await self._db.flush()
        metrics.increment(metrics.MFA_CHALLENGES)
        phone = next((f.phone_last_digits for f in factors if f.phone_last_digits), None)
        methods = [f.kind for f in factors]
        if await recovery_codes.remaining(self._db, user.id) > 0:
            methods.append("recovery_code")
        return Challenge(
            token=token,
            methods=methods,
            phone_last_digits=phone,
            expires_in=int(PENDING_LIFETIME.total_seconds()),
            recovery_pending=await delayed_recovery.pending_for(self._db, user.id) is not None,
        )

    async def user_of(self, token: str) -> User:
        """Whose password the live pending sign-in proves; for starting a recovery."""
        pending = await self._live(token)
        return (await self._db.execute(select(User).where(User.id == pending.user_id))).scalar_one()

    async def send(
        self,
        token: str,
        *,
        method: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> sent_codes.CodeSent:
        """Send a code for `method` for this pending sign-in, replacing any earlier one."""
        pending = await self._live(token)
        user = (await self._db.execute(select(User).where(User.id == pending.user_id))).scalar_one()
        kind = FactorKind(method)
        factor = (
            await self._db.execute(
                select(SecondFactor).where(
                    SecondFactor.user_id == user.id,
                    SecondFactor.kind == kind.value,
                    SecondFactor.status == FactorStatus.ACTIVE.value,
                )
            )
        ).scalar_one_or_none()
        if factor is None:
            raise MethodNotEnrolledError

        cap = get_settings().factor_code_sends_per_challenge
        if pending.codes_sent >= cap:
            await sent_codes.record_limited(
                user=user, kind=kind, ip_address=ip_address, user_agent=user_agent
            )
            raise CodeSendLimitedError(int(PENDING_LIFETIME.total_seconds()))
        await sent_codes.check_caps(
            user=user, kind=kind, ip_address=ip_address, user_agent=user_agent
        )

        code = sent_codes.new_code()
        claimed = (
            await self._db.execute(
                update(PendingSignIn)
                .where(PendingSignIn.id == pending.id, PendingSignIn.codes_sent < cap)
                .values(
                    codes_sent=PendingSignIn.codes_sent + 1,
                    sent_code_hash=sealing.sent_code_digest(code),
                    sent_code_kind=kind.value,
                )
                .returning(PendingSignIn.codes_sent)
            )
        ).scalar_one_or_none()
        if claimed is None:
            # A concurrent send took the last one between the read above and here.
            await sent_codes.record_limited(
                user=user, kind=kind, ip_address=ip_address, user_agent=user_agent
            )
            raise CodeSendLimitedError(int(PENDING_LIFETIME.total_seconds()))

        phone = (
            sealing.unseal_factor_value(factor.id, "phone", bytes(factor.sealed_phone)).decode()
            if factor.sealed_phone is not None
            else None
        )
        expires_at = await sent_codes.send(self._db, user=user, kind=kind, code=code, phone=phone)
        await self._db.execute(
            update(PendingSignIn)
            .where(PendingSignIn.id == pending.id)
            .values(sent_code_expires_at=expires_at)
        )
        return sent_codes.CodeSent(
            expires_in=int(sent_codes.CODE_LIFETIME.total_seconds()),
            sends_remaining=cap - int(claimed),
        )

    async def complete(
        self,
        token: str,
        *,
        method: str,
        code: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> Completed:
        pending = await self._live(token)
        user = (await self._db.execute(select(User).where(User.id == pending.user_id))).scalar_one()

        async def spend_sent_code(kind: str, presented: str) -> bool:
            spent = await self._db.execute(
                update(PendingSignIn)
                .where(
                    PendingSignIn.id == pending.id,
                    PendingSignIn.sent_code_kind == kind,
                    PendingSignIn.sent_code_hash == sealing.sent_code_digest(presented),
                    PendingSignIn.sent_code_expires_at > func.now(),
                )
                .values(sent_code_hash=None, sent_code_expires_at=None)
                .returning(PendingSignIn.id)
            )
            return spent.first() is not None

        try:
            await verify_code(
                self._db,
                user=user,
                method=method,
                code=code,
                ip_address=ip_address,
                user_agent=user_agent,
                sent=spend_sent_code,
            )
        except FactorThrottledError:
            await self._record_failure(pending, void=True)
            raise
        except SecondFactorInvalidError:
            await self._record_failure(pending, void=False)
            raise

        completed = (
            await self._db.execute(
                update(PendingSignIn)
                .where(
                    PendingSignIn.id == pending.id,
                    PendingSignIn.completed_at.is_(None),
                    PendingSignIn.voided_at.is_(None),
                    PendingSignIn.expires_at > func.now(),
                )
                .values(completed_at=func.now())
                .returning(PendingSignIn.id)
            )
        ).first()
        if completed is None:
            raise PendingSignInInvalidError

        factors = ["password", method]
        issued = await SessionService(self._db).issue(
            user_id=user.id,
            organization_id=user.organization_id,
            user_agent=user_agent,
            ip_address=ip_address,
            auth_factors=factors,
        )
        # Signing in with both factors is a recent confirmation (research R9).
        await stamp(self._db, issued.session.id, utcnow())
        audit = AuditService(self._db)
        await audit.record(
            action=AuditAction.MFA_CHALLENGE_SUCCEEDED,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            resource_type="session",
            resource_id=issued.session.id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"method": method},
        )
        await AuthenticationService(self._db).record_success(
            user, ip_address=ip_address, user_agent=user_agent, auth_factors=factors
        )
        cancelled = await delayed_recovery.cancel_for(
            self._db, user.id, CancelledBy.SECOND_FACTOR_SIGN_IN
        )
        remaining = await recovery_codes.remaining(self._db, user.id)
        return Completed(
            issued=issued,
            user=user,
            method=method,
            recovery_codes_remaining=(
                remaining if method == "recovery_code" or remaining <= LOW_RECOVERY_CODES else None
            ),
            recovery_cancelled=cancelled,
        )

    async def _live(self, token: str) -> PendingSignIn:
        """The pending sign-in `token` names, if it can still be completed.

        The caller has bound the tenant from the token's prefix; a prefix naming another
        organization therefore finds nothing here, and so does an edited one, because the
        digest covers the whole value.
        """
        row = (
            await self._db.execute(
                select(PendingSignIn).where(
                    PendingSignIn.token_hash == hash_token(token),
                    PendingSignIn.completed_at.is_(None),
                    PendingSignIn.voided_at.is_(None),
                    PendingSignIn.expires_at > func.now(),
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise PendingSignInInvalidError
        return row

    async def _record_failure(self, pending: PendingSignIn, *, void: bool) -> None:
        async with durable_tenant_transaction(pending.organization_id) as durable:
            values: dict[str, object] = {"failed_attempts": PendingSignIn.failed_attempts + 1}
            if void:
                values["voided_at"] = func.now()
            row = (
                await durable.execute(
                    update(PendingSignIn)
                    .where(PendingSignIn.id == pending.id)
                    .values(**values)
                    .returning(PendingSignIn.failed_attempts)
                )
            ).first()
            if row is not None and row[0] >= MAX_FAILED_ATTEMPTS and not void:
                await durable.execute(
                    update(PendingSignIn)
                    .where(PendingSignIn.id == pending.id, PendingSignIn.voided_at.is_(None))
                    .values(voided_at=func.now())
                )
