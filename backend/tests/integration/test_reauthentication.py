"""Spec 005 T024 — recent confirmation before security changes (FR-003, D7, research R9).

An open session is not enough to change how an account is protected: an unattended laptop,
or a stolen access token, must not be able to add a factor of the thief's choosing. So the
session must have confirmed the password, and a current second factor once one is active,
within the last five minutes.

Time is moved by ageing `sessions.reauthenticated_at` on the owner connection rather than
by waiting. That changes **when** the confirmation happened, never **whether** the route
checks it.

The last class is FR-027 from the other side: nothing **outside** security management asks
for this, so a password-only session can still use the rest of the product (D6).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    FACTORS,
    REAUTHENTICATE,
    VALID_PASSWORD,
    bearer,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _age_confirmation(session: AsyncSession, email: str, minutes: int = 6) -> None:
    await session.execute(
        text(
            "UPDATE sessions"
            " SET reauthenticated_at = reauthenticated_at - make_interval(mins => :m)"
            " FROM users u WHERE u.id = sessions.user_id AND u.email_normalized = :e"
        ),
        {"m": minutes, "e": email.lower()},
    )
    await session.commit()


class TestTheWindow:
    async def test_signing_in_opens_it(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        assert response.status_code == 201, response.text

    @pytest.mark.parametrize("route", ["start", "proof"])
    async def test_it_lapses_after_five_minutes(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
        route: str,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        started = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        await _age_confirmation(owner_session, confirmed_user)
        if route == "start":
            response = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        else:
            response = await api_client.post(
                f"{FACTORS}/totp/proof",
                headers=bearer(token),
                json={
                    "code": totp_now(started.json()["totp_secret"]),
                    "acknowledged_recovery_terms": True,
                },
            )
        assert response.status_code == 403
        assert response.json()["error_code"] == "reauthentication_required"

    async def test_confirming_reopens_it(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        await _age_confirmation(owner_session, confirmed_user)
        confirmed = await api_client.post(
            REAUTHENTICATE, headers=bearer(token), json={"password": VALID_PASSWORD}
        )
        assert confirmed.status_code == 204
        response = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        assert response.status_code == 201


class TestOnceAFactorIsActive:
    async def test_the_password_alone_does_not_confirm(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        token = enrolled_user["access_token"]
        await _age_confirmation(owner_session, enrolled_user["email"])
        response = await api_client.post(
            REAUTHENTICATE, headers=bearer(token), json={"password": VALID_PASSWORD}
        )
        assert response.status_code == 401
        assert response.json()["error_code"] == "second_factor_invalid"

    async def test_the_password_and_a_current_code_confirm(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        token = enrolled_user["access_token"]
        await _age_confirmation(owner_session, enrolled_user["email"])
        response = await api_client.post(
            REAUTHENTICATE,
            headers=bearer(token),
            json={
                "password": VALID_PASSWORD,
                "method": "totp",
                "code": totp_now(enrolled_user["secret"]),
            },
        )
        assert response.status_code == 204, response.text
        replacement = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        assert replacement.status_code == 201

    async def test_the_confirmation_is_audited(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await api_client.post(
            REAUTHENTICATE,
            headers=bearer(enrolled_user["access_token"]),
            json={
                "password": VALID_PASSWORD,
                "method": "totp",
                "code": totp_now(enrolled_user["secret"]),
            },
        )
        count = (
            await owner_session.execute(
                text(
                    "SELECT count(*) FROM audit_entries a JOIN users u ON u.id = a.actor_user_id"
                    " WHERE u.email_normalized = :e AND a.action = 'mfa.reauthenticated'"
                ),
                {"e": enrolled_user["email"].lower()},
            )
        ).scalar_one()
        assert count == 1


class TestNothingElseAsksForIt:
    @pytest.mark.parametrize("path", ["/api/v1/me", "/api/v1/projects", "/api/v1/me/sessions"])
    async def test_an_aged_password_only_session_still_works(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
        path: str,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        await _age_confirmation(owner_session, confirmed_user)
        assert (await api_client.get(path, headers=bearer(token))).status_code == 200
