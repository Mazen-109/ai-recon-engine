"""Spec 005 — codes sent by email or SMS: making one, keeping it, sending it, capping it.

Shared by enrollment (T038), which sends a code to prove the address or phone, and by the
second step of sign-in and re-confirmation (T039), which send one to use it.

**What is kept cannot give the code back** (FR-005, research R3). The record is a keyed
digest (`sealing.sent_code_digest`); the outgoing message holds the code sealed, expires at
the same instant as the code, and is scrubbed then if it was never delivered (R7).

**Sending is capped before anything is sent** (FR-030, research R5): per account and per
source here, and per pending sign-in or enrollment by the caller, who holds that count.
Reaching a cap is audited in its own transaction, because the `429` that follows rolls the
request back.
"""

from __future__ import annotations

import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core import sealing
from src.core.db import durable_tenant_transaction
from src.core.rate_limit import get_throttle
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.second_factor import FactorKind
from src.models.user import User
from src.services.audit import AuditService
from src.services.email.outbox import enqueue_sent_code
from src.services.email.templates import second_factor_code_email
from src.services.factors.errors import CodeSendLimitedError, InvalidPhoneNumberError
from src.services.sms.templates import second_factor_code_sms

CODE_LIFETIME = timedelta(minutes=5)
#: E.164: a plus, a country code that does not start with 0, at most 15 digits in all.
E164 = re.compile(r"\+[1-9][0-9]{6,14}")
CHANNELS = {FactorKind.EMAIL_CODE: "email", FactorKind.SMS_CODE: "sms"}
SENT_KINDS = frozenset(k.value for k in CHANNELS)
#: Compare-and-delete, so a code is spent once and a wrong guess spends nothing.
_CONSUME = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


@dataclass(frozen=True, slots=True)
class CodeSent:
    """A code committed for delivery: how long it lives, and how many more may be sent."""

    expires_in: int
    sends_remaining: int


def valid_phone(phone: str | None) -> str:
    """The number, if it is E.164; otherwise `InvalidPhoneNumberError` (FR-031)."""
    if phone is None or E164.fullmatch(phone) is None:
        raise InvalidPhoneNumberError
    return phone


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def matches(code: str, digest: bytes | None) -> bool:
    if digest is None:
        return False
    return hmac.compare_digest(sealing.sent_code_digest(code), bytes(digest))


async def check_caps(
    *,
    user: User,
    kind: FactorKind,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    """FR-030's per-account and per-source caps; each attempt counts."""
    state = await get_throttle().check_code_send(user_id=user.id, ip=ip_address)
    if not state.allowed:
        await record_limited(user=user, kind=kind, ip_address=ip_address, user_agent=user_agent)
        raise CodeSendLimitedError(state.retry_after_seconds)


async def record_limited(
    *,
    user: User,
    kind: FactorKind,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    async with durable_tenant_transaction(user.organization_id) as durable:
        await AuditService(durable).record(
            action=AuditAction.MFA_CODE_SEND_LIMITED,
            organization_id=user.organization_id,
            outcome=AuditOutcome.FAILURE,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"channel": CHANNELS[kind]},
        )


async def send(
    db: AsyncSession, *, user: User, kind: FactorKind, code: str, phone: str | None
) -> datetime:
    """Commit `code` for delivery to the user's address or `phone`. Returns its expiry."""
    if kind is FactorKind.SMS_CODE:
        if phone is None:
            raise InvalidPhoneNumberError
        message = second_factor_code_sms(to=phone, code=code)
        return await enqueue_sent_code(db, user.organization_id, message, lifetime=CODE_LIFETIME)
    return await enqueue_sent_code(
        db,
        user.organization_id,
        second_factor_code_email(to=user.email, code=code),
        lifetime=CODE_LIFETIME,
    )


# ── re-confirmation codes (`POST /me/reauthenticate/send`) ─────────────────────
#
# Not in the data model, which keeps a sign-in code on its pending sign-in and an
# enrollment code on its factor row, and is silent on re-confirmation. Kept in Redis,
# keyed by the session, for the code's 5 minutes: only a keyed digest (FR-005), one
# code per session (a newer send replaces it, as FR-029 has it for sign-in), and spent
# once by compare-and-delete. Losing Redis loses only an unexpired code; the user asks
# for another. Recorded as a decision the owner may overturn (PROJECT-LOG, T039).


def _reconfirmation_key(session_id: UUID) -> str:
    return f"factor_reconfirm:{session_id}"


def _reconfirmation_value(kind: str, code: str) -> str:
    return f"{kind}:{sealing.sent_code_digest(code).hex()}"


async def keep_reconfirmation_code(session_id: UUID, kind: FactorKind, code: str) -> None:
    await get_throttle().redis.set(
        _reconfirmation_key(session_id),
        _reconfirmation_value(kind.value, code),
        ex=int(CODE_LIFETIME.total_seconds()),
    )


async def spend_reconfirmation_code(session_id: UUID, kind: str, code: str) -> bool:
    spent = await get_throttle().redis.eval(  # type: ignore[misc]
        _CONSUME, 1, _reconfirmation_key(session_id), _reconfirmation_value(kind, code)
    )
    return bool(spent)
