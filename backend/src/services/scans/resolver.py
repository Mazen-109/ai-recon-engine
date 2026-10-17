"""T031 — what the preflight step asks DNS, behind a port a test can replace (research R5).

Three answers, and the difference between the last two is the one that matters:

* **`Resolved`** — the addresses the name denotes now, every A and every AAAA. All of them
  are checked against the denylist, not the first: a name answering with one routable and
  one reserved address is the case the check exists for, and which comes back first is
  the name owner's to choose.
* **`Unresolvable`** — the name has no address records (NXDOMAIN, or NODATA on both
  families). The scan fails at once and is **not** retried: a name with no records will
  not acquire them between attempts (spec edge case, as corrected 2026-10-18).
* **`Transient`** — the lookup could not complete: timeout, SERVFAIL, no reachable
  nameserver. Retried with backoff (FR-024), because nothing about the name is known.

**Nothing from an answer's text leaves this module except parsed addresses.** Resolver
output is untrusted input (Principle V): records are parsed into `ipaddress` objects or
dropped, at most 64 are kept, and failure is described by a fixed code, never by the
exception's message — which, for SERVFAIL, can quote the upstream server.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Literal, Protocol

import dns.asyncresolver
import dns.exception
import dns.resolver

from src.core.config import get_settings

IPAddress = IPv4Address | IPv6Address

#: The bound `scan_attempts.resolved_addresses` enforces with a CHECK.
MAX_ADDRESSES = 64

TransientCode = Literal["timeout", "servfail", "dns_error"]


@dataclass(frozen=True, slots=True)
class Resolved:
    addresses: tuple[IPAddress, ...]


@dataclass(frozen=True, slots=True)
class Unresolvable:
    pass


@dataclass(frozen=True, slots=True)
class Transient:
    code: TransientCode


Resolution = Resolved | Unresolvable | Transient


class PreflightResolver(Protocol):
    async def resolve(self, name: str) -> Resolution: ...


def _bounded(addresses: list[IPAddress]) -> Resolved:
    unique = list(dict.fromkeys(addresses))
    return Resolved(tuple(unique[:MAX_ADDRESSES]))


def _parse(text: str) -> IPAddress | None:
    try:
        return ip_address(text)
    except ValueError:
        return None


class DnsPythonResolver:
    """A and AAAA under one shared time budget.

    The budget is for the pair, not per query: each query's `lifetime` is whatever is
    left, so a slow A lookup cannot leave a full fresh budget for AAAA and double the
    step's worst case.
    """

    def __init__(self, budget_seconds: float | None = None) -> None:
        self._budget = budget_seconds or get_settings().scan_resolver_timeout_seconds

    async def resolve(self, name: str) -> Resolution:
        deadline = time.monotonic() + self._budget
        found: list[IPAddress] = []
        for rdtype in ("A", "AAAA"):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return Transient("timeout")
            resolver = dns.asyncresolver.Resolver()
            resolver.timeout = remaining
            resolver.lifetime = remaining
            try:
                answer = await resolver.resolve(name, rdtype)
            except dns.resolver.NXDOMAIN:
                return Unresolvable()
            except dns.resolver.NoAnswer:
                continue
            except dns.exception.Timeout:
                return Transient("timeout")
            except dns.resolver.NoNameservers:
                return Transient("servfail")
            except dns.exception.DNSException:
                return Transient("dns_error")
            found.extend(a for a in (_parse(str(r)) for r in answer) if a is not None)
        if not found:
            return Unresolvable()
        return _bounded(found)


class TableResolver:
    """Answers from a fixed table. The dev switches use it, and so does every test."""

    def __init__(
        self,
        answers: dict[str, list[str]] | None = None,
        *,
        fail: TransientCode | Literal["nxdomain"] | None = None,
    ) -> None:
        self.answers = answers or {}
        self.fail = fail
        self.calls: list[str] = []

    async def resolve(self, name: str) -> Resolution:
        self.calls.append(name)
        if self.fail == "nxdomain":
            return Unresolvable()
        if self.fail is not None:
            return Transient(self.fail)
        raw = self.answers.get(name.rstrip(".").lower())
        if not raw:
            return Unresolvable()
        return _bounded([a for a in (_parse(r) for r in raw) if a is not None])


def _dev_resolver() -> PreflightResolver | None:
    """The quickstart's switches (scenarios 4 and 7). Refused in production by settings."""
    s = get_settings()
    if not (s.dev_resolver_overrides or s.dev_resolver_fail):
        return None
    answers: dict[str, list[str]] = {}
    for entry in filter(None, (e.strip() for e in s.dev_resolver_overrides.split(";"))):
        name, _, addresses = entry.partition("=")
        answers[name.strip().lower()] = [a.strip() for a in addresses.split(",") if a.strip()]
    fail = s.dev_resolver_fail or None
    if fail is None:
        return _OverridingResolver(TableResolver(answers), DnsPythonResolver())
    return TableResolver(answers, fail=fail)


class _OverridingResolver:
    """Overridden names answer from the table; every other name goes to real DNS."""

    def __init__(self, overrides: TableResolver, fallback: PreflightResolver) -> None:
        self._overrides = overrides
        self._fallback = fallback

    async def resolve(self, name: str) -> Resolution:
        if name.rstrip(".").lower() in self._overrides.answers:
            return await self._overrides.resolve(name)
        return await self._fallback.resolve(name)


_resolver: PreflightResolver | None = None


def get_resolver() -> PreflightResolver:
    global _resolver
    if _resolver is None:
        _resolver = _dev_resolver() or DnsPythonResolver()
    return _resolver


def set_resolver(resolver: PreflightResolver | None) -> None:
    """Test seam — no test may reach a real resolver (Constitution Principle IV)."""
    global _resolver
    _resolver = resolver
