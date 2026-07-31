"""T048 — a pooled connection must carry no residual tenant context.

This is the single highest-value test in the foundational phase. If the organization
context were set with a plain ``SET`` instead of ``SET LOCAL`` / ``set_config(...,
true)``, the setting would survive on the pooled connection and the *next* request
served by that connection would run under the previous tenant's identity.

The failure would be silent, intermittent, and load-dependent — worst in production,
invisible in a single-threaded test. So it gets an explicit test rather than a
comment.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from src.core.db import current_org_context, get_sessionmaker, set_org_context


@pytest.mark.integration
class TestConnectionIsolation:
    async def test_context_is_visible_inside_its_transaction(
        self, configured_environment: None
    ) -> None:
        org = uuid4()
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, org)
            assert await current_org_context(session) == str(org)

    async def test_context_does_not_survive_the_transaction(
        self, configured_environment: None
    ) -> None:
        """The core guarantee: transaction-local, not connection-local."""
        org = uuid4()
        maker = get_sessionmaker()

        async with maker() as session:
            async with session.begin():
                await set_org_context(session, org)
                assert await current_org_context(session) == str(org)

            # New transaction on the same session, and therefore very likely the
            # same physical connection.
            async with session.begin():
                leaked = await current_org_context(session)

        assert leaked is None, (
            f"tenant context {leaked!r} survived its transaction. The context must be "
            f"set with set_config(..., is_local => true); a plain SET persists on the "
            f"pooled connection and leaks one tenant's identity into the next request."
        )

    async def test_context_does_not_leak_across_pooled_sessions(
        self, configured_environment: None
    ) -> None:
        """Exercise the pool directly: bind, release, re-acquire, and check."""
        org = uuid4()
        maker = get_sessionmaker()

        for _ in range(5):
            async with maker() as session, session.begin():
                await set_org_context(session, org)

        observed: list[str | None] = []
        for _ in range(5):
            async with maker() as session, session.begin():
                observed.append(await current_org_context(session))

        assert all(v is None for v in observed), (
            f"a recycled connection carried a tenant context: {observed}"
        )

    async def test_unscoped_session_sees_no_tenant_rows(self, configured_environment: None) -> None:
        """With no context bound, every RLS policy must match nothing.

        Fail-closed is the property under test. A missing context returning *all*
        rows instead of none would be the worst possible default.
        """
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            count = (await session.execute(text("SELECT count(*) FROM audit_entries"))).scalar_one()
        assert count == 0
