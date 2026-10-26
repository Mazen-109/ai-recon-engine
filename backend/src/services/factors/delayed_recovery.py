"""Spec 005 T047 — delayed recovery (FR-018, FR-033 to FR-037, D3, D12, research R6).

The way back for someone who has lost every factor and every recovery code, and therefore
also the path an attacker holding only the password would try. It is safe because of what
it does **not** do quickly:

- **Starting changes nothing.** It needs the password (a live pending sign-in), issues no
  session and touches no factor (FR-033). A second start while one is pending returns the
  first, unchanged: nothing restarts or shortens the wait (FR-034).
- **The wait is fixed at seven days** (D12), announced at once and again 24 hours before
  it takes effect, by email and to every enrolled phone, each with a cancel link (FR-035).
- **Anyone holding the account can stop it without the password** (FR-036): the link, a
  signed-in session, or a sign-in with a factor. Cancelling can only keep factors, so it
  needs nothing more.
- **The worker does the rest** (research R6). Starting writes `recovery.remind` and
  `recovery.complete` instructions in the same transaction, due at `effective_at - 24 h`
  and `effective_at`. Each handler takes the row by compare-and-set and does nothing if it
  was cancelled or already acted, so a cancelled recovery's instructions fire and find
  nothing, and a redelivered one is harmless.

**The cancel token is derived, not stored** (a decision this module makes; PROJECT-LOG,
Phase 5). The 24-hour reminder must carry the same working link as the first
announcement, six days later, and only the link's digest is kept. So the secret half is an
HMAC of the recovery's id under a key derived from the factor sealing key: the database
alone cannot produce it, and the reminder can rebuild it. The token is shaped like every
pre-session credential, `<organization_id>.<secret>` (research R2).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import sealing
from src.core.db import durable_tenant_transaction
from src.core.ids import new_id
from src.core.revocation import get_revocation_cache
from src.core.security import hash_token
from src.models.audit_entry import AuditAction
from src.models.outbound_message import MessageKind
from src.models.outbox import InstructionKind, InstructionStatus, OutboxInstruction
from src.models.pending_sign_in import PendingSignIn
from src.models.recovery_code import RecoveryCode
from src.models.recovery_request import CancelledBy, RecoveryRequest
from src.models.second_factor import FactorKind, FactorStatus, SecondFactor
from src.models.session import RevokedReason
from src.models.user import User
from src.repositories.base import OrganizationContext
from src.repositories.outbox import OutboxRepository
from src.services.audit import AuditService
from src.services.email.outbox import enqueue_email, enqueue_sms
from src.services.email.templates import (
    recovery_cancelled_email,
    recovery_completed_email,
    recovery_reminder_email,
    recovery_started_email,
)
from src.services.sessions import SessionService
from src.services.sms.templates import recovery_reminder_sms, recovery_started_sms

WAIT = timedelta(days=7)
REMINDER_BEFORE = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class RecoveryStatus:
    started_at: datetime
    effective_at: datetime


def cancel_token(recovery_id: UUID, organization_id: UUID) -> str:
    key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"recon/recovery-cancel/v1").derive(
        sealing.factor_key()
    )
    secret = hmac.new(key, recovery_id.bytes, hashlib.sha256).digest()
    return f"{organization_id}.{base64.urlsafe_b64encode(secret).decode().rstrip('=')}"


def _pending() -> list[ColumnElement[bool]]:
    return [RecoveryRequest.cancelled_at.is_(None), RecoveryRequest.completed_at.is_(None)]


async def pending_for(db: AsyncSession, user_id: UUID) -> RecoveryRequest | None:
    return (
        await db.execute(
            select(RecoveryRequest).where(RecoveryRequest.user_id == user_id, *_pending())
        )
    ).scalar_one_or_none()


async def _phones(db: AsyncSession, user_id: UUID) -> list[str]:
    factors = (
        (
            await db.execute(
                select(SecondFactor).where(
                    SecondFactor.user_id == user_id,
                    SecondFactor.kind == FactorKind.SMS_CODE.value,
                    SecondFactor.status == FactorStatus.ACTIVE.value,
                    SecondFactor.sealed_phone.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        sealing.unseal_factor_value(f.id, "phone", bytes(f.sealed_phone)).decode()  # type: ignore[arg-type]
        for f in factors
    ]


async def start(
    db: AsyncSession, *, user: User, ip_address: str | None, user_agent: str | None
) -> RecoveryStatus:
    """Start a recovery for `user`, or return the one already pending, unchanged."""
    existing = await pending_for(db, user.id)
    if existing is not None:
        return RecoveryStatus(existing.started_at, existing.effective_at)

    now = (await db.execute(select(func.now()))).scalar_one()
    recovery_id = new_id()
    effective_at = now + WAIT
    token = cancel_token(recovery_id, user.organization_id)
    db.add(
        RecoveryRequest(
            id=recovery_id,
            organization_id=user.organization_id,
            user_id=user.id,
            cancel_token_hash=hash_token(token),
            started_at=now,
            started_ip=ip_address,
            effective_at=effective_at,
        )
    )
    await db.flush()
    outbox = OutboxRepository(db, OrganizationContext(user.organization_id))
    outbox.enqueue(
        InstructionKind.RECOVERY_REMIND, recovery_id, available_at=effective_at - REMINDER_BEFORE
    )
    outbox.enqueue(InstructionKind.RECOVERY_COMPLETE, recovery_id, available_at=effective_at)

    await AuditService(db).record(
        action=AuditAction.RECOVERY_STARTED,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        resource_type="recovery_request",
        resource_id=recovery_id,
        ip_address=ip_address,
        user_agent=user_agent,
        metadata={"effective_at": effective_at.isoformat()},
    )
    await enqueue_email(
        db,
        user.organization_id,
        MessageKind.RECOVERY_STARTED,
        recovery_started_email(to=user.email, effective_at=effective_at, cancel_token=token),
    )
    for phone in await _phones(db, user.id):
        await enqueue_sms(
            db,
            user.organization_id,
            MessageKind.RECOVERY_STARTED,
            recovery_started_sms(to=phone, effective_at=effective_at, cancel_token=token),
        )
    return RecoveryStatus(now, effective_at)


async def _cancelled(
    db: AsyncSession, row_filter: list[ColumnElement[bool]], by: CancelledBy
) -> bool:
    """Cancel whatever pending recovery matches, and say so. ``False`` when none did."""
    cancelled = (
        await db.execute(
            update(RecoveryRequest)
            .where(*row_filter, *_pending())
            .values(cancelled_at=func.now(), cancelled_by=by.value)
            .returning(RecoveryRequest.id, RecoveryRequest.user_id, RecoveryRequest.organization_id)
        )
    ).first()
    if cancelled is None:
        return False
    recovery_id, user_id, organization_id = cancelled
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    await AuditService(db).record(
        action=AuditAction.RECOVERY_CANCELLED,
        organization_id=organization_id,
        actor_user_id=user_id,
        resource_type="recovery_request",
        resource_id=recovery_id,
        metadata={"cancelled_by": by.value},
    )
    await enqueue_email(
        db, organization_id, MessageKind.RECOVERY_CANCELLED, recovery_cancelled_email(to=user.email)
    )
    return True


async def cancel_by_link(db: AsyncSession, token: str) -> None:
    """The caller has bound the tenant from the token's prefix. Says nothing either way."""
    await _cancelled(db, [RecoveryRequest.cancel_token_hash == hash_token(token)], CancelledBy.LINK)


