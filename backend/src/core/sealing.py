"""Spec 005 T008 — AES-GCM sealing, shared by the outbox and second factors.

Extracted from `services/email/outbox.py`, where Spec 004 (research R7) sealed queued
account emails, so that factor secrets and phone numbers (Spec 005 research R3) use the
same primitive rather than a second copy of it.

Two formats sit on the one primitive (`seal` / `unseal`: ``nonce || ciphertext``):

* **Messages** keep Spec 004's format exactly: the message id as associated data and no
  version byte. A message still pending when this deploys was sealed that way, so changing
  the format would strand it as undeliverable. `tests/unit/test_sealing.py` opens a body
  built the old way by hand.
* **Factor values** add a leading version byte, and bind each value to its row id **and**
  field name, so a sealed secret copied to another user's row, or a sealed phone number
  moved into the secret column, does not open. The version byte is also the associated
  data's first byte, so a value cannot be relabelled to another version either.

Keys: each has its own setting, required in production. Elsewhere each is derived from
SECRET_KEY under its own label, so a laptop and CI need no extra secret and the two
derived keys still differ.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr

from src.core.config import get_settings

_NONCE_BYTES = 12
FACTOR_FORMAT_VERSION = 1


class SealError(ValueError):
    """The value does not open with this key and associated data."""


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(_NONCE_BYTES)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def unseal(key: bytes, sealed: bytes, aad: bytes) -> bytes:
    nonce, ciphertext = sealed[:_NONCE_BYTES], sealed[_NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except (InvalidTag, ValueError) as exc:
        raise SealError("value does not open") from exc


# ── Keys ──────────────────────────────────────────────────────────────────────


def _configured_or_derived(configured: SecretStr | None, label: bytes) -> bytes:
    if configured is not None:
        return bytes.fromhex(configured.get_secret_value())
    # Development and CI only: settings refuse to start production without the key.
    secret_key = get_settings().secret_key.get_secret_value().encode()
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=label).derive(secret_key)


def message_key() -> bytes:
    """Spec 004's key. The label is unchanged, so derived keys still open old bodies."""
    return _configured_or_derived(get_settings().message_sealing_key, b"recon/message-sealing/v1")


def factor_key() -> bytes:
    return _configured_or_derived(get_settings().factor_sealing_key, b"recon/factor-sealing/v1")


# ── Factor values (Spec 005 research R3) ──────────────────────────────────────


def _factor_aad(row_id: UUID, field: str) -> bytes:
    return bytes([FACTOR_FORMAT_VERSION]) + row_id.bytes + field.encode()


def seal_factor_value(row_id: UUID, field: str, plaintext: bytes) -> bytes:
    return bytes([FACTOR_FORMAT_VERSION]) + seal(
        factor_key(), plaintext, _factor_aad(row_id, field)
    )


def unseal_factor_value(row_id: UUID, field: str, sealed: bytes) -> bytes:
    if not sealed or sealed[0] != FACTOR_FORMAT_VERSION:
        raise SealError("unknown factor format version")
    return unseal(factor_key(), sealed[1:], _factor_aad(row_id, field))


def sent_code_digest(code: str) -> bytes:
    """A keyed digest of an emailed or texted code (research R3).

    Six digits under a bare hash are reversed by trying a million values. Keyed, a read of
    the database alone cannot test a guess; the key is derived from the factor key so it
    is never the same bytes as anything that encrypts.
    """
    key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"recon/sent-code/v1").derive(
        factor_key()
    )
    return hmac.new(key, code.encode(), hashlib.sha256).digest()


def mcp_token_digest(token: str) -> str:
    """A keyed digest of an MCP access token's secret (Spec 007, research R4).

    The secret is high-entropy, so a plain hash would already resist guessing; it is keyed
    all the same so a read of `mcp_access_tokens` alone cannot confirm a stolen token
    against its row. Argon2id is deliberately *not* used — that is the password primitive,
    and a per-request verification on a high-entropy value does not want its cost. The key
    is derived from SECRET_KEY under its own label, so it is never the same bytes as the
    sealing or sent-code keys. Hex, to sit in the `Text`, unique `token_hash` column.
    """
    key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"recon/mcp-token/v1").derive(
        get_settings().secret_key.get_secret_value().encode()
    )
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()
