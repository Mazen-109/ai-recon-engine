"""T085 — account emails through the outbox: render, seal, enqueue, deliver, scrub (R7).

Spec 001 sent mail from inside the request, before the transaction that made it true had
committed. A registration that failed after `_send` had mailed a working link for an
account that did not exist. Here the message is a row written in the request's own
transaction, with a `message.deliver` instruction beside it (FR-035): roll back, and
neither exists. The relay publishes the instruction after commit, and a worker delivers.

**The row holds a usable credential, so it is sealed.** The rendered message contains a
single-use link, and `one_time_tokens` stores only digests precisely so that the database
never holds one. The body is AES-GCM ciphertext bound to its row's id, and it is set to
NULL on delivery, when retries run out, and when the link has expired anyway (FR-036).

**Delivery is three short steps, and the provider is never called inside a transaction.**

1. *Claim.* Compare-and-set the instruction to `done`, so a second delivery of the same
   instruction (at-least-once, research R1) finds it taken and stops. Then schedule a
   follow-up **now**, before trying, even on the last attempt. A worker that dies mid-send
   leaves it behind: with retries left it is the next attempt, so a crash costs a delay and
   not the email; with none left it finds the attempts used up and scrubs the message as
   `attempt_lost`. Before the US6 security review the last attempt had no follow-up, and a
   crash there left a working link sealed in the table for good.
2. *Send*, outside any transaction.
3. *Record.* Delivered: scrub, and cancel the follow-up scheduled in step 1. Failed: keep
   it as the retry, or, with none left, mark the message `undelivered`, scrub it, and
   cancel the follow-up.

The first retry is scheduled `message_retry_base_seconds` out, which settings require to
exceed the provider timeout, so the retry cannot start while the attempt it backs up is
still waiting on SMTP.

Nothing here logs a body, an address, or a token. Logs carry the message id and kind.

**Spec 005 added a channel and a scrub.** A row's `channel` says whether its sealed body
is an email or a text, and which sender delivers it; email rows keep Spec 004's exact
format, so a body sealed before the change still opens. A message carrying a sign-in code
also gets a `message.scrub` instruction at its expiry, which erases the body if it is still
pending then: the delivery path only erases an expired body when it next runs, and FR-005
bounds how long a code may sit sealed here. AES-GCM itself now lives in `core/sealing.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics, sealing
from src.core.config import get_settings
from src.core.db import durable_tenant_transaction
from src.core.ids import new_id
from src.models.outbound_message import Channel, MessageKind, MessageState, OutboundMessage
from src.models.outbox import InstructionKind, InstructionStatus, OutboxInstruction
from src.models.user import normalize_email
from src.repositories.base import OrganizationContext, TenantRepository
from src.repositories.outbox import OutboxRepository
from src.services.email.adapters import get_email_sender
from src.services.email.base import EmailDeliveryError, EmailMessage
from src.services.sms.adapters import get_sms_sender
from src.services.sms.base import SmsDeliveryError, SmsMessage, SmsRejectedError

log = structlog.get_logger(__name__)

#: A notice carries no link, so nothing expires with it; a day is long enough to outlast
#: any provider outage the retries cover, and short enough that the row is soon inert.
_NOTICE_LIFETIME_SECONDS = 86_400


class UnsealError(ValueError):
    """The ciphertext does not open with this key for this message id."""


class OutboundMessageRepository(TenantRepository[OutboundMessage]):
    model = OutboundMessage

    async def lock(self, message_id: UUID) -> OutboundMessage | None:
        result = await self._session.execute(
            self._scoped().where(OutboundMessage.id == message_id).with_for_update()
        )
        return result.scalar_one_or_none()


# ── Sealing (research R7) ──────────────────────────────────────────────────────


def seal(message_id: UUID, message: EmailMessage | SmsMessage) -> bytes:
    """Encrypt the rendered message. The id is associated data, so a body moved onto
    another row does not open there. An email's JSON is Spec 004's, field for field."""
    if isinstance(message, SmsMessage):
        payload: dict[str, str | None] = {"to": message.to, "body": message.body}
    else:
        payload = {
            "to": message.to,
            "subject": message.subject,
            "text_body": message.text_body,
            "html_body": message.html_body,
        }
    return sealing.seal(sealing.message_key(), json.dumps(payload).encode(), message_id.bytes)


def unseal(
    message_id: UUID, sealed: bytes, channel: str = Channel.EMAIL.value
) -> EmailMessage | SmsMessage:
    try:
        plaintext = sealing.unseal(sealing.message_key(), sealed, message_id.bytes)
    except sealing.SealError as exc:
        raise UnsealError(str(message_id)) from exc
    if channel == Channel.SMS.value:
        return SmsMessage(**json.loads(plaintext))
    return EmailMessage(**json.loads(plaintext))


def recipient_hash(address: str) -> str:
    """A keyed digest of the normalized address: correlatable, not reversible by lookup."""
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, normalize_email(address).encode(), hashlib.sha256).hexdigest()


def phone_hash(phone: str) -> str:
    """`recipient_hash` for an E.164 number, under the same key and a distinct prefix."""
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, f"tel:{phone}".encode(), hashlib.sha256).hexdigest()


def _lifetime_seconds(kind: MessageKind) -> int:
    settings = get_settings()
    if kind in (MessageKind.CONFIRMATION, MessageKind.CONFIRMATION_RESEND):
        return settings.email_confirmation_ttl_seconds
    if kind is MessageKind.PASSWORD_RESET:
        return settings.password_reset_ttl_seconds
    return _NOTICE_LIFETIME_SECONDS


def retry_delay(attempt: int) -> timedelta:
    """FR-036's backoff after attempt `attempt`: base x 3^(n-1), capped."""
    settings = get_settings()
    seconds = min(
        settings.message_retry_base_seconds * 3 ** (attempt - 1),
        settings.message_retry_cap_seconds,
    )
    return timedelta(seconds=seconds)


