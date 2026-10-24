"""Spec 005 T017 — the outbound SMS port (research R8).

The email port's shape, for the email port's reasons: the provider is a deployment choice,
and only the `message.deliver` worker calls a sender (`services/email/outbox.py`), so a text
exists if and only if the change it reports committed (Spec 004 US6). No endpoint sends.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SmsMessage:
    #: E.164, for example ``+15550100000``.
    to: str
    body: str


class SmsDeliveryError(RuntimeError):
    """Delivery failed and may succeed later; the outbox retries it with backoff.

    Raised only for conditions worth retrying, and never carrying provider text, which can
    name internal hosts (Spec 001 FR-034).
    """


class SmsRejectedError(RuntimeError):
    """The provider refused the message for good: a bad number, a blocked recipient.

    Retrying would only repeat the refusal and spend money doing it.
    """


class SmsSender(ABC):
    @abstractmethod
    async def send(self, message: SmsMessage) -> None: ...
