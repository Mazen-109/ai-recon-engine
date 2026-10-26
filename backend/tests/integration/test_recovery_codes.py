"""Spec 005 T043 — recovery codes at sign-in, and a new set (FR-015, FR-017, D10).

Written before a recovery code could sign anyone in. A recovery code is the way back
after losing a device, so what is asserted is that it is exactly that and no more:

* it signs in **once**, and the session records `recovery_code`, never the factor it
  stood in for (data model, `auth_factor`);
* the second use is refused with **the same body** as a wrong code (FR-014);
* using one tells the owner by email, which carries no code, and is audited with the
  count that remains;
* the answer says how many remain, and so does any sign-in once 3 or fewer do (D10);
* a new set needs a recent confirmation, and voids every earlier code at the moment it
  exists (FR-017).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    RECOVERY_CODES,
    VERIFY,
    RecordingEmailSender,
    bearer,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _redeem(api_client: Any, email: str, code: str) -> Any:
    await sign_in_password(api_client, email)
    return await api_client.post(VERIFY, json={"method": "recovery_code", "code": code})


async def _latest_factors(session: AsyncSession, email: str) -> list[str]:
    factors = (
        await session.execute(
            text(
                "SELECT s.auth_factors FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE u.email_normalized = :e ORDER BY s.issued_at DESC LIMIT 1"
            ),
            {"e": email.lower()},
        )
    ).scalar_one()
    return list(factors)


class TestARecoveryCodeSignsInOnce:
    async def test_it_signs_in_and_records_itself(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        response = await _redeem(
            api_client, enrolled_user["email"], enrolled_user["recovery_codes"][0]
        )
        assert response.status_code == 200, response.text
        assert response.json()["recovery_codes_remaining"] == 9
        assert await _latest_factors(owner_session, enrolled_user["email"]) == [
            "password",
            "recovery_code",
        ]

    async def test_it_accepts_the_code_as_people_copy_it(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        """Lower case, spaces for the dash: normalized before it is compared."""
        code = enrolled_user["recovery_codes"][0].lower().replace("-", " ")
        response = await _redeem(api_client, enrolled_user["email"], code)
        assert response.status_code == 200, response.text

    async def test_the_second_use_is_refused_like_a_wrong_code(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        code = enrolled_user["recovery_codes"][0]
        assert (await _redeem(api_client, enrolled_user["email"], code)).status_code == 200
        again = await _redeem(api_client, enrolled_user["email"], code)
        wrong = await api_client.post(
            VERIFY, json={"method": "recovery_code", "code": "AAAAA-AAAAA"}
        )
        assert again.status_code == 401
        assert again.json()["error_code"] == "second_factor_invalid"
        assert again.json()["detail"] == wrong.json()["detail"]


class TestUsingOneIsToldAndRecorded:
    async def test_an_email_without_the_code_and_an_audit_entry(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        await outbox.delivered()
        outbox.clear()
        code = enrolled_user["recovery_codes"][0]
        await _redeem(api_client, enrolled_user["email"], code)

        notices = [m for m in await outbox.delivered() if m.to.lower() == enrolled_user["email"]]
        assert len(notices) == 1, [m.subject for m in notices]
        assert code not in notices[0].text_body
        assert code.replace("-", "") not in notices[0].text_body

        (metadata,) = (
            await owner_session.execute(
                text(
                    "SELECT a.metadata FROM audit_entries a JOIN users u"
                    " ON u.id = a.actor_user_id WHERE u.email_normalized = :e"
                    " AND a.action = 'mfa.recovery_code_used'"
                ),
                {"e": enrolled_user["email"].lower()},
            )
        ).one()
        assert metadata == {"remaining": 9}


class TestTheCountThatRemains:
    async def test_any_sign_in_says_so_once_three_or_fewer_remain(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        codes = enrolled_user["recovery_codes"]
        for code in codes[:6]:
            assert (await _redeem(api_client, enrolled_user["email"], code)).status_code == 200
        await sign_in_password(api_client, enrolled_user["email"])
        four_left = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert four_left.json()["recovery_codes_remaining"] is None

        assert (await _redeem(api_client, enrolled_user["email"], codes[6])).status_code == 200
        await sign_in_password(api_client, enrolled_user["email"])
        three_left = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"], 1)}
        )
        assert three_left.status_code == 200, three_left.text
        assert three_left.json()["recovery_codes_remaining"] == 3

    async def test_with_none_left_it_is_not_offered(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        for code in enrolled_user["recovery_codes"]:
            assert (await _redeem(api_client, enrolled_user["email"], code)).status_code == 200
        challenge = await sign_in_password(api_client, enrolled_user["email"])
        assert challenge.json()["methods"] == ["totp"]


class TestANewSet:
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
        response = await api_client.post(
            RECOVERY_CODES, headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 403
        assert response.json()["error_code"] == "reauthentication_required"

    async def test_every_earlier_code_stops_working_and_the_new_ones_work(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            RECOVERY_CODES, headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 201, response.text
        fresh = response.json()["codes"]

        stale = await _redeem(
            api_client, enrolled_user["email"], enrolled_user["recovery_codes"][1]
        )
        assert stale.status_code == 401
        works = await _redeem(api_client, enrolled_user["email"], fresh[0])
        assert works.status_code == 200, works.text
