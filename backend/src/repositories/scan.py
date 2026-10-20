"""T022 — scan data access, tenant-scoped by construction.

Every read starts from `TenantRepository._scoped()`. What is here: reading a scan (and
locking it, for the worker's take), finding a target's active one, inserting a scan in a
way that turns FR-008's and FR-007's database verdicts into typed answers, the detail
view's transitions and attempts (T039), the per-target summaries the target list renders
(T046), the two history listings (T075, FR-029), and the dashboard's counts (T076).

**State changes are not here.** They go through `services/scans/lifecycle.apply_transition`
and nowhere else, so this repository has no update of `state` and must not grow one.
A lease renewal is not a state change, which is why `renew_lease` is here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, func, literal, select, tuple_, update
from sqlalchemy.exc import IntegrityError

from src.models.scan import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    Scan,
    ScanAttempt,
    ScanState,
    ScanTransition,
)
from src.repositories.base import TenantRepository

ACTIVE_TARGET_INDEX = "uq_scans_active_target"
IDEMPOTENCY_INDEX = "uq_scans_idempotency"


class ScanAlreadyActiveError(Exception):
    """FR-008 — the target already has a Queued, Running or Cancelling scan."""

    def __init__(self, active_scan_id: UUID | None) -> None:
        super().__init__("the target already has an active scan")
        self.active_scan_id = active_scan_id


class IdempotencyKeyTakenError(Exception):
    """FR-007 — a concurrent request carrying the same key committed its scan first."""


def _violates(exc: IntegrityError, constraint: str) -> bool:
    cause = getattr(exc.orig, "__cause__", None)
    return getattr(cause, "constraint_name", None) == constraint or constraint in str(exc.orig)


class ScanRepository(TenantRepository[Scan]):
    model = Scan

    async def find_active_for_target(self, target_id: UUID) -> Scan | None:
        result = await self._session.execute(
            self._scoped().where(
                Scan.target_id == target_id,
                Scan.state.in_([s.value for s in ACTIVE_STATES]),
            )
        )
        return result.scalar_one_or_none()

    async def get_for_update(self, scan_id: UUID) -> Scan | None:
        """Read and lock the row until the transaction ends — the worker's take (R3).

        The lock is what makes "this lease has lapsed" a fact rather than a reading: a
        renewal is an `UPDATE` of the same row, so it waits behind the lock and then finds
        the lease owner changed, instead of renewing a lease another worker just took.
        `populate_existing` because the session may already hold an older copy.
        """
        result = await self._session.execute(
            self._scoped()
            .where(Scan.id == scan_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def find_by_idempotency_key(self, key: str) -> Scan | None:
        result = await self._session.execute(self._scoped().where(Scan.idempotency_key == key))
        return result.scalar_one_or_none()

    async def release_idempotency_key(self, scan_id: UUID) -> None:
        """Forget a key past FR-007's 24 hours, so it can name a new scan.

        The retention job is meant to do this on a timer. Doing it here as well means a
        key past its window never refuses a request merely because the job has not run.
        """
        await self._session.execute(
            update(Scan)
            .where(Scan.organization_id == self.organization_id, Scan.id == scan_id)
            .values(idempotency_key=None)
            .execution_options(synchronize_session=False)
        )

    async def renew_lease(self, scan_id: UUID, owner: str, seconds: int) -> bool:
        """Extend a Running scan's lease, if `owner` still holds it (T041).

        Not a state change, which is why it may live here. False means the lease has
        moved, or the scan is no longer Running — cancelled, most often — and either way
        the step holding it should stop.
        """
        result = await self._session.execute(
            update(Scan)
            .where(
                Scan.organization_id == self.organization_id,
                Scan.id == scan_id,
                Scan.lease_owner == owner,
                Scan.state == ScanState.RUNNING.value,
            )
            .values(lease_expires_at=func.now() + timedelta(seconds=seconds))
            .returning(Scan.id)
            .execution_options(synchronize_session=False)
        )
        return result.scalar_one_or_none() is not None

    async def count_running(self) -> int:
        """FR-019's count, over `ix_scans_org_running`."""
        return await self.count(Scan.state == ScanState.RUNNING.value)

    async def insert(self, scan: Scan) -> Scan:
        """Add and flush inside a savepoint, mapping both unique indexes to typed errors.

        A pre-check cannot guarantee one active scan per target — two requests can both
        pass it — so the partial unique index decides (research R9). The same is true of
        two requests carrying one `Idempotency-Key` (FR-007). The savepoint is what lets
        the caller still read *which* scan won after the violation; a failed flush outside
        one leaves the transaction unusable.
        """
        try:
            async with self._session.begin_nested():
                self.add(scan)
                await self._session.flush()
        except IntegrityError as exc:
            if _violates(exc, IDEMPOTENCY_INDEX):
                raise IdempotencyKeyTakenError from exc
            if not _violates(exc, ACTIVE_TARGET_INDEX):
                raise
            active = await self.find_active_for_target(scan.target_id)
            raise ScanAlreadyActiveError(active.id if active else None) from exc
        return scan

    # ── The detail view (T039) ──────────────────────────────────────────────────

    async def transitions_for(self, scan_id: UUID) -> list[ScanTransition]:
        """Oldest first. Ids are v7, so ordering by id is ordering by insertion."""
        result = await self._session.execute(
            select(ScanTransition)
            .where(
                ScanTransition.organization_id == self.organization_id,
                ScanTransition.scan_id == scan_id,
            )
            .order_by(ScanTransition.id)
        )
        return list(result.scalars())

    async def attempts_for(self, scan_id: UUID) -> list[ScanAttempt]:
        result = await self._session.execute(
            select(ScanAttempt)
            .where(
                ScanAttempt.organization_id == self.organization_id,
                ScanAttempt.scan_id == scan_id,
            )
            .order_by(ScanAttempt.number)
        )
        return list(result.scalars())

    async def current_attempt(self, scan: Scan) -> ScanAttempt | None:
        """The attempt `attempt_count` names — the one a worker is, or was, running."""
        result = await self._session.execute(
            select(ScanAttempt).where(
                ScanAttempt.organization_id == self.organization_id,
                ScanAttempt.scan_id == scan.id,
                ScanAttempt.number == scan.attempt_count,
            )
        )
        return result.scalar_one_or_none()

    async def retried_by(self, scan_id: UUID) -> UUID | None:
        result = await self._session.execute(
            select(Scan.id)
            .where(Scan.organization_id == self.organization_id, Scan.retry_of_scan_id == scan_id)
            .order_by(Scan.id)
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Per-target summaries for the target list (T046, FR-030) ───────────────────

    async def active_for_targets(self, target_ids: Sequence[UUID]) -> dict[UUID, Scan]:
        """One query for a page of targets. FR-008 makes the answer at most one each."""
        if not target_ids:
            return {}
        result = await self._session.execute(
            self._scoped().where(
                Scan.target_id.in_(target_ids),
                Scan.state.in_([s.value for s in ACTIVE_STATES]),
            )
        )
        return {scan.target_id: scan for scan in result.scalars()}

    async def last_finished_for_targets(self, target_ids: Sequence[UUID]) -> dict[UUID, Scan]:
        """Each target's most recently created terminal scan, in one `DISTINCT ON` query."""
        if not target_ids:
            return {}
        result = await self._session.execute(
            self._scoped()
            .where(
                Scan.target_id.in_(target_ids),
                Scan.state.in_([s.value for s in TERMINAL_STATES]),
            )
            .order_by(Scan.target_id, Scan.created_at.desc(), Scan.id.desc())
            .distinct(Scan.target_id)
        )
        return {scan.target_id: scan for scan in result.scalars()}

    # ── History (T075, FR-029) and the dashboard panel (T076, FR-031) ─────────────────

    async def list_for_target(
        self,
        target_id: UUID,
        *,
        states: Sequence[ScanState] | None = None,
        limit: int = 25,
        cursor_created_at: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[Scan]:
        """A target's scans, newest first, over `ix_scans_target_listing`."""
        return await self._history(
            Scan.target_id == target_id,
            states=states,
            limit=limit,
            cursor_created_at=cursor_created_at,
            cursor_id=cursor_id,
        )

    async def list_for_project(
        self,
        project_id: UUID,
        *,
        states: Sequence[ScanState] | None = None,
        limit: int = 25,
        cursor_created_at: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[Scan]:
        """A project's scans across every target, over `ix_scans_project_listing`.

        Keyed on `scans.project_id`, never joined through `targets`: a retired target's
        scans belong in this list (US5 AS2), and a join filtering on target status is the
        edit that would quietly drop them.
        """
        return await self._history(
            Scan.project_id == project_id,
            states=states,
            limit=limit,
            cursor_created_at=cursor_created_at,
            cursor_id=cursor_id,
        )

    async def _history(
        self,
        owner: ColumnElement[bool],
        *,
        states: Sequence[ScanState] | None,
        limit: int,
        cursor_created_at: datetime | None,
        cursor_id: UUID | None,
    ) -> list[Scan]:
        """`(created_at DESC, id DESC)` behind one equality — both listing indexes' shape.

        The cursor is a row-value comparison on the same pair, for the reason
        `ProjectRepository.list_page` gives, so it bounds the index read rather than
        filtering after it (T077 pins the plan). The state filter is a residual filter:
        no index leads with `state`, and seven values over a newest-first read stop
        early on any page that has rows to show.
        """
        stmt = self._scoped().where(owner)
        if states:
            stmt = stmt.where(Scan.state.in_([state.value for state in states]))
        if cursor_created_at is not None and cursor_id is not None:
            stmt = stmt.where(
                tuple_(Scan.created_at, Scan.id)
                < tuple_(literal(cursor_created_at), literal(cursor_id))
            )
        stmt = stmt.order_by(Scan.created_at.desc(), Scan.id.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars())

    async def recent(self, limit: int) -> list[Scan]:
        """The organization's newest scans, for the dashboard."""
        result = await self._session.execute(
            self._scoped().order_by(Scan.created_at.desc(), Scan.id.desc()).limit(limit)
        )
        return list(result.scalars())

    async def count_active(self) -> int:
        return await self.count(Scan.state.in_([s.value for s in ACTIVE_STATES]))

    async def count_ended_since(self, state: ScanState, since: datetime) -> int:
        """Scans that reached `state` at or after `since` — by when they ended, not began."""
        return await self.count(Scan.state == state.value, Scan.finished_at >= since)
