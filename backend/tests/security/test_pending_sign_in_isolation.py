"""Spec 005 T025 — the pending sign-in is read before any session exists, so its tenant
binding is the whole of its isolation (CR-Tenancy, research R2).

The cookie is `<organization_id>.<secret>`. The request binds the organization from the
prefix, then looks the row up by the digest of the **whole** value, under RLS. So a prefix
changed to another organization must find nothing: not the other tenant's rows (RLS), and
not this tenant's row either (the digest no longer matches). Both halves are asserted, by
answering exactly as a missing cookie does.

Factors are per user even inside one organization's schema, so the second class checks the
user boundary too: one account's overview never shows another's factor.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from tests.conftest import FACTORS, VERIFY, bearer, sign_in_password, totp_now

pytestmark = [pytest.mark.security, pytest.mark.asyncio]


class TestThePrefix:
    async def test_another_organizations_prefix_finds_nothing(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        value = api_client.cookies.get("pending_sign_in")
        _, secret = value.split(".", 1)
        api_client.cookies.set("pending_sign_in", f"{uuid4()}.{secret}", path="/api/v1/auth")
        response = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"

    @pytest.mark.parametrize("value", ["", "no-separator", "not-a-uuid.abc", "."])
    async def test_a_malformed_value_finds_nothing(
        self, api_client: Any, enrolled_user: dict[str, Any], value: str
    ) -> None:
        api_client.cookies.set("pending_sign_in", value, path="/api/v1/auth")
        response = await api_client.post(VERIFY, json={"method": "totp", "code": "123456"})
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"


class TestFactorsBelongToOneUser:
    async def test_another_accounts_overview_shows_none_of_them(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: Any,
    ) -> None:
        other_email = f"other-{uuid4().hex[:10]}@example.com"
        await api_client.post(
            "/api/v1/auth/register", json={"email": other_email, "password": "Recon!Engine7"}
        )
        token = await outbox.latest_token(other_email)
        await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        other = (await sign_in_password(api_client, other_email)).json()["access_token"]

        overview = (await api_client.get(FACTORS, headers=bearer(other))).json()
        assert overview["factors"] == []
        assert overview["recovery_codes_remaining"] == 0
