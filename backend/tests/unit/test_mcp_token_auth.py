"""Spec 007 T005 — the MCP access token's cryptographic primitives.

Written before the issuing/authenticating code that rests on them. What is pinned here is
exactly what a stolen copy of `mcp_access_tokens` must not yield and what a presented
secret must reproduce:

* the stored value is a **keyed** digest, not a bare hash, so a database read alone cannot
  confirm a guessed or stolen secret against its row;
* hashing is deterministic, so authentication is "hash the presented secret, match the
  unique column" with no per-row work;
* the secret carries high entropy and an identifying marker, and the stored `token_prefix`
  reveals only a short, non-secret head of it.

Unit tier, no container.
"""

from __future__ import annotations

import hashlib

from src.services.mcp import auth


class TestTheSecret:
    def test_it_carries_the_marker(self) -> None:
        assert auth.generate_token_secret().startswith(auth.TOKEN_MARKER)

    def test_two_secrets_differ(self) -> None:
        assert auth.generate_token_secret() != auth.generate_token_secret()

    def test_it_is_high_entropy(self) -> None:
        """256 bits behind it, so the string is far longer than the marker and prefix."""
        secret = auth.generate_token_secret()
        assert len(secret) > auth.PREFIX_LENGTH + len(auth.TOKEN_MARKER)


class TestTheHash:
    def test_it_is_stable_for_one_secret(self) -> None:
        secret = auth.generate_token_secret()
        assert auth.hash_token(secret) == auth.hash_token(secret)

    def test_different_secrets_hash_differently(self) -> None:
        assert auth.hash_token(auth.generate_token_secret()) != auth.hash_token(
            auth.generate_token_secret()
        )

    def test_it_is_keyed_not_a_bare_hash(self) -> None:
        """A read of the table must not let an attacker confirm a guess by hashing it
        themselves — so the stored digest is not one anyone can recompute without the key."""
        secret = "mcp_known-value"
        assert auth.hash_token(secret) != hashlib.sha256(secret.encode()).hexdigest()


class TestThePrefix:
    def test_it_is_a_short_non_secret_head(self) -> None:
        secret = auth.generate_token_secret()
        prefix = auth.token_prefix(secret)
        assert len(prefix) == auth.PREFIX_LENGTH
        assert secret.startswith(prefix)

    def test_it_is_far_shorter_than_the_secret(self) -> None:
        """So it discloses no useful fraction of the 256-bit secret."""
        secret = auth.generate_token_secret()
        assert len(auth.token_prefix(secret)) < len(secret)
