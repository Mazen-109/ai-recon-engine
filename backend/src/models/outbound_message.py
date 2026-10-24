"""T080 — an account email waiting for, or past, delivery (FR-035, FR-036, research R7).

The row is written in the same transaction as the change it reports or the token it
carries, with a `message.deliver` instruction beside it. Roll back, and neither exists.

**The body is sealed.** A confirmation or reset message contains a working single-use
link, and `one_time_tokens` was designed never to hold one in a usable form. So the
rendered message is AES-GCM ciphertext here, and it is set to NULL once it has been
delivered, once its retries are exhausted, and once the token it carries has expired.
What remains for the operator is the kind, a keyed hash of the recipient, the attempts
and the outcome — enough to answer "did it go out", and nothing that could be replayed.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, SmallInteger, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class MessageKind(enum.StrEnum):
    CONFIRMATION = "confirmation"
    CONFIRMATION_RESEND = "confirmation_resend"
    PASSWORD_RESET = "password_reset"  # noqa: S105
    DUPLICATE_REGISTRATION = "duplicate_registration"
    PASSWORD_CHANGED = "password_changed"  # noqa: S105
    # Spec 005. Only `second_factor_code` carries a credential; the rest are notices.
    SECOND_FACTOR_CODE = "second_factor_code"
    FACTOR_ADDED = "factor_added"
    FACTOR_REPLACED = "factor_replaced"
    FACTOR_REMOVED = "factor_removed"
    RECOVERY_CODE_USED = "recovery_code_used"
    RECOVERY_CODES_REGENERATED = "recovery_codes_regenerated"
    SECOND_FACTOR_THROTTLED = "second_factor_throttled"
    RECOVERY_STARTED = "recovery_started"
    RECOVERY_REMINDER = "recovery_reminder"
    RECOVERY_CANCELLED = "recovery_cancelled"
    RECOVERY_COMPLETED = "recovery_completed"


class Channel(enum.StrEnum):
    """Spec 005 research R7. Which sender delivers the row, and how its body is read."""

    EMAIL = "email"
    SMS = "sms"


class MessageState(enum.StrEnum):
    PENDING = "pending"
    DELIVERED = "delivered"
    UNDELIVERED = "undelivered"


def _in(column: str, values: type[enum.StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class OutboundMessage(Base):
    __tablename__ = "outbound_messages"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=Channel.EMAIL.value, default=Channel.EMAIL.value
    )
    #: HMAC of the normalized address, so deliveries correlate without the address.
    recipient_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    sealed_body: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=MessageState.PENDING.value
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    #: A machine-readable code. Never the provider's free text, which can name hosts.
    last_error: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("kind", MessageKind), name="ck_outbound_messages_kind"),
        CheckConstraint(_in("state", MessageState), name="ck_outbound_messages_state"),
        CheckConstraint(_in("channel", Channel), name="ck_outbound_messages_channel"),
        # A finished message holds no link: the database refuses the row that would.
        CheckConstraint(
            "state = 'pending' OR sealed_body IS NULL", name="ck_outbound_messages_scrubbed"
        ),
        CheckConstraint("attempts >= 0", name="ck_outbound_messages_attempts"),
        Index("ix_outbound_messages_state", "state", "created_at"),
    )
