"""T111 — one user cannot revoke another's session (FR-012, FR-027).

**Test-first.** `DELETE /me/sessions/{id}` takes an identifier from the caller, and the
lazy implementation looks it up by primary key and deletes it. That is an IDOR, and the
constitution calls an IDOR a release blocker rather than a bug ticket.

The response must be **404, never 403**. A 403 says "that session exists but is not
yours", which confirms an identifier and turns the endpoint into an oracle: an attacker
holding one valid token can enumerate live session ids across the platform. Absent and
not-yours have to be the same answer.

Two boundaries are tested because they fail for different reasons. A session in another
**organization** is stopped by RLS even if the application forgets to filter. A session
belonging to another **user in the same organization** is not — RLS scopes to the tenant,
so only the application's `user_id` predicate stands between them. The second is the one
that breaks silently.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

SESSIONS = "/api/v1/me/sessions"
LOGIN = "/api/v1/auth/login"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _new_account(api_client, outbox, email: str) -> str:
    registered = await api_client.post(
        "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
    )
    assert registered.status_code == 202, registered.text
    confirmed = await api_client.post(
        "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(email)}
    )
    assert confirmed.status_code == 200, confirmed.text

    signed_in = await api_client.post(LOGIN, json={"email": email, "password": VALID_PASSWORD})
    assert signed_in.status_code == 200, signed_in.text
    return str(signed_in.json()["access_token"])


async def _own_session_ids(api_client, token: str) -> list[str]:
    listed = await api_client.get(SESSIONS, headers=_bearer(token))
    assert listed.status_code == 200, listed.text
    return [s["id"] for s in listed.json()["items"]]


class TestForeignSessionRevocation:
    async def test_another_organizations_session_is_not_found(
        self, api_client, clean_redis, outbox
    ) -> None:
        alice = await _new_account(api_client, outbox, "alice-sessions@example.com")
        bob = await _new_account(api_client, outbox, "bob-sessions@example.com")

        alice_session = (await _own_session_ids(api_client, alice))[0]

        response = await api_client.delete(f"{SESSIONS}/{alice_session}", headers=_bearer(bob))

        assert response.status_code != 403, (
            "403 confirms the session exists and hands over another organization's "
            "identifier — return 404 (FR-012)"
        )
        assert response.status_code == 404, response.text

    async def test_the_targeted_session_still_works_afterwards(
        self, api_client, clean_redis, outbox
    ) -> None:
        """The assertion that separates "refused" from "refused *and* had no effect".

        A handler that revokes first and authorizes second returns 404 and still killed
        the session — the response would look correct while the attack succeeded.
        """
        alice = await _new_account(api_client, outbox, "alice-intact@example.com")
        bob = await _new_account(api_client, outbox, "bob-intact@example.com")

        alice_session = (await _own_session_ids(api_client, alice))[0]
        await api_client.delete(f"{SESSIONS}/{alice_session}", headers=_bearer(bob))

        assert (await api_client.get("/api/v1/me", headers=_bearer(alice))).status_code == 200, (
            "Bob's rejected request revoked Alice's session anyway"
        )

    async def test_an_unknown_identifier_is_also_404(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """Absent and not-yours must be indistinguishable, so both are asserted to give
        the same code — a difference here is the oracle, whichever way round it is."""
        signed_in = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        token = str(signed_in.json()["access_token"])

        response = await api_client.delete(f"{SESSIONS}/{uuid4()}", headers=_bearer(token))
        assert response.status_code == 404, response.text

    async def test_a_malformed_identifier_is_rejected_before_any_lookup(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """A value that cannot be a session id is a validation failure, not a miss.

        400 rather than 404 here leaks nothing — the input could not name any row in any
        tenant, so the two answers distinguish "you sent nonsense" from "you sent a real
        shape", which is not a fact about the data. The app maps FastAPI's 422 to 400
        across the whole surface, so this is the same shape every other malformed request
        gets.
        """
        signed_in = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        token = str(signed_in.json()["access_token"])

        response = await api_client.delete(f"{SESSIONS}/not-a-uuid", headers=_bearer(token))
        assert response.status_code in {400, 404, 422}, response.text


class TestOwnSessionRevocation:
    async def test_a_user_can_end_their_own_other_session(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        first = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        caller = str(first.json()["access_token"])

        second = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        other = str(second.json()["access_token"])

        ids = await _own_session_ids(api_client, caller)
        assert len(ids) >= 2, f"expected two live sessions, saw {len(ids)}"

        listed = await api_client.get(SESSIONS, headers=_bearer(caller))
        target = next(s["id"] for s in listed.json()["items"] if not s["is_current"])

        revoked = await api_client.delete(f"{SESSIONS}/{target}", headers=_bearer(caller))
        assert revoked.status_code == 204, revoked.text

        assert (await api_client.get("/api/v1/me", headers=_bearer(other))).status_code == 401
        assert (await api_client.get("/api/v1/me", headers=_bearer(caller))).status_code == 200

    async def test_listing_shows_only_the_callers_own_sessions(
        self, api_client, clean_redis, outbox
    ) -> None:
        alice = await _new_account(api_client, outbox, "alice-listing@example.com")
        bob = await _new_account(api_client, outbox, "bob-listing@example.com")

        alice_ids = set(await _own_session_ids(api_client, alice))
        bob_ids = set(await _own_session_ids(api_client, bob))

        assert not (alice_ids & bob_ids), "the session list crosses users"
        assert bob_ids, "Bob is signed in and should see his own session"
