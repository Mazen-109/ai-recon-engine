"""T081-T083 — account emails go through the outbox (US6, FR-035, FR-036, SC-010).

Written before `services/email/outbox.py` existed, and observed failing against the
synchronous `_send` it replaced: under `_send`, a request that failed after the send had
already mailed a working link for a change that was then rolled back.

**Every send is forced to fail the same way.** `enqueue_email` is wrapped so that it
records the message and then raises, which is the exact position `_send` used to occupy:
after the email exists, before the transaction commits. If the message survives that, the
outbox is not transactional.

**Delivery runs through the worker's entry point.** `deliver_pending_messages` finds due
`message.deliver` instructions and runs `tasks.execute`, tenant-bound as in a worker. The
provider is the filesystem adapter, or a sender that fails on purpose; nothing here reaches
a real host (Principle IV).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from src.api.v1 import auth
from src.core import metrics
from src.core.ids import new_id
from src.services.email import outbox as email_outbox
from src.services.email.adapters import FilesystemEmailSender, set_email_sender
from src.services.email.base import EmailDeliveryError
from tests.conftest import (
    OTHER_VALID_PASSWORD,
    TOKEN_PATTERN,
    VALID_PASSWORD,
    deliver_pending_messages,
    role_sessions,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REGISTER = "/api/v1/auth/register"
CONFIRM = "/api/v1/auth/confirm-email"
RESEND = "/api/v1/auth/resend-confirmation"
RESET_REQUEST = "/api/v1/auth/password-reset/request"
RESET_CONFIRM = "/api/v1/auth/password-reset/confirm"


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _messages(address: str) -> list[dict[str, Any]]:
    """The operator's view of what was sent to `address`: rows found by its keyed hash."""
    return await _owner(
        "SELECT id, kind, state, sealed_body, attempts, last_error, expires_at, delivered_at"
        " FROM outbound_messages WHERE recipient_hash = :h ORDER BY created_at, id",
        h=email_outbox.recipient_hash(address),
    )


async def _make_retries_due(message_id: Any) -> None:
    """Skip the backoff: the schedule is asserted separately, the outcome is what matters."""
    await _owner(
        "UPDATE outbox_instructions SET available_at = now()"
        " WHERE subject_id = :m AND kind = 'message.deliver' AND status = 'pending'",
        m=message_id,
    )


@dataclass
class Mailbox:
    """The filesystem adapter, read back."""

    directory: Path

    def mail(self, address: str) -> list[dict[str, Any]]:
        found = []
        for path in sorted(self.directory.glob("*.json")):
            message = json.loads(path.read_text(encoding="utf-8"))
            if message["to"].lower() == address.lower():
                found.append(message)
        return found

    async def latest_token(self, address: str) -> str:
        await deliver_pending_messages()
        tokens = [t for m in self.mail(address) for t in TOKEN_PATTERN.findall(m["text_body"])]
        assert tokens, f"no token was delivered to {address}"
        return tokens[-1]


@pytest.fixture
def mailbox(tmp_path: Path, configured_environment: None) -> Any:
    set_email_sender(FilesystemEmailSender(str(tmp_path)))
    yield Mailbox(tmp_path)
    set_email_sender(None)


@dataclass
class FlakySender:
    """Fails `failures` times, then delivers. `failures=None` never recovers."""

    failures: int | None
    attempts: int = 0
    sent: list[Any] = field(default_factory=list)

    async def send(self, message: Any) -> None:
        self.attempts += 1
        if self.failures is None or self.attempts <= self.failures:
            raise EmailDeliveryError("Could not send the message.")
        self.sent.append(message)


# ── The five sends (FR-035) ─────────────────────────────────────────────────────
#
# Each case is a setup, run normally and committed, and an act, which is the request that
# sends the message under test. The act is what the failure is injected into.

Act = Callable[[Any, str, Mailbox], Awaitable[Any]]


async def _register(client: Any, address: str) -> None:
    response = await client.post(REGISTER, json={"email": address, "password": VALID_PASSWORD})
    assert response.status_code == 202, response.text


async def _confirmed(client: Any, address: str, mailbox: Mailbox) -> None:
    await _register(client, address)
    token = await mailbox.latest_token(address)
    response = await client.post(CONFIRM, json={"token": token})
    assert response.status_code == 200, response.text


