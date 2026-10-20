"""T103 — dashboard response models (FR-022, FR-023).

Mirrors `contracts/openapi.yaml`. Two shapes here carry design decisions rather than
just field lists.

**`UnavailablePanel` has no count field, and that is the point.** A dashboard area whose
data source does not exist yet must not be representable by a number. Rendering `0`
findings does not read as "this capability is not built" — it reads as *"we looked and
found no vulnerabilities"*, which is a security claim this platform has not earned. An
absent capability and an empty result are different facts and must not share a
representation. The model therefore cannot express a count at all: there is no optional
field to leave unset and no default to forget to override.

**`SecurityActivityEntry` is defined here but shared with US4.** The dashboard's
`recent_activity` and `GET /me/security-activity` (T109) return the same rows from the
same `AuditService.list_for_user` query. Whichever story landed first owned the schema;
US3 did, so US4 imports it from here rather than declaring a second copy that drifts.

The panel is a *projection* of `audit_entries`, not the row: `correlation_id`,
`ip_address` and `audit_metadata` are deliberately absent. The audit table is the
forensic record and is allowlisted at write time (research.md R5); this is the
user-facing view of it, and a user does not need — and should not be handed — the
correlation id that ties their session to internal logs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.project import ProjectResponse
from src.schemas.scan import ScanResponse

#: Which specification supplies each not-yet-built panel, per the roadmap in `plan.md`
#: (Phase 5 — Results Engine). Stated so the empty state can tell the user *when* rather
#: than only *not yet*. Scans left this list at Spec 004 T076.
FINDINGS_AVAILABLE_IN = "spec-006"


class UnavailablePanel(BaseModel):
    """A dashboard area whose data source belongs to a later specification.

    Note what is missing and cannot be added by accident: no `total`, no `count`, no
    `items`. See the module docstring — this is FR-023, and it is enforced by the type
    rather than by a convention at each construction site.
    """

    model_config = ConfigDict(extra="forbid")

    state: Literal["unavailable"] = "unavailable"
    reason: Literal["not_yet_implemented"] = "not_yet_implemented"
    available_in: str | None = None


class SecurityActivityEntry(BaseModel):
    """One audited event, as its own actor sees it. Shared with US4 (T109)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    action: str
    outcome: Literal["success", "failure"]
    approximate_location: str | None = None
    device_description: str | None = None
    occurred_at: datetime


class ProjectsPanel(BaseModel):
    """The one panel with real data behind it, so it reports real numbers.

    `total` counts every project; `active` and `archived` partition it. `recent` is
    capped at five and excludes archived projects — archiving removes a project from the
    default view (FR-019), and a dashboard that still surfaced it would contradict the
    list the user just filtered it out of. It still counts in `archived`; it just does
    not show.
    """

    state: Literal["available"] = "available"
    total: int
    active: int
    archived: int
    recent: list[ProjectResponse]


class ScansPanel(BaseModel):
    """Spec 004 T076, FR-031 — the scan area, now that there is something to measure.

    **Zeros are honest here** where they were forbidden before: the engine exists, so
    `active_count: 0` is a reading, not a placeholder. The rule `UnavailablePanel` enforces
    was never "no zeros"; it was "no number for a thing nobody measured".

    **Blocked and Failed are two counts**, never one sum. Blocked is *policy stopped this*
    and Failed is *it broke*; a single "unsuccessful" figure would hide the one a security
    reviewer most needs to see. Both cover scans that **ended** in the last 30 days.
    """

    state: Literal["available"] = "available"
    active_count: int = Field(ge=0)
    recent: list[ScanResponse] = Field(max_length=5)
    blocked_count_30d: int = Field(ge=0)
    failed_count_30d: int = Field(ge=0)


class DashboardSummary(BaseModel):
    projects: ProjectsPanel
    recent_activity: list[SecurityActivityEntry]
    scans: ScansPanel
    findings: UnavailablePanel
