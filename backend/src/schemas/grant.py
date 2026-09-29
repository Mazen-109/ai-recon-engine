"""T086 — grant request and response models.

Mirrors the `grants` section of `specs/003-target-management/contracts/openapi.yaml`.

**The three fields that make a grant a grant are not `Field(...)`-required here**, for
the reason `schemas/target.py` gives about the attestation: a Pydantic failure produces a
generic `validation_error` with no `rule`, and FR-040/FR-041 are the two refusals a user
most needs named. `evidence`, `scope` and `expires_at` therefore arrive optional at this
layer and are refused by `services/targets/grants.py` as `grant_evidence_missing`,
`grant_scope_empty` and `grant_expiry_missing`.

The contract still marks them required, and that is not a contradiction: it describes
what a well-formed request contains, and this describes what the boundary must let
through in order to answer badly-formed ones usefully.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.target import ExclusionResponse, TargetKindLiteral

GrantKindLiteral = Literal["bounty_program", "pentest_engagement", "customer_authorization"]
EvidenceKindLiteral = Literal["url", "document"]
GrantStateLiteral = Literal["live", "expired", "revoked"]

#: The same bound the `value` field on a target carries, and the same reasoning: 255 is
#: not in the rule enum and has no category to name, so the generic answer is the honest
#: one for a value nothing could have meant.
SCOPE_ENTRY_MAX = 255


class EvidenceRequest(BaseModel):
    """Where the authorization is retained (FR-040).

    ``ref`` is unbounded-below at this layer — an empty string reaches the service and
    comes back as `grant_evidence_missing`, which is the sentence that tells a user what
    to do. `min_length=1` here would answer "String should have at least 1 character".
    """

    kind: EvidenceKindLiteral
    ref: str = ""


class GrantCreateRequest(BaseModel):
    kind: GrantKindLiteral
    name: Annotated[str, Field(min_length=1, max_length=120)]
    evidence: EvidenceRequest | None = None
    scope_statement: Annotated[str | None, Field(default=None, max_length=4000)] = None
    scope: list[Annotated[str, Field(max_length=SCOPE_ENTRY_MAX)]] = Field(default_factory=list)
    #: Defaults to the moment of recording, which is the ordinary case for an engagement
    #: entered as it begins. Never defaulted for `expires_at` — see the service.
    effective_from: datetime | None = None
    expires_at: datetime | None = None


class GrantAmendRequest(BaseModel):
    """Every field optional, and `scope_statement` distinguishes absent from null.

    `model_fields_set` is what tells "leave the statement alone" from "clear it", which
    a plain `None` default cannot: both arrive as `None`. The route reads the set rather
    than the value, so a user can remove a stale published-scope quote without having to
    send an empty string that would then be stored as one.
    """

    name: Annotated[str | None, Field(default=None, min_length=1, max_length=120)] = None
    scope_statement: Annotated[str | None, Field(default=None, max_length=4000)] = None
    scope: list[Annotated[str, Field(max_length=SCOPE_ENTRY_MAX)]] | None = None
    expires_at: datetime | None = None


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: EvidenceKindLiteral
    ref: str


class GrantResponse(BaseModel):
    """A grant as the list renders it.

    ``state`` is derived on read and never stored — see
    :class:`src.models.authorization_grant.GrantState`. Serving it as a field is what
    lets a client render "expired" without carrying its own clock, and re-deriving it per
    response is what stops that field from being a cached lie.
    """

    id: UUID
    kind: GrantKindLiteral
    name: str
    evidence: EvidenceResponse
    scope_statement: str | None = None
    effective_from: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    state: GrantStateLiteral
    scope_count: int
    attached_target_count: int


class ScopeEntryResponse(BaseModel):
    id: UUID
    kind: TargetKindLiteral
    value: str


class GrantDetailResponse(GrantResponse):
    """The grant, its declared scope, and the out-of-scope list carved out of it.

    ``exclusions`` is an empty list rather than an omitted key, exactly as on a target, so
    a client can tell "none" from "this version does not report them". The same
    `ExclusionResponse` the target detail carries — one contract schema, one model
    (FR-043).
    """

    scope: list[ScopeEntryResponse] = Field(default_factory=list)
    exclusions: list[ExclusionResponse] = Field(default_factory=list)


class GrantAmendResponse(GrantDetailResponse):
    """The amended grant, plus what the amendment cost (T088).

    ``orphaned_target_ids`` is present and empty on an amendment that narrowed nothing.
    A client cannot distinguish an absent key from "no targets were orphaned", and the
    difference matters here more than most: the field's whole purpose is to be read after
    a scope change, and a UI that treated absence as safety would say nothing on exactly
    the request that needed to say something.
    """

    orphaned_target_ids: list[UUID] = Field(default_factory=list)


class AttachGrantRequest(BaseModel):
    grant_id: UUID