# ── The request side ───────────────────────────────────────────────────────────


async def enqueue_email(
    session: AsyncSession,
    organization_id: UUID,
    kind: MessageKind,
    message: EmailMessage,
    *,
    lifetime: timedelta | None = None,
) -> UUID:
    """Record `message` in the caller's transaction. Nothing is sent here.

    The caller must already have bound `organization_id` on `session`: the row and its
    instruction are tenant rows, and `WITH CHECK` refuses them otherwise.

    `lifetime` is for a message carrying a sign-in code (Spec 005): it expires with the
    code, and a `message.scrub` at that moment erases it if it is still pending (FR-005).
    """
    message_id, _ = await _enqueue(
        session,
        organization_id,
        kind,
        Channel.EMAIL,
        recipient_hash(message.to),
        message,
        lifetime,
    )
    return message_id


async def enqueue_sms(
    session: AsyncSession,
    organization_id: UUID,
    kind: MessageKind,
    message: SmsMessage,
    *,
    lifetime: timedelta | None = None,
) -> UUID:
    """`enqueue_email` for a text (Spec 005 research R7). The same guarantees hold."""
    message_id, _ = await _enqueue(
        session, organization_id, kind, Channel.SMS, phone_hash(message.to), message, lifetime
    )
    return message_id


async def enqueue_sent_code(
    session: AsyncSession,
    organization_id: UUID,
    message: EmailMessage | SmsMessage,
    *,
    lifetime: timedelta,
) -> datetime:
    """A `second_factor_code` message by either channel. Returns its expiry, so the code's
    own record can carry the same instant and the two never disagree (FR-005)."""
    if isinstance(message, SmsMessage):
        channel, recipient = Channel.SMS, phone_hash(message.to)
    else:
        channel, recipient = Channel.EMAIL, recipient_hash(message.to)
    _, expires_at = await _enqueue(
        session,
        organization_id,
        MessageKind.SECOND_FACTOR_CODE,
        channel,
        recipient,
        message,
        lifetime,
    )
    return expires_at


async def _enqueue(
    session: AsyncSession,
    organization_id: UUID,
    kind: MessageKind,
    channel: Channel,
    recipient: str,
    message: EmailMessage | SmsMessage,
    lifetime: timedelta | None,
) -> tuple[UUID, datetime]:
    context = OrganizationContext(organization_id)
    message_id = new_id()
    # The database's clock, read once: the expiry and the scrub that enforces it are then
    # the same instant, rather than two `now()`s that the scrub could precede.
    now = (await session.execute(select(func.now()))).scalar_one()
    expires_at = now + (lifetime or timedelta(seconds=_lifetime_seconds(kind)))
    OutboundMessageRepository(session, context).add(
        OutboundMessage(
            id=message_id,
            kind=kind.value,
            channel=channel.value,
            recipient_hash=recipient,
            sealed_body=seal(message_id, message),
            expires_at=expires_at,
        )
    )
    outbox = OutboxRepository(session, context)
    outbox.enqueue(InstructionKind.MESSAGE_DELIVER, message_id)
    if lifetime is not None:
        outbox.enqueue(InstructionKind.MESSAGE_SCRUB, message_id, available_at=expires_at)
    return message_id, expires_at


