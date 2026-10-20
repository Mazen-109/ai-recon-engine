"""T066 — audit coverage for the eleven identity actions (CR-Audit items 1-11).

Asserted against the *enumerated list*, never a count. A count passes when one action
is dropped and another duplicated; an enumeration cannot. `IDENTITY_ACTIONS` is the
same frozenset the model defines, so adding an action to the enum without emitting it
fails here rather than being discovered during an incident.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from src.models.audit_entry import IDENTITY_ACTIONS, AuditAction
from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD, refresh_cookie

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _actions_written(session) -> set[str]:
    rows = (await session.execute(text("SELECT DISTINCT action FROM audit_entries"))).scalars()
    return {str(r) for r in rows}


async def _exercise_every_identity_path(api_client, owner_session, outbox, email: str) -> None:
    """Walk every flow that should produce one of CR-Audit items 1-11."""
    register = "/api/v1/auth/register"
    login = "/api/v1/auth/login"

    # 1 registration, 2 email confirmed
    await api_client.post(register, json={"email": email, "password": VALID_PASSWORD})
    token = await outbox.latest_token(email)
    await api_client.post("/api/v1/auth/confirm-email", json={"token": token})

    # 4 sign-in failed, 6 authentication throttled
    for _ in range(6):
        await api_client.post(login, json={"email": email, "password": "Wrong!Pass9"})

    from src.core.rate_limit import get_redis

    await get_redis().flushdb()

    # 3 sign-in succeeded
    signed_in = await api_client.post(login, json={"email": email, "password": VALID_PASSWORD})
    refresh = signed_in.cookies["refresh_token"]

    # 11 refresh-token reuse detected (also revokes the family)
    rotated = await api_client.post("/api/v1/auth/refresh", headers=refresh_cookie(refresh))
    await api_client.post("/api/v1/auth/refresh", headers=refresh_cookie(refresh))

    # 5 sign-out, 10 session revoked
    fresh = await api_client.post(login, json={"email": email, "password": VALID_PASSWORD})
    await api_client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {fresh.json()['access_token']}",
            **refresh_cookie(fresh.cookies["refresh_token"]),
        },
    )

    # 8 password reset requested, 9 password reset completed, 7 password changed
    await api_client.post("/api/v1/auth/password-reset/request", json={"email": email})
    reset_token = await outbox.latest_token(email)
    await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": OTHER_VALID_PASSWORD},
    )
    assert rotated.status_code in {200, 401}


class TestIdentityAuditCoverage:
    async def test_every_identity_action_is_emitted(
        self, api_client, owner_session, unique_email, outbox, clean_redis
    ) -> None:
        await _exercise_every_identity_path(api_client, owner_session, outbox, unique_email)

        written = await _actions_written(owner_session)
        expected = {a.value for a in IDENTITY_ACTIONS}
        missing = expected - written

        assert not missing, (
            f"{len(missing)} of the 11 identity actions in CR-Audit were never written: "
            f"{sorted(missing)}. Each is an action an incident responder would look for "
            "and not find."
        )

    async def test_the_identity_flows_emit_no_project_actions(
        self, api_client, owner_session, unique_email, outbox, clean_redis
    ) -> None:
        """Signing in and resetting a password must not touch project audit actions.

        Scoped to the organization under test. This assertion was originally global,
        which was only correct while US2 did not exist — once projects shipped, other
        tests in the same database made it fail for a reason that had nothing to do with
        the identity flows.
        """
        await _exercise_every_identity_path(api_client, owner_session, outbox, unique_email)

        rows = (
            (
                await owner_session.execute(
                    text(
                        """
                        SELECT DISTINCT a.action
                          FROM audit_entries a JOIN users u ON u.id = a.actor_user_id
                         WHERE u.email_normalized = :email
                        """
                    ),
                    {"email": unique_email.lower()},
                )
            )
            .scalars()
            .all()
        )
        assert not {str(r) for r in rows if str(r).startswith("project.")}


class TestAuditContent:
    async def test_entries_carry_a_correlation_id(
        self, api_client, owner_session, unique_email, outbox
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        nulls = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE correlation_id IS NULL")
            )
        ).scalar_one()
        assert int(nulls) == 0, "an entry with no correlation id cannot be traced (SC-007)"

    async def test_no_credential_material_reaches_metadata(
        self, api_client, owner_session, unique_email, outbox, clean_redis
    ) -> None:
        await _exercise_every_identity_path(api_client, owner_session, outbox, unique_email)

        rows = (
            (await owner_session.execute(text("SELECT metadata FROM audit_entries")))
            .scalars()
            .all()
        )

        # Checked on *keys*, not on a substring of the whole blob. `auth_factors:
        # ["password"]` names the authentication method and is explicitly allowlisted in
        # data-model.md — a blanket search for the word flags that legitimate value and
        # would push someone to rename the factor rather than fix a real leak.
        forbidden = ("password", "token", "secret", "credential", "authorization", "hash")
        for metadata in rows:
            for key in metadata or {}:
                lowered = key.lower()
                assert not any(f in lowered for f in forbidden), (
                    f"credential-shaped key {key!r} reached audit metadata: {metadata}"
                )

        # And no value may look like secret material, whatever it is called.
        for metadata in rows:
            for key, value in (metadata or {}).items():
                if isinstance(value, str):
                    assert len(value) < 40, (
                        f"metadata[{key!r}] holds a {len(value)}-character string, which is "
                        f"the shape of a token rather than a description: {value[:20]}..."
                    )

    async def test_failed_signin_is_recorded_as_a_failure_outcome(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": "Wrong!Pass9"}
        )
        outcome = (
            await owner_session.execute(
                text(
                    "SELECT outcome FROM audit_entries WHERE action = :a "
                    "ORDER BY occurred_at DESC LIMIT 1"
                ),
                {"a": AuditAction.AUTH_LOGIN_FAILED.value},
            )
        ).scalar_one()
        assert str(outcome) == "failure"
