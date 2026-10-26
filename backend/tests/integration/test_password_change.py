"""T110 — changing a password ends every *other* session and spares the caller (FR-026).

**Test-first, and the asymmetry is the whole requirement.** "Revoke all sessions" is the
easy implementation and it is wrong: it signs the user out of the tab they are standing
in, immediately after a security action they took deliberately. "Revoke none" is the other
easy implementation and it is worse — the stolen session the user changed their password
to evict keeps working.

So the assertions come in pairs. Every one that checks a foreign session died is matched
by one checking the caller's survived, because an implementation can satisfy either alone
and only the conjunction is FR-026.

The failed-attempt case (US4 scenario 3) is here too: a wrong current password must be
refused *and audited*, and the audit must survive the 401 that rolls the request back —
the same durability problem the failed sign-in path hit in Phase 3V.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD, refresh_cookie

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ME = "/api/v1/me"
PASSWORD = "/api/v1/me/password"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _sign_in(api_client, email: str, password: str = VALID_PASSWORD) -> str:
    response = await api_client.post(LOGIN, json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


class TestOtherSessionsEnd:
    async def test_the_calling_session_survives_and_the_other_does_not(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        caller = await _sign_in(api_client, confirmed_user)
        other = await _sign_in(api_client, confirmed_user)

        # Both work before the change, or the assertions afterwards prove nothing.
        assert (await api_client.get(ME, headers=_bearer(caller))).status_code == 200
        assert (await api_client.get(ME, headers=_bearer(other))).status_code == 200

        changed = await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )
        assert changed.status_code == 200, changed.text

        assert (await api_client.get(ME, headers=_bearer(caller))).status_code == 200, (
            "the session that performed the change was signed out — FR-026 keeps it alive"
        )
        assert (await api_client.get(ME, headers=_bearer(other))).status_code == 401, (
            "another device kept working after a password change; that is the session the "
            "user changed their password to evict"
        )

    async def test_the_new_password_is_the_one_that_works(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        caller = await _sign_in(api_client, confirmed_user)
        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )

        stale = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert stale.status_code == 401, "the old password still signs in"

        fresh = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": OTHER_VALID_PASSWORD}
        )
        assert fresh.status_code == 200, fresh.text

    async def test_revoked_sessions_are_marked_password_change_not_logout(
        self, api_client, confirmed_user, clean_redis, owner_session
    ) -> None:
        """The reason column is what an incident responder reads. Recording a forced
        revocation as `logout` would say the user did it themselves — the same confusion
        Phase 3R fixed for rotation."""
        caller = await _sign_in(api_client, confirmed_user)
        await _sign_in(api_client, confirmed_user)

        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )

        reasons = (
            (
                await owner_session.execute(
                    text(
                        """
                    SELECT DISTINCT s.revoked_reason
                      FROM sessions s JOIN users u ON u.id = s.user_id
                     WHERE u.email_normalized = :email AND s.revoked_at IS NOT NULL
                    """
                    ),
                    {"email": confirmed_user.lower()},
                )
            )
            .scalars()
            .all()
        )

        assert "password_change" in set(reasons), f"revoked with {set(reasons)}"


async def _sign_in_for_refresh(api_client, email: str) -> tuple[str, str]:
    """The access token and the refresh token one sign-in issued."""
    response = await api_client.post(LOGIN, json={"email": email, "password": VALID_PASSWORD})
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"]), response.cookies["refresh_token"]


class TestPasswordChangedAtIsCompared:
    """`password_changed_at` as the second line behind explicit revocation.

    Explicit revocation is what normally ends the other sessions, so to test the second
    line the first has to be taken away: the other session's revocation is undone by hand,
    which stands in for a session the bulk update never saw (one created concurrently with
    the change). Paired with the caller's own refresh, because a comparison that ignored
    FR-026's exemption would pass the first assertion by signing everyone out.
    """

    async def test_a_session_that_escaped_revocation_cannot_refresh(
        self, api_client, confirmed_user, clean_redis, owner_session
    ) -> None:
        caller, _ = await _sign_in_for_refresh(api_client, confirmed_user)
        _, other_refresh = await _sign_in_for_refresh(api_client, confirmed_user)

        changed = await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )
        assert changed.status_code == 200, changed.text

        await owner_session.execute(
            text(
                """
                UPDATE sessions s SET revoked_at = NULL, revoked_reason = NULL
                  FROM users u
                 WHERE u.id = s.user_id AND u.email_normalized = :email
                   AND s.revoked_reason = 'password_change'
                """
            ),
            {"email": confirmed_user.lower()},
        )
        await owner_session.commit()

        response = await api_client.post(REFRESH, headers=refresh_cookie(other_refresh))
        assert response.status_code == 401, (
            "a session issued before the password change refreshed once its explicit "
            "revocation was missing; password_changed_at is not being compared"
        )

    async def test_the_calling_session_still_refreshes_after_the_change(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        caller, caller_refresh = await _sign_in_for_refresh(api_client, confirmed_user)

        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )

        response = await api_client.post(REFRESH, headers=refresh_cookie(caller_refresh))
        assert response.status_code == 200, (
            "the session that performed the change could not refresh — FR-026 keeps it alive"
        )


class TestWrongCurrentPassword:
    async def test_is_refused(self, api_client, confirmed_user, clean_redis) -> None:
        caller = await _sign_in(api_client, confirmed_user)
        response = await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": "Wrong!Password9", "new_password": OTHER_VALID_PASSWORD},
        )
        assert response.status_code == 401, response.text

    async def test_leaves_the_old_password_working(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        caller = await _sign_in(api_client, confirmed_user)
        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": "Wrong!Password9", "new_password": OTHER_VALID_PASSWORD},
        )

        assert (
            await api_client.post(LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD})
        ).status_code == 200

    async def test_does_not_revoke_anything(self, api_client, confirmed_user, clean_redis) -> None:
        """A failed attempt that still ended every session would be a denial-of-service
        primitive for anyone holding one valid access token."""
        caller = await _sign_in(api_client, confirmed_user)
        other = await _sign_in(api_client, confirmed_user)

        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": "Wrong!Password9", "new_password": OTHER_VALID_PASSWORD},
        )

        assert (await api_client.get(ME, headers=_bearer(other))).status_code == 200

    async def test_is_audited_despite_the_401_rolling_the_request_back(
        self, api_client, confirmed_user, clean_redis, owner_session
    ) -> None:
        """US4 scenario 3. The handler raises, which rolls the transaction back and would
        take the evidence with it — the failure mode Phase 3V found for sign-in, throttle
        trips, and reuse detection. A failed password change belongs in the same class."""
        caller = await _sign_in(api_client, confirmed_user)
        await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": "Wrong!Password9", "new_password": OTHER_VALID_PASSWORD},
        )

        rows = (
            await owner_session.execute(
                text(
                    """
                    SELECT count(*)
                      FROM audit_entries a JOIN users u ON u.id = a.actor_user_id
                     WHERE u.email_normalized = :email
                       AND a.action = 'auth.password_changed'
                       AND a.outcome = 'failure'
                    """
                ),
                {"email": confirmed_user.lower()},
            )
        ).scalar_one()

        assert int(rows) >= 1, "the rejected password change left no audit entry"


class TestNewPasswordPolicy:
    async def test_a_weak_new_password_is_rejected(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        caller = await _sign_in(api_client, confirmed_user)
        response = await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": "short"},
        )
        assert response.status_code == 400, response.text

    async def test_the_policy_is_the_same_one_registration_enforces(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """FR-002 says "at registration and at every password change". A change path with
        a laxer rule is a way to walk around the policy entirely."""
        caller = await _sign_in(api_client, confirmed_user)
        response = await api_client.post(
            PASSWORD,
            headers=_bearer(caller),
            json={"current_password": VALID_PASSWORD, "new_password": "alllowercase123"},
        )
        assert response.status_code == 400, "composition rules are not applied on change"
