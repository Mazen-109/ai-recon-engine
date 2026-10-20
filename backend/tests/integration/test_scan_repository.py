"""T022, T025 — the two repositories, at the point where the database decides.

* `ScanRepository.insert` turns FR-008's partial unique index into `ScanAlreadyActiveError`
  carrying the active scan's id. Only an *active* scan blocks a second one — a finished
  scan must not, or a target could be scanned exactly once.
* `OutboxRepository.enqueue` stamps the organization and the current request's
  correlation ID, which is how a trace crosses the queue (FR-032).

US2's T054 races two HTTP requests against the same index; this is the narrower claim
beneath it, that the repository reports the verdict correctly.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import get_sessionmaker, set_org_context
from src.models.outbox import InstructionKind
from src.models.scan import Scan, ScanBasis, ScanState
from src.models.target import TargetKind
from src.repositories.base import OrganizationContext
from src.repositories.outbox import OutboxRepository
from src.repositories.scan import ScanAlreadyActiveError, ScanRepository
from tests.conftest import insert_scan, role_sessions, seed_scan_tenant


@pytest.fixture
async def tenant(configured_environment: None) -> dict[str, UUID]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        return await seed_scan_tenant(session, label="repository")


def _new_scan(tenant: dict[str, UUID]) -> Scan:
    return Scan(
        project_id=tenant["project_id"],
        target_id=tenant["target_id"],
        target_value="fixture.example-fixture.com",
        target_kind=TargetKind.DOMAIN,
        basis=ScanBasis.OWNERSHIP.value,
        created_by_user_id=tenant["user_id"],
        correlation_id=uuid4(),
    )


async def _bound(session: AsyncSession, tenant: dict[str, UUID]) -> OrganizationContext:
    await set_org_context(session, tenant["organization_id"])
    return OrganizationContext(tenant["organization_id"])


async def test_a_second_active_scan_is_refused_naming_the_first(tenant: dict[str, UUID]) -> None:
    async with get_sessionmaker()() as session, session.begin():
        repo = ScanRepository(session, await _bound(session, tenant))
        first = await repo.insert(_new_scan(tenant))
        with pytest.raises(ScanAlreadyActiveError) as refused:
            await repo.insert(_new_scan(tenant))
        assert refused.value.active_scan_id == first.id
        # The savepoint kept the transaction usable: the first scan is still there.
        assert (await repo.find_active_for_target(tenant["target_id"])) is not None


async def test_a_finished_scan_does_not_block_the_next(tenant: dict[str, UUID]) -> None:
    async with role_sessions("migration_database_url")() as session, session.begin():
        await insert_scan(session, tenant, state="succeeded")
    async with get_sessionmaker()() as session, session.begin():
        repo = ScanRepository(session, await _bound(session, tenant))
        scan = await repo.insert(_new_scan(tenant))
        assert scan.state == ScanState.QUEUED


async def test_an_instruction_carries_the_request_correlation_id(tenant: dict[str, UUID]) -> None:
    request_id = uuid4()
    structlog.contextvars.bind_contextvars(correlation_id=str(request_id))
    try:
        async with get_sessionmaker()() as session, session.begin():
            repo = OutboxRepository(session, await _bound(session, tenant))
            instruction = repo.enqueue(InstructionKind.SCAN_RUN, uuid4())
            await session.flush()
            assert instruction.correlation_id == request_id
            assert instruction.organization_id == tenant["organization_id"]
    finally:
        structlog.contextvars.unbind_contextvars("correlation_id")


async def test_an_instruction_outside_a_request_gets_its_own_trace(
    tenant: dict[str, UUID],
) -> None:
    structlog.contextvars.clear_contextvars()
    async with get_sessionmaker()() as session, session.begin():
        repo = OutboxRepository(session, await _bound(session, tenant))
        instruction = repo.enqueue(InstructionKind.SCAN_RUN, uuid4())
        await session.flush()
        assert isinstance(instruction.correlation_id, UUID)
