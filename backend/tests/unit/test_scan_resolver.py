"""T032 — how the preflight resolver classifies what DNS says (research R5).

The classification decides whether a scan is retried, failed, or checked, so each branch
is pinned against the exception dnspython actually raises. `dns.asyncresolver.Resolver`
is replaced for the whole module; no test here sends a query.
"""

from __future__ import annotations

from ipaddress import ip_address
from typing import Any

import dns.exception
import dns.resolver
import pytest

from src.core.config import get_settings
from src.services.scans import resolver as module
from src.services.scans.resolver import (
    MAX_ADDRESSES,
    DnsPythonResolver,
    Resolved,
    TableResolver,
    Transient,
    Unresolvable,
)


class _Record:
    def __init__(self, text: str) -> None:
        self._text = text

    def __str__(self) -> str:
        return self._text


def _install(monkeypatch: pytest.MonkeyPatch, behaviour: dict[str, Any]) -> None:
    """Make `Resolver.resolve(name, rdtype)` answer or raise per record type."""

    async def resolve(self: object, name: str, rdtype: str) -> list[_Record]:
        outcome = behaviour[rdtype]
        if isinstance(outcome, BaseException):
            raise outcome
        return [_Record(t) for t in outcome]

    monkeypatch.setattr(module.dns.asyncresolver.Resolver, "resolve", resolve)


class TestClassification:
    async def test_both_families_are_collected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, {"A": ["93.184.215.14"], "AAAA": ["2606:2800:21f:cb07::1"]})
        result = await DnsPythonResolver(1).resolve("example.com")
        assert result == Resolved(
            (ip_address("93.184.215.14"), ip_address("2606:2800:21f:cb07::1"))
        )

    async def test_nodata_on_one_family_is_an_absence(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, {"A": ["93.184.215.14"], "AAAA": dns.resolver.NoAnswer()})
        result = await DnsPythonResolver(1).resolve("example.com")
        assert result == Resolved((ip_address("93.184.215.14"),))

    async def test_nodata_on_both_is_unresolvable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, {"A": dns.resolver.NoAnswer(), "AAAA": dns.resolver.NoAnswer()})
        assert await DnsPythonResolver(1).resolve("example.com") == Unresolvable()

    async def test_nxdomain_is_unresolvable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, {"A": dns.resolver.NXDOMAIN(), "AAAA": ["::1"]})
        assert await DnsPythonResolver(1).resolve("example.com") == Unresolvable()

    @pytest.mark.parametrize(
        ("raised", "code"),
        [
            (dns.exception.Timeout(), "timeout"),
            (dns.resolver.NoNameservers(), "servfail"),
            (dns.exception.DNSException("upstream 10.0.0.53 said: secret"), "dns_error"),
        ],
        ids=["timeout", "servfail", "other"],
    )
    async def test_an_incomplete_lookup_is_transient_with_a_fixed_code(
        self, monkeypatch: pytest.MonkeyPatch, raised: BaseException, code: str
    ) -> None:
        _install(monkeypatch, {"A": raised, "AAAA": raised})
        result = await DnsPythonResolver(1).resolve("example.com")
        # The code is a literal; the exception's text, which can quote the upstream
        # server, never travels with it.
        assert result == Transient(code)  # type: ignore[arg-type]

    async def test_answers_are_bounded_and_deduplicated(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        many = [f"93.184.{i // 256}.{i % 256}" for i in range(MAX_ADDRESSES + 1)]
        _install(monkeypatch, {"A": [*many, many[0]], "AAAA": dns.resolver.NoAnswer()})
        result = await DnsPythonResolver(1).resolve("example.com")
        assert isinstance(result, Resolved)
        assert len(result.addresses) == MAX_ADDRESSES
        assert len(set(result.addresses)) == MAX_ADDRESSES

    async def test_a_record_that_is_not_an_address_is_dropped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, {"A": ["not-an-address", "93.184.215.14"], "AAAA": []})
        result = await DnsPythonResolver(1).resolve("example.com")
        assert result == Resolved((ip_address("93.184.215.14"),))


class TestTable:
    async def test_unknown_names_are_unresolvable(self) -> None:
        assert await TableResolver({}).resolve("nowhere.example") == Unresolvable()

    async def test_a_forced_failure_wins(self) -> None:
        fake = TableResolver({"example.com": ["93.184.215.14"]}, fail="servfail")
        assert await fake.resolve("example.com") == Transient("servfail")
        assert fake.calls == ["example.com"]


class TestDevSwitches:
    def test_overrides_parse_into_a_table(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(
            "DEV_RESOLVER_OVERRIDES", "example.com=192.0.2.10, 93.184.215.14;b.test=::1"
        )
        get_settings.cache_clear()
        try:
            dev = module._dev_resolver()
            assert isinstance(dev, module._OverridingResolver)
            assert dev._overrides.answers == {
                "example.com": ["192.0.2.10", "93.184.215.14"],
                "b.test": ["::1"],
            }
        finally:
            monkeypatch.delenv("DEV_RESOLVER_OVERRIDES")
            get_settings.cache_clear()

    def test_no_switch_means_no_dev_resolver(self) -> None:
        assert module._dev_resolver() is None
