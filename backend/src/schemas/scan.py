"""T039, T046 — scan response models.

Mirrors `specs/004-scan-engine/contracts/openapi.yaml`. The literals below are spelled out
rather than derived from the enums in `models/scan.py` so that the OpenAPI schema FastAPI
generates names every value — and `tests/contract` compares those values against the
contract, which is what notices an enum gaining a member the contract does not list.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ScanStateLiteral = Literal[
    "queued", "running", "cancelling", "succeeded", "failed", "blocked", "cancelled"
]
#: Spec 006 — the HexStrike profile a scan may run. Spelled out (not derived from
#: `ScanProfile`) for the same reason the state literals are: the generated OpenAPI names
#: every value and the contract test pins them.
ScanProfileLiteral = Literal["recon", "web", "exploit"]
ScanReasonLiteral = Literal[
    "target_no_longer_eligible",
    "denied_by_denylist",
    "target_changed",
    "unresolvable",
    "timed_out",
    "retries_exhausted",
    "internal_error",
    "cancelled_by_user",
    "target_deleted",
    "retry_scheduled",
    "worker_lost",
]
AttemptOutcomeLiteral = Literal[
    "succeeded", "transient_error", "failed", "blocked", "cancelled", "lease_lost"
]


class ScanBasisResponse(BaseModel):
    """The snapshot of what authorized the scan when it was created (FR-003)."""

    form: Literal["ownership", "grant"]
    grant_id: UUID | None = None


class UserRef(BaseModel):
    id: UUID
    display_name: str


class ScanCreateRequest(BaseModel):
    """Optional body for starting a scan (Spec 006).

    `profile` names the HexStrike tool set the scan runs after the dispatch gate clears it.
    Absent (or no body at all) is the pre-006 preflight-only path: the scan resolves and
    denylist-checks the target and stores nothing.

    It is a plain string here, not `ScanProfileLiteral`, on purpose: an unknown profile is a
    domain refusal — `422` with `rule: scan_profile_unknown`, decided at creation by
    `ScanDispatcher._validated_profile` — not a generic request-schema `400`. The response's
    `profile` still carries the enumerated literal, so clients see the valid set.
    """

    profile: str | None = None


class ScanResponse(BaseModel):
    id: UUID
    project_id: UUID
    target_id: UUID
    target_value: str
    profile: ScanProfileLiteral | None = None
    state: ScanStateLiteral
    reason: ScanReasonLiteral | None = None
    eligibility_reason: str | None = None
    basis: ScanBasisResponse
    created_by: UserRef
    cancelled_by: UserRef | None = None
    retry_of_scan_id: UUID | None = None
    attempt_count: int = Field(ge=0)
    correlation_id: UUID
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ScanTransitionResponse(BaseModel):
    from_state: ScanStateLiteral | None = None
    to_state: ScanStateLiteral
    reason: ScanReasonLiteral | None = None
    attempt: int | None = None
    occurred_at: datetime


class ToolOutcomeResponse(BaseModel):
    """One named tool's run/fail within an attempt (Spec 006)."""

    tool: str
    ok: bool
    #: A short, safe category for why the tool failed (never raw tool output); null when it ran.
    reason: str | None = None


class ScanAttemptResponse(BaseModel):
    number: int = Field(ge=1)
    started_at: datetime
    ended_at: datetime | None = None
    outcome: AttemptOutcomeLiteral | None = None
    error_code: str | None = None
    resolved_addresses: list[str] = Field(default_factory=list, max_length=64)
    #: Spec 006 — per-tool run/fail, so a client can see that an attempt which succeeded
    #: overall still had some tools fail (a partial result). Empty for a preflight-only attempt.
    tool_outcomes: list[ToolOutcomeResponse] = Field(default_factory=list)


class ScanDetailResponse(ScanResponse):
    retried_by_scan_id: UUID | None = None
    transitions: list[ScanTransitionResponse]
    attempts: list[ScanAttemptResponse]


class ActiveScanSummary(BaseModel):
    """`Target.active_scan` (FR-030): enough to render a live label and link to it."""

    id: UUID
    state: ScanStateLiteral


class LastScanSummary(BaseModel):
    """`Target.last_scan` (FR-030): the most recent scan that has ended."""

    id: UUID
    state: ScanStateLiteral
    reason: ScanReasonLiteral | None = None
    finished_at: datetime | None = None