async def cancel_for(db: AsyncSession, user_id: UUID, by: CancelledBy) -> bool:
    return await _cancelled(db, [RecoveryRequest.user_id == user_id], by)


# ── The worker side: `recovery.remind` and `recovery.complete` ──────────────────────


async def _claim(db: AsyncSession, instruction_id: UUID) -> bool:
    claimed = await db.execute(
        update(OutboxInstruction)
        .where(
            OutboxInstruction.id == instruction_id,
            OutboxInstruction.status.in_(
                (InstructionStatus.PENDING.value, InstructionStatus.DISPATCHED.value)
            ),
        )
        .values(status=InstructionStatus.DONE.value, finished_at=func.now())
        .returning(OutboxInstruction.id)
    )
    return claimed.first() is not None


async def handle_remind(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    """The 24-hour notice (FR-035), once, and only while the recovery is still pending."""
    async with durable_tenant_transaction(context.organization_id) as db:
        if not await _claim(db, instruction.id):
            return
        row = (
            await db.execute(
                update(RecoveryRequest)
                .where(
                    RecoveryRequest.id == instruction.subject_id,
                    RecoveryRequest.reminded_at.is_(None),
                    *_pending(),
                )
                .values(reminded_at=func.now())
                .returning(RecoveryRequest.user_id, RecoveryRequest.effective_at)
            )
        ).first()
        if row is None:
            return
        user_id, effective_at = row
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
        token = cancel_token(instruction.subject_id, context.organization_id)
        await AuditService(db).record(
            action=AuditAction.RECOVERY_REMINDED,
            organization_id=context.organization_id,
            actor_user_id=user_id,
            resource_type="recovery_request",
            resource_id=instruction.subject_id,
        )
        await enqueue_email(
            db,
            context.organization_id,
            MessageKind.RECOVERY_REMINDER,
            recovery_reminder_email(to=user.email, effective_at=effective_at, cancel_token=token),
        )
        for phone in await _phones(db, user_id):
            await enqueue_sms(
                db,
                context.organization_id,
                MessageKind.RECOVERY_REMINDER,
                recovery_reminder_sms(to=phone, effective_at=effective_at, cancel_token=token),
            )


async def handle_complete(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    """FR-037: every factor and code removed, every session ended, the owner told."""
    async with durable_tenant_transaction(context.organization_id) as db:
        if not await _claim(db, instruction.id):
            return
        row = (
            await db.execute(
                update(RecoveryRequest)
                .where(RecoveryRequest.id == instruction.subject_id, *_pending())
                .values(completed_at=func.now())
                .returning(RecoveryRequest.user_id)
            )
        ).first()
        if row is None:
            return
        (user_id,) = row
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()

        removed = (
            await db.execute(
                delete(SecondFactor)
                .where(
                    SecondFactor.user_id == user_id,
                    SecondFactor.status == FactorStatus.ACTIVE.value,
                )
                .returning(SecondFactor.id)
            )
        ).all()
        await db.execute(delete(SecondFactor).where(SecondFactor.user_id == user_id))
        await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
        revoked = await SessionService(db).revoke_all_for_user(
            user_id, RevokedReason.RECOVERY_COMPLETED
        )
        cache = get_revocation_cache()
        for session_id in revoked:
            await cache.revoke_session(
                organization_id=context.organization_id, session_id=session_id
            )
        await db.execute(
            update(PendingSignIn)
            .where(
                PendingSignIn.user_id == user_id,
                PendingSignIn.completed_at.is_(None),
                PendingSignIn.voided_at.is_(None),
            )
            .values(voided_at=func.now())
        )
        await AuditService(db).record(
            action=AuditAction.RECOVERY_COMPLETED,
            organization_id=context.organization_id,
            actor_user_id=user_id,
            resource_type="recovery_request",
            resource_id=instruction.subject_id,
            metadata={"factors_removed": len(removed), "sessions_revoked": len(revoked)},
        )
        await enqueue_email(
            db,
            context.organization_id,
            MessageKind.RECOVERY_COMPLETED,
            recovery_completed_email(to=user.email),
        )
