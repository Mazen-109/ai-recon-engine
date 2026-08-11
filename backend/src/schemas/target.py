"""T037 — target request and response models.

Mirrors `specs/003-target-management/contracts/openapi.yaml`. Lives beside
`schemas/project.py` rather than inside the router, which is where the task text put it:
every other resource in this service keeps its boundary models here, and one resource
shaped differently is a thing the next reader has to check rather than know.

**Three fields the contract constrains are deliberately not constrained here**, and the
reason is the same for all three: FR-007 requires the refusal to name its category, and a
Pydantic failure produces a generic `validation_error` with no `rule`.

* ``attestation`` is optional at this layer though the contract requires it, so that an
  absent one and an unaffirmed one both reach the service and both come back as
  `attestation_not_affirmed`. Required here, the absent case would answer "field
  required" — technically a 400, and useless to a UI trying to name the blocking field.
* ``labels`` carries no ``max_length``, so `label_count_exceeded` and `label_too_long`
  are reachable as named rules rather than as `too_long` on ``body.labels``.
* ``value`` is bounded at 255 because that bound is not in the rule enum and has no
  category to name — the one place where the generic answer is the honest one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TargetKindLiteral = Literal["domain", "address", "range"]
TargetStatusLiteral = Literal[
    "unverified", "verified", "verification_failed", "authorized", "retired"
]


class AttestationStatementResponse(BaseModel):
    """The wording in force, and the version `POST /targets` will accept.

    Read by the add-target form so the copy shown and the copy stored are one string
    (FR-002, ruling D5).
    """

    text: str
    version: str


class AttestationRequest(BaseModel):
    """FR-002 — the claim, as the user affirmed it.

    ``statement_version`` is what the form displayed. It is checked against the wording
    currently in force rather than trusted: see `services/targets/lifecycle.py`.
    """

    affirmed: bool = False
    statement_version: Annotated[str, Field(max_length=32)]


class TargetCreateRequest(BaseModel):
    kind: TargetKindLiteral
    value: Annotated[str, Field(max_length=255)]
    attestation: AttestationRequest | None = None
    note: Annotated[str | None, Field(default=None, max_length=2000)] = None
    labels: list[str] = Field(default_factory=list)


class AuthorizationBasis(BaseModel):
    """What authorizes traffic to this target — never an attestation (FR-046)."""

    form: Literal["ownership", "grant"]
    grant_id: UUID | None = None
    grant_name: str | None = None
    expires_at: datetime | None = None


class TargetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    kind: TargetKindLiteral
    #: The normalized canonical form — the A-label for a domain, the bare address, the
    #: CIDR for a range. `raw_value` is a detail-only field (T060).
    value: str
    status: TargetStatusLiteral
    authorization_basis: AuthorizationBasis | None
    scan_eligible: bool
    exclusion_count: int
    labels: list[str]
    version: int
    created_at: datetime
    updated_at: datetime
