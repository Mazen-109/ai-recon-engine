"""T168 — revocation cache keys are tenant-namespaced (Constitution III).

III states that cache keys MUST be tenant-namespaced, without exception. The two
revocation key families were addressed by bare session and user id, even though the
organization is known at every write and every read: `logout` holds a `Principal`,
the password-reset path holds the `User`, and `current_principal` has already decoded
the `org` claim before it asks.

There is no exploitable collision today because both ids are UUIDs — which is exactly
why this needs a test rather than a comment. The property is prophylactic, nothing
observable breaks when it regresses, and the next cache added here will be copied from
the shape of this one.

Run against an in-memory double rather than a container, matching `test_login_throttle`:
the assertions are about key construction, which a real Redis would not exercise any
harder.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from src.core.revocation import RevocationCache, _session_key, _user_cutoff_key


class FakeRedis:
    """The four operations RevocationCache uses."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def setex(self, key: str, ttl: int, value: str) -> None:
        self.values[key] = value
        self.ttls[key] = ttl

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def delete(self, key: str) -> None:
        self.values.pop(key, None)
        self.ttls.pop(key, None)

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, client: FakeRedis) -> None:
        self._client = client
        self._queued: list[str] = []

    def get(self, key: str) -> None:
        self._queued.append(key)

    async def execute(self) -> list[Any]:
        return [self._client.values.get(k) for k in self._queued]


@pytest.fixture
def cache() -> tuple[RevocationCache, FakeRedis]:
    fake = FakeRedis()
    return RevocationCache(fake), fake  # type: ignore[arg-type]


def test_session_key_carries_the_organization() -> None:
    org, session = uuid4(), uuid4()
    key = _session_key(organization_id=org, session_id=session)
    assert str(org) in key, f"no organization id in {key!r}"
    assert str(session) in key


def test_user_cutoff_key_carries_the_organization() -> None:
    org, user = uuid4(), uuid4()
    key = _user_cutoff_key(organization_id=org, user_id=user)
    assert str(org) in key, f"no organization id in {key!r}"
    assert str(user) in key


@pytest.mark.asyncio
async def test_session_revocation_does_not_cross_organizations(
    cache: tuple[RevocationCache, FakeRedis],
) -> None:
    """The same session id under two organizations is two independent entries.

    Synthetic — UUIDs do not actually collide. The point is that the namespace is
    load-bearing: if the org is dropped from the key, this fails.
    """
    revocation, _ = cache
    org_a, org_b, session_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()

    await revocation.revoke_session(organization_id=org_a, session_id=session_id)

    assert await revocation.is_revoked(
        organization_id=org_a, session_id=session_id, user_id=user_id, issued_at=0
    )
    assert not await revocation.is_revoked(
        organization_id=org_b, session_id=session_id, user_id=user_id, issued_at=0
    )


@pytest.mark.asyncio
async def test_user_cutoff_does_not_cross_organizations(
    cache: tuple[RevocationCache, FakeRedis],
) -> None:
    revocation, _ = cache
    org_a, org_b, session_id, user_id = uuid4(), uuid4(), uuid4(), uuid4()

    await revocation.revoke_user_before(organization_id=org_a, user_id=user_id, issued_before=100)

    assert await revocation.is_revoked(
        organization_id=org_a, session_id=session_id, user_id=user_id, issued_at=50
    )
    assert not await revocation.is_revoked(
        organization_id=org_b, session_id=session_id, user_id=user_id, issued_at=50
    )


@pytest.mark.asyncio
async def test_cutoff_still_spares_a_token_minted_in_the_same_second(
    cache: tuple[RevocationCache, FakeRedis],
) -> None:
    """Namespacing must not disturb the `<` boundary the caller's own new session
    depends on (see the Phase 3V `iat` repair)."""
    revocation, _ = cache
    org, session_id, user_id = uuid4(), uuid4(), uuid4()

    await revocation.revoke_user_before(organization_id=org, user_id=user_id, issued_before=100)

    assert await revocation.is_revoked(
        organization_id=org, session_id=session_id, user_id=user_id, issued_at=99
    )
    assert not await revocation.is_revoked(
        organization_id=org, session_id=session_id, user_id=user_id, issued_at=100
    )
