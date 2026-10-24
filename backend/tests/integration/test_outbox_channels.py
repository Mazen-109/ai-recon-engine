"""Spec 005 T018 — the outbox's second channel, and the scrub at a code's expiry.

Written before either existed. Three properties:

* **A text goes through the same outbox as an email** (research R7): sealed in the row,
  delivered by the `message.deliver` worker through the SMS sender, and scrubbed after.
* **A code-bearing message is erased at its expiry** (FR-005 as qualified on 2026-10-23):
  a `message.scrub` instruction is written beside it, due when the code stops working,
  and erases the sealed body if it is still pending then, whether or not it was ever
  delivered.
* **The scrub never touches a message it should not**: one already delivered, or one not
  yet expired, is left as it is, and running the scrub twice changes nothing.

Instructions run through the worker's own entry point, `tasks.execute`, tenant-bound, as
`deliver_pending_messages` does. Nothing reaches a real host (Principle IV).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import durable_tenant_transaction
from src.models.outbound_message import MessageKind
from src.services.email import outbox
from src.services.email.base import EmailMessage
from src.services.sms.adapters import set_sms_sender
from src.services.sms.base import SmsMessage
from src.workers import tasks
from tests.conftest import role_sessions, seed_scan_tenant

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class RecordingSmsSender:
    def __init__(self) -> None:
        self.sent: list[SmsMessage] = []

    async def send(self, message: SmsMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def texts(configured_environment: None) -> Any:
    sender = RecordingSmsSender()
    set_sms_sender(sender)  # type: ignore[arg-type]
    yield sender
    set_sms_sender(None)


@pytest.fixture
async def organization(configured_environment: None, owner_session: AsyncSession) -> UUID:
    ids = await seed_scan_tenant(owner_session, label="channels")
    await owner_session.commit()
    return ids["organization_id"]


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _run(organization: UUID, message_id: UUID, kind: str) -> None:
    rows = await _owner(
        "SELECT id FROM outbox_instructions WHERE subject_id = :m AND kind = :k"
        " AND status IN ('pending', 'dispatched')",
        m=message_id,
        k=kind,
    )
    for row in rows:
        await tasks.execute(row["id"], organization)


async def _message(message_id: UUID) -> dict[str, Any]:
    (row,) = await _owner(
        "SELECT channel, state, sealed_body, last_error, recipient_hash"
        " FROM outbound_messages WHERE id = :m",
        m=message_id,
    )
    return row


async def _expire(message_id: UUID) -> None:
    await _owner(
        "UPDATE outbound_messages SET expires_at = now() - interval '1 second' WHERE id = :m",
        m=message_id,
    )
    await _owner(
        "UPDATE outbox_instructions SET available_at = now() - interval '1 second'"
        " WHERE subject_id = :m AND kind = 'message.scrub'",
        m=message_id,
    )


class TestTheSmsChannel:
    async def test_a_text_is_sealed_delivered_and_scrubbed(
        self, organization: UUID, texts: RecordingSmsSender
    ) -> None:
        async with durable_tenant_transaction(organization) as session:
            message_id = await outbox.enqueue_sms(
                session,
                organization,
                MessageKind.SECOND_FACTOR_CODE,
                SmsMessage(to="+15550100042", body="Your code is 482193."),
                lifetime=timedelta(minutes=5),
            )
        stored = await _message(message_id)
        assert stored["channel"] == "sms"
        assert b"482193" not in bytes(stored["sealed_body"])
        assert "15550100042" not in stored["recipient_hash"]

        await _run(organization, message_id, "message.deliver")

        assert [t.body for t in texts.sent] == ["Your code is 482193."]
        delivered = await _message(message_id)
        assert delivered["state"] == "delivered"
        assert delivered["sealed_body"] is None


class TestTheScrub:
    async def _code_email(self, organization: UUID) -> UUID:
        async with durable_tenant_transaction(organization) as session:
            return await outbox.enqueue_email(
                session,
                organization,
                MessageKind.SECOND_FACTOR_CODE,
                EmailMessage(to="owner@example.com", subject="Code", text_body="Code 482193"),
                lifetime=timedelta(minutes=5),
            )

    async def test_a_code_message_gets_a_scrub_due_at_its_expiry(self, organization: UUID) -> None:
        message_id = await self._code_email(organization)
        (row,) = await _owner(
            "SELECT i.available_at - m.expires_at AS gap FROM outbox_instructions i"
            " JOIN outbound_messages m ON m.id = i.subject_id"
            " WHERE i.subject_id = :m AND i.kind = 'message.scrub'",
            m=message_id,
        )
        assert abs(row["gap"].total_seconds()) < 1

    async def test_a_notice_without_a_code_gets_no_scrub(self, organization: UUID) -> None:
        async with durable_tenant_transaction(organization) as session:
            message_id = await outbox.enqueue_email(
                session,
                organization,
                MessageKind.FACTOR_ADDED,
                EmailMessage(to="owner@example.com", subject="Notice", text_body="Added."),
            )
        rows = await _owner(
            "SELECT id FROM outbox_instructions WHERE subject_id = :m AND kind = 'message.scrub'",
            m=message_id,
        )
        assert rows == []

    async def test_an_undelivered_code_is_erased_at_expiry(self, organization: UUID) -> None:
        message_id = await self._code_email(organization)
        await _expire(message_id)
        await _run(organization, message_id, "message.scrub")
        scrubbed = await _message(message_id)
        assert scrubbed["sealed_body"] is None
        assert scrubbed["state"] == "undelivered"
        assert scrubbed["last_error"] == "expired"

    async def test_a_message_not_yet_expired_is_left_alone(self, organization: UUID) -> None:
        message_id = await self._code_email(organization)
        await _owner(
            "UPDATE outbox_instructions SET available_at = now()"
            " WHERE subject_id = :m AND kind = 'message.scrub'",
            m=message_id,
        )
        await _run(organization, message_id, "message.scrub")
        assert (await _message(message_id))["state"] == "pending"

    async def test_a_delivered_message_is_left_alone_and_twice_is_harmless(
        self, organization: UUID, outbox_sender: Any
    ) -> None:
        message_id = await self._code_email(organization)
        await _run(organization, message_id, "message.deliver")
        await _expire(message_id)
        await _run(organization, message_id, "message.scrub")
        await _run(organization, message_id, "message.scrub")
        assert (await _message(message_id))["state"] == "delivered"


@pytest.fixture
def outbox_sender(outbox: Any) -> Any:
    """The suite's recording email sender, under a name that says what it is for here."""
    return outbox
