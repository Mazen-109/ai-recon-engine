"""T027 — the outbox relay: the only bridge from a committed transaction to the queue.

Run as its own process (`python -m src.workers.relay`). Each pass claims due, pending
instructions, publishes each to Celery, and marks it dispatched — **publish, then mark**
(research R1). A relay that dies between the two leaves the rows pending and the next
pass publishes them again; that duplicate is harmless because a worker takes a scan by
compare-and-set (research R3), so the second delivery finds it taken and does nothing.
The opposite order would lose work: mark, crash, and the instruction is dispatched in the
table and absent from the queue.

**It connects as `recon_relay`**, which can read `outbox_instructions` across every
organization and update four bookkeeping columns, and holds no privilege on any other
table (migration 0013, research R4). The relay never learns what a scan targets: an
instruction is ids only.

`run_once` takes its session factory and its publisher as arguments so tests drive one
pass at a time without a broker or a background loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Protocol
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core import metrics
from src.core.config import get_settings
from src.core.logging import configure_logging
from src.models.outbox import InstructionKind
from src.repositories.outbox import claim_due, count_pending, mark_dispatched

log = structlog.get_logger(__name__)


class Publisher(Protocol):
    def __call__(
        self, kind: InstructionKind, instruction_id: UUID, organization_id: UUID
    ) -> None: ...


def celery_publisher(kind: InstructionKind, instruction_id: UUID, organization_id: UUID) -> None:
    """Send one instruction to the Celery task named for its kind.

    The payload is the instruction id and its organization — tenant-namespaced, as
    Principle III requires of queue payloads — and nothing a tenant wrote.
    """
    from src.workers.app import app

    app.send_task(
        kind.value,
        kwargs={"instruction_id": str(instruction_id), "organization_id": str(organization_id)},
    )


async def run_once(
    sessions: Callable[[], AsyncSession], publish: Publisher, *, batch: int | None = None
) -> int:
    """One relay pass. Returns how many instructions were published."""
    limit = batch or get_settings().relay_batch_size
    async with sessions() as session, session.begin():
        due = await claim_due(session, limit)
        published: list[UUID] = []
        for instruction in due:
            publish(InstructionKind(instruction.kind), instruction.id, instruction.organization_id)
            published.append(instruction.id)
            metrics.increment(metrics.OUTBOX_PUBLISHED, labels={"kind": instruction.kind})
        await mark_dispatched(session, published)
        metrics.gauge(metrics.OUTBOX_QUEUE_DEPTH, float(await count_pending(session)))
    return len(published)


def relay_sessionmaker() -> async_sessionmaker[AsyncSession]:
    url = get_settings().relay_database_url
    if not url:
        msg = "RELAY_DATABASE_URL is required to run the relay"
        raise RuntimeError(msg)
    engine = create_async_engine(url, pool_size=2, max_overflow=0, pool_pre_ping=True)
    return async_sessionmaker(engine, expire_on_commit=False)


async def main() -> None:  # pragma: no cover - the loop is exercised by quickstart, not unit tests
    configure_logging()
    sessions = relay_sessionmaker()
    interval = get_settings().relay_poll_interval_seconds
    log.info("relay_started", poll_interval_seconds=interval)
    while True:
        try:
            published = await run_once(sessions, celery_publisher)
        except Exception:
            # One failed pass must not end the process: the rows are still pending and the
            # next pass retries them. Logged with the stack so a persistent fault is seen.
            log.exception("relay_pass_failed")
            published = 0
        if published == 0:
            await asyncio.sleep(interval)


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())
