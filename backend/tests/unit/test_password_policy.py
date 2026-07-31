"""T141 — password strength policy (FR-002, clarified 2026-07-29).

The clarified policy is **composition-based**: minimum 8 characters with at least one
uppercase letter, one lowercase letter, one digit, and one symbol. This supersedes the
length-over-composition rule the code originally shipped with.

Every rejection must name the *specific* unmet requirement. A generic "invalid
password" tells the user to guess, and guessing against four independent rules is how
people end up at `Password1!` — the exact shape this policy is weakest against.
"""

from __future__ import annotations

import pytest

from src.services.password_policy import PasswordPolicy


@pytest.fixture
def policy() -> PasswordPolicy:
    return PasswordPolicy()


class TestAccepts:
    @pytest.mark.parametrize(
        "password",
        [
            "Recon!Engine7",
            "Another!Pass9",
            "Different!Pass8",
            "Aa1!aaaa",  # exactly 8, one of each class — the boundary
        ],
    )
    def test_compliant_passwords_pass_composition(
        self, policy: PasswordPolicy, password: str
    ) -> None:
        result = policy.check_composition(password)
        assert result.ok, f"{password!r} should satisfy the policy, got {result.code}"


class TestRejects:
    @pytest.mark.parametrize(
        ("password", "expected_code"),
        [
            ("Ab1!efg", "password_too_short"),  # 7 characters
            ("Abcdefg1", "password_missing_symbol"),
            ("Abcdef!x", "password_missing_digit"),
            ("abcdef1!", "password_missing_uppercase"),
            ("ABCDEF1!", "password_missing_lowercase"),
        ],
    )
    def test_rejection_names_the_specific_unmet_requirement(
        self, policy: PasswordPolicy, password: str, expected_code: str
    ) -> None:
        result = policy.check_composition(password)
        assert not result.ok
        assert result.code == expected_code, (
            f"{password!r} should be rejected as {expected_code}, got {result.code}. "
            "A generic code makes the requirement unguessable."
        )

    def test_overlong_password_is_rejected(self, policy: PasswordPolicy) -> None:
        # A denial-of-service control, not a strength rule: Argon2id cost scales
        # with input length.
        result = policy.check_composition("Aa1!" + "x" * 200)
        assert not result.ok
        assert result.code == "password_too_long"

    def test_every_rejection_carries_a_human_message(self, policy: PasswordPolicy) -> None:
        for password in ("Ab1!efg", "Abcdefg1", "abcdef1!", "ABCDEF1!"):
            result = policy.check_composition(password)
            assert result.message, f"{password!r} rejected with no message"


class TestBoundary:
    def test_seven_characters_fails_and_eight_passes(self, policy: PasswordPolicy) -> None:
        assert not policy.check_composition("Aa1!aaa").ok  # 7
        assert policy.check_composition("Aa1!aaaa").ok  # 8

    def test_length_is_checked_before_composition(self, policy: PasswordPolicy) -> None:
        """A short password missing classes reports length first.

        Reporting four failures at once for a 3-character password is noise; the user
        needs the first actionable step.
        """
        result = policy.check_composition("Ab1")
        assert result.code == "password_too_short"


class TestSymbolDefinition:
    @pytest.mark.parametrize("symbol", ["!", "@", "#", "$", "%", "^", "&", "*", "-", "_", "?"])
    def test_common_symbols_are_accepted(self, policy: PasswordPolicy, symbol: str) -> None:
        assert policy.check_composition(f"Abcdefg1{symbol}").ok

    def test_space_counts_as_a_symbol(self, policy: PasswordPolicy) -> None:
        """Passphrases with spaces must not be silently rejected.

        A user typing "Correct Horse 7" has met the spirit of every rule; refusing it
        because a space is not punctuation is the kind of surprise that drives people
        to `Password1!`.
        """
        assert policy.check_composition("Correct Horse 7").ok
