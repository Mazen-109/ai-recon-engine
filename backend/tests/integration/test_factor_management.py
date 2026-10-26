"""Spec 005 T053 — replacing and removing a factor (US3; FR-020, FR-021, FR-038, D13).

Written before a factor could be removed. Changing how an account is protected is the moment
an attacker who reached a session would most like to act, and the moment a user is most
likely to switch protection off by accident, so:

* **a replacement is seamless and exact**: the old authenticator works until the new one is
  proved, and stops at that moment;
* **removal needs a recent confirmation** (FR-003), and ends every other session and voids
  waiting pending sign-ins, as activation does (FR-021);
* **email is never left alone** (FR-038, D13): removing the last authenticator or SMS factor
  while email codes are on is refused with `409 email_would_be_alone` until confirmed, and
  then removes both; replacing the last one never touches email;
* **the owner is told**: `factor_replaced` and `factor_removed` emails;
* **an account left without a factor keeps no recovery codes**: they stood in for a factor
  that no longer exists (a decision recorded in PROJECT-LOG, Phase 6).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    FACTORS,
    VERIFY,
    RecordingEmailSender,
    bearer,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _active_kinds(session: AsyncSession, email: str) -> list[str]:
    rows = await session.execute(
        text(
            "SELECT f.kind FROM second_factors f JOIN users u ON u.id = f.user_id"
            " WHERE u.email_normalized = :e AND f.status = 'active' ORDER BY f.kind"
        ),
        {"e": email.lower()},
    )
    return [str(k) for k in rows.scalars()]


async def _verify_totp(api_client: Any, email: str, secret: str, offset: int = 0) -> Any:
    await sign_in_password(api_client, email)
    return await api_client.post(VERIFY, json={"method": "totp", "code": totp_now(secret, offset)})


class TestReplacingAnAuthenticator:
    async def test_the_old_one_works_until_the_new_one_is_proved(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        email, old = enrolled_user["email"], enrolled_user["secret"]
        headers = bearer(enrolled_user["access_token"])
        started = await api_client.post(FACTORS, headers=headers, json={"kind": "totp"})
        new = started.json()["totp_secret"]
        assert (await _verify_totp(api_client, email, old)).status_code == 200

        proved = await api_client.post(
            f"{FACTORS}/totp/proof",
            headers=headers,
            json={"code": totp_now(new), "acknowledged_recovery_terms": True},
        )
        assert proved.status_code == 200, proved.text
        assert (await _verify_totp(api_client, email, old, 1)).status_code == 401
        assert (await _verify_totp(api_client, email, new, 1)).status_code == 200

    async def test_replacing_the_last_one_leaves_email_alone(
        self, api_client: Any, email_enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        headers = bearer(email_enrolled_user["access_token"])
        started = await api_client.post(FACTORS, headers=headers, json={"kind": "totp"})
        proved = await api_client.post(
            f"{FACTORS}/totp/proof",
            headers=headers,
            json={
                "code": totp_now(started.json()["totp_secret"]),
                "acknowledged_recovery_terms": True,
            },
        )
        assert proved.status_code == 200, proved.text
        assert await _active_kinds(owner_session, email_enrolled_user["email"]) == [
            "email_code",
            "totp",
        ]


class TestRemovingAFactor:
    async def test_it_needs_a_recent_confirmation(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await owner_session.execute(
            text(
                "UPDATE sessions SET reauthenticated_at = now() - interval '10 minutes'"
                " FROM users u WHERE u.id = sessions.user_id AND u.email_normalized = :e"
            ),
            {"e": enrolled_user["email"].lower()},
        )
        await owner_session.commit()
        response = await api_client.delete(
            f"{FACTORS}/totp", headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 403
        assert response.json()["error_code"] == "reauthentication_required"

    async def test_it_ends_other_sessions_and_voids_waiting_sign_ins(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        other = (await _verify_totp(api_client, email, enrolled_user["secret"])).json()
        await sign_in_password(api_client, email)  # a pending sign-in, left waiting

        removed = await api_client.delete(
            f"{FACTORS}/totp", headers=bearer(enrolled_user["access_token"])
        )
        assert removed.status_code == 200, removed.text

        assert (
            await api_client.get(FACTORS, headers=bearer(other["access_token"]))
        ).status_code == 401
        assert (
            await api_client.get(FACTORS, headers=bearer(enrolled_user["access_token"]))
        ).status_code == 200
        waiting = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"], 1)}
        )
        assert waiting.status_code == 401
        assert waiting.json()["error_code"] == "pending_sign_in_invalid"

    async def test_the_last_one_takes_the_recovery_codes_with_it(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        response = await api_client.delete(
            f"{FACTORS}/totp", headers=bearer(enrolled_user["access_token"])
        )
        assert response.json()["recovery_codes_remaining"] == 0
        signed_in = await sign_in_password(api_client, enrolled_user["email"])
        assert "access_token" in signed_in.json(), "the password alone signs in again"

    async def test_the_owner_is_told(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        await outbox.delivered()
        outbox.clear()
        await api_client.delete(f"{FACTORS}/totp", headers=bearer(enrolled_user["access_token"]))
        notices = [m for m in await outbox.delivered() if m.to.lower() == enrolled_user["email"]]
        assert len(notices) == 1
        assert enrolled_user["secret"] not in notices[0].text_body


class TestEmailIsNeverLeftAlone:
    async def test_removing_the_last_companion_is_refused_until_confirmed(
        self, api_client: Any, email_enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        headers = bearer(email_enrolled_user["access_token"])
        refused = await api_client.delete(f"{FACTORS}/totp", headers=headers)
        assert refused.status_code == 409
        assert refused.json()["error_code"] == "email_would_be_alone"
        assert await _active_kinds(owner_session, email_enrolled_user["email"]) == [
            "email_code",
            "totp",
        ]

        confirmed = await api_client.delete(
            f"{FACTORS}/totp", headers=headers, params={"confirm_email_removal": "true"}
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["factors"] == []
        assert await _active_kinds(owner_session, email_enrolled_user["email"]) == []

    async def test_email_itself_can_be_removed_without_asking(
        self, api_client: Any, email_enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        response = await api_client.delete(
            f"{FACTORS}/email_code", headers=bearer(email_enrolled_user["access_token"])
        )
        assert response.status_code == 200, response.text
        assert await _active_kinds(owner_session, email_enrolled_user["email"]) == ["totp"]

    async def test_a_cascade_is_audited_as_such(
        self, api_client: Any, email_enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await api_client.delete(
            f"{FACTORS}/totp",
            headers=bearer(email_enrolled_user["access_token"]),
            params={"confirm_email_removal": "true"},
        )
        metadata = (
            await owner_session.execute(
                text(
                    "SELECT a.metadata FROM audit_entries a JOIN users u"
                    " ON u.id = a.actor_user_id WHERE u.email_normalized = :e"
                    " AND a.action = 'mfa.factor_removed'"
                ),
                {"e": email_enrolled_user["email"].lower()},
            )
        ).scalar_one()
        assert metadata["kind"] == "totp"
        assert metadata["cascaded"] is True
