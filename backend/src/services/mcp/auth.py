"""Spec 007 — the MCP access token's cryptographic primitives.

An MCP client (e.g. Claude Desktop) cannot run the browser refresh-cookie flow, so it
authenticates with a presentable secret. These are the pieces every later step rests on:

* `generate_token_secret` mints a high-entropy secret with a fixed, human-recognisable
  marker so a leaked string is identifiable as an MCP token (and greppable in logs that
  should never have held it).
* `hash_token` is what the database stores — a **keyed** digest (``sealing.mcp_token_digest``),
  so a read of `mcp_access_tokens` alone cannot confirm a stolen secret against its row.
  The column is unique, so a presented secret resolves to at most one token.
* `token_prefix` is the non-secret head shown in listings so a user can tell their tokens
  apart without the secret ever being stored or shown again after issuance.

Issuing, authenticating and revoking tokens (the DB-and-audit operations) build on these
and arrive with the user stories that own their authz and tenancy tests — the gate is the
whole point, so those are written test-first against the database, not here.
"""

from __future__ import annotations

import secrets

from src.core import sealing

#: Bytes of entropy behind the secret, before URL-safe encoding. 32 bytes = 256 bits.
TOKEN_BYTE_LENGTH = 32

#: Marks the string as an MCP token wherever it surfaces. Not a secret and not security-
#: bearing — purely so a leaked or mislogged value is recognisable for what it is.
TOKEN_MARKER = "mcp_"  # noqa: S105 — an identifying marker, not a secret or a password

#: Characters of the secret kept as the non-secret `token_prefix`. Long enough to tell a
#: handful of tokens apart, short enough to reveal no useful fraction of a 256-bit secret.
PREFIX_LENGTH = 12


def generate_token_secret() -> str:
    """Mint a new token secret. Shown to the user exactly once, then only ever hashed."""
    return TOKEN_MARKER + secrets.token_urlsafe(TOKEN_BYTE_LENGTH)


def hash_token(secret: str) -> str:
    """The keyed digest stored in `mcp_access_tokens.token_hash`. Deterministic, so a
    presented secret is verified by hashing it and matching the unique column."""
    return sealing.mcp_token_digest(secret)


def token_prefix(secret: str) -> str:
    """The non-secret head of the secret, for listings."""
    return secret[:PREFIX_LENGTH]
