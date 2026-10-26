"""Spec 005 T028 — enrolling a factor, and the overview of the account's factors.

**A pending enrollment protects nothing** (FR-002). Starting one writes a `pending` row that
sign-in never reads; only proving it with a valid code makes it `active`. Starting again
replaces the pending row, so two tabs cannot leave two secrets waiting to be proved.

**Activation is the password change's asymmetry** (FR-020, D5, research R10): every other
session ends and the one that made the change survives, in the database and in the
access-token revocation cache, and by id, never by cutoff, since a cutoff would also end
the caller's own token. Pending sign-ins waiting on the old state are voided with them.

**Removing a factor ends other sessions as activating one does** (FR-021), and **never
leaves email codes alone** (FR-038, D13): removing the last authenticator or SMS factor
while email is active is refused until confirmed, then removes both in one step. An
account left with no factor keeps no recovery codes, which stood in for one.

**Replacing a factor is activation over an active one of the same kind** (US3). The old row
is deleted in the same transaction the new one becomes active, so the old code stops
working at the moment the new one starts.

**An emailed or texted code proves the address or phone** (FR-031): starting sends a code
(`sent_codes`), and only that code activates the factor. **An emailed code is never the
only factor** (FR-032, D11): checked when starting and again when proving, under `SELECT …
FOR UPDATE` of the user's active factors, so no concurrent change can slip between the
check and the activation. **The phone is personal data**: checked for E.164 form before
anything is stored or sent, sealed to its row and field, and shown only by its last two
digits.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import segno
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import otp, sealing
from src.core.config import get_settings
from src.core.ids import new_id
from src.core.rate_limit import get_throttle
from src.core.revocation import get_revocation_cache
from src.core.security import utcnow
from src.models.audit_entry import AuditAction
from src.models.outbound_message import MessageKind
from src.models.pending_sign_in import PendingSignIn
from src.models.second_factor import FactorKind, FactorStatus, SecondFactor
from src.models.session import RevokedReason
from src.models.user import User
from src.services.audit import AuditService
from src.services.email.outbox import enqueue_email
from src.services.email.templates import (
    factor_added_email,
    factor_removed_email,
    factor_replaced_email,
    recovery_codes_regenerated_email,
)
from src.services.factors import delayed_recovery, recovery_codes, sent_codes
from src.services.factors.errors import (
    EmailNeedsAnotherFactorError,
    EmailWouldBeAloneError,
    EnrollmentNotFoundError,
    FactorNotFoundError,
    FactorThrottledError,
    KindNotEnabledError,
    NoActiveFactorError,
    SecondFactorInvalidError,
)
from src.services.factors.reauthentication import require_recent
from src.services.sessions import SessionService

ENROLLMENT_LIFETIME = timedelta(minutes=15)
ISSUER = "AI Recon Engine"
#: The order factors are listed and offered in: strongest first.
KIND_ORDER = (FactorKind.TOTP, FactorKind.SMS_CODE, FactorKind.EMAIL_CODE)
#: The factors an emailed code may stand beside (FR-032, D11).
EMAIL_COMPANIONS = (FactorKind.TOTP.value, FactorKind.SMS_CODE.value)


def enrollable_kinds() -> list[FactorKind]:
    """What this deployment offers: SMS only while it is switched on."""
    settings = get_settings()
    if not settings.mfa_enrollment_enabled:
        return []
    return [k for k in KIND_ORDER if k is not FactorKind.SMS_CODE or settings.mfa_sms_enabled]


@dataclass(frozen=True, slots=True)
class FactorSummary:
    kind: str
    proved_at: datetime
    last_used_at: datetime | None
    phone_last_digits: str | None


@dataclass(frozen=True, slots=True)
class Overview:
    factors: list[FactorSummary]
    recovery_codes_remaining: int
    enrollable: list[str]
    recovery: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class PendingEnrollment:
    kind: str
    expires_in: int
    totp_secret: str | None = None
    totp_qr_svg: str | None = None
    code_sent: bool = False


@dataclass(frozen=True, slots=True)
class Activation:
    overview: Overview
    sessions_ended: int
    recovery_codes: list[str] | None = field(default=None)


async def active_factors(db: AsyncSession, user_id: UUID) -> list[SecondFactor]:
    rows = (
        (
            await db.execute(
                select(SecondFactor).where(
                    SecondFactor.user_id == user_id,
                    SecondFactor.status == FactorStatus.ACTIVE.value,
                )
            )
        )
        .scalars()
        .all()
    )
    order = {kind.value: i for i, kind in enumerate(KIND_ORDER)}
    return sorted(rows, key=lambda f: order[f.kind])


def _qr_svg(uri: str) -> str:
    """A standalone SVG document, namespace included.

    The page shows it as an `<img>` from a `data:` URI, so that nothing in it can run on the
    page; an image is parsed as its own document, and an SVG without its namespace does not
    render there. `segno`'s `svg_inline()` leaves the namespace out (it is meant for markup
    pasted into HTML), which is how the first browser check found only the alt text.
    """
    buffer = io.BytesIO()
    segno.make(uri, error="m").save(
        buffer, kind="svg", xmldecl=False, svgns=True, nl=False, scale=4, dark="#000", light="#fff"
    )
    return buffer.getvalue().decode("utf-8")


class EnrollmentService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        user_id: UUID,
        organization_id: UUID,
        session_id: UUID,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        self._db = session
        self._user_id = user_id
        self._organization_id = organization_id
        self._session_id = session_id
        self._ip = ip_address
        self._ua = user_agent
        self._audit = AuditService(session)

    async def overview(self) -> Overview:
        factors = await active_factors(self._db, self._user_id)
        pending = await delayed_recovery.pending_for(self._db, self._user_id)
        return Overview(
            factors=[
                FactorSummary(
                    kind=f.kind,
                    proved_at=f.proved_at,  # type: ignore[arg-type]  # active rows have one
                    last_used_at=f.last_used_at,
                    phone_last_digits=f.phone_last_digits,
                )
                for f in factors
            ],
            recovery_codes_remaining=await recovery_codes.remaining(self._db, self._user_id),
            # FR-035: a pending recovery is announced on every signed-in screen too.
            recovery=(
                None
                if pending is None
                else {"started_at": pending.started_at, "effective_at": pending.effective_at}
            ),
            # Offered kinds, less email until another factor is active (FR-032). Starting
            # one already held is how it is replaced (US3).
            enrollable=[
                k.value
                for k in enrollable_kinds()
                if k is not FactorKind.EMAIL_CODE
                or any(f.kind in EMAIL_COMPANIONS for f in factors)
            ],
        )

    async def start(self, kind: FactorKind, phone: str | None = None) -> PendingEnrollment:
        if kind not in enrollable_kinds():
            raise KindNotEnabledError
        await require_recent(self._db, self._session_id)
        # A number given with any other kind is ignored, never stored.
        phone = sent_codes.valid_phone(phone) if kind is FactorKind.SMS_CODE else None

        user = (await self._db.execute(select(User).where(User.id == self._user_id))).scalar_one()
        if kind is FactorKind.EMAIL_CODE:
            await self._require_email_companion()
        if kind is not FactorKind.TOTP:
            await sent_codes.check_caps(
                user=user, kind=kind, ip_address=self._ip, user_agent=self._ua
            )

        await self._db.execute(
            delete(SecondFactor).where(
                SecondFactor.user_id == self._user_id,
                SecondFactor.kind == kind.value,
                SecondFactor.status == FactorStatus.PENDING.value,
            )
        )
        row_id = new_id()
        row = SecondFactor(
            id=row_id,
            organization_id=self._organization_id,
            user_id=self._user_id,
            kind=kind.value,
            status=FactorStatus.PENDING.value,
            expires_at=func.now() + ENROLLMENT_LIFETIME,
        )
        secret: bytes | None = None
        code: str | None = None
        if kind is FactorKind.TOTP:
            secret = otp.generate_secret()
            row.sealed_secret = sealing.seal_factor_value(row_id, "secret", secret)
        else:
            code = sent_codes.new_code()
            row.enrollment_code_hash = sealing.sent_code_digest(code)
            row.enrollment_codes_sent = 1
        if phone is not None:
            row.sealed_phone = sealing.seal_factor_value(row_id, "phone", phone.encode())
            row.phone_last_digits = phone[-2:]
        self._db.add(row)
        await self._db.flush()
        if code is not None:
            row.enrollment_code_expires_at = await sent_codes.send(
                self._db, user=user, kind=kind, code=code, phone=phone
            )
            await self._db.flush()

        await self._audit.record(
            action=AuditAction.MFA_ENROLLMENT_STARTED,
            organization_id=self._organization_id,
            actor_user_id=self._user_id,
            resource_type="second_factor",
            resource_id=row_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"kind": kind.value},
        )
        lifetime = int(ENROLLMENT_LIFETIME.total_seconds())
        if secret is None:
            return PendingEnrollment(kind=kind.value, expires_in=lifetime, code_sent=True)
        uri = otp.provisioning_uri(secret, account=user.email, issuer=ISSUER)
        return PendingEnrollment(
            kind=kind.value,
            expires_in=lifetime,
            totp_secret=otp.encode_secret(secret),
            totp_qr_svg=_qr_svg(uri),
        )

    async def prove(self, kind: FactorKind, code: str) -> Activation:
        await require_recent(self._db, self._session_id)
        pending = (
            await self._db.execute(
                select(SecondFactor)
                .where(
                    SecondFactor.user_id == self._user_id,
                    SecondFactor.kind == kind.value,
                    SecondFactor.status == FactorStatus.PENDING.value,
                    SecondFactor.expires_at > func.now(),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if pending is None:
            raise EnrollmentNotFoundError
        # T066: a proof is a code like any other, so it goes through the second step's
        # throttle, checked before the comparison (FR-012).
        throttle = get_throttle()
        state = await throttle.check_factor(user_id=self._user_id, ip=self._ip)
        if not state.allowed:
            raise FactorThrottledError(state.retry_after_seconds)
        try:
            step = await self._check_proof(pending, kind, code)
        except SecondFactorInvalidError:
            failures = await throttle.record_factor_failure(user_id=self._user_id, ip=self._ip)
            if failures >= get_settings().login_max_failures_per_account:
                raise FactorThrottledError(get_settings().login_throttle_duration_seconds) from None
            raise
        await throttle.clear_factor(user_id=self._user_id)
        if kind is FactorKind.EMAIL_CODE:
            await self._require_email_companion()

        previous = await active_factors(self._db, self._user_id)
        replacing = any(f.kind == kind.value for f in previous)
        first = not previous

        await self._db.execute(
            delete(SecondFactor).where(
                SecondFactor.user_id == self._user_id,
                SecondFactor.kind == kind.value,
                SecondFactor.status == FactorStatus.ACTIVE.value,
            )
        )
        await self._db.flush()
        now = utcnow()
        pending.status = FactorStatus.ACTIVE.value
        pending.proved_at = now
        pending.expires_at = None
        pending.last_accepted_step = step
        pending.enrollment_code_hash = None
        pending.enrollment_code_expires_at = None
        await self._db.flush()

        ended = await self._end_other_sessions(now)
        codes = (
            await recovery_codes.issue_set(
                self._db, user_id=self._user_id, organization_id=self._organization_id
            )
            if first
            else None
        )

        user = (await self._db.execute(select(User).where(User.id == self._user_id))).scalar_one()
        await self._audit.record(
            action=AuditAction.MFA_FACTOR_REPLACED
            if replacing
            else AuditAction.MFA_FACTOR_ACTIVATED,
            organization_id=self._organization_id,
            actor_user_id=self._user_id,
            resource_type="second_factor",
            resource_id=pending.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"kind": kind.value, "sessions_revoked": ended},
        )
        await enqueue_email(
            self._db,
            self._organization_id,
            MessageKind.FACTOR_REPLACED if replacing else MessageKind.FACTOR_ADDED,
            (factor_replaced_email if replacing else factor_added_email)(
                to=user.email, kind=kind.value
            ),
        )
        return Activation(
            overview=await self.overview(), sessions_ended=ended, recovery_codes=codes
        )

    async def remove(self, kind: FactorKind, *, confirm_email_removal: bool) -> Overview:
        await require_recent(self._db, self._session_id)
        held = (
            (
                await self._db.execute(
                    select(SecondFactor)
                    .where(
                        SecondFactor.user_id == self._user_id,
                        SecondFactor.status == FactorStatus.ACTIVE.value,
                    )
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        kinds = {f.kind for f in held}
        if kind.value not in kinds:
            raise FactorNotFoundError
        removing = [kind.value]
        companions_left = kinds & set(EMAIL_COMPANIONS) - {kind.value}
        if kind.value in EMAIL_COMPANIONS and "email_code" in kinds and not companions_left:
            if not confirm_email_removal:
                raise EmailWouldBeAloneError
            removing.append(FactorKind.EMAIL_CODE.value)

        await self._db.execute(
            delete(SecondFactor).where(
                SecondFactor.user_id == self._user_id, SecondFactor.kind.in_(removing)
            )
        )
        if kinds <= set(removing):
            await self._db.execute(
                delete(SecondFactor).where(SecondFactor.user_id == self._user_id)
            )
            await recovery_codes.discard(self._db, self._user_id)
        ended = await self._end_other_sessions(utcnow())

        user = (await self._db.execute(select(User).where(User.id == self._user_id))).scalar_one()
        await self._audit.record(
            action=AuditAction.MFA_FACTOR_REMOVED,
            organization_id=self._organization_id,
            actor_user_id=self._user_id,
            resource_type="user",
            resource_id=self._user_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={
                "kind": kind.value,
                "sessions_revoked": ended,
                "cascaded": len(removing) > 1,
            },
        )
        await enqueue_email(
            self._db,
            self._organization_id,
            MessageKind.FACTOR_REMOVED,
            factor_removed_email(to=user.email, kinds=removing),
        )
        return await self.overview()

    async def regenerate_recovery_codes(self) -> list[str]:
        """FR-017: a new set, voiding every earlier code in the same transaction."""
        await require_recent(self._db, self._session_id)
        if not await active_factors(self._db, self._user_id):
            raise NoActiveFactorError
        codes = await recovery_codes.issue_set(
            self._db, user_id=self._user_id, organization_id=self._organization_id
        )
        user = (await self._db.execute(select(User).where(User.id == self._user_id))).scalar_one()
        await self._audit.record(
            action=AuditAction.MFA_RECOVERY_CODES_REGENERATED,
            organization_id=self._organization_id,
            actor_user_id=self._user_id,
            resource_type="user",
            resource_id=self._user_id,
            ip_address=self._ip,
            user_agent=self._ua,
        )
        await enqueue_email(
            self._db,
            self._organization_id,
            MessageKind.RECOVERY_CODES_REGENERATED,
            recovery_codes_regenerated_email(to=user.email),
        )
        return codes

    async def _check_proof(self, pending: SecondFactor, kind: FactorKind, code: str) -> int | None:
        """The authenticator's accepted step, or ``None`` for a sent code. A wrong or
        expired code raises `SecondFactorInvalidError`."""
        if kind is FactorKind.TOTP:
            if pending.sealed_secret is None:
                raise EnrollmentNotFoundError
            secret = sealing.unseal_factor_value(pending.id, "secret", bytes(pending.sealed_secret))
            step = otp.verify(secret, code, now=time.time(), last_accepted_step=None)
            if step is None:
                raise SecondFactorInvalidError
            return step
        now = (await self._db.execute(select(func.now()))).scalar_one()
        expires = pending.enrollment_code_expires_at
        if expires is None or expires <= now:
            raise SecondFactorInvalidError
        if not sent_codes.matches(code, pending.enrollment_code_hash):
            raise SecondFactorInvalidError
        return None

    async def _require_email_companion(self) -> None:
        """FR-032, under `SELECT … FOR UPDATE` of the user's active factors."""
        companions = (
            (
                await self._db.execute(
                    select(SecondFactor.id)
                    .where(
                        SecondFactor.user_id == self._user_id,
                        SecondFactor.status == FactorStatus.ACTIVE.value,
                        SecondFactor.kind.in_(EMAIL_COMPANIONS),
                    )
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        if not companions:
            raise EmailNeedsAnotherFactorError

    async def _end_other_sessions(self, now: datetime) -> int:
        """D5: every other session ends, by id in the revocation cache too (research R10),
        and pending sign-ins waiting on the old state are voided (FR-021)."""
        revoked = await SessionService(self._db).revoke_all_for_user(
            self._user_id, RevokedReason.FACTOR_CHANGE, except_session_id=self._session_id
        )
        cache = get_revocation_cache()
        for session_id in revoked:
            await cache.revoke_session(organization_id=self._organization_id, session_id=session_id)
        await self._db.execute(
            update(PendingSignIn)
            .where(
                PendingSignIn.user_id == self._user_id,
                PendingSignIn.completed_at.is_(None),
                PendingSignIn.voided_at.is_(None),
            )
            .values(voided_at=now)
        )
        return len(revoked)
