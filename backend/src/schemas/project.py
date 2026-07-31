"""T092 — project request and response models.

Mirrors `contracts/openapi.yaml`. Two validation behaviours are deliberate and tested:

* **Trim before measuring.** A user who pastes a 64-character name with a trailing space
  should not be told it is 65 characters long. The stored value is trimmed and the
  uniqueness index ignores edge whitespace anyway, so measuring the raw string would
  reject input that is actually valid.
* **Interior whitespace is preserved.** "Acme  Corp" stays distinct from "Acme Corp" —
  collapsing it would silently merge two names the user considers different.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.config import get_settings

Description = Annotated[str | None, Field(default=None, max_length=2000)]

#: Rejected outright rather than stripped: a newline in a project name breaks every list,
#: log line, and export that assumes one row per line (data-model.md validation rules).
_CONTROL_CHARACTERS = frozenset(chr(c) for c in range(32)) | {chr(127)}


def _clean_name(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("Project name cannot be blank.")
    if any(c in _CONTROL_CHARACTERS for c in trimmed):
        raise ValueError("Project name cannot contain control characters.")
    limit = get_settings().project_name_max_length
    if len(trimmed) > limit:
        raise ValueError(f"Project name cannot be longer than {limit} characters.")
    return trimmed


class ProjectCreateRequest(BaseModel):
    name: str
    description: Description

    _clean = field_validator("name")(_clean_name)


class ProjectUpdateRequest(BaseModel):
    """A PATCH with no fields is a request to change nothing.

    The contract marks this `minProperties: 1`; accepting it would return 200 and an
    unchanged project, which reads as success and is not.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: Description

    _clean = field_validator("name")(_clean_name)

    @model_validator(mode="after")
    def _require_one_field(self) -> ProjectUpdateRequest:
        if self.name is None and "description" not in self.model_fields_set:
            raise ValueError("Provide a name or a description to update.")
        return self


class ProjectDeleteRequest(BaseModel):
    """FR-020 — the user reproduces the name rather than clicking through a modal."""

    confirm_name: Annotated[str, Field(min_length=1, max_length=64)]


class ProjectActor(BaseModel):
    id: UUID
    display_name: str | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    status: Literal["active", "archived"]
    archived_at: datetime | None
    created_by: ProjectActor
    created_at: datetime
    updated_at: datetime
