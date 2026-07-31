"""T062 — refresh rotation and reuse detection (research.md R1).

Rotation alone is hygiene. Rotation *with reuse detection* is what turns a stolen
refresh token from a silent, indefinite compromise into a detected event: when a token
that has already been rotated is presented again, either the attacker or the victim is
replaying, and there is no way to tell which — so the whole family dies.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"


async def _login(api_client, email: str) -> str:
    response = await api_client.post(LOGIN, json={"email": email, "password": VALID_PASSWORD})
    assert response.status_code == 200
    return response.cookies["refresh_token"]


class TestRotation:
    async def test_refresh_issues_a_new_token(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        first = await _login(api_client, confirmed_user)
        response = await api_client.post(REFRESH, cookies={"refresh_token": first})
        assert response.status_code == 200
        assert response.cookies["refresh_token"] != first

    async def test_rotated_token_stops_working(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        first = await _login(api_client, confirmed_user)
        await api_client.post(REFRESH, cookies={"refresh_token": first})
        replay = await api_client.post(REFRESH, cookies={"refresh_token": first})
        assert replay.status_code == 401

    async def test_family_id_is_stable_across_rotations(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        first = await _login(api_client, confirmed_user)
        second = await api_client.post(REFRESH, cookies={"refresh_token": first})
        third = await api_client.post(
            REFRESH, cookies={"refresh_token": second.cookies["refresh_token"]}
        )
        assert third.status_code == 200

        # Scoped to this user: `owner_session` connects as a superuser, which RLS does
        # not confine, so an unscoped query returns every session the whole suite has
        # created and the count would be meaningless.
        families = (
            (
                await owner_session.execute(
                    text(
                        """
                        SELECT DISTINCT s.family_id
                          FROM sessions s JOIN users u ON u.id = s.user_id
                         WHERE u.email_normalized = :email
                        """
                    ),
                    {"email": confirmed_user.lower()},
                )
            )
            .scalars()
            .all()
        )
        assert len(families) == 1, "rotation must not start a new session family"


class TestReuseDetection:
    async def test_replay_revokes_the_entire_family(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        first = await _login(api_client, confirmed_user)
        rotated = await api_client.post(REFRESH, cookies={"refresh_token": first})
        successor = rotated.cookies["refresh_token"]

        # The attacker replays the token they stole before it was rotated.
        replay = await api_client.post(REFRESH, cookies={"refresh_token": first})
        assert replay.status_code == 401

        # The victim's live token must now also be dead — we cannot tell which party
        # is which, so both lose.
        after = await api_client.post(REFRESH, cookies={"refresh_token": successor})
        assert after.status_code == 401, (
            "the successor survived a detected replay — reuse detection is revoking "
            "only the presented token, not the family"
        )

    async def test_reuse_is_audited(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        first = await _login(api_client, confirmed_user)
        await api_client.post(REFRESH, cookies={"refresh_token": first})
        await api_client.post(REFRESH, cookies={"refresh_token": first})

        count = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE action = :a"),
                {"a": "session.reuse_detected"},
            )
        ).scalar_one()
        assert int(count) >= 1, "a refresh-token replay is CR-Audit item 11"

    async def test_other_sessions_are_unaffected(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """A replay on one device must not sign the user out everywhere — families
        are per-device, and over-revoking would make the control unusable."""
        device_a = await _login(api_client, confirmed_user)
        device_b = await _login(api_client, confirmed_user)

        await api_client.post(REFRESH, cookies={"refresh_token": device_a})
        await api_client.post(REFRESH, cookies={"refresh_token": device_a})

        still_live = await api_client.post(REFRESH, cookies={"refresh_token": device_b})
        assert still_live.status_code == 200


class TestStorage:
    async def test_refresh_tokens_are_never_stored_in_plaintext(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        token = await _login(api_client, confirmed_user)
        rows = (
            (await owner_session.execute(text("SELECT refresh_token_hash FROM sessions")))
            .scalars()
            .all()
        )
        assert rows, "no session row was written"
        for stored in rows:
            assert token.encode() not in bytes(stored), (
                "a database read must not yield working credentials"
            )
