"""T062a — the 30-minute idle window, end to end (FR-008, clarified 2026-07-29).

`tests/unit/test_session_idle_window.py` pins the arithmetic; this pins that the
arithmetic is actually *wired into* refresh. Both directions are asserted: a timeout
that never fires and one that fires instantly both pass a one-sided test.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD, refresh_cookie

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REFRESH = "/api/v1/auth/refresh"


async def _login(api_client, email: str) -> str:
    response = await api_client.post(
        "/api/v1/auth/login", json={"email": email, "password": VALID_PASSWORD}
    )
    assert response.status_code == 200
    return response.cookies["refresh_token"]


async def _age_sessions(session, *, minutes: int = 0, days: int = 0) -> None:
    """Push every live session back in time rather than waiting for the clock.

    The owners' `password_changed_at` moves with them. Otherwise the sessions would
    predate their own account's password, which refresh refuses on its own grounds and
    which the idle window is not what these tests are about.
    """
    await session.execute(
        text(
            """
            UPDATE users
               SET password_changed_at = password_changed_at
                                         - make_interval(mins => :m, days => :d)
             WHERE id IN (SELECT user_id FROM sessions WHERE revoked_at IS NULL)
            """
        ),
        {"m": minutes, "d": days},
    )
    await session.execute(
        text(
            """
            UPDATE sessions
               SET last_active_at = last_active_at - make_interval(mins => :m, days => :d),
                   issued_at      = issued_at      - make_interval(mins => :m, days => :d),
                   expires_at     = expires_at     - make_interval(mins => :m, days => :d)
             WHERE revoked_at IS NULL
            """
        ),
        {"m": minutes, "d": days},
    )
    await session.commit()


class TestIdleWindow:
    async def test_session_idle_for_31_minutes_cannot_refresh(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        token = await _login(api_client, confirmed_user)
        await _age_sessions(owner_session, minutes=31)
        response = await api_client.post(REFRESH, headers=refresh_cookie(token))
        assert response.status_code == 401

    async def test_session_idle_for_29_minutes_still_can(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        """The half a one-sided test would miss."""
        token = await _login(api_client, confirmed_user)
        await _age_sessions(owner_session, minutes=29)
        response = await api_client.post(REFRESH, headers=refresh_cookie(token))
        assert response.status_code == 200, (
            "a 29-minute-idle session was rejected — the idle window is firing early"
        )

    async def test_refresh_resets_the_idle_clock(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        token = await _login(api_client, confirmed_user)
        await _age_sessions(owner_session, minutes=29)

        rotated = await api_client.post(REFRESH, headers=refresh_cookie(token))
        assert rotated.status_code == 200

        # Another 29 minutes: still inside the window, because activity moved it.
        await _age_sessions(owner_session, minutes=29)
        again = await api_client.post(
            REFRESH, headers=refresh_cookie(rotated.cookies["refresh_token"])
        )
        assert again.status_code == 200


class TestAbsoluteCap:
    async def test_continuously_active_session_dies_at_thirty_days(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        """Without the cap, refreshing inside every idle window keeps a stolen
        session alive indefinitely."""
        token = await _login(api_client, confirmed_user)
        await _age_sessions(owner_session, days=31)
        response = await api_client.post(REFRESH, headers=refresh_cookie(token))
        assert response.status_code == 401
