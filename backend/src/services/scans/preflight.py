"""T042, T057 — the preflight step: resolve, then apply the denylist (FR-020, research R5).

The scan's one real step until Spec 006 adds tools after it, and it is real work rather
than a placeholder: it closes Spec 003's deferred *"a name that resolves into reserved
space is caught at scan dispatch"*.

By target kind:

* **domain** — resolve A and AAAA through the resolver port, then check **every** address.
  One reserved address among several blocks the scan: which address a client reaches
  first is the name owner's choice, not ours.
* **address** — the address is its own set.
* **range** — the network is its own set, checked for overlap with reserved space.

**The denylist is `services/targets/denylist.py` itself, imported** (FR-021). Not a copy
and not a call to the eligibility resolver: a verified `example.com` does not authorize the
cloud address it resolves to, so asking eligibility about each address would refuse nearly
every domain scan. What the addresses must clear is the denylist, which applies regardless
of basis — including a current ownership proof.

This module performs no database work. The caller records the result.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from ipaddress import ip_address, ip_network

from src.core.config import get_settings
from src.models.target import TargetKind
from src.services.scans.resolver import (
    PreflightResolver,
    Resolved,
    Transient,
    TransientCode,
    Unresolvable,
)
from src.services.targets import denylist


@dataclass(frozen=True, slots=True)
class Clear:
    """Every address cleared the denylist. `addresses` is what the attempt records."""

    addresses: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Denied:
    """At least one address is reserved space. `rule` is the denylist's own name for it."""

    addresses: tuple[str, ...]
    rule: str


@dataclass(frozen=True, slots=True)
class NoAddresses:
    """The name has no address records. Failed, never retried (spec edge case)."""


@dataclass(frozen=True, slots=True)
class TryAgain:
    """The lookup could not complete. Retried with backoff (FR-024)."""

    code: TransientCode


PreflightResult = Clear | Denied | NoAddresses | TryAgain


async def preflight(kind: TargetKind, value: str, resolver: PreflightResolver) -> PreflightResult:
    hold = get_settings().dev_preflight_hold_seconds
    if hold > 0:
        # Quickstart's switch for holding a scan Running long enough to cancel or kill
        # it. Settings refuse it in production.
        await asyncio.sleep(hold)

    if kind is TargetKind.DOMAIN:
        answer = await resolver.resolve(value)
        if isinstance(answer, Unresolvable):
            return NoAddresses()
        if isinstance(answer, Transient):
            return TryAgain(answer.code)
        assert isinstance(answer, Resolved)
        addresses = tuple(str(address) for address in answer.addresses)
        for address in answer.addresses:
            entry = denylist.entry_for_address(address)
            if entry is not None:
                return Denied(addresses, entry.rule)
        return Clear(addresses)

    if kind is TargetKind.ADDRESS:
        address = ip_address(value)
        entry = denylist.entry_for_address(address)
        return Denied((str(address),), entry.rule) if entry else Clear((str(address),))

    network = ip_network(value, strict=False)
    entry = denylist.containing_entry(network) or denylist.overlapping_entry(network)
    return Denied((str(network),), entry.rule) if entry else Clear((str(network),))
