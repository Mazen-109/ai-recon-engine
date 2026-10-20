"""T042 — the outbound email port.

Kept behind a port for two reasons. The obvious one is that the provider is a
deployment choice. The other is that delivery moved: Spec 001 sent from inside the
request, and since Spec 004 US6 only the `message.deliver` worker calls a sender
(`services/email/outbox.py`). Every endpoint records a sealed message instead.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text_body: str
    html_body: str | None = None


class EmailDeliveryError(RuntimeError):
    """Delivery failed, and may succeed later. The outbox retries it with backoff.

    Raised only for conditions worth retrying. The message carries no provider text,
    which can name internal hosts (FR-034).
    """


class EmailSender(ABC):
    @abstractmethod
    async def send(self, message: EmailMessage) -> None: ...
