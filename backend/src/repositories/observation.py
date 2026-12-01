"""T010 — tenant-scoped data access for the HexStrike result store (Spec 006).

``observations`` and ``evidence_blobs`` are written together by the recon step: a tool's
raw output becomes one bounded evidence blob, and the normalized findings become
observations that reference it. Both are tenant tables, so both go through
``TenantRepository`` and inherit the ``organization_id`` stamp (Principle III); RLS is the
backstop.

No row here is ever updated. A scan's results are written once, when the attempt records
its outcome, and only read afterward (the Spec 007 workspace reads them). This repository
therefore exposes insert and read, and must not grow a mutator.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from src.models.evidence_blob import EvidenceBlob
from src.models.observation import Observation
from src.repositories.base import TenantRepository


class EvidenceBlobRepository(TenantRepository[EvidenceBlob]):
    model = EvidenceBlob

    async def list_for_scan(self, scan_id: UUID) -> list[EvidenceBlob]:
        result = await self._session.execute(
            self._scoped().where(EvidenceBlob.scan_id == scan_id).order_by(EvidenceBlob.created_at)
        )
        return list(result.scalars())


class ObservationRepository(TenantRepository[Observation]):
    model = Observation

    async def list_for_scan(self, scan_id: UUID, *, limit: int = 200) -> list[Observation]:
        """A scan's observations, oldest first (ids are v7, so id order is insert order)."""
        result = await self._session.execute(
            self._scoped()
            .where(Observation.scan_id == scan_id)
            .order_by(Observation.id)
            .limit(limit)
        )
        return list(result.scalars())

    async def list_for_target(self, target_id: UUID, *, limit: int = 200) -> list[Observation]:
        result = await self._session.execute(
            self._scoped()
            .where(Observation.target_id == target_id)
            .order_by(Observation.id.desc())
            .limit(limit)
        )
        return list(result.scalars())

    async def count_for_scan(self, scan_id: UUID) -> int:
        return await self.count(Observation.scan_id == scan_id)

    def add_all(self, observations: Sequence[Observation]) -> None:
        """Stamp the tenant on each and stage them; the caller's transaction commits."""
        for observation in observations:
            self.add(observation)
