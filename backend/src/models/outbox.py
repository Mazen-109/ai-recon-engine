"""T017 — the transactional outbox (research R1).

An instruction is written in the same transaction as the thing it concerns, and the relay
publishes it only after that transaction commits. That is the whole of FR-004: a scan
exists if and only if its transaction committed, and no worker can be handed work for a
scan that does not exist.

**`subject_id` has no foreign key.** An instruction may outlive its subject — a target
deleted while its scan's instruction is in flight — and the worker that finds the subject
missing must mark the instruction done and stop, not fail (FR-034).

**The payload is ids only.** `recon_relay` can read every row of this table across
organizations (research R4), so nothing here may be tenant data beyond the fact that work
exists: no target value, no address, no message body.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, SmallInteger, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class InstructionKind(enum.StrEnum):
    SCAN_RUN = "scan.run"
    SCAN_LEASE_CHECK = "scan.lease_check"
    SCAN_DEADLINE = "scan.deadline"
    MESSAGE_DELIVER = "message.deliver"
    # Spec 005: delayed recovery's two steps (research R6), and the erase of a
    # code-bearing message at its expiry (research R7, FR-005).
    RECOVERY_REMIND = "recovery.remind"
    RECOVERY_COMPLETE = "recovery.complete"
    MESSAGE_SCRUB = "message.scrub"


class InstructionStatus(enum.StrEnum):
    PENDING = "pending"
    DISPATCHED = "dispatched"
    DONE = "done"
    #: FR-025's dead letter. Kept until a retention decision says otherwise.
    DEAD = "dead"


def _in(column: str, values: type[enum.StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class OutboxInstruction(Base):
    __tablename__ = "outbox_instructions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    subject_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    #: FR-032 — copied from the originating request, bound into every worker log line.
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=InstructionStatus.PENDING.value
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("kind", InstructionKind), name="ck_outbox_kind"),
        CheckConstraint(_in("status", InstructionStatus), name="ck_outbox_status"),
        Index("ix_outbox_due", "available_at", postgresql_where=text("status = 'pending'")),
        Index("ix_outbox_subject", "subject_id"),
    )
