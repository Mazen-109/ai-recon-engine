"""T058 — the account-enumeration surface (FR-006, research.md R4).

Every public endpoint that takes an email address is an oracle if it behaves
differently for a registered one. Identical bodies are necessary but not sufficient:
timing leaks the same fact, which is why sign-in verifies against a dummy hash when the
address is unknown.
"""

from __future__ import annotations

import time

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]


class TestResponseParity:
    async def test_registration_parity(self, api_client, confirmed_user, outbox) -> None:
        known = await api_client.post(
            "/api/v1/auth/register",
            json={"email": confirmed_user, "password": VALID_PASSWORD},
        )
        unknown = await api_client.post(
            "/api/v1/auth/register",
            json={"email": "nobody-here@example.com", "password": VALID_PASSWORD},
        )
        assert known.status_code == unknown.status_code
        assert known.json() == unknown.json()

    async def test_reset_request_parity(self, api_client, confirmed_user, clean_redis) -> None:
        known = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": confirmed_user}
        )
        unknown = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": "nobody-here@example.com"}
        )
        assert known.status_code == unknown.status_code
        assert known.json() == unknown.json()

    async def test_login_parity(self, api_client, confirmed_user, clean_redis) -> None:
        wrong = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": "Wrong!Pass9"}
        )
        unknown = await api_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody-here@example.com", "password": "Wrong!Pass9"},
        )
        assert wrong.status_code == unknown.status_code
        assert wrong.json()["detail"] == unknown.json()["detail"]
        assert wrong.json()["error_code"] == unknown.json()["error_code"]


class TestTimingParity:
    async def test_unknown_address_is_not_measurably_faster(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """Constant-shape responses with variable timing still leak.

        The comparison is deliberately loose — this is a coarse guard against the
        *structural* mistake of skipping the hash entirely for an unknown user, not a
        precise side-channel measurement, which a shared CI runner cannot make.
        """

        async def timed(email: str) -> float:
            start = time.perf_counter()
            await api_client.post(
                "/api/v1/auth/login", json={"email": email, "password": "Wrong!Pass9"}
            )
            return time.perf_counter() - start

        # Warm the hasher so the first call does not dominate.
        await timed(confirmed_user)

        async def best_of_three(email: str) -> float:
            samples = [await timed(email) for _ in range(3)]
            return min(samples)

        known = await best_of_three(confirmed_user)
        unknown = await best_of_three("nobody-here@example.com")

        assert unknown > known * 0.25, (
            f"unknown-address sign-in returned in {unknown:.4f}s versus {known:.4f}s for a "
            "known address — the dummy-hash verification is probably being skipped"
        )
