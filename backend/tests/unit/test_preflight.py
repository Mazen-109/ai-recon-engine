"""T053 — the denylist is applied to every address preflight resolves (FR-020, FR-021).

Test-first under Principle IV: this is the half of the dispatch rule that does not depend
on what a tenant stored. A verified domain is authorized; the addresses it resolves to are
not thereby cleared, and one reserved address among several is enough to block the scan —
which address a client reaches is the name owner's choice, not ours.

No database and no network: the resolver is a `TableResolver`.
"""

from __future__ import annotations

from ipaddress import ip_address

import pytest

from src.models.target import TargetKind
from src.services.scans import preflight as preflight_module
from src.services.scans.preflight import Clear, Denied, NoAddresses, TryAgain, preflight
from src.services.scans.resolver import TableResolver
from src.services.targets import denylist

ROUTABLE = "1.0.0.1"
ROUTABLE_V6 = "2606:4700:4700::1111"


async def test_every_address_routable_is_clear() -> None:
    resolver = TableResolver({"acme-fixture.com": [ROUTABLE, ROUTABLE_V6]})
    result = await preflight(TargetKind.DOMAIN, "acme-fixture.com", resolver)
    assert result == Clear((ROUTABLE, ROUTABLE_V6))


@pytest.mark.parametrize(
    "reserved", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "100.64.0.1", "fd00::1"]
)
@pytest.mark.parametrize("position", ["first", "last"])
async def test_one_reserved_address_among_several_denies(reserved: str, position: str) -> None:
    answers = [ROUTABLE, reserved] if position == "last" else [reserved, ROUTABLE]
    resolver = TableResolver({"mixed-fixture.com": answers})
    result = await preflight(TargetKind.DOMAIN, "mixed-fixture.com", resolver)
    assert isinstance(result, Denied)
    assert result.addresses == tuple(answers), "the attempt records the whole resolved set"
    entry = denylist.entry_for_address(ip_address(reserved))
    assert entry is not None and result.rule == entry.rule


async def test_the_denylist_does_not_care_about_the_basis() -> None:
    """Preflight is not told the basis at all — a current ownership proof cannot exempt."""
    import inspect

    assert "basis" not in inspect.signature(preflight).parameters


@pytest.mark.parametrize(
    ("kind", "value", "denied"),
    [
        (TargetKind.ADDRESS, ROUTABLE, False),
        (TargetKind.ADDRESS, "192.168.1.1", True),
        (TargetKind.RANGE, "1.1.1.0/24", False),
        (TargetKind.RANGE, "10.31.0.0/24", True),
        (TargetKind.RANGE, "203.0.112.0/23", True),  # overlaps TEST-NET-3
    ],
)
async def test_addresses_and_ranges_are_their_own_set(
    kind: TargetKind, value: str, denied: bool
) -> None:
    resolver = TableResolver()
    result = await preflight(kind, value, resolver)
    assert isinstance(result, Denied) is denied
    assert isinstance(result, Clear | Denied) and result.addresses == (value,)
    assert resolver.calls == [], "an address is not looked up"


async def test_no_records_is_unresolvable_and_a_failed_lookup_is_transient() -> None:
    assert isinstance(await preflight(TargetKind.DOMAIN, "gone.com", TableResolver()), NoAddresses)
    failing = TableResolver(fail="servfail")
    assert await preflight(TargetKind.DOMAIN, "flaky.com", failing) == TryAgain("servfail")


def test_the_denylist_is_the_target_module_itself() -> None:
    """FR-021 — "the same denylist" is met by importing it, not by a copy."""
    assert preflight_module.denylist is denylist
    assert denylist.__name__ == "src.services.targets.denylist"