# ── The worker side: `message.deliver` ─────────────────────────────────────────


async def _claim(session: AsyncSession, context: OrganizationContext, instruction_id: UUID) -> bool:
    claimed = await session.execute(
        update(OutboxInstruction)
        .where(
            OutboxInstruction.organization_id == context.organization_id,
            OutboxInstruction.id == instruction_id,
            OutboxInstruction.status.in_(
                (InstructionStatus.PENDING.value, InstructionStatus.DISPATCHED.value)
            ),
        )
        .values(status=InstructionStatus.DONE.value, finished_at=func.now())
        .returning(OutboxInstruction.id)
    )
    return claimed.first() is not None


def _finish(message: OutboundMessage, state: MessageState, error: str | None) -> None:
    message.state = state.value
    message.last_error = error
    message.sealed_body = None
    if state is MessageState.DELIVERED:
        message.delivered_at = func.now()
    else:
        metrics.increment(metrics.MESSAGES_UNDELIVERED)
        log.warning(
            "message_undelivered", message_id=str(message.id), kind=message.kind, error=error
        )


async def handle_deliver(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    # 1. Claim, schedule the retry, and take the sealed body out.
    async with durable_tenant_transaction(context.organization_id) as session:
        if not await _claim(session, context, instruction.id):
            return
        message = await OutboundMessageRepository(session, context).lock(instruction.subject_id)
        if message is None or message.state != MessageState.PENDING.value:
            return
        now = (await session.execute(select(func.now()))).scalar_one()
        if message.expires_at <= now or message.sealed_body is None:
            _finish(message, MessageState.UNDELIVERED, "expired")
            return
        max_attempts = get_settings().message_max_retries + 1
        if message.attempts >= max_attempts:
            # The follow-up of a last attempt whose worker never came back to record it.
            _finish(message, MessageState.UNDELIVERED, "attempt_lost")
            return
        message.attempts += 1
        attempt = message.attempts
        retries_left = attempt < max_attempts
        follow_up_id = (
            OutboxRepository(session, context)
            .enqueue(
                InstructionKind.MESSAGE_DELIVER,
                message.id,
                available_at=now + retry_delay(attempt),
                correlation_id=instruction.correlation_id,
            )
            .id
        )
        sealed = bytes(message.sealed_body)
        message_id, kind, channel = message.id, message.kind, message.channel

    # 2. Send, holding no transaction open across the provider.
    error: str | None = None
    retryable = False
    try:
        opened = unseal(message_id, sealed, channel)
        if isinstance(opened, SmsMessage):
            await get_sms_sender().send(opened)
        else:
            await get_email_sender().send(opened)
    except UnsealError:
        error = "unseal_failed"  # a wrong key does not get better with time
    except (EmailDeliveryError, SmsDeliveryError):
        error, retryable = "provider_unavailable", True
    except SmsRejectedError:
        error = "provider_rejected"  # a bad number does not get better with time either

    # 3. Record the outcome.
    async with durable_tenant_transaction(context.organization_id) as session:
        message = await OutboundMessageRepository(session, context).lock(message_id)
        if message is None or message.state != MessageState.PENDING.value:
            return
        if error is None:
            _finish(message, MessageState.DELIVERED, None)
            log.info("message_delivered", message_id=str(message_id), kind=kind, attempt=attempt)
        elif retryable and retries_left:
            message.last_error = error
            log.warning(
                "message_delivery_failed",
                message_id=str(message_id),
                kind=kind,
                attempt=attempt,
                error=error,
            )
            return
        else:
            _finish(message, MessageState.UNDELIVERED, error)
        await OutboxRepository(session, context).finish(follow_up_id)


# ── The worker side: `message.scrub` (Spec 005, FR-005) ─────────────────────────


async def handle_scrub(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    """Erase a code-bearing message that is still pending once its code has expired.

    Delivery erases an expired body too, but only when a delivery attempt next runs, which
    may be minutes after expiry. This runs at the expiry itself. Idempotent: a message that
    was delivered, already scrubbed, or is somehow not yet expired is left alone.
    """
    async with durable_tenant_transaction(context.organization_id) as session:
        if not await _claim(session, context, instruction.id):
            return
        message = await OutboundMessageRepository(session, context).lock(instruction.subject_id)
        if message is None or message.state != MessageState.PENDING.value:
            return
        now = (await session.execute(select(func.now()))).scalar_one()
        if message.expires_at > now:
            return
        _finish(message, MessageState.UNDELIVERED, "expired")
