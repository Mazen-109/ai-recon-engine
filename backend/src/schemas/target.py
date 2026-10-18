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

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.scan import ActiveScanSummary, LastScanSummary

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


class TargetEditRequest(BaseModel):
    """T109 — a partial update, and the three fields FR-030 makes editable.

    **`kind` is absent, and its absence is the rule.** The stored kind decides which
    validation runs, so a body that could change it would let one row's value move between
    `normalized_value` and `address` — the state `ck_targets_kind_value_consistent` exists
    to make unreachable, arriving as a 500 rather than as a refusal. A user who typed the
    wrong kind deletes the target and adds it again, which is one more click and leaves an
    audit trail that says what happened.

    ``labels`` carries no ``max_length`` here for the reason `TargetCreateRequest` gives:
    `label_count_exceeded` and `label_too_long` are named rules, and a Pydantic failure
    produces a generic `validation_error` with no `rule` for a UI to act on.

    Unknown keys are ignored rather than refused. A client that sends the whole row back —
    which is what a form built from a `TargetDetail` does — must not be refused for
    including the fields it was given.
    """

    model_config = ConfigDict(extra="ignore")

    value: Annotated[str | None, Field(default=None, max_length=255)] = None
    note: Annotated[str | None, Field(default=None, max_length=2000)] = None
    labels: list[str] | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> TargetEditRequest:
        """`minProperties: 1`. An empty patch is a conflict manufactured from nothing.

        Accepted, it would increment `version` and change no field — invalidating every
        other tab's precondition on behalf of a request that asked for nothing.
        """
        if not self.model_fields_set:
            msg = "Send at least one of value, note, or labels."
            raise ValueError(msg)
        return self

    @property
    def note_set(self) -> bool:
        """Whether the client *sent* a note, which is not whether it sent a value.

        `{"note": null}` clears it and `{}` leaves it alone, and only a client that can
        express both can offer a "clear this field" control. The same distinction
        `schemas/project.py` draws for a description.
        """
        return "note" in self.model_fields_set


class AuthorizationBasis(BaseModel):
    """What authorizes traffic to this target — never an attestation (FR-046)."""

    form: Literal["ownership", "grant"]
    grant_id: UUID | None = None
    grant_name: str | None = None
    expires_at: datetime | None = None


class LapsedGrant(BaseModel):
    """The grant still attached to this target that no longer authorizes it.

    A field of its own rather than a ``state`` on `AuthorizationBasis`, because a non-null
    basis has always meant "this authorizes traffic", and every reader that tests it for
    null would start treating a revoked grant as one. Revoked outranks expired, exactly as
    `AuthorizationGrant.state` and the eligibility resolver order them.
    """

    grant_id: UUID
    grant_name: str
    state: Literal["expired", "revoked"]
    expires_at: datetime
    revoked_at: datetime | None = None


class TargetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    kind: TargetKindLiteral
    #: The normalized canonical form — the A-label for a domain, the bare address, the
    #: CIDR for a range. `raw_value` is a detail-only field (T056).
    value: str
    status: TargetStatusLiteral
    authorization_basis: AuthorizationBasis | None
    #: Set while an attached grant is revoked or expired — the attachment outlives the
    #: grant, and "it lapsed" is a different next action from "there never was one".
    lapsed_grant: LapsedGrant | None = None
    scan_eligible: bool
    #: How many addresses a range covers — **null for every other kind, and null for an
    #: IPv6 range** (research R8). Derived from `network` on read rather than stored; see
    #: `services/targets/lifecycle.py::address_count` for why both nulls are the same
    #: answer rather than a missing value.
    address_count: int | None = None
    exclusion_count: int
    labels: list[str]
    version: int
    created_at: datetime
    updated_at: datetime
    #: Spec 004, FR-030 — additive. The Queued, Running or Cancelling scan, if any
    #: (FR-008 makes it at most one), and the most recent one that has ended.
    active_scan: ActiveScanSummary | None = None
    last_scan: LastScanSummary | None = None


class AttestationActor(BaseModel):
    """Who affirmed it. An id alone — the name is the account service's to render."""

    id: UUID


class AttestationResponse(BaseModel):
    """The claim as it was made (FR-002, FR-018).

    ``statement_text`` is the copy stored verbatim at creation, **not** the wording
    currently in force. A detail view that re-read the setting would show every historical
    attestation as agreeing with today's text, which is the one thing this record exists
    to be able to contradict.
    """

    attested_by: AttestationActor
    attested_at: datetime
    statement_text: str
    statement_version: str


VerificationMethodLiteral = Literal["dns_txt", "http_file"]
VerificationOutcomeLiteral = Literal[
    "succeeded", "record_absent", "record_mismatch", "lookup_failed", "refused_rate_limit"
]


class ChallengeRequest(BaseModel):
    """Which proof the user intends to publish (FR-021).

    No default. `dns_txt` is the method the UI presents first — it involves no outbound
    fetch to a user-supplied host (research R6) — but presenting a default and *assuming*
    one are different things: a client that omits the field has not chosen, and silently
    picking the safer method for it would make the choice invisible in the record of what
    was issued.
    """

    method: VerificationMethodLiteral


class ChallengeResponse(BaseModel):
    """The record to publish. **The only place the token is ever disclosed.**"""

    id: UUID
    method: VerificationMethodLiteral
    expected_record: str
    #: The DNS name to create the record at, or the path to serve the file from.
    record_name: str | None = None
    expires_at: datetime


class VerificationResultResponse(BaseModel):
    """What one check found (FR-022).

    A failed proof is a `200` with a failing outcome. The four failure outcomes are the
    diagnosis, and mapping them onto HTTP statuses would lose the distinction between
    "you have not published yet" and "we could not complete the lookup", which are fixed
    by different people.
    """

    method: VerificationMethodLiteral
    outcome: VerificationOutcomeLiteral
    #: What was found, truncated — never the expected token, and for `http_file` never the
    #: response body (research R6).
    observed_evidence: str | None = None
    attempted_at: datetime
    #: The status this attempt produced. Present on a check, **absent on history**: an
    #: attempt row records what was found, not what the target became, and stamping today's
    #: status onto every past attempt would state a fact about now as a fact about then.
    target_status: TargetStatusLiteral | None = None


class VerificationState(BaseModel):
    """Ownership proof, when there is one. Null when nothing has ever been attempted.

    Null rather than an object of nulls: "not verified" and "verified at no time" are
    different facts, and an empty object reads as an attempt that happened.
    """

    verified_at: datetime | None = None
    expires_at: datetime | None = None
    recent_attempts: list[VerificationResultResponse] = Field(default_factory=list)


class ExclusionResponse(BaseModel):
    """One carve-out (FR-012). Defined here so `TargetDetail` can hold the real type.

    `schemas/exclusion.py` re-exports this rather than declaring a second copy: the six
    exclusion endpoints and the two detail responses serve one contract schema, and two
    models that had to be kept agreeing would eventually not.
    """

    id: UUID
    kind: TargetKindLiteral
    #: The canonical value as entered — an address renders as `1.0.0.1`, not as the
    #: `1.0.0.1/32` network the column holds.
    value: str
    created_at: datetime


class TargetDetailResponse(TargetResponse):
    """One target, with everything FR-018 requires a reader to see without leaving.

    ``exclusions`` is an empty list rather than an omitted field, so a client can tell
    "none" from "this version does not report them".
    """

    raw_value: str
    note: str | None
    attestation: AttestationResponse
    verification: VerificationState | None
    exclusions: list[ExclusionResponse] = Field(default_factory=list)
