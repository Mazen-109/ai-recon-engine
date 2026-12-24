"""Spec 007 T011 — an MCP token is bound to one organization, enforced by RLS.

A token issued in organization A authenticates *as* a user in A, and is invisible to any
other tenant: another organization can neither list it nor revoke it, because the
`mcp_access_tokens` row is filtered out by row-level security — not found, never forbidden.
This proves the tenancy boundary at the database, below the web API.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import set_org_context
from src.services.mcp import auth
from tests.conftest import role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _a_user_in(org_id: UUID) -> UUID:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(
            text("SELECT id FROM users WHERE organization_id = :o LIMIT 1"), {"o": org_id}
        )
        row = result.mappings().one()
    return UUID(str(row["id"]))


async def test_a_token_authenticates_as_its_owner(
    app_session: AsyncSession, scan_tenant: dict[str, Any]
) -> None:
    org = scan_tenant["organization_id"]  # already a UUID from the fixture
    user = await _a_user_in(org)
    await set_org_context(app_session, org)

    issued = await auth.issue_token(app_session, organization_id=org, user_id=user, name="laptop")

    authenticated = await auth.authenticate(app_session, issued.secret)
    assert authenticated is not None
    assert authenticated.organization_id == org
    assert authenticated.user_id == user
    assert authenticated.token_id == issued.record.id

    listed = await auth.list_tokens(app_session)
    assert issued.record.id in {token.id for token in listed}


async def test_another_tenant_can_neither_see_nor_revoke_the_token(
    app_session: AsyncSession, scan_tenant: dict[str, Any]
) -> None:
    org = scan_tenant["organization_id"]  # already a UUID from the fixture
    user = await _a_user_in(org)
    await set_org_context(app_session, org)
    issued = await auth.issue_token(app_session, organization_id=org, user_id=user, name="laptop")

    # Switch the session to a different tenant: RLS now hides A's row entirely.
    other_org = uuid4()
    await set_org_context(app_session, other_org)

    assert await auth.list_tokens(app_session) == []
    revoked = await auth.revoke_token(
        app_session,
        organization_id=other_org,
        token_id=issued.record.id,
        actor_user_id=user,
    )
    assert revoked is False

    # Back in A, the token is untouched and can still be revoked by its owner.
    await set_org_context(app_session, org)
    assert await auth.revoke_token(
        app_session, organization_id=org, token_id=issued.record.id, actor_user_id=user
    )
    [row] = await auth.list_tokens(app_session)
    assert row.id == issued.record.id
    assert row.revoked_at is not None
    # A revoked token no longer authenticates.
    assert await auth.authenticate(app_session, issued.secret) is None
