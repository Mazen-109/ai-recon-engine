"""T002 — the target policy settings, and the two of them that can refuse.

The defaults are assertions rather than documentation because two of them carry a
measured research finding: the IPv4 cap is a **count** and the IPv6 floor is a
**prefix**, and applying the count to IPv6 admits only /118 and narrower — which is
to say it excludes every allocation a registry actually makes (research R8).

The guards matter more than the values. A validator that has never been watched refuse
anything is indistinguishable from a comment, and both of these fail silently in
production if they are wrong: an empty attestation statement still creates targets, and
a zero-length IPv6 prefix still stores a range — one that is the whole internet.

Unit tier, no container. The behaviour these settings govern is Phase 2's.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config import get_settings


def _settings():  # type: ignore[no-untyped-def]
    return get_settings()


class TestDefaults:
    def test_the_ipv4_cap_is_a_thousand_and_twenty_four_addresses(self) -> None:
        assert _settings().target_ipv4_range_max_addresses == 1_024

    def test_the_ipv6_floor_is_a_prefix_and_not_a_count(self) -> None:
        # /32, so a real /48 or /56 allocation is accepted. Were this expressed as
        # 1,024 addresses it would mean /118, and no tenant would ever enter one.
        assert _settings().target_ipv6_min_prefix_length == 32

    def test_verification_is_valid_for_ninety_days(self) -> None:
        assert _settings().target_verification_validity_days == 90

    def test_verification_is_limited_per_target_and_per_organization(self) -> None:
        settings = _settings()
        assert settings.verification_max_checks_per_target_per_hour == 10
        assert settings.verification_max_checks_per_org_per_hour == 100

    def test_the_attestation_statement_is_ruling_d5_verbatim(self) -> None:
        # Pinned in full, not by substring, and this is the one test in the file that is
        # *meant* to be brittle. FR-002 stores the statement verbatim, so the text is the
        # record; D5 fixes it and says the version must move whenever the text does.
        # Nothing in the schema can catch a text edit that leaves the version behind —
        # every stored row stays accurate and only the label on it goes wrong. This
        # assertion is the only place that failure is visible, so a wording change is
        # meant to land here and be updated deliberately, alongside the version.
        assert _settings().attestation_statement_text == (
            "I confirm that I am authorized to perform reconnaissance and security "
            "testing against this target, either because my organization owns or "
            "controls it or because a named engagement or published program scope "
            "authorizes it, and I accept responsibility for the activity this platform "
            "performs against it on my behalf."
        )
        assert _settings().attestation_statement_version == "2026-08-09"

    def test_the_statement_names_both_authorization_bases(self) -> None:
        # Principle II v1.1.0 recognises ownership *or* a scoped, evidenced grant. A
        # statement that only mentioned ownership would ask this product's two named
        # personas — the pentester and the bounty hunter — to claim ownership of assets
        # they are authorized to test and do not own, which is the position D4 removed
        # the checkbox from. Kept separate from the verbatim pin above so a future
        # rewording still has to satisfy the property, not just match a string.
        text = _settings().attestation_statement_text
        assert "owns or controls" in text
        assert "program scope" in text


class TestGuards:
    @pytest.mark.parametrize("value", ["", "   "])
    def test_an_empty_attestation_statement_is_refused_at_startup(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("ATTESTATION_STATEMENT_TEXT", value)
        get_settings.cache_clear()
        try:
            with pytest.raises(ValidationError, match="must not be empty"):
                get_settings()
        finally:
            get_settings.cache_clear()

    @pytest.mark.parametrize("value", ["0", "129"])
    def test_a_prefix_outside_one_to_128_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        # 0 is the interesting end: `::/0` passes every "is this a network" check and
        # means the entire address space as a single target.
        monkeypatch.setenv("TARGET_IPV6_MIN_PREFIX_LENGTH", value)
        get_settings.cache_clear()
        try:
            with pytest.raises(ValidationError):
                get_settings()
        finally:
            get_settings.cache_clear()

    def test_a_zero_address_cap_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TARGET_IPV4_RANGE_MAX_ADDRESSES", "0")
        get_settings.cache_clear()
        try:
            with pytest.raises(ValidationError):
                get_settings()
        finally:
            get_settings.cache_clear()


class TestTheyAreConfiguration:
    def test_the_cap_can_be_moved_without_a_deploy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TARGET_IPV4_RANGE_MAX_ADDRESSES", "4096")
        get_settings.cache_clear()
        try:
            assert get_settings().target_ipv4_range_max_addresses == 4_096
        finally:
            get_settings.cache_clear()