async def _reset_token(client: Any, address: str, mailbox: Mailbox) -> str:
    await _confirmed(client, address, mailbox)
    await client.post(RESET_REQUEST, json={"email": address})
    return await mailbox.latest_token(address)


@dataclass(frozen=True)
class Send:
    kind: str
    setup: Callable[[Any, str, Mailbox], Awaitable[Any]]
    act: Callable[[Any, str, Any], Awaitable[Any]]


async def _nothing(client: Any, address: str, mailbox: Mailbox) -> None:
    return None


SENDS = {
    "confirmation": Send(
        "confirmation",
        _nothing,
        lambda c, a, _: c.post(REGISTER, json={"email": a, "password": VALID_PASSWORD}),
    ),
    "resend": Send(
        "confirmation_resend",
        lambda c, a, m: _register(c, a),
        lambda c, a, _: c.post(RESEND, json={"email": a}),
    ),
    "reset": Send(
        "password_reset",
        _confirmed,
        lambda c, a, _: c.post(RESET_REQUEST, json={"email": a}),
    ),
    "duplicate_registration": Send(
        "duplicate_registration",
        lambda c, a, m: _register(c, a),
        lambda c, a, _: c.post(REGISTER, json={"email": a, "password": VALID_PASSWORD}),
    ),
    "password_changed": Send(
        "password_changed",
        _reset_token,
        lambda c, a, token: c.post(
            RESET_CONFIRM, json={"token": token, "new_password": OTHER_VALID_PASSWORD}
        ),
    ),
}


