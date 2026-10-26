"""Spec 005 T045 — the recovery cancel link reveals nothing, and reaches no other tenant.

The link works without a password or a session (FR-036), so it is the one recovery route
anyone can call. Two properties make that safe:

* **one answer for every token**: unknown, already used, cancelled and completed tokens get
  exactly the body a valid one does, so the route cannot be used to learn whether an
  account has a recovery pending (contract);
* **the prefix binds the tenant**: a token whose `<organization_id>` prefix is swapped for
  another organization's is looked up there, finds nothing, and cancels nothing on either
  side (research R2).

Written before the route existed.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    MY_RECOVERY,
    RECOVERY_CANCEL,
    RecordingEmailSender,
    bearer,
    latest_cancel_token,
    run_recovery_instruction,
    start_recovery,
)

pytestmark = [pytest.mark.security, pytest.mark.asyncio]


async def _state(session: AsyncSession, email: str) -> Any:
    return (
        (
            await session.execute(
                text(
                    "SELECT r.id, r.organization_id, r.cancelled_at, r.completed_at"
                    " FROM recovery_requests r JOIN users u ON u.id = r.user_id"
                    " WHERE u.email_normalized = :e"
                ),
                {"e": email.lower()},
            )
        )
        .mappings()
        .one()
    )


async def _cancel(api_client: Any, token: str) -> Any:
    response = await api_client.post(RECOVERY_CANCEL, json={"token": token})
    assert response.status_code == 200, response.text
    return response.json()


class TestOneAnswerForEveryToken:
    async def test_unknown_used_cancelled_and_completed_answer_alike(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        token = await latest_cancel_token(outbox, email)
        organization, _, secret = token.partition(".")

        valid = await _cancel(api_client, token)
        used = await _cancel(api_client, token)
        unknown = await _cancel(api_client, f"{organization}.{'x' * len(secret)}")
        garbage = await _cancel(api_client, "not-a-token")
        assert valid == used == unknown == garbage

        # Cancelled from a session instead, then the link: the same answer again.
        await api_client.delete(MY_RECOVERY, headers=bearer(enrolled_user["access_token"]))
        assert await _cancel(api_client, token) == valid

    async def test_a_completed_recovery_answers_alike(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        token = await latest_cancel_token(outbox, email)
        row = await _state(owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.complete", row["id"], row["organization_id"]
        )
        answer = await _cancel(api_client, token)
        assert answer == await _cancel(api_client, "not-a-token")
        assert (await _state(owner_session, email))["cancelled_at"] is None


class TestThePrefixBindsTheTenant:
    async def test_a_swapped_prefix_cancels_nothing_anywhere(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        token = await latest_cancel_token(outbox, email)
        _, _, secret = token.partition(".")
        other = (
            await owner_session.execute(
                text("SELECT id FROM organizations WHERE id <> :o LIMIT 1"),
                {"o": (await _state(owner_session, email))["organization_id"]},
            )
        ).scalar_one()

        await _cancel(api_client, f"{other}.{secret}")
        assert (await _state(owner_session, email))["cancelled_at"] is None
