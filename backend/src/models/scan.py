"""T006, T016 — the scan, its transitions and attempts, and the states they move through.

Mirrors migration `0013_scan_engine`, which is the source of truth. `state` and `reason`
are `text` columns under `CHECK` constraints; the expressions here are generated from the
enums below, and `test_model_metadata.py` asserts that the database's constraints name
every label these enums hold.

**Text and a CHECK, not a PostgreSQL enum.** Spec 003 used enum types and paid for it in
`0010`: `ALTER TYPE … ADD VALUE` is one-way, so every label added later is a migration
that cannot be cleanly reversed. Spec 006 is certain to add scan reasons (a tool that
crashed is neither `unresolvable` nor `internal_error`), and a `CHECK` is replaced in one
statement in either direction.

**Blocked is not Failed** (clarified 2026-10-17). Blocked means the scan was not, or was no
longer, allowed to run; Failed means it was allowed and could not complete. They share no
reason, and `test_scan_transitions.py` asserts it, because the more important of the two
answers is the one that disappears into a failure count when they are merged.

**The basis columns have no foreign keys** (research R6). They are a snapshot of what Spec
003's eligibility answer named when the scan was created, and "what authorized this
traffic" must stay answerable after that grant is revoked, expired, or deleted.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, SmallInteger, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.models.target import TARGET_KIND, TargetKind


class ScanState(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


#: FR-009 — the last four are terminal, and a terminal scan never changes state (FR-012).
TERMINAL_STATES: frozenset[ScanState] = frozenset(
    {ScanState.SUCCEEDED, ScanState.FAILED, ScanState.BLOCKED, ScanState.CANCELLED}
)

#: The states FR-008's partial unique index counts as active.
ACTIVE_STATES: frozenset[ScanState] = frozenset(
    {ScanState.QUEUED, ScanState.RUNNING, ScanState.CANCELLING}
)


class ScanReason(enum.StrEnum):
    """FR-014's closed set, plus the two reasons only a transition carries."""

    # Blocked — not allowed to run
    TARGET_NO_LONGER_ELIGIBLE = "target_no_longer_eligible"
    DENIED_BY_DENYLIST = "denied_by_denylist"
    TARGET_CHANGED = "target_changed"
    # Failed — allowed, could not complete
    UNRESOLVABLE = "unresolvable"
    TIMED_OUT = "timed_out"
    RETRIES_EXHAUSTED = "retries_exhausted"
    INTERNAL_ERROR = "internal_error"
    # Cancelled, and the Cancelling that precedes it
    CANCELLED_BY_USER = "cancelled_by_user"
    TARGET_DELETED = "target_deleted"
    # Running → Queued only; never a scan's final reason
    RETRY_SCHEDULED = "retry_scheduled"
    WORKER_LOST = "worker_lost"


#: Which reasons may be a scan's *final* reason, by terminal state (data-model §Reason set).
FINAL_REASONS: dict[ScanState, frozenset[ScanReason]] = {
    ScanState.BLOCKED: frozenset(
        {
            ScanReason.TARGET_NO_LONGER_ELIGIBLE,
            ScanReason.DENIED_BY_DENYLIST,
            ScanReason.TARGET_CHANGED,
        }
    ),
    ScanState.FAILED: frozenset(
        {
            ScanReason.UNRESOLVABLE,
            ScanReason.TIMED_OUT,
            ScanReason.RETRIES_EXHAUSTED,
            ScanReason.INTERNAL_ERROR,
        }
    ),
    ScanState.CANCELLED: frozenset({ScanReason.CANCELLED_BY_USER, ScanReason.TARGET_DELETED}),
}

#: The reasons a Cancelling row holds: the request that put it there.
PENDING_REASONS: frozenset[ScanReason] = frozenset(
    {ScanReason.CANCELLED_BY_USER, ScanReason.TARGET_DELETED}
)


class ScanBasis(enum.StrEnum):
    """Spec 003's `Decision.basis`, snapshotted (research R6)."""

    OWNERSHIP = "ownership"
    GRANT = "grant"


class AttemptOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    TRANSIENT_ERROR = "transient_error"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    LEASE_LOST = "lease_lost"


def _in(column: str, values: Iterable[enum.StrEnum]) -> str:
    """`column IN ('a', 'b')` — declared order for an enum class, sorted for a set.

    Sets have no order, and a CHECK expression that changed text between two imports
    would read as a schema change to anyone diffing `pg_get_constraintdef`.
    """
    ordered = [v.value for v in values]
    if not isinstance(values, type):
        ordered.sort()
    return f"{column} IN ({', '.join(repr(v) for v in ordered)})"


