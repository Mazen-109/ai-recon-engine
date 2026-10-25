"""Spec 005 T036 — codes sent by email or SMS (FR-005, FR-029, FR-030).

Written before sending existed. A sent code is weaker than an authenticator's, because it
travels, so what is asserted is everything that bounds it:

* **nothing is sent before the password is accepted** (FR-029), so the second step cannot
  be used to mail or text a stranger;
* **only the newest code works**: sending again voids the one before (FR-029);
* **sending is capped** at 3 per pending sign-in, 10 per account per hour and 30 per
  source per hour, each answered `429` and audited (FR-030, research R5);
* **a code stops working 5 minutes after it is sent** (FR-005), whatever the pending
  sign-in's own lifetime;
* **what is kept cannot give the code back**: the record is a keyed digest, the outgoing
  message is sealed, it expires with the code, and `message.scrub` erases it at expiry if
  it was never delivered (FR-005 as qualified, research R7).

The codes go by email here; the channel makes no difference to any of these rules, and
SMS is driven end to end in `test_email_and_sms_factors.py`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import sealing
from src.workers import tasks
from tests.conftest import (
    LOGIN,
    SEND,
    VERIFY,
    RecordingEmailSender,
    latest_emailed_code,
    sign_in_password,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: A documentation address (RFC 5737), one per test that counts by source.
SOURCE = "203.0.113.7"


async def _one(session: AsyncSession, sql: str, **params: Any) -> Any:
    return (await session.execute(text(sql), params)).mappings().one()


async def _user(session: AsyncSession, email: str) -> Any:
    return await _one(
        session,
        "SELECT id, organization_id FROM users WHERE email_normalized = :e",
        e=email.lower(),
    )


async def _codes_queued(session: AsyncSession, organization_id: Any) -> int:
    row = await _one(
        session,
        "SELECT count(*) AS n FROM outbound_messages"
        " WHERE organization_id = :o AND kind = 'second_factor_code'",
        o=organization_id,
    )
    return int(row["n"])


async def _pending(session: AsyncSession, user_id: Any) -> Any:
    return await _one(
        session,
        "SELECT id, sent_code_hash, sent_code_expires_at, expires_at,"
        " clock_timestamp() AS db_now"
        " FROM pending_sign_ins WHERE user_id = :u ORDER BY created_at DESC LIMIT 1",
        u=user_id,
    )


async def _send(api_client: Any, source: str = SOURCE) -> Any:
    return await api_client.post(
        SEND, json={"method": "email_code"}, headers={"X-Forwarded-For": source}
    )


async def _limited(session: AsyncSession, user_id: Any) -> list[Any]:
    rows = await session.execute(
        text(
            "SELECT metadata FROM audit_entries"
            " WHERE actor_user_id = :u AND action = 'mfa.code_send_limited'"
        ),
        {"u": user_id},
    )
    return [row[0] for row in rows]


class TestNothingIsSentBeforeThePassword:
    async def test_a_wrong_password_leaves_nothing_to_send_from(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        before = await _codes_queued(owner_session, user["organization_id"])
        refused = await api_client.post(
            LOGIN, json={"email": email_enrolled_user["email"], "password": "Wrong!Pass9"}
        )
        assert refused.status_code == 401
        response = await _send(api_client)
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"
        assert await _codes_queued(owner_session, user["organization_id"]) == before

    async def test_the_password_alone_sends_nothing_until_asked(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        before = await _codes_queued(owner_session, user["organization_id"])
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert await _codes_queued(owner_session, user["organization_id"]) == before
        assert (await _send(api_client)).status_code == 202
        assert await _codes_queued(owner_session, user["organization_id"]) == before + 1


class TestOnlyTheNewestCodeWorks:
    async def test_a_second_send_voids_the_first(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        first = await latest_emailed_code(outbox, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        second = await latest_emailed_code(outbox, email_enrolled_user["email"])
        # Two independent six-digit codes match one time in a million; the digest test
        # below pins the replacement without depending on them differing.
        assert first != second

        stale = await api_client.post(VERIFY, json={"method": "email_code", "code": first})
        assert stale.status_code == 401
        assert stale.json()["error_code"] == "second_factor_invalid"
        fresh = await api_client.post(VERIFY, json={"method": "email_code", "code": second})
        assert fresh.status_code == 200, fresh.text


class TestTheSendingCaps:
    async def test_the_fourth_send_for_one_pending_sign_in(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        await sign_in_password(api_client, email_enrolled_user["email"])
        statuses = [(await _send(api_client)).status_code for _ in range(4)]
        assert statuses == [202, 202, 202, 429]
        assert await _limited(owner_session, user["id"]) == [{"channel": "email"}]

    async def test_the_eleventh_per_account_per_hour(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
    ) -> None:
        """The fixture's enrollment already sent one code this hour, and an enrollment's
        code counts against the account like any other (research R5). Nine sign-in sends
        then reach ten; the next is the eleventh. Three pending sign-ins from three
        sources, then a fourth, so neither the per-challenge nor the per-source cap trips.
        """
        user = await _user(owner_session, email_enrolled_user["email"])
        statuses: list[int] = []
        for attempt in range(4):
            await sign_in_password(api_client, email_enrolled_user["email"])
            for _ in range(3 if attempt < 3 else 1):
                statuses.append((await _send(api_client, f"203.0.113.{attempt + 10}")).status_code)
        assert statuses == [202] * 9 + [429]
        limited = await api_client.post(
            SEND, json={"method": "email_code"}, headers={"X-Forwarded-For": "203.0.113.99"}
        )
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert len(await _limited(owner_session, user["id"])) == 2

    async def test_the_thirty_first_per_source_per_hour(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
        roomy_account_cap: None,
    ) -> None:
        """The source's own default of 30, reached by one account whose hourly cap is
        lifted for this test only, so the account's cap cannot be what trips."""
        user = await _user(owner_session, email_enrolled_user["email"])
        statuses: list[int] = []
        while len(statuses) < 31:
            await sign_in_password(api_client, email_enrolled_user["email"])
            for _ in range(min(3, 31 - len(statuses))):
                statuses.append((await _send(api_client)).status_code)
        assert statuses == [202] * 30 + [429]
        assert len(await _limited(owner_session, user["id"])) == 1


