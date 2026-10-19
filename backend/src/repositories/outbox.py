"""T025 — the outbox, from both of its sides (research R1, R4).

Two roles touch `outbox_instructions` and they get two entry points, deliberately apart:

* **`OutboxRepository`** — the application role, tenant-scoped like every other
  repository. It writes an instruction in the caller's transaction, which is the entire
  mechanism: commit, and the work exists; roll back, and it never did (FR-004).
* **`claim_due` / `mark_dispatched` / `count_pending`** — the relay role, which can read
  every organization's rows in this one table and nothing else. These take a bare
  session because there is no tenant to scope to; the role's grants are the boundary,
  and `tests/integration/test_outbox_relay.py` proves they hold.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics
from src.core.correlation import get_correlation_id
from src.core.ids import new_id
from src.models.outbox import InstructionKind, InstructionStatus, OutboxInstruction
from src.repositories.base import TenantRepository


class OutboxRepository(TenantRepository[OutboxInstruction]):
    model = OutboxInstruction

    def enqueue(
        self,
        kind: InstructionKind,
        subject_id: UUID,
        *,
        available_at: datetime | None = None,
        correlation_id: UUID | None = None,
    ) -> OutboxInstruction:
        """Write an instruction into the caller's transaction. Nothing is published here.

        The correlation ID defaults to the current request's, so an instruction written
        while serving a request carries that request's trace across the queue (FR-032).
        A worker re-enqueueing (a retry, a deadline) passes the scan's own ID instead.
        """
        cid = correlation_id
        if cid is None:
            current = get_correlation_id()
            cid = UUID(current) if current else new_id()
        instruction = OutboxInstruction(
            id=new_id(), kind=kind.value, subject_id=subject_id, correlation_id=cid
        )
        if available_at is not None:
            instruction.available_at = available_at
        return self.add(instruction)

    async def finish(
        self, instruction_id: UUID, *, dead: bool = False, error: str | None = None
    ) -> None:
        """Mark an instruction done — or dead, FR-025's dead letter — from the worker."""
        if dead:
            metrics.increment(metrics.OUTBOX_DEAD)
        await self._session.execute(
            update(OutboxInstruction)
            .where(
                OutboxInstruction.organization_id == self.organization_id,
                OutboxInstruction.id == instruction_id,
            )
            .values(
                status=(InstructionStatus.DEAD if dead else InstructionStatus.DONE).value,
                last_error=error,
                finished_at=func.now(),
            )
        )


# ── The relay's side: recon_relay only ───────────────────────────────────────


async def claim_due(session: AsyncSession, limit: int) -> Sequence[OutboxInstruction]:
    """Lock up to `limit` due, pending instructions for this relay pass.

    `SKIP LOCKED` lets two relays run without publishing the same row twice in one pass;
    the lock lasts until the caller's transaction ends, which is after it has published
    and marked them.
    """
    result = await session.execute(
        select(OutboxInstruction)
        .where(
            OutboxInstruction.status == InstructionStatus.PENDING.value,
            OutboxInstruction.available_at <= func.now(),
        )
        .order_by(OutboxInstruction.available_at, OutboxInstruction.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return list(result.scalars())


async def mark_dispatched(session: AsyncSession, instruction_ids: Sequence[UUID]) -> None:
    if not instruction_ids:
        return
    await session.execute(
        update(OutboxInstruction)
        .where(OutboxInstruction.id.in_(instruction_ids))
        .values(
            status=InstructionStatus.DISPATCHED.value,
            dispatched_at=func.now(),
            attempts=OutboxInstruction.attempts + 1,
        )
        .execution_options(synchronize_session=False)
    )


async def count_pending(session: AsyncSession) -> int:
    """Queue depth for FR-038. Only the relay can count across organizations."""
    result = await session.execute(
        select(func.count())
        .select_from(OutboxInstruction)
        .where(OutboxInstruction.status == InstructionStatus.PENDING.value)
    )
    return int(result.scalar_one())
