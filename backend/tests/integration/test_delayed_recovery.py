"""Spec 005 T044 — delayed recovery (FR-018, FR-033 to FR-037, D12, research R6).

Written before recovery existed. Delayed recovery is the only way back for someone who has
lost every factor and every code, and therefore also the path an attacker with only the
password would try. So everything that makes it safe is asserted:

* **starting it changes nothing yet**: it needs the password (a pending sign-in), issues
  no session and touches no factor (FR-033);
* **the wait is fixed**: seven days, and starting again does not move it; a password
  change during the wait does not cancel it (FR-034, D12);
* **it is announced**: by email and to every enrolled phone, each with a working cancel
  link, and on `GET /me/second-factors` (FR-035);
* **anyone holding the account can stop it, without the password**: by the link, from a
  session, or by signing in with a factor (FR-036);
* **the worker does the rest**: a reminder 24 hours before, and at the end every factor
  and code removed, every session ended and the owner told (FR-037); a cancelled
  recovery's instructions do nothing, and a redelivered one is harmless (research R6).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    FACTORS,
    LOGIN,
    MY_RECOVERY,
    RECOVERY,
    RECOVERY_CANCEL,
    TEST_PHONE,
    VALID_PASSWORD,
    VERIFY,
    RecordingEmailSender,
    RecordingSmsSender,
    bearer,
    enroll_sms_code,
    latest_cancel_token,
    run_recovery_instruction,
    sign_in_password,
    start_recovery,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NEW_PASSWORD = "Changed!Pass8"


async def _recovery(session: AsyncSession, email: str) -> Any:
    return (
        (
            await session.execute(
                text(
                    "SELECT r.id, r.organization_id, r.started_at, r.effective_at,"
                    " r.reminded_at, r.cancelled_at, r.cancelled_by, r.completed_at"
                    " FROM recovery_requests r JOIN users u ON u.id = r.user_id"
                    " WHERE u.email_normalized = :e ORDER BY r.started_at DESC"
                ),
                {"e": email.lower()},
            )
        )
        .mappings()
        .all()
    )


async def _count(session: AsyncSession, sql: str, email: str) -> int:
    return int((await session.execute(text(sql), {"e": email.lower()})).scalar_one())


FACTOR_COUNT = (
    "SELECT count(*) FROM second_factors f JOIN users u ON u.id = f.user_id"
    " WHERE u.email_normalized = :e AND f.status = 'active'"
)
CODE_COUNT = (
    "SELECT count(*) FROM recovery_codes c JOIN users u ON u.id = c.user_id"
    " WHERE u.email_normalized = :e"
)
LIVE_SESSIONS = (
    "SELECT count(*) FROM sessions s JOIN users u ON u.id = s.user_id"
    " WHERE u.email_normalized = :e AND s.revoked_at IS NULL"
)


class TestStartingChangesNothingYet:
    async def test_it_needs_the_password(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(RECOVERY)
        assert response.status_code == 401

    async def test_it_issues_no_session_and_touches_no_factor(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        sessions = await _count(owner_session, LIVE_SESSIONS, email)
        response = await start_recovery(api_client, email)
        assert response.status_code == 202, response.text
        assert await _count(owner_session, LIVE_SESSIONS, email) == sessions
        assert await _count(owner_session, FACTOR_COUNT, email) == 1
        assert await _count(owner_session, CODE_COUNT, email) == 10


class TestTheWaitIsFixed:
    async def test_seven_days_and_a_second_start_moves_nothing(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        first = (await start_recovery(api_client, email)).json()
        second = await start_recovery(api_client, email)
        assert second.status_code == 202
        assert second.json() == first
        (row,) = await _recovery(owner_session, email)
        assert row["effective_at"] - row["started_at"] == timedelta(days=7)

    async def test_a_password_change_does_not_cancel_it(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        changed = await api_client.post(
            "/api/v1/me/password",
            headers=bearer(enrolled_user["access_token"]),
            json={"current_password": VALID_PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert changed.status_code in (200, 204), changed.text
        (row,) = await _recovery(owner_session, email)
        assert row["cancelled_at"] is None


class TestItIsAnnounced:
    async def test_by_email_with_a_cancel_link_and_on_the_overview(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        email = enrolled_user["email"]
        started = (await start_recovery(api_client, email)).json()
        assert await latest_cancel_token(outbox, email)
        overview = (
            await api_client.get(FACTORS, headers=bearer(enrolled_user["access_token"]))
        ).json()
        assert overview["recovery"] == started

    async def test_by_text_to_every_enrolled_phone(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        sms_enabled: None,
        texts: RecordingSmsSender,
    ) -> None:
        await enroll_sms_code(api_client, enrolled_user["access_token"], TEST_PHONE, texts)
        texts.sent.clear()
        await start_recovery(api_client, enrolled_user["email"])
        await texts.codes_for(TEST_PHONE)  # delivers
        bodies = [m.body for m in texts.sent if m.to == TEST_PHONE]
        assert len(bodies) == 1
        assert "/recovery/cancel?token=" in bodies[0]


class TestAnyoneHoldingTheAccountCanStopIt:
    async def test_by_the_link_without_a_password(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        token = await latest_cancel_token(outbox, email)
        response = await api_client.post(RECOVERY_CANCEL, json={"token": token})
        assert response.status_code == 200
        (row,) = await _recovery(owner_session, email)
        assert row["cancelled_by"] == "link"

    async def test_from_a_session(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        response = await api_client.delete(
            MY_RECOVERY, headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 204
        (row,) = await _recovery(owner_session, email)
        assert row["cancelled_by"] == "session"

    async def test_by_signing_in_with_a_factor(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        challenge = await sign_in_password(api_client, email)
        assert challenge.json()["recovery_pending"] is True
        response = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert response.status_code == 200, response.text
        assert response.json()["recovery_cancelled"] is True
        (row,) = await _recovery(owner_session, email)
        assert row["cancelled_by"] == "second_factor_sign_in"


class TestTheWorkerDoesTheRest:
    async def test_the_instructions_are_due_at_the_right_moments(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await start_recovery(api_client, enrolled_user["email"])
        (row,) = await _recovery(owner_session, enrolled_user["email"])
        due = dict(
            (
                await owner_session.execute(
                    text(
                        "SELECT kind, available_at FROM outbox_instructions WHERE subject_id = :r"
                    ),
                    {"r": row["id"]},
                )
            ).all()
        )
        assert due == {
            "recovery.remind": row["effective_at"] - timedelta(hours=24),
            "recovery.complete": row["effective_at"],
        }

    async def test_the_reminder_is_sent_once_with_a_working_link(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        first_link = await latest_cancel_token(outbox, email)
        outbox.clear()
        (row,) = await _recovery(owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.remind", row["id"], row["organization_id"]
        )
        reminders = [m for m in await outbox.delivered() if m.to.lower() == email]
        assert len(reminders) == 1
        assert await latest_cancel_token(outbox, email) == first_link
        (row,) = await _recovery(owner_session, email)
        assert row["reminded_at"] is not None

    async def test_completion_removes_every_factor_and_ends_every_session(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        outbox.clear()
        (row,) = await _recovery(owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.complete", row["id"], row["organization_id"]
        )

        assert await _count(owner_session, FACTOR_COUNT, email) == 0
        assert await _count(owner_session, CODE_COUNT, email) == 0
        assert await _count(owner_session, LIVE_SESSIONS, email) == 0
        reasons = (
            (
                await owner_session.execute(
                    text(
                        "SELECT DISTINCT s.revoked_reason::text FROM sessions s"
                        " JOIN users u ON u.id = s.user_id WHERE u.email_normalized = :e"
                        " AND s.revoked_at > :t"
                    ),
                    {"e": email, "t": row["started_at"]},
                )
            )
            .scalars()
            .all()
        )
        assert list(reasons) == ["recovery_completed"]
        assert [m for m in await outbox.delivered() if m.to.lower() == email]
        (row,) = await _recovery(owner_session, email)
        assert row["completed_at"] is not None

        # The next sign-in is the password alone, as before any factor (FR-037).
        signed_in = await api_client.post(LOGIN, json={"email": email, "password": VALID_PASSWORD})
        assert "access_token" in signed_in.json()

    async def test_a_cancelled_recovery_does_nothing_when_its_time_comes(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        await api_client.delete(MY_RECOVERY, headers=bearer(enrolled_user["access_token"]))
        (row,) = await _recovery(owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.complete", row["id"], row["organization_id"]
        )
        assert await _count(owner_session, FACTOR_COUNT, email) == 1
        (row,) = await _recovery(owner_session, email)
        assert row["completed_at"] is None

    async def test_a_redelivered_completion_is_harmless(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
        owner_session: AsyncSession,
    ) -> None:
        email = enrolled_user["email"]
        await start_recovery(api_client, email)
        (row,) = await _recovery(owner_session, email)
        await run_recovery_instruction(
            owner_session, "recovery.complete", row["id"], row["organization_id"]
        )
        completed_at = (await _recovery(owner_session, email))[0]["completed_at"]
        # Deliver the first completion's notice before clearing, or it arrives later and is
        # counted as the redelivery's.
        await outbox.delivered()
        outbox.clear()
        # As if the broker delivered it again after it had run.
        await owner_session.execute(
            text(
                "UPDATE outbox_instructions SET status = 'pending', finished_at = NULL"
                " WHERE subject_id = :r AND kind = 'recovery.complete'"
            ),
            {"r": row["id"]},
        )
        await owner_session.commit()
        await run_recovery_instruction(
            owner_session, "recovery.complete", row["id"], row["organization_id"]
        )
        assert (await _recovery(owner_session, email))[0]["completed_at"] == completed_at
        assert [m for m in await outbox.delivered() if m.to.lower() == email] == []
