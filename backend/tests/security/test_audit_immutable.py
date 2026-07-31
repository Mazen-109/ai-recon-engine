"""T031 — the application cannot modify or delete an audit entry (research.md R5).

Constitution Principle VI says the audit log is one "the application cannot modify or
delete". *Cannot*, not *does not* — so the test targets the database privilege and the
trigger, not the service layer. A service-layer-only guarantee is one refactor away
from being untrue, and nothing would fail.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import set_org_context

MUTATION_ERRORS = (ProgrammingError, DBAPIError)


async def _seed_organization(session: AsyncSession, org_id: str) -> None:
    """Create a real tenant for the entry to reference.

    ``audit_entries.organization_id`` gained a foreign key in migration 0003, so a
    fabricated id is no longer insertable. Both rows go in one transaction because the
    organization/owner pair references itself through a DEFERRABLE constraint.
    """
    user_id = str(uuid4())
    await session.execute(
        text(
            """
            INSERT INTO organizations (id, name, slug, owner_user_id)
            VALUES (:org, :slug, :slug, :user)
            """
        ),
        {"org": org_id, "slug": f"audit-{org_id[:8]}", "user": user_id},
    )
    await session.execute(
        text(
            """
            INSERT INTO users
                (id, organization_id, email, email_normalized, password_hash, status)
            VALUES (:user, :org, :email, :email, 'x', 'active')
            """
        ),
        {"user": user_id, "org": org_id, "email": f"audit-{user_id[:8]}@example.test"},
    )


async def _insert_entry(session: AsyncSession, org_id: str) -> str:
    entry_id = str(uuid4())
    await session.execute(
        text(
            """
            INSERT INTO audit_entries
                (id, organization_id, action, outcome, correlation_id, metadata)
            VALUES
                (:id, :org, 'auth.login_succeeded', 'success', :cid, '{}'::jsonb)
            """
        ),
        {"id": entry_id, "org": org_id, "cid": str(uuid4())},
    )
    return entry_id


@pytest.mark.security
class TestAuditImmutability:
    async def test_application_role_can_insert(self, app_session: AsyncSession) -> None:
        """Insert must work, or the append-only guarantee is just "no audit log"."""
        org = str(uuid4())
        async with app_session.begin():
            await set_org_context(app_session, org)
            await _seed_organization(app_session, org)
            entry_id = await _insert_entry(app_session, org)
            found = (
                await app_session.execute(
                    text("SELECT count(*) FROM audit_entries WHERE id = :id"), {"id": entry_id}
                )
            ).scalar_one()
        assert found == 1

    async def test_application_role_cannot_update(self, app_session: AsyncSession) -> None:
        org = str(uuid4())
        async with app_session.begin():
            await set_org_context(app_session, org)
            await _seed_organization(app_session, org)
            entry_id = await _insert_entry(app_session, org)

        with pytest.raises(MUTATION_ERRORS) as exc_info:
            async with app_session.begin():
                await set_org_context(app_session, org)
                await app_session.execute(
                    text("UPDATE audit_entries SET outcome = 'failure' WHERE id = :id"),
                    {"id": entry_id},
                )
        assert (
            "permission denied" in str(exc_info.value).lower()
            or "append-only" in str(exc_info.value).lower()
        )

    async def test_application_role_cannot_delete(self, app_session: AsyncSession) -> None:
        org = str(uuid4())
        async with app_session.begin():
            await set_org_context(app_session, org)
            await _seed_organization(app_session, org)
            entry_id = await _insert_entry(app_session, org)

        with pytest.raises(MUTATION_ERRORS) as exc_info:
            async with app_session.begin():
                await set_org_context(app_session, org)
                await app_session.execute(
                    text("DELETE FROM audit_entries WHERE id = :id"), {"id": entry_id}
                )
        assert (
            "permission denied" in str(exc_info.value).lower()
            or "append-only" in str(exc_info.value).lower()
        )

    async def test_application_role_cannot_truncate(self, app_session: AsyncSession) -> None:
        with pytest.raises(MUTATION_ERRORS):
            async with app_session.begin():
                await app_session.execute(text("TRUNCATE audit_entries"))

    async def test_privileges_are_revoked_not_merely_unused(
        self, app_session: AsyncSession
    ) -> None:
        """Assert the grant state directly, independent of any statement succeeding."""
        rows = (
            (
                await app_session.execute(
                    text(
                        """
                    SELECT privilege_type
                      FROM information_schema.role_table_grants
                     WHERE grantee = 'recon_app' AND table_name = 'audit_entries'
                    """
                    )
                )
            )
            .scalars()
            .all()
        )
        granted = {r.upper() for r in rows}
        assert "SELECT" in granted
        assert "INSERT" in granted
        assert not granted & {"UPDATE", "DELETE", "TRUNCATE"}, (
            f"recon_app holds mutating privileges on audit_entries: {granted}"
        )

    async def test_trigger_is_installed_as_a_second_barrier(
        self, app_session: AsyncSession
    ) -> None:
        """The revoke is what makes it true; the trigger catches a careless re-grant."""
        count = (
            await app_session.execute(
                text(
                    """
                    SELECT count(*) FROM pg_trigger
                     WHERE tgrelid = 'audit_entries'::regclass
                       AND tgname = 'audit_entries_no_mutation'
                       AND NOT tgisinternal
                    """
                )
            )
        ).scalar_one()
        assert count == 1
