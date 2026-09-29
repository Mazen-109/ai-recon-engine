"""T114 — account request and response models (FR-025 to FR-028).

Mirrors `contracts/openapi.yaml`. Two validation behaviours carry decisions rather than
just types.

**The time zone is checked against the tz database, not a pattern.** FR-025 says the
change is "reflected wherever timestamps are shown", so an unrecognised identifier either
crashes the formatter or silently falls back to UTC — and the user then reads every
timestamp in the wrong zone with nothing on screen to explain it. Membership in
`zoneinfo.available_timezones()` is used rather than constructing a `ZoneInfo`, because
lookup behaviour for odd casing differs between a case-sensitive filesystem and the
bundled `tzdata` package; an explicit set is the same answer everywhere.

**A PATCH with no fields is rejected**, matching `minProperties: 1` and the project
update model. Accepting it returns 200 and an unchanged user, which reads as success and
is not. `display_name: null` is a *value* — an explicit clear — and is distinguished from
omission through `model_fields_set`, so "leave it alone" and "remove it" stay different
requests.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

#: Reuses the projection US3 defined; US4 is the second consumer, not a second copy.
from src.schemas.dashboard import SecurityActivityEntry

__all__ = [
    "AccountUpdateRequest",
    "CurrentUser",
    "OrganizationSummary",
    "PasswordChangeRequest",
    "SecurityActivityEntry",
    "SecurityActivityPage",
    "SessionList",
    "SessionSummary",
]


@lru_cache(maxsize=1)
def _known_timezones() -> frozenset[str]:
    """Cached: `available_timezones()` walks the tz database on every call."""
    return frozenset(available_timezones())


def _clean_timezone(value: str) -> str:
    if value not in _known_timezones():
        raise ValueError("Enter a valid IANA time zone identifier, for example 'Europe/London'.")
    return value


class OrganizationSummary(BaseModel):
    id: UUID
    name: str
    slug: str
    #: Spec 001 has exactly one role. Spec 010 widens the enum; typing it as a literal now
    #: means the day it widens is a deliberate contract change rather than a silent one.
    role: Literal["owner"] = "owner"


class CurrentUser(BaseModel):
    """Field-by-field rather than `from_attributes` over the ORM row.

    The `users` table holds `password_hash`. A model that inherited its fields would
    serialize it the moment someone added a column, which is how a credential ends up in
    a response nobody re-reviewed (FR-032).
    """

    id: UUID
    email: str
    display_name: str | None
    status: Literal["pending_confirmation", "active", "suspended"]
    timezone: str
    last_login_at: datetime | None
    created_at: datetime
    organization: OrganizationSummary


class AccountUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str | None, Field(default=None, max_length=100)]
    timezone: str | None = None

    _clean_tz = field_validator("timezone")(lambda v: v if v is None else _clean_timezone(v))

    @model_validator(mode="after")
    def _require_one_field(self) -> AccountUpdateRequest:
        if not ({"display_name", "timezone"} & self.model_fields_set):
            raise ValueError("Provide a display name or a time zone to update.")
        return self


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Bounded but otherwise unvalidated — it is checked against the stored hash, and
    #: applying the *new* password's policy to it would reject a user whose existing
    #: password predates a policy change and lock them out of changing it.
    current_password: Annotated[str, Field(min_length=1, max_length=128)]
    new_password: Annotated[str, Field(min_length=1, max_length=128)]


class SessionSummary(BaseModel):
    """What the user is shown about one of their own sessions.

    Deliberately not the row: `refresh_token_hash`, `family_id` and `previous_session_id`
    are absent. The hash is credential material, and the family graph describes rotation
    internals that would tell an attacker who compromised one device how the others chain.
    """

    id: UUID
    is_current: bool
    device_description: str | None
    approximate_location: str | None
    auth_factors: list[str]
    issued_at: datetime
    last_active_at: datetime
    expires_at: datetime


class SessionList(BaseModel):
    items: list[SessionSummary]


class SecurityActivityPage(BaseModel):
    items: list[SecurityActivityEntry]
    next_cursor: str | None
