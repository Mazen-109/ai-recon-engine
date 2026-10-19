"""Fixtures for the security tier.

`tenant_client_factory` exists because the generated cross-tenant matrix in
`test_cross_tenant.py` asked for it and **it had never been written**. The parametrized
test referencing it was skipped from Phase 2 onward — first because route discovery
returned nothing, so the missing fixture was never reached. Both halves had to be broken
for the suite to stay green; fixing one exposed the other.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

import pytest_asyncio

from tests.conftest import VALID_PASSWORD, organization_id_from_token


class TenantClient:
    """An `api_client` with one organization's bearer token attached.

    A thin wrapper rather than a second `AsyncClient`: the app is in-process and the
    middleware stack is what the assertions care about, so sharing the transport and
    varying only the credential is both cheaper and closer to what two real tenants do.
    """

    def __init__(self, client: Any, token: str, organization_id: UUID | None) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"}
        self.organization_id = organization_id

    def _with_credential(self, extra: dict[str, str] | None) -> dict[str, str]:
        """Merge caller headers over the bearer token, never in place of it.

        ``headers=`` used to collide with the credential this wrapper exists to attach —
        passing one through ``**kwargs`` raised ``TypeError: got multiple values for
        'headers'``, so the only way to send a header was to send no token. The four
        lifecycle routes need an `If-Match` *and* a credential on the same request.
        """
        return {**self._headers, **(extra or {})}

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        json_body = kwargs.pop("json", None)
        if json_body is None and method.upper() in {"POST", "PATCH", "PUT", "DELETE"}:
            json_body = {}
        headers = self._with_credential(kwargs.pop("headers", None))
        return await self._client.request(method, path, headers=headers, json=json_body, **kwargs)

    async def get(self, path: str, **kwargs: Any) -> Any:
        headers = self._with_credential(kwargs.pop("headers", None))
        return await self._client.get(path, headers=headers, **kwargs)

    async def post(self, path: str, **kwargs: Any) -> Any:
        headers = self._with_credential(kwargs.pop("headers", None))
        return await self._client.post(path, headers=headers, **kwargs)


@pytest_asyncio.fixture
async def tenant_client_factory(
    api_client: Any, outbox: Any, clean_redis: None
) -> AsyncIterator[Callable[[], Awaitable[tuple[TenantClient, UUID | None]]]]:
    """Produce an authenticated client in a brand-new organization, on demand.

    Registration creates exactly one organization per user (FR-013), so registering
    through the public endpoints is the cheapest way to obtain a genuinely separate
    tenant. Seeding rows directly would risk constructing a tenant state the application
    itself cannot produce — the reason `confirmed_user` goes through the real flow too.

    `clean_redis` is requested because each call burns per-source throttle budget: every
    in-process request resolves to the same client address, so a factory used several
    times in one test would otherwise trip the sign-in limiter and fail for a reason
    unrelated to isolation.
    """

    async def _make() -> tuple[TenantClient, UUID | None]:
        email = f"tenant-{uuid4().hex[:12]}@example.com"

        registered = await api_client.post(
            "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
        )
        assert registered.status_code == 202, registered.text

        confirmed = await api_client.post(
            "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(email)}
        )
        assert confirmed.status_code == 200, confirmed.text

        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": email, "password": VALID_PASSWORD}
        )
        assert signed_in.status_code == 200, signed_in.text

        token = str(signed_in.json()["access_token"])
        return TenantClient(api_client, token, organization_id_from_token(token)), None

    yield _make
