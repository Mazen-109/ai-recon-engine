"""T022 — scan data access, tenant-scoped by construction.

Every read starts from `TenantRepository._scoped()`. The history listings (FR-029) are
T075's and are not here yet; what is here is what the lifecycle needs before any story
runs — reading a scan, finding a target's active one, and inserting a scan in a way that
turns FR-008's database verdict into a typed answer. Idempotency lookup and the detail
view's transitions and attempts arrive with their callers (T038, T039).

**State changes are not here.** They go through `services/scans/lifecycle.apply_transition`
and nowhere else, so this repository has no `update` and must not grow one.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.exc import IntegrityError

from src.models.scan import ACTIVE_STATES, Scan
from src.repositories.base import TenantRepository

ACTIVE_TARGET_INDEX = "uq_scans_active_target"


class ScanAlreadyActiveError(Exception):
    """FR-008 — the target already has a Queued, Running or Cancelling scan."""

    def __init__(self, active_scan_id: UUID | None) -> None:
        super().__init__("the target already has an active scan")
        self.active_scan_id = active_scan_id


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

    async def insert(self, scan: Scan) -> Scan:
        """Add and flush inside a savepoint, mapping FR-008's index to a typed error.

        A pre-check cannot guarantee one active scan per target — two requests can both
        pass it — so the partial unique index decides (research R9). The savepoint is
        what lets the caller still read *which* scan is active after the violation; a
        failed flush outside one leaves the transaction unusable.
        """
        try:
            async with self._session.begin_nested():
                self.add(scan)
                await self._session.flush()
        except IntegrityError as exc:
            if not _violates(exc, ACTIVE_TARGET_INDEX):
                raise
            active = await self.find_active_for_target(scan.target_id)
            raise ScanAlreadyActiveError(active.id if active else None) from exc
        return scan