_STATE_REASONS = (
    "(state IN ('queued', 'running', 'succeeded') AND reason IS NULL)"
    f" OR (state = 'cancelling' AND {_in('reason', PENDING_REASONS)})"
    + "".join(
        f" OR (state = '{state.value}' AND {_in('reason', FINAL_REASONS[state])})"
        for state in (ScanState.CANCELLED, ScanState.BLOCKED, ScanState.FAILED)
    )
)


class Scan(Base):
    """One request to perform reconnaissance against one target (spec: Key Entities)."""

    __tablename__ = "scans"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    #: CASCADE — FR-034, clarified: deleting a target deletes its scans, after the active
    #: ones are stopped; their audit entries remain.
    target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    #: The target's value at creation. FR-018 compares it before every step.
    target_value: Mapped[str] = mapped_column(Text, nullable=False)
    target_kind: Mapped[TargetKind] = mapped_column(TARGET_KIND, nullable=False)
    #: Spec 006 — which HexStrike profile (recon/web/exploit) this scan runs. Nullable so
    #: scans created before the backend existed, and the preflight-only path, need no value.
    profile: Mapped[str | None] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=ScanState.QUEUED.value)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Spec 003's `Reason`, verbatim, when this scan was blocked for eligibility.
    eligibility_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    basis_grant_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    basis_target_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    cancelled_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    retry_of_scan_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="SET NULL"), nullable=True
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("state", ScanState), name="ck_scans_state"),
        CheckConstraint(_STATE_REASONS, name="ck_scans_reason_matches_state"),
        CheckConstraint(
            "eligibility_reason IS NULL OR reason = 'target_no_longer_eligible'",
            name="ck_scans_eligibility_reason",
        ),
        CheckConstraint(
            "(basis = 'ownership' AND basis_grant_id IS NULL)"
            " OR (basis = 'grant' AND basis_grant_id IS NOT NULL)",
            name="ck_scans_basis",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_scans_attempt_count"),
        CheckConstraint(
            "(lease_owner IS NULL) = (lease_expires_at IS NULL)", name="ck_scans_lease_pair"
        ),
        Index(
            "uq_scans_active_target",
            "target_id",
            unique=True,
            postgresql_where=text(_in("state", ACTIVE_STATES)),
        ),
        Index(
            "uq_scans_idempotency",
            "organization_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index("ix_scans_target_listing", "target_id", text("created_at DESC"), text("id DESC")),
        Index("ix_scans_project_listing", "project_id", text("created_at DESC"), text("id DESC")),
        Index(
            "ix_scans_org_running", "organization_id", postgresql_where=text("state = 'running'")
        ),
        # Migration 0015: the dashboard's newest five and its 30-day counts, by tenant.
        Index("ix_scans_org_recent", "organization_id", text("created_at DESC"), text("id DESC")),
        Index("ix_scans_org_state_finished", "organization_id", "state", "finished_at"),
    )


class ScanTransition(Base):
    """One recorded change of state. Append-only for `recon_app` (migration 0013)."""

    __tablename__ = "scan_transitions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    #: NULL only on the creation row.
    from_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_state: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            f"from_state IS NULL OR {_in('from_state', ScanState)}",
            name="ck_scan_transitions_from_state",
        ),
        CheckConstraint(_in("to_state", ScanState), name="ck_scan_transitions_to_state"),
        CheckConstraint(
            f"reason IS NULL OR {_in('reason', ScanReason)}", name="ck_scan_transitions_reason"
        ),
        Index("ix_scan_transitions_scan", "scan_id", "id"),
    )


class ScanAttempt(Base):
    """One execution of a scan's work by a worker."""

    __tablename__ = "scan_attempts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    worker: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Machine-readable only. Never text taken from a resolver answer (Principle V).
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_addresses: Mapped[list[str]] = mapped_column(
        ARRAY(INET), nullable=False, server_default=text("'{}'::inet[]")
    )
    #: Spec 006 — per-tool run/fail for a HexStrike attempt, so a partial failure stores its
    #: successful observations and still records which tools failed. A list of
    #: `{"tool": str, "ok": bool}`; empty for a preflight-only (profile-less) attempt.
    tool_outcomes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    __table_args__ = (
        UniqueConstraint("scan_id", "number", name="uq_scan_attempts_number"),
        CheckConstraint("number >= 1", name="ck_scan_attempts_number"),
        CheckConstraint(
            f"outcome IS NULL OR {_in('outcome', AttemptOutcome)}",
            name="ck_scan_attempts_outcome",
        ),
        CheckConstraint(
            "cardinality(resolved_addresses) <= 64", name="ck_scan_attempts_address_bound"
        ),
    )
