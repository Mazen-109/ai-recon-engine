"""Spec 005 T006 — time-based one-time codes, RFC 6238, on the standard library.

Research R1. HMAC-SHA-1, six digits, thirty-second steps: the parameters every common
authenticator app accepts without being told, so anything else would break some of them.
The algorithm is small and fully specified, and `tests/unit/test_otp.py` pins it to the
RFC's own published vectors, which is why it is written here rather than imported: it
keeps a dependency off the one path where supply-chain risk matters most.

**What makes a code single-use** is not storing codes. `verify` returns the step it
accepted, the caller stores it per factor, and any later step at or below it is refused
(FR-010). That one integer also closes the gap drift tolerance would open: once the code
for step *n + 1* has been used, the still-valid code for step *n* is refused.

The clock is always passed in. A verification that read the wall clock itself could not be
tested at a step boundary, and a step boundary is where an off-by-one hides.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import struct
from base64 import b32encode
from urllib.parse import quote, urlencode

STEP_SECONDS = 30
DIGITS = 6
#: Steps of drift accepted either side of the current one (FR-011). One step covers a
#: phone up to thirty seconds out, which is the drift that happens; two would double a
#: guesser's odds for clocks that are broken rather than slow.
DRIFT_STEPS = 1
#: RFC 4226 section 4 recommends 160 bits.
SECRET_BYTES = 20


def generate_secret() -> bytes:
    return secrets.token_bytes(SECRET_BYTES)


def encode_secret(secret: bytes) -> str:
    """Base32 without padding, the form authenticator apps take for manual entry."""
    return b32encode(secret).decode("ascii").rstrip("=")


def step_at(moment: float) -> int:
    return int(moment // STEP_SECONDS)


def totp_at(secret: bytes, step: int, *, digits: int = DIGITS) -> str:
    """The code for one step: RFC 4226's HOTP with the step as the counter."""
    digest = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10**digits:0{digits}d}"


def verify(secret: bytes, code: str, *, now: float, last_accepted_step: int | None) -> int | None:
    """The step `code` is valid for, or ``None``.

    Refuses anything but six ASCII digits before doing any work, refuses every step at or
    below `last_accepted_step`, and compares in constant time. Every candidate step is
    compared, matched or not, so the time taken does not say which step a code was for.
    """
    if len(code) != DIGITS or not (code.isascii() and code.isdigit()):
        return None
    current = step_at(now)
    accepted: int | None = None
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        matches = hmac.compare_digest(totp_at(secret, step), code)
        fresh = last_accepted_step is None or step > last_accepted_step
        if matches and fresh and accepted is None:
            accepted = step
    return accepted


def provisioning_uri(secret: bytes, *, account: str, issuer: str) -> str:
    """The ``otpauth://`` URI a QR code carries (Key Uri Format, as authenticators read it).

    The algorithm, digits and period are the defaults every reader assumes, so they are
    left out rather than stated: some older apps refuse a URI that names them.
    """
    label = quote(f"{issuer}:{account}", safe=":")
    query = urlencode({"secret": encode_secret(secret), "issuer": issuer}, quote_via=quote)
    return f"otpauth://totp/{label}?{query}"
