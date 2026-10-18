"""T022 — scan data access, tenant-scoped by construction.

Every read starts from `TenantRepository._scoped()`. The history listings (FR-029) are
T075's and are not here yet. What is here: reading a scan (and locking it, for the
worker's take), finding a target's active one, inserting a scan in a way that turns
FR-008's and FR-007's database verdicts into typed answers, the detail view's transitions
and attempts (T039), and the per-target summaries the target list renders (T046).

**State changes are not here.** They go through `services/scans/lifecycle.apply_transition`
and nowhere else, so this repository has no update of `state` and must not grow one.
A lease renewal is not a state change, which is why `renew_lease` is here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, update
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
