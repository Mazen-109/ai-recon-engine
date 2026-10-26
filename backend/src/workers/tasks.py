"""T030 — the worker's tasks, and the prologue every one of them shares.

The relay publishes `{instruction_id, organization_id}` to a task named for the
instruction's kind. Each task runs `execute()`, which:

1. **binds the tenant before reading anything.** A worker holds no cross-tenant privilege
   (research R4); it is an ordinary `recon_app` session that learns its organization from
   the instruction it was handed. `tenant_transaction()` binds `app.current_org_id` as the
   first statement of every transaction it opens, because the binding is
   transaction-local and a step that opens a second transaction is a step that would
   otherwise run unbound. `tests/integration/test_worker_tenancy.py` holds that line;
2. **binds the trace before logging anything.** The instruction carries the correlation ID
   of the request that caused it, and every log line the task writes carries it (FR-032);
3. **treats a missing or finished instruction as already handled.** Delivery is
   at-least-once, so a second delivery of finished work is normal, not an error;
4. **hands off to the kind's handler.** Handlers are registered by the user stories that
   build them (`scan.run` in US1, `scan.lease_check` in US1, `scan.deadline` in US4,
   `message.deliver` in US6, and Spec 005's `message.scrub`, `recovery.remind` and
   `recovery.complete`). A kind with no handler yet is dead-lettered with a reason
   rather than dropped, so a deployment ahead of its code fails visibly.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

import structlog

from src.core.correlation import bind_request_context
from src.models.outbox import InstructionKind, InstructionStatus, OutboxInstruction
from src.repositories.base import OrganizationContext
from src.repositories.outbox import OutboxRepository
from src.services.email.outbox import handle_deliver, handle_scrub
from src.services.factors.delayed_recovery import handle_complete, handle_remind
from src.services.scans.execution import (
    handle_deadline,
    handle_lease_check,
    handle_run,
    tenant_transaction,
)
from src.workers.app import app, run

log = structlog.get_logger(__name__)

Handler = Callable[[OrganizationContext, OutboxInstruction], Awaitable[None]]

#: One handler per kind. A kind missing here is dead-lettered with `no_handler`.
HANDLERS: dict[InstructionKind, Handler] = {
    InstructionKind.SCAN_RUN: handle_run,
    InstructionKind.SCAN_LEASE_CHECK: handle_lease_check,
    InstructionKind.SCAN_DEADLINE: handle_deadline,
    InstructionKind.MESSAGE_DELIVER: handle_deliver,
    InstructionKind.MESSAGE_SCRUB: handle_scrub,
    InstructionKind.RECOVERY_REMIND: handle_remind,
    InstructionKind.RECOVERY_COMPLETE: handle_complete,
}

__all__ = ["HANDLERS", "execute", "tenant_transaction"]


async def execute(instruction_id: UUID, organization_id: UUID) -> None:
    structlog.contextvars.clear_contextvars()
    context = OrganizationContext(organization_id)
    async with tenant_transaction(context) as session:
        instruction = await OutboxRepository(session, context).get(instruction_id)
        if instruction is None or instruction.status in (
            InstructionStatus.DONE.value,
            InstructionStatus.DEAD.value,
        ):
            return
        bind_request_context(
            correlation_id=str(instruction.correlation_id),
            organization_id=str(organization_id),
        )
        kind = InstructionKind(instruction.kind)
        handler = HANDLERS.get(kind)
        if handler is None:
            log.error(
                "instruction_has_no_handler", kind=kind.value, instruction_id=str(instruction_id)
            )
            await OutboxRepository(session, context).finish(
                instruction.id, dead=True, error="no_handler"
            )
            return
        session.expunge(instruction)
    await handler(context, instruction)


def _celery_task(kind: InstructionKind) -> None:
    @app.task(name=kind.value, bind=False)  # type: ignore[untyped-decorator]  # celery is untyped
    def _task(instruction_id: str, organization_id: str) -> None:
        run(execute(UUID(instruction_id), UUID(organization_id)))


for _kind in InstructionKind:
    _celery_task(_kind)
