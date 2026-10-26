"""Spec 005 T020 — enrolling an authenticator (US1; FR-001 to FR-004, FR-020, FR-023).

Written before the enrollment routes existed. The properties that matter are the ones a
plausible implementation gets subtly wrong:

* an **unproved** enrollment protects nothing and changes nothing about sign-in (FR-002);
* activation ends every **other** session and spares the caller's, in the database **and**
  in the access-token revocation cache, by id (FR-020, D5, research R10), which is the
  password change's asymmetry and its reasons;
* recovery codes are returned once and stored only as digests (FR-004);
* the secret is sealed at rest and never appears in the notice email (FR-005, FR-023).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    FACTORS,
    LOGIN,
    VALID_PASSWORD,
    bearer,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ME = "/api/v1/me"
REFRESH = "/api/v1/auth/refresh"


async def _start(api_client: Any, token: str) -> str:
    started = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
    assert started.status_code == 201, started.text
    return str(started.json()["totp_secret"])


async def _prove(api_client: Any, token: str, code: str) -> Any:
    return await api_client.post(
        f"{FACTORS}/totp/proof",
        headers=bearer(token),
        json={"code": code, "acknowledged_recovery_terms": True},
    )


async def _challenged(api_client: Any, email: str) -> bool:
    response = await api_client.post(LOGIN, json={"email": email, "password": VALID_PASSWORD})
    assert response.status_code == 200, response.text
    return bool(response.json().get("second_factor_required"))


class TestAPendingEnrollmentProtectsNothing:
    async def test_starting_does_not_change_sign_in(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        await _start(api_client, token)
        assert not await _challenged(api_client, confirmed_user)

    async def test_a_wrong_code_leaves_it_pending(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        secret = await _start(api_client, token)
        wrong = f"{(int(totp_now(secret)) + 1) % 10**6:06d}"
        assert (await _prove(api_client, token, wrong)).status_code == 401
        assert not await _challenged(api_client, confirmed_user)
        assert (await _prove(api_client, token, totp_now(secret))).status_code == 200

    async def test_starting_again_replaces_the_pending_secret(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        first = await _start(api_client, token)
        second = await _start(api_client, token)
        assert first != second
        assert (await _prove(api_client, token, totp_now(first))).status_code == 401
        assert (await _prove(api_client, token, totp_now(second))).status_code == 200

    async def test_an_expired_enrollment_cannot_be_proved(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        secret = await _start(api_client, token)
        await owner_session.execute(
            text(
                "UPDATE second_factors SET expires_at = now() - interval '1 minute'"
                " FROM users u WHERE u.id = second_factors.user_id"
                " AND u.email_normalized = :e AND second_factors.status = 'pending'"
            ),
            {"e": confirmed_user.lower()},
        )
        await owner_session.commit()
        assert (await _prove(api_client, token, totp_now(secret))).status_code == 404


class TestActivation:
    async def test_it_turns_the_challenge_on(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        assert await _challenged(api_client, enrolled_user["email"])

    async def test_codes_are_returned_once_and_stored_as_digests(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        codes = enrolled_user["recovery_codes"]
        overview = await api_client.get(FACTORS, headers=bearer(enrolled_user["access_token"]))
        for code in codes:
            assert code not in overview.text
        stored = (
            (
                await owner_session.execute(
                    text(
                        "SELECT r.code_hash FROM recovery_codes r JOIN users u ON u.id = r.user_id"
                        " WHERE u.email_normalized = :e"
                    ),
                    {"e": enrolled_user["email"].lower()},
                )
            )
            .scalars()
            .all()
        )
        assert len(stored) == 10
        for code in codes:
            assert code.encode() not in b"".join(bytes(h) for h in stored)

    async def test_the_secret_is_sealed_at_rest(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        import base64

        secret = enrolled_user["secret"]
        raw = base64.b32decode(secret + "=" * (-len(secret) % 8))
        sealed = (
            await owner_session.execute(
                text(
                    "SELECT f.sealed_secret FROM second_factors f JOIN users u ON u.id = f.user_id"
                    " WHERE u.email_normalized = :e AND f.status = 'active'"
                ),
                {"e": enrolled_user["email"].lower()},
            )
        ).scalar_one()
        assert raw not in bytes(sealed)
        assert secret.encode() not in bytes(sealed)


class TestOtherSessionsEnd:
    """FR-020, D5. Asserted in pairs, as `test_password_change.py` does: a session that
    should have ended has, and the one that made the change has not."""

    async def test_the_caller_survives_and_the_other_session_does_not(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        other = await sign_in_password(api_client, confirmed_user)
        other_token = other.json()["access_token"]
        other_refresh = other.cookies["refresh_token"]
        caller = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]

        secret = await _start(api_client, caller)
        proved = await _prove(api_client, caller, totp_now(secret))
        assert proved.status_code == 200, proved.text
        assert proved.json()["sessions_ended"] == 1

        assert (await api_client.get(ME, headers=bearer(caller))).status_code == 200, (
            "the session that enrolled was signed out; FR-020 keeps it"
        )
        assert (await api_client.get(ME, headers=bearer(other_token))).status_code == 401, (
            "another session's access token kept working after enrollment"
        )
        refreshed = await api_client.post(
            REFRESH, headers={"Cookie": f"refresh_token={other_refresh}"}
        )
        assert refreshed.status_code == 401, "another session could still refresh"

        reasons = set(
            (
                await owner_session.execute(
                    text(
                        "SELECT DISTINCT s.revoked_reason::text FROM sessions s"
                        " JOIN users u ON u.id = s.user_id"
                        " WHERE u.email_normalized = :e AND s.revoked_at IS NOT NULL"
                    ),
                    {"e": confirmed_user.lower()},
                )
            ).scalars()
        )
        assert "factor_change" in reasons, f"revoked with {reasons}"


class TestTheNotice:
    async def test_a_factor_added_email_carries_no_secret_or_code(
        self, api_client: Any, confirmed_user: str, clean_redis: None, outbox: Any
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        secret = await _start(api_client, token)
        proved = await _prove(api_client, token, totp_now(secret))
        codes = proved.json()["recovery_codes"]

        delivered = [m for m in await outbox.delivered() if m.to.lower() == confirmed_user]
        assert len(delivered) == 1, [m.subject for m in delivered]
        body = delivered[0].text_body + (delivered[0].html_body or "")
        assert secret not in body
        for code in codes:
            assert code not in body


class TestGuessingAProofIsThrottled:
    """Spec 005 T066 finding: proving an enrollment had no limit on wrong codes. Guessing
    needs the victim's own session, confirmed in the last five minutes, but a sent code is
    six digits and an enrollment lasts fifteen minutes. A proof now goes through the same
    throttle as the second step: checked before the code is compared, five wrong per
    account in fifteen minutes, after which a correct code is refused too (FR-012)."""

    async def test_the_fifth_wrong_proof_trips_it_and_a_right_one_is_then_refused(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        from tests.conftest import FACTORS, bearer, sign_in_password, totp_now

        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        headers = bearer(token)
        secret = (await api_client.post(FACTORS, headers=headers, json={"kind": "totp"})).json()[
            "totp_secret"
        ]
        valid = {totp_now(secret, offset) for offset in (-1, 0, 1)}
        wrong = next(f"{n:06d}" for n in range(10**6) if f"{n:06d}" not in valid)
        body = {"acknowledged_recovery_terms": True}

        statuses = [
            (
                await api_client.post(
                    f"{FACTORS}/totp/proof", headers=headers, json={**body, "code": wrong}
                )
            ).status_code
            for _ in range(5)
        ]
        assert statuses == [401, 401, 401, 401, 429]
        right = await api_client.post(
            f"{FACTORS}/totp/proof", headers=headers, json={**body, "code": totp_now(secret)}
        )
        assert right.status_code == 429, "a correct proof got through a tripped throttle"