@pytest.fixture
def roomy_account_cap(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from src.core.config import get_settings

    monkeypatch.setenv("FACTOR_CODE_SENDS_PER_ACCOUNT_PER_HOUR", "1000")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


class TestASentCodeLivesFiveMinutes:
    async def test_it_expires_five_minutes_after_it_is_sent(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
        outbox: RecordingEmailSender,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        pending = await _pending(owner_session, user["id"])
        lifetime = (pending["sent_code_expires_at"] - pending["db_now"]).total_seconds()
        assert 290 <= lifetime <= 300, lifetime

        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        await owner_session.execute(
            text(
                "UPDATE pending_sign_ins SET sent_code_expires_at = now() - interval '1 second'"
                " WHERE id = :p"
            ),
            {"p": pending["id"]},
        )
        await owner_session.commit()
        still = await _pending(owner_session, user["id"])
        assert still["expires_at"] > still["db_now"], "the pending sign-in itself must be live"

        response = await api_client.post(VERIFY, json={"method": "email_code", "code": code})
        assert response.status_code == 401
        assert response.json()["error_code"] == "second_factor_invalid"


class TestWhatIsKept:
    async def test_the_record_is_a_keyed_digest(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
        outbox: RecordingEmailSender,
    ) -> None:
        """A bare hash of six digits is reversed by trying a million values; keyed, a read
        of the database alone cannot test a guess (research R3)."""
        user = await _user(owner_session, email_enrolled_user["email"])
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        stored = bytes((await _pending(owner_session, user["id"]))["sent_code_hash"])
        assert stored == sealing.sent_code_digest(code)
        assert stored != hashlib.sha256(code.encode()).digest()

    async def test_the_message_is_sealed_and_expires_with_the_code(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
        outbox: RecordingEmailSender,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        message = await _latest_code_message(owner_session, user["organization_id"])
        sealed = bytes(message["sealed_body"])
        pending = await _pending(owner_session, user["id"])
        assert message["expires_at"] == pending["sent_code_expires_at"]
        assert message["scrub_at"] == message["expires_at"]

        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        assert code.encode() not in sealed

    async def test_an_undelivered_code_is_scrubbed_at_its_expiry(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        owner_session: AsyncSession,
        outbox: RecordingEmailSender,
    ) -> None:
        user = await _user(owner_session, email_enrolled_user["email"])
        await outbox.delivered()
        outbox.clear()
        await sign_in_password(api_client, email_enrolled_user["email"])
        assert (await _send(api_client)).status_code == 202
        message = await _latest_code_message(owner_session, user["organization_id"])
        # Still sealed and pending: the message just sent, and not one already delivered,
        # whose body is gone anyway and would let this pass without a scrub.
        assert message["sealed_body"] is not None
        for sql in (
            "UPDATE outbound_messages SET expires_at = now() - interval '1 second' WHERE id = :m",
            "UPDATE outbox_instructions SET available_at = now() - interval '1 second'"
            " WHERE subject_id = :m AND kind = 'message.scrub'",
        ):
            await owner_session.execute(text(sql), {"m": message["id"]})
        await owner_session.commit()

        await tasks.execute(message["scrub_id"], user["organization_id"])
        scrubbed = await _one(
            owner_session,
            "SELECT sealed_body FROM outbound_messages WHERE id = :m",
            m=message["id"],
        )
        assert scrubbed["sealed_body"] is None
        assert await outbox.delivered() == [], "an expired code was delivered after all"


async def _latest_code_message(session: AsyncSession, organization_id: Any) -> Any:
    return await _one(
        session,
        "SELECT m.id, m.sealed_body, m.expires_at, i.id AS scrub_id, i.available_at AS scrub_at"
        " FROM outbound_messages m"
        " JOIN outbox_instructions i ON i.subject_id = m.id AND i.kind = 'message.scrub'"
        " WHERE m.organization_id = :o AND m.kind = 'second_factor_code'"
        " ORDER BY m.created_at DESC LIMIT 1",
        o=organization_id,
    )
