"""T036 — opaque cursor pagination with stable ordering (FR-024).

Offset pagination is wrong here: a project created while the user pages will shift
every subsequent row, so an item can be seen twice or missed entirely. The cursor
encodes the last row's sort key, so concurrent writes do not disturb pages already
served — which is what US3 scenario 3 and T102 actually test.

The cursor is base64 of ``<iso8601>|<uuid>``, not encrypted. It carries no secret and
no tenant identity: it is a position, and the RLS policy still confines what it can
address. Making it opaque only discourages clients from parsing it.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from src.api.errors import ValidationFailedError

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


@dataclass(frozen=True, slots=True)
class Cursor:
    occurred_at: datetime
    row_id: UUID

    def encode(self) -> str:
        raw = f"{self.occurred_at.isoformat()}|{self.row_id}"
        return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")

    @classmethod
    def decode(cls, value: str) -> Cursor:
        try:
            padded = value + "=" * (-len(value) % 4)
            raw = base64.urlsafe_b64decode(padded.encode()).decode()
            ts, _, rid = raw.partition("|")
            parsed = datetime.fromisoformat(ts)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return cls(occurred_at=parsed, row_id=UUID(rid))
        except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
            raise ValidationFailedError("The pagination cursor is not valid.") from exc


@dataclass(slots=True)
class Page[T]:
    items: list[T]
    next_cursor: str | None
    total_count: int | None = None


def normalize_limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    if limit < 1 or limit > MAX_LIMIT:
        raise ValidationFailedError(f"limit must be between 1 and {MAX_LIMIT}.")
    return limit
