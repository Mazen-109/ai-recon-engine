"""Spec 005 T005 — the authenticator algorithm, pinned by RFC 6238's own vectors.

Written before `core/otp.py` existed (research R1). The vectors come from RFC 6238
Appendix B, SHA-1 rows, whose seed is the ASCII string "12345678901234567890". The RFC
publishes eight-digit codes; a six-digit code is the same HOTP value modulo 10^6, so both
lengths are asserted, and an implementation that truncates differently fails one of them.

The rest pins the two properties the specification adds on top of the algorithm: one
step of clock drift either way is accepted and two are not (FR-011), and a step at or
below the last one accepted is refused, which is what makes a code single-use across its
whole window (FR-010).

Unit tier, no container. The clock is always passed in.
"""

from __future__ import annotations

import base64

import pytest

from src.core.otp import (
    DIGITS,
    STEP_SECONDS,
    generate_secret,
    provisioning_uri,
    step_at,
    totp_at,
    verify,
)

_RFC_SEED = b"12345678901234567890"

#: RFC 6238 Appendix B, the SHA-1 rows: (Unix time, eight-digit TOTP).
_RFC_VECTORS = [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
]


class TestParameters:
    def test_the_parameters_every_common_authenticator_accepts(self) -> None:
        assert STEP_SECONDS == 30
        assert DIGITS == 6

    def test_the_step_is_unix_time_over_thirty(self) -> None:
        assert step_at(59) == 1
        assert step_at(60) == 2
        assert step_at(1111111109) == 37037036


class TestRfcVectors:
    @pytest.mark.parametrize(("moment", "expected"), _RFC_VECTORS)
    def test_eight_digits(self, moment: int, expected: str) -> None:
        assert totp_at(_RFC_SEED, step_at(moment), digits=8) == expected

    @pytest.mark.parametrize(("moment", "expected"), _RFC_VECTORS)
    def test_six_digits_are_the_same_value_truncated(self, moment: int, expected: str) -> None:
        assert totp_at(_RFC_SEED, step_at(moment)) == expected[-6:]


class TestVerify:
    def _code(self, moment: float) -> str:
        return totp_at(_RFC_SEED, step_at(moment))

    def test_the_current_code_is_accepted_and_its_step_returned(self) -> None:
        now = 1234567890.0
        assert verify(_RFC_SEED, self._code(now), now=now, last_accepted_step=None) == step_at(now)

    @pytest.mark.parametrize("offset", [-30, 30], ids=["one-step-slow", "one-step-fast"])
    def test_one_step_of_drift_is_accepted(self, offset: int) -> None:
        now = 1234567890.0
        code = self._code(now + offset)
        assert verify(_RFC_SEED, code, now=now, last_accepted_step=None) == step_at(now + offset)

    @pytest.mark.parametrize("offset", [-60, 60], ids=["two-steps-slow", "two-steps-fast"])
    def test_two_steps_of_drift_are_refused(self, offset: int) -> None:
        now = 1234567890.0
        assert verify(_RFC_SEED, self._code(now + offset), now=now, last_accepted_step=None) is None

    def test_a_wrong_code_is_refused(self) -> None:
        now = 1234567890.0
        wrong = f"{(int(self._code(now)) + 1) % 10**6:06d}"
        assert verify(_RFC_SEED, wrong, now=now, last_accepted_step=None) is None

    def test_the_same_code_is_refused_once_its_step_was_accepted(self) -> None:
        """FR-010: the code is still inside its window, and it must still be refused."""
        now = 1234567890.0
        accepted = verify(_RFC_SEED, self._code(now), now=now, last_accepted_step=None)
        assert accepted is not None
        assert verify(_RFC_SEED, self._code(now), now=now + 5, last_accepted_step=accepted) is None

    def test_an_earlier_step_is_refused_after_a_later_one_was_accepted(self) -> None:
        """Otherwise the code from one step before could still be used once the newer one
        has been: drift tolerance must not reopen a window that has been spent past."""
        now = 1234567890.0
        later = step_at(now) + 1
        assert verify(_RFC_SEED, self._code(now), now=now, last_accepted_step=later) is None

    def test_the_next_step_is_accepted_after_the_current_one(self) -> None:
        now = 1234567890.0
        current = step_at(now)
        nxt = self._code(now + 30)
        assert verify(_RFC_SEED, nxt, now=now + 30, last_accepted_step=current) == current + 1

    # The last case is full-width digits on purpose: `str.isdigit` accepts them, so the
    # check has to insist on ASCII as well.
    @pytest.mark.parametrize(
        "code",
        ["", "12345", "1234567", "12345a", " 123456", "１２３４５６"],  # noqa: RUF001
    )
    def test_anything_but_six_ascii_digits_is_refused(self, code: str) -> None:
        assert verify(_RFC_SEED, code, now=1234567890.0, last_accepted_step=None) is None


class TestSecrets:
    def test_a_secret_is_160_random_bits(self) -> None:
        """RFC 4226's recommended length."""
        assert len(generate_secret()) == 20

    def test_two_secrets_differ(self) -> None:
        assert generate_secret() != generate_secret()

    def test_the_provisioning_uri_carries_the_base32_secret_and_issuer(self) -> None:
        secret = b"\x00" * 20
        uri = provisioning_uri(secret, account="ada@example.com", issuer="AI Recon Engine")
        encoded = base64.b32encode(secret).decode().rstrip("=")
        assert uri.startswith("otpauth://totp/AI%20Recon%20Engine:ada%40example.com?")
        assert f"secret={encoded}" in uri
        assert "issuer=AI%20Recon%20Engine" in uri
