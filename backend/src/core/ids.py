"""UUIDv7 primary keys.

Time-ordered, so they cluster well in B-tree indexes, and unlike `bigserial` they do
not leak a sequential row count to anyone who can see an identifier.

`uuid.uuid7` landed in the standard library in Python 3.14. The project targets 3.12+,
so fall back to a local implementation of RFC 9562 §5.7 when it is unavailable.
"""

from __future__ import annotations

import os
import time
import uuid
from typing import Final

_HAS_STDLIB_UUID7: Final = hasattr(uuid, "uuid7")


def _uuid7_fallback() -> uuid.UUID:
    """RFC 9562 §5.7: 48-bit big-endian Unix epoch milliseconds, then random bits."""
    unix_ms = int(time.time() * 1000)
    rand = os.urandom(10)

    value = unix_ms << 80
    value |= int.from_bytes(rand, "big")

    # Version 7 in bits 48-51, variant 0b10 in bits 64-65.
    value &= ~(0xF << 76)
    value |= 0x7 << 76
    value &= ~(0b11 << 62)
    value |= 0b10 << 62

    return uuid.UUID(int=value)


def new_id() -> uuid.UUID:
    """Generate a UUIDv7."""
    if _HAS_STDLIB_UUID7:
        return uuid.uuid7()  # type: ignore[attr-defined,no-any-return]
    return _uuid7_fallback()
