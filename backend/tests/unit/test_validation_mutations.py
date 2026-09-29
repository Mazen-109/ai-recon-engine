"""T013 — weaken each rule and confirm a *named* test catches it.

A test suite that passes proves the code does what the suite checks. It does not prove
the suite would notice if the code stopped doing it, and the three rules in the
validation core are exactly the kind that fail silently: each has an obvious wrong
implementation that passes casual review and most fixtures.

So each weakening below is the obvious wrong implementation, patched into the place the
real one is used, followed by an assertion that a specific test in
`test_target_validation.py` goes red. **The named test is part of the assertion.** If a
rule can be broken without turning something red, the rule is a comment with a docstring.

This is the executable form of the argument `data-model.md` makes for `ck_targets_*` and
T017a makes for the label bound: a constraint nobody has watched reject anything is
indistinguishable from one that does not exist.
"""

from __future__ import annotations

from collections.abc import Callable
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network

import pytest

from src.services.targets.validation import TargetPolicy, TargetRefusedError
from tests.unit import test_target_validation as suite

#: `pytest.raises(...)` raises `Failed` when nothing was raised, and `Failed` derives from
#: BaseException rather than Exception, so an over-narrow catch here would report every
#: mutation as "survived".
RED = (AssertionError, pytest.fail.Exception)


def _private_only(value: str) -> IPv4Address | IPv6Address:
    """The single-flag address check. Accepts carrier-grade NAT."""
    address = ip_address(value.strip())
    if address.is_private:
        raise TargetRefusedError("address_private", "private")
    return address


def _global_only(value: str) -> IPv4Address | IPv6Address:
    """The other single-flag address check. Accepts multicast."""
    address = ip_address(value.strip())
    if not address.is_global:
        raise TargetRefusedError("address_reserved", "not globally routable")
    return address


def _flags_instead_of_overlaps(value: str, *, policy: TargetPolicy) -> IPv4Network | IPv6Network:
    """The range check written from the network's own flags. Accepts a straddling block."""
    network = ip_network(value.strip(), strict=True)
    if not network.is_global or network.is_private:
        raise TargetRefusedError("range_overlaps_reserved", "reserved")
    return network


def _stdlib_idna2003(value: str) -> str:
    """Normalization through the built-in codec. Collapses `ß` to `ss`."""
    return value.strip().rstrip(".").encode("idna").decode("ascii")


def _cgnat_case() -> None:
    suite.TestAddressClassification().test_cgnat_is_not_private_and_would_pass_a_private_only_check()


def _multicast_case() -> None:
    suite.TestAddressClassification().test_multicast_is_global_and_would_pass_a_global_only_check()


def _straddling_case() -> None:
    suite.TestRangeValidation().test_a_range_straddling_reserved_space_is_refused()


def _idn_case() -> None:
    suite.TestDomainNormalization().test_uts46_is_used_rather_than_the_stdlib_idna2003_codec()


MUTATIONS: tuple[tuple[str, str, Callable[..., object], Callable[[], None]], ...] = (
    ("is_private alone", "classify_address", _private_only, _cgnat_case),
    ("is_global alone", "classify_address", _global_only, _multicast_case),
    (
        "network flags instead of overlaps()",
        "validate_range",
        _flags_instead_of_overlaps,
        _straddling_case,
    ),
    ("stdlib IDNA2003 instead of UTS-46", "normalize_domain", _stdlib_idna2003, _idn_case),
)


@pytest.mark.parametrize(
    ("description", "target", "weakened", "named_test"),
    MUTATIONS,
    ids=[mutation[0] for mutation in MUTATIONS],
)
def test_weakening_a_rule_turns_a_named_test_red(
    monkeypatch: pytest.MonkeyPatch,
    description: str,
    target: str,
    weakened: Callable[..., object],
    named_test: Callable[[], None],
) -> None:
    # Patched on the *test module*, not on `validation`, because the suite imported these
    # names directly — rebinding the source module would leave the tests calling the real
    # implementation and every mutation would look survivable.
    monkeypatch.setattr(suite, target, weakened)
    with pytest.raises(RED):
        named_test()


def test_the_named_tests_pass_without_the_mutation() -> None:
    # The control. Without it, a test method that had been renamed or had become vacuous
    # would still satisfy every assertion above — an AttributeError is red too, and
    # "the mutation was caught" would be indistinguishable from "the case is gone".
    for _, _, _, named_test in MUTATIONS:
        named_test()
