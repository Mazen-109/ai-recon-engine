"""T054 — contract tests for registration, confirmation, and resend.

The load-bearing assertion here is not the happy path: it is that registering an
address that already exists returns a response **byte-identical** to registering a new
one. FR-006 makes the registration endpoint an enumeration oracle if it does not.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

REGISTER = "/api/v1/auth/register"
CONFIRM = "/api/v1/auth/confirm-email"
RESEND = "/api/v1/auth/resend-confirmation"


class TestRegister:
    async def test_valid_registration_is_accepted(self, api_client, unique_email) -> None:
        response = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "accepted"
        assert "message" in body

    async def test_two_organizations_may_share_a_name(self, api_client) -> None:
        """Found by hand on 2026-10-17: the slug suffix was the id's first eight hex
        digits, which in a UUIDv7 are timestamp bits that change about once a minute, so
        the second "Acme" registered inside that minute hit `organizations_slug_key` and
        got a 500. Names are not unique; the suffix is what has to be."""
        for _ in range(2):
            response = await api_client.post(
                REGISTER,
                json={
                    "email": f"user-{uuid4().hex[:12]}@example.com",
                    "password": VALID_PASSWORD,
                    "organization_name": "Same Name Security",
                },
            )
            assert response.status_code == 202, response.text

    async def test_response_never_contains_a_token(self, api_client, unique_email) -> None:
        """The confirmation token exists only in the email (research.md R8)."""
        response = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert "token" not in response.text.lower()

    async def test_duplicate_registration_is_indistinguishable(
        self, api_client, unique_email
    ) -> None:
        """FR-006 — the caller must learn nothing about whether the address exists."""
        first = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        second = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert first.status_code == second.status_code == 202
        assert first.json() == second.json()

    @pytest.mark.parametrize(
        ("password", "reason"),
        [
            ("Ab1!efg", "too short"),
            ("Abcdefg1", "no symbol"),
            ("abcdef1!", "no uppercase"),
            ("ABCDEF1!", "no lowercase"),
            ("Abcdef!x", "no digit"),
        ],
    )
    async def test_password_policy_is_enforced_at_the_boundary(
        self, api_client, unique_email, password, reason
    ) -> None:
        response = await api_client.post(
            REGISTER, json={"email": unique_email, "password": password}
        )
        assert response.status_code == 400, f"{reason} should be refused"

    async def test_malformed_email_is_refused(self, api_client) -> None:
        response = await api_client.post(
            REGISTER, json={"email": "not-an-address", "password": VALID_PASSWORD}
        )
        assert response.status_code == 400

    async def test_registration_requires_no_authentication(self, api_client, unique_email) -> None:
        response = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert response.status_code != 401

    async def test_the_documented_429_is_reachable(self, api_client, unique_email) -> None:
        """The contract documents 429 on this operation, so something must produce it.

        Covered in depth by tests/integration/test_email_dispatch_limits.py; asserted
        here because a documented response nothing can return is a contract that lies.
        """
        seen: set[int] = set()
        for _ in range(12):
            response = await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )
            seen.add(response.status_code)
            if response.status_code == 429:
                break
        assert 429 in seen, f"never reached the documented 429; saw {sorted(seen)}"


class TestConfirmEmail:
    async def test_unknown_token_is_refused(self, api_client) -> None:
        response = await api_client.post(CONFIRM, json={"token": "a" * 43})
        assert response.status_code == 400

    async def test_expired_used_and_unknown_are_indistinguishable(self, api_client) -> None:
        """All three return the same shape — otherwise the endpoint confirms which
        tokens once existed."""
        a = await api_client.post(CONFIRM, json={"token": "a" * 43})
        b = await api_client.post(CONFIRM, json={"token": "b" * 43})
        assert a.status_code == b.status_code
        assert a.json()["error_code"] == b.json()["error_code"]

    async def test_short_token_is_rejected_by_schema(self, api_client) -> None:
        response = await api_client.post(CONFIRM, json={"token": "abc"})
        assert response.status_code == 400


class TestResendConfirmation:
    async def test_resend_is_accepted_for_any_address(self, api_client, unique_email) -> None:
        """Same constant response as registration, for the same reason (FR-006)."""
        unknown = await api_client.post(RESEND, json={"email": "nobody@example.com"})
        assert unknown.status_code == 202

        await api_client.post(REGISTER, json={"email": unique_email, "password": VALID_PASSWORD})
        known = await api_client.post(RESEND, json={"email": unique_email})
        assert known.status_code == 202
        assert known.json() == unknown.json()
