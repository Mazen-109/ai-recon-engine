"""Spec 005 T007 — AES-GCM sealing, extracted from the outbox and reused for factors.

Written before `core/sealing.py` existed (research R3). Three things are pinned:

* **The primitive.** A sealed value opens with the same key and associated data, and with
  nothing else: another key, another row, another field all fail.
* **The message format does not move.** The outbox has sealed bodies since Spec 004 as
  `nonce || ciphertext` with the message id as associated data and no version byte. A
  message still pending at deploy time was sealed in that format, so the extraction must
  open it unchanged. That is why the version byte is the factor format's alone.
* **The factor format** binds each value to its row id **and** field name, with a version
  byte, under a key that is not the message key even when both are derived.

Unit tier, no container.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.core import sealing
from src.core.sealing import SealError

_KEY = bytes(range(32))
_OTHER_KEY = bytes(range(1, 33))


class TestPrimitive:
    def test_a_sealed_value_round_trips(self) -> None:
        sealed = sealing.seal(_KEY, b"plaintext", b"aad")
        assert sealing.unseal(_KEY, sealed, b"aad") == b"plaintext"

    def test_the_ciphertext_does_not_contain_the_plaintext(self) -> None:
        assert b"plaintext" not in sealing.seal(_KEY, b"plaintext", b"aad")

    def test_two_seals_of_one_value_differ(self) -> None:
        """A fresh nonce each time: equal plaintexts must not be visible as equal rows."""
        assert sealing.seal(_KEY, b"v", b"a") != sealing.seal(_KEY, b"v", b"a")

    def test_other_associated_data_does_not_open(self) -> None:
        with pytest.raises(SealError):
            sealing.unseal(_KEY, sealing.seal(_KEY, b"v", b"row-1"), b"row-2")

    def test_another_key_does_not_open(self) -> None:
        with pytest.raises(SealError):
            sealing.unseal(_OTHER_KEY, sealing.seal(_KEY, b"v", b"a"), b"a")

    def test_a_truncated_value_does_not_open(self) -> None:
        with pytest.raises(SealError):
            sealing.unseal(_KEY, b"short", b"a")


class TestMessageFormatIsUnchanged:
    def test_a_body_sealed_in_the_spec_004_format_still_opens(self) -> None:
        """Built by hand, exactly as `services/email/outbox.py` built it before T008."""
        message_id = uuid4()
        nonce = os.urandom(12)
        legacy = nonce + AESGCM(sealing.message_key()).encrypt(
            nonce, b'{"to": "a@example.com"}', message_id.bytes
        )
        assert sealing.unseal(sealing.message_key(), legacy, message_id.bytes) == (
            b'{"to": "a@example.com"}'
        )


class TestFactorFormat:
    def test_a_factor_value_round_trips(self) -> None:
        row = uuid4()
        sealed = sealing.seal_factor_value(row, "secret", b"\x01" * 20)
        assert sealing.unseal_factor_value(row, "secret", sealed) == b"\x01" * 20

    def test_it_carries_a_version_byte(self) -> None:
        assert (
            sealing.seal_factor_value(uuid4(), "secret", b"v")[0] == sealing.FACTOR_FORMAT_VERSION
        )

    def test_another_row_does_not_open(self) -> None:
        """A secret copied onto someone else's factor row must not authenticate them."""
        sealed = sealing.seal_factor_value(uuid4(), "secret", b"v")
        with pytest.raises(SealError):
            sealing.unseal_factor_value(uuid4(), "secret", sealed)

    def test_another_field_does_not_open(self) -> None:
        """A sealed phone number moved into the secret column must not open as a secret."""
        row = uuid4()
        sealed = sealing.seal_factor_value(row, "phone", b"+15550100000")
        with pytest.raises(SealError):
            sealing.unseal_factor_value(row, "secret", sealed)

    def test_an_unknown_version_does_not_open(self) -> None:
        row = uuid4()
        sealed = bytearray(sealing.seal_factor_value(row, "secret", b"v"))
        sealed[0] = sealing.FACTOR_FORMAT_VERSION + 1
        with pytest.raises(SealError):
            sealing.unseal_factor_value(row, "secret", bytes(sealed))


class TestKeys:
    def test_derived_factor_and_message_keys_differ(self) -> None:
        """With neither configured, both come from SECRET_KEY, under different labels."""
        assert sealing.factor_key() != sealing.message_key()

    def test_keys_are_256_bits(self) -> None:
        assert len(sealing.factor_key()) == 32
        assert len(sealing.message_key()) == 32


class TestSentCodeDigest:
    def test_the_digest_is_stable_for_one_code(self) -> None:
        assert sealing.sent_code_digest("123456") == sealing.sent_code_digest("123456")

    def test_different_codes_differ(self) -> None:
        assert sealing.sent_code_digest("123456") != sealing.sent_code_digest("123457")

    def test_the_digest_is_keyed_not_a_bare_hash(self) -> None:
        """A bare SHA-256 of six digits is reversed by trying a million values; a keyed
        one needs the key as well (research R3)."""
        import hashlib

        assert sealing.sent_code_digest("123456") != hashlib.sha256(b"123456").digest()