class TestOnlyAfterCommit:
    """SC-010 — a message exists if and only if the transaction that reports it commits."""

    @pytest.mark.parametrize("name", list(SENDS))
    async def test_a_failed_transaction_delivers_nothing(
        self,
        name: str,
        api_client: Any,
        unique_email: str,
        mailbox: Mailbox,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        send = SENDS[name]
        state = await send.setup(api_client, unique_email, mailbox)
        await deliver_pending_messages()
        before = len(mailbox.mail(unique_email))
        rows_before = len(await _messages(unique_email))

        recorded = auth.enqueue_email

        async def record_then_fail(*args: Any, **kwargs: Any) -> Any:
            await recorded(*args, **kwargs)
            raise RuntimeError("forced: the transaction fails after the message is recorded")

        monkeypatch.setattr(auth, "enqueue_email", record_then_fail)
        try:
            response = await send.act(api_client, unique_email, state)
        except RuntimeError:
            response = None
        assert response is None or response.status_code == 500

        await deliver_pending_messages()
        assert len(mailbox.mail(unique_email)) == before, f"{name}: a rolled-back send arrived"
        assert len(await _messages(unique_email)) == rows_before, (
            f"{name}: the message row outlived the transaction that wrote it"
        )

    @pytest.mark.parametrize("name", list(SENDS))
    async def test_a_committed_transaction_delivers_exactly_once(
        self, name: str, api_client: Any, unique_email: str, mailbox: Mailbox
    ) -> None:
        send = SENDS[name]
        state = await send.setup(api_client, unique_email, mailbox)
        await deliver_pending_messages()
        before = len(mailbox.mail(unique_email))

        response = await send.act(api_client, unique_email, state)
        assert response.status_code in (200, 202), response.text
        assert len(mailbox.mail(unique_email)) == before, "nothing is sent inside the request"

        await deliver_pending_messages()
        await deliver_pending_messages()  # a second pass finds nothing left to do
        assert len(mailbox.mail(unique_email)) == before + 1

        latest = (await _messages(unique_email))[-1]
        assert latest["kind"] == send.kind
        assert latest["state"] == "delivered"
        assert latest["attempts"] == 1

    async def test_a_redelivered_instruction_does_not_send_twice(
        self, api_client: Any, unique_email: str, mailbox: Mailbox
    ) -> None:
        """At-least-once delivery from the broker must not mean two emails (R1)."""
        await _register(api_client, unique_email)
        [instruction] = await _owner(
            "SELECT o.id, o.organization_id FROM outbox_instructions o"
            " JOIN outbound_messages m ON m.id = o.subject_id WHERE m.recipient_hash = :h",
            h=email_outbox.recipient_hash(unique_email),
        )
        from src.workers import tasks

        await tasks.execute(instruction["id"], instruction["organization_id"])
        await tasks.execute(instruction["id"], instruction["organization_id"])
        assert len(mailbox.mail(unique_email)) == 1


class TestSealedAndScrubbed:
    """FR-036, research R7 — the stored message is never a usable link at rest for long."""

    async def test_the_body_is_ciphertext_until_delivery_then_null(
        self, api_client: Any, unique_email: str, mailbox: Mailbox
    ) -> None:
        await _register(api_client, unique_email)
        [pending] = await _messages(unique_email)
        sealed = bytes(pending["sealed_body"])
        assert pending["state"] == "pending"

        token = await mailbox.latest_token(unique_email)
        assert token.encode() not in sealed
        assert b"confirm-email" not in sealed
        assert unique_email.encode() not in sealed
        # And it is this message's ciphertext, not noise: it opens with its own id only.
        assert token in email_outbox.unseal(pending["id"], sealed).text_body
        with pytest.raises(email_outbox.UnsealError):
            email_outbox.unseal(new_id(), sealed)

        [delivered] = await _messages(unique_email)
        assert delivered["state"] == "delivered"
        assert delivered["sealed_body"] is None
        assert delivered["delivered_at"] is not None

    async def test_an_expired_message_is_scrubbed_even_if_never_delivered(
        self, api_client: Any, unique_email: str, mailbox: Mailbox
    ) -> None:
        await _register(api_client, unique_email)
        [pending] = await _messages(unique_email)
        await _owner(
            "UPDATE outbound_messages SET expires_at = now() - interval '1 second' WHERE id = :m",
            m=pending["id"],
        )

        await deliver_pending_messages()

        [expired] = await _messages(unique_email)
        assert expired["sealed_body"] is None
        assert (expired["state"], expired["last_error"]) == ("undelivered", "expired")
        assert mailbox.mail(unique_email) == [], "an expired link must not be sent"

    async def test_the_expiry_is_the_token_lifetime_and_a_day_for_notices(
        self, api_client: Any, unique_email: str, mailbox: Mailbox
    ) -> None:
        await _register(api_client, unique_email)
        await _register(api_client, unique_email)  # the duplicate notice
        [confirmation, notice] = await _owner(
            "SELECT kind, extract(epoch FROM expires_at - created_at) AS ttl"
            " FROM outbound_messages WHERE recipient_hash = :h ORDER BY created_at, id",
            h=email_outbox.recipient_hash(unique_email),
        )
        from src.core.config import get_settings

        assert confirmation["kind"] == "confirmation"
        assert float(confirmation["ttl"]) == pytest.approx(
            get_settings().email_confirmation_ttl_seconds, abs=5
        )
        assert notice["kind"] == "duplicate_registration"
        assert float(notice["ttl"]) == pytest.approx(86_400, abs=5)

    async def test_no_log_line_and_no_response_carries_the_body_or_the_token(
        self,
        api_client: Any,
        unique_email: str,
        mailbox: Mailbox,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        capsys.readouterr()
        response = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        await deliver_pending_messages()
        [delivered] = mailbox.mail(unique_email)
        [token] = TOKEN_PATTERN.findall(delivered["text_body"])

        out = capsys.readouterr().out
        assert token not in out
        assert token not in response.text
        assert "confirm-email?token" not in out
        assert delivered["text_body"][:60] not in out


class TestRetries:
    """FR-036 — bounded retries, then a visible undelivered record."""

    async def test_a_provider_that_recovers_delivers_once(
        self, api_client: Any, unique_email: str, configured_environment: None
    ) -> None:
        sender = FlakySender(failures=2)
        set_email_sender(sender)  # type: ignore[arg-type]
        try:
            await _register(api_client, unique_email)
            [message] = await _messages(unique_email)
            for _ in range(3):
                await deliver_pending_messages()
                await _make_retries_due(message["id"])
            await deliver_pending_messages()
        finally:
            set_email_sender(None)

        assert sender.attempts == 3
        assert len(sender.sent) == 1
        [row] = await _messages(unique_email)
        assert (row["state"], row["attempts"], row["sealed_body"]) == ("delivered", 3, None)
        assert row["last_error"] is None

    async def test_the_retry_waits_with_bounded_backoff(
        self, api_client: Any, unique_email: str, configured_environment: None
    ) -> None:
        set_email_sender(FlakySender(failures=None))  # type: ignore[arg-type]
        try:
            await _register(api_client, unique_email)
            await deliver_pending_messages()
        finally:
            set_email_sender(None)
        [message] = await _messages(unique_email)
        [retry] = await _owner(
            "SELECT extract(epoch FROM available_at - now()) AS wait FROM outbox_instructions"
            " WHERE subject_id = :m AND status = 'pending'",
            m=message["id"],
        )
        from src.core.config import get_settings

        settings = get_settings()
        wait = float(retry["wait"])
        assert 0 < wait <= settings.message_retry_cap_seconds
        assert wait == pytest.approx(settings.message_retry_base_seconds, abs=2)

    async def test_a_provider_that_never_recovers_ends_undelivered_and_visible(
        self,
        api_client: Any,
        unique_email: str,
        mailbox: Mailbox,
    ) -> None:
        from src.core.config import get_settings

        sender = FlakySender(failures=None)
        set_email_sender(sender)  # type: ignore[arg-type]
        undelivered_before = int(
            metrics.snapshot()["counters"].get(metrics.MESSAGES_UNDELIVERED, 0)
        )
        await _register(api_client, unique_email)
        [message] = await _messages(unique_email)
        for _ in range(get_settings().message_max_retries + 3):
            await deliver_pending_messages()
            await _make_retries_due(message["id"])

        assert sender.attempts == get_settings().message_max_retries + 1, "bounded"
        [row] = await _messages(unique_email)
        assert row["state"] == "undelivered"
        assert row["last_error"] == "provider_unavailable"
        assert row["sealed_body"] is None
        assert row["attempts"] == get_settings().message_max_retries + 1
        assert (
            int(metrics.snapshot()["counters"].get(metrics.MESSAGES_UNDELIVERED, 0))
            == undelivered_before + 1
        )
        assert not await _owner(
            "SELECT 1 FROM outbox_instructions WHERE subject_id = :m AND status = 'pending'",
            m=message["id"],
        ), "an exhausted message must not keep a retry scheduled"

        # The user's way out is unchanged: ask again, and the new link works.
        set_email_sender(FilesystemEmailSender(str(mailbox.directory)))
        response = await api_client.post(RESEND, json={"email": unique_email})
        assert response.status_code == 202
        token = await mailbox.latest_token(unique_email)
        confirmed = await api_client.post(CONFIRM, json={"token": token})
        assert confirmed.status_code == 200, confirmed.text


class TestACrashOnTheLastAttempt:
    """Found by the US6 security review (2026-10-19), written before the fix.

    A backup instruction was scheduled only while retries remained. A worker that died
    during the final attempt, or a provider adapter that raised anything other than
    `EmailDeliveryError`, left the message `pending` with its working link sealed in the
    table, and no instruction would ever read it again: "NULL after `expires_at`" broken.
    """

    async def test_the_message_is_still_scrubbed_and_marked(
        self,
        api_client: Any,
        unique_email: str,
        scan_settings: Callable[..., None],
    ) -> None:
        scan_settings(MESSAGE_MAX_RETRIES=0)

        class Crashing:
            async def send(self, message: Any) -> None:
                raise RuntimeError("the worker died mid-send")

        set_email_sender(Crashing())  # type: ignore[arg-type]
        try:
            await _register(api_client, unique_email)
            with pytest.raises(RuntimeError):
                await deliver_pending_messages()
            [message] = await _messages(unique_email)
            assert (message["state"], message["attempts"]) == ("pending", 1)

            await _make_retries_due(message["id"])
            await deliver_pending_messages()
        finally:
            set_email_sender(None)

        [row] = await _messages(unique_email)
        assert row["sealed_body"] is None, "a crashed final attempt left a working link stored"
        assert (row["state"], row["last_error"]) == ("undelivered", "attempt_lost")
        assert row["attempts"] == 1, "the follow-up records the loss; it does not send again"
