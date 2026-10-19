"""T057 — registration creates exactly one organization and one owner, atomically.

FR-013. The interesting part is the circular foreign key: `organizations.owner_user_id`
references `users`, and `users.organization_id` references `organizations`. The FK is
`DEFERRABLE INITIALLY DEFERRED` so both rows can be inserted in one transaction. The
alternative — a nullable owner backfilled afterwards — permits an ownerless
organization to exist, which nothing downstream is prepared for.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _count(session, table: str, **where) -> int:
    clause = " AND ".join(f"{k} = :{k}" for k in where) or "TRUE"
    query = f"SELECT count(*) FROM {table} WHERE {clause}"  # noqa: S608 - literal table names
    result = await session.execute(text(query), where)
    return int(result.scalar_one())


class TestAtomicCreation:
    async def test_one_organization_and_one_user(
        self, api_client, owner_session, unique_email, outbox
    ) -> None:
        response = await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert response.status_code == 202

        row = (
            await owner_session.execute(
                text(
                    """
                    SELECT u.id, u.organization_id, u.status, o.owner_user_id
                      FROM users u JOIN organizations o ON o.id = u.organization_id
                     WHERE u.email_normalized = :email
                    """
                ),
                {"email": unique_email.lower()},
            )
        ).one()
        user_id, org_id, status, owner_user_id = row

        assert owner_user_id == user_id, "the registering user must own the organization"
        assert status == "pending_confirmation"
        assert await _count(owner_session, "users", organization_id=org_id) == 1

    async def test_registration_is_all_or_nothing(self, api_client, owner_session, outbox) -> None:
        """A rejected registration must leave no organization behind.

        An orphan organization is invisible to the user and to every tenant-scoped
        query, so it would accumulate silently.
        """
        before = await _count(owner_session, "organizations")
        response = await api_client.post(
            "/api/v1/auth/register", json={"email": "bad@example.com", "password": "weak"}
        )
        assert response.status_code == 400
        assert await _count(owner_session, "organizations") == before

    async def test_each_registration_gets_its_own_organization(
        self, api_client, owner_session, outbox
    ) -> None:
        """Spec Assumptions: personal organization by default, one member each."""
        emails = [f"iso-{i}-{id(self)}@example.com" for i in range(3)]
        for email in emails:
            await api_client.post(
                "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
            )

        rows = (
            (
                await owner_session.execute(
                    text("SELECT organization_id FROM users WHERE email_normalized = ANY(:emails)"),
                    {"emails": [e.lower() for e in emails]},
                )
            )
            .scalars()
            .all()
        )
        assert len(set(rows)) == 3, "organizations must not be shared between registrations"


class TestAuditAndMail:
    async def test_registration_is_audited(
        self, api_client, owner_session, unique_email, outbox
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        count = await _count(owner_session, "audit_entries", action="user.registered")
        assert count >= 1

    async def test_confirmation_email_is_sent_once(self, api_client, unique_email, outbox) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert len(await outbox.tokens_for(unique_email)) == 1

    async def test_duplicate_registration_notifies_the_genuine_owner(
        self, api_client, unique_email, outbox
    ) -> None:
        """FR-006 / US1 scenario 9 — the caller learns nothing, but the real owner
        is told that someone tried to register their address."""
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        await outbox.delivered()
        outbox.clear()

        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        [message] = await outbox.delivered()
        assert message.to.lower() == unique_email.lower()
        # It must not be a second usable confirmation link for an account the
        # attacker does not control.
        assert not await outbox.tokens_for(unique_email), (
            "a duplicate-registration notice must not carry a confirmation token"
        )
