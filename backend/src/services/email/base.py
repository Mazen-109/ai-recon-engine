"""T042 — the outbound email port.

Kept behind a port for two reasons. The obvious one is that the provider is a
deployment choice. The load-bearing one is that Spec 003 replaces the synchronous
adapter with a queued task (research.md R7), and this interface is the seam that
makes that a one-file change rather than a refactor of every caller.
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
    """Delivery failed. Surfaced to the caller as an actionable retry prompt.

    Until Spec 003 supplies a queue, sending is on the request path, so a provider
    failure is a user-visible failure rather than a background retry.
    """


class EmailSender(ABC):
    @abstractmethod
    async def send(self, message: EmailMessage) -> None: ...
