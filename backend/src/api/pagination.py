"""T036 — opaque cursor pagination with stable ordering (FR-024).

Offset pagination is wrong here: a project created while the user pages will shift
every subsequent row, so an item can be seen twice or missed entirely. The cursor
encodes the last row's sort key, so concurrent writes do not disturb pages already
served — which is what US3 scenario 3 and T102 actually test.

The cursor is base64 of ``<iso8601>|<uuid>``, not encrypted. It carries no secret and
no tenant identity: it is a position, and the RLS policy still confines what it can
address. Making it opaque only discourages clients from parsing it.

``SortCursor`` (T053) is the same idea for a surface with more than one ordering, and it
carries the ordering it was issued for. Both live here rather than one growing a mode
flag: ``Cursor`` has a single caller with a single ordering, and giving it a `sort` field
that is always ``"updated_at"`` would be a parameter nobody may vary.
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


@dataclass(frozen=True, slots=True)
class SortCursor:
    """T053 — a position in an ordering that is not necessarily by time.

    `Cursor` above encodes a timestamp because the surface it was built for (`GET
    /projects`) has one ordering. Targets sort by `value` **or** `created_at`, in either
    direction, so the key here is carried as text and typed by whoever reads it.

    **It records the ordering it was cut against, and a mismatch is refused.** A cursor is
    a position *in an ordering*: handed back with a different `sort` or `order`, its key is
    compared against a column it never described. The request would succeed, return a
    plausible page, and repeat or skip rows with nothing to indicate it — the exact failure
    FR-017 exists to prevent, arriving through the mechanism that prevents it. Refusing
    turns a silent wrong answer into a 400 the client can act on by restarting the list.

    The encoding is `<sort>|<order>|<row_id>|<key>` because **the key goes last and is
    never split**: a value may one day contain the separator, and everything before it
    cannot. Base64 for the same reason as `Cursor` — it carries no secret and no tenant
    identity, and opacity only discourages clients from parsing it.
    """

    sort: str
    order: str
    key: str
    row_id: UUID

    def encode(self) -> str:
        raw = f"{self.sort}|{self.order}|{self.row_id}|{self.key}"
        return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")

    @classmethod
    def decode(cls, value: str, *, sort: str, order: str) -> SortCursor:
        try:
            padded = value + "=" * (-len(value) % 4)
            raw = base64.urlsafe_b64decode(padded.encode()).decode()
            cursor_sort, cursor_order, row_id, key = raw.split("|", 3)
            decoded = cls(sort=cursor_sort, order=cursor_order, key=key, row_id=UUID(row_id))
        except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
            raise ValidationFailedError("The pagination cursor is not valid.") from exc

        if decoded.sort != sort or decoded.order != order:
            raise ValidationFailedError(
                "That pagination cursor was issued for a different ordering. "
                "Start the list again to sort by something else."
            )
        return decoded

    def as_datetime(self) -> datetime:
        """The key as the timestamp a `created_at` ordering compares against.

        A hand-edited cursor reaches here with arbitrary text, so the failure is a 400
        rather than the 500 an unhandled `ValueError` would produce inside the query.
        """
        try:
            parsed = datetime.fromisoformat(self.key)
        except ValueError as exc:
            raise ValidationFailedError("The pagination cursor is not valid.") from exc
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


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
