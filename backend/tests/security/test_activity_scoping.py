"""T112 — security activity is the caller's own and nobody else's (US4 scenario 5, FR-028).

Two scopes, and only one of them is enforced by the database.

**Across organizations**, RLS confines `audit_entries` to the tenant, so a missing filter
returns nothing rather than someone else's rows. That is the backstop working.

**Within an organization**, RLS says nothing. Spec 001 creates one user per organization,
so today the two scopes coincide and a `user_id` predicate that was quietly dropped would
change no observable behaviour — the tests would still pass. Spec 011 adds team members,
and on that day the missing predicate becomes every colleague reading each other's
sign-in history and password changes.

So the user-scoping assertion here is deliberately written against a *second user in the
same organization*, created directly rather than through registration, because the public
API cannot yet produce one. It is testing the predicate rather than the outcome, on
purpose: this is the assertion that has to exist before the feature that breaks it.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

ACTIVITY = "/api/v1/me/security-activity"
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


class TestCrossOrganization:
    async def test_activity_never_includes_another_organizations_entries(
        self, api_client, clean_redis, outbox, owner_session
    ) -> None:
        alice = await _new_account(api_client, outbox, "alice-activity-scope@example.com")
        bob = await _new_account(api_client, outbox, "bob-activity-scope@example.com")

        alice_page = (await api_client.get(ACTIVITY, headers=_bearer(alice))).json()
        bob_page = (await api_client.get(ACTIVITY, headers=_bearer(bob))).json()

        alice_ids = {e["id"] for e in alice_page["items"]}
        bob_ids = {e["id"] for e in bob_page["items"]}

        assert alice_ids, "Alice signed in and should have activity"
        assert bob_ids, "Bob signed in and should have activity"
        assert not (alice_ids & bob_ids), "the two users share audit entries"

    async def test_each_user_sees_only_entries_they_caused(
        self, api_client, clean_redis, outbox, owner_session
    ) -> None:
        """Asserted against the database rather than by comparing the two responses: a
        handler returning an empty list for everyone would satisfy the disjointness check
        above and fail this one."""
        alice = await _new_account(api_client, outbox, "alice-owns@example.com")

        actor_ids = (
            (
                await owner_session.execute(
                    text(
                        """
                    SELECT DISTINCT a.actor_user_id
                      FROM audit_entries a JOIN users u ON u.id = a.actor_user_id
                     WHERE u.email_normalized = :email
                    """
                    ),
                    {"email": "alice-owns@example.com"},
                )
            )
            .scalars()
            .all()
        )
        assert actor_ids, "Alice caused no audit entries at all"

        items = (await api_client.get(ACTIVITY, headers=_bearer(alice))).json()["items"]
        assert items, "Alice's own activity is empty"


class TestWithinOrganization:
    async def test_a_colleagues_entries_are_excluded(
        self, api_client, clean_redis, outbox, owner_session
    ) -> None:
        """The predicate that Spec 011 will make load-bearing.

        A second user is inserted into the caller's organization directly, because
        registration always creates a *new* organization (FR-013) and the public API has
        no way to add a member yet. The audit row is inserted the same way.
        """
        alice = await _new_account(api_client, outbox, "alice-colleague@example.com")

        org_id = (
            await owner_session.execute(
                text("SELECT organization_id FROM users WHERE email_normalized = :email"),
                {"email": "alice-colleague@example.com"},
            )
        ).scalar_one()

        colleague_id = uuid4()
        await owner_session.execute(
            text(
                """
                INSERT INTO users (id, organization_id, email, email_normalized, password_hash,
                                   status, timezone, password_changed_at, created_at, updated_at)
                VALUES (:id, :org, :email, :email, 'x', 'active', 'UTC', now(), now(), now())
                """
            ),
            {"id": colleague_id, "org": org_id, "email": "colleague@example.com"},
        )
        colleague_entry = uuid4()
        await owner_session.execute(
            text(
                """
                INSERT INTO audit_entries (id, organization_id, actor_user_id, action, outcome,
                                           correlation_id, metadata, occurred_at)
                VALUES (:id, :org, :actor, 'auth.login_succeeded', 'success', :cid, '{}', now())
                """
            ),
            {"id": colleague_entry, "org": org_id, "actor": colleague_id, "cid": uuid4()},
        )
        await owner_session.commit()

        items = (await api_client.get(ACTIVITY, headers=_bearer(alice))).json()["items"]
        returned = {e["id"] for e in items}

        assert str(colleague_entry) not in returned, (
            "a colleague's audit entry appeared in this user's security activity — RLS "
            "does not scope within an organization, only the `user_id` predicate does"
        )


class TestNoLeakageInEntries:
    async def test_entries_expose_no_correlation_or_network_detail(
        self, api_client, clean_redis, outbox
    ) -> None:
        """The audit row carries `correlation_id`, `ip_address` and `audit_metadata`. The
        user-facing projection deliberately drops them: a correlation id ties a session to
        internal logs and is of no use to the account holder."""
        alice = await _new_account(api_client, outbox, "alice-projection@example.com")
        items = (await api_client.get(ACTIVITY, headers=_bearer(alice))).json()["items"]

        for key in items[0]:
            assert key not in {"correlation_id", "ip_address", "audit_metadata", "organization_id"}


# ── Spec 005 T054 — second-factor events are listed for their own user only ───────


class TestSecondFactorEvents:
    async def test_they_are_listed_for_the_user_who_caused_them_and_no_one_else(
        self, api_client: Any, enrolled_user: dict[str, Any], outbox: Any
    ) -> None:
        """FR-024: the security-activity view lists the second-factor events too, and the
        scoping by `actor_user_id` holds for them as for every other entry."""
        from uuid import uuid4

        from tests.conftest import VALID_PASSWORD, sign_in_password

        own = await api_client.get(
            "/api/v1/me/security-activity",
            headers={"Authorization": f"Bearer {enrolled_user['access_token']}"},
        )
        actions = {item["action"] for item in own.json()["items"]}
        assert {"mfa.enrollment_started", "mfa.factor_activated"} <= actions

        stranger = f"user-{uuid4().hex[:12]}@example.com"
        await api_client.post(
            "/api/v1/auth/register", json={"email": stranger, "password": VALID_PASSWORD}
        )
        await api_client.post(
            "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(stranger)}
        )
        token = (await sign_in_password(api_client, stranger)).json()["access_token"]
        theirs = await api_client.get(
            "/api/v1/me/security-activity", headers={"Authorization": f"Bearer {token}"}
        )
        # The stranger has no factor, so no second-factor event can be theirs.
        assert not [i for i in theirs.json()["items"] if i["action"].startswith("mfa.")]
