"""T010 — tenant-scoped data access for generated artifacts and bridge configs (Spec 006).

``generated_artifacts`` holds offensive payloads (US4, MSFVenom) with the authorization
basis retained on the row; ``bridge_configs`` holds the Burp proxy routing (US3). Both are
tenant tables reached only through ``TenantRepository`` (Principle III), RLS behind it.
"""

from __future__ import annotations

from uuid import UUID

from src.models.bridge_config import BridgeConfig, BridgeScope
from src.models.generated_artifact import GeneratedArtifact
from src.repositories.base import TenantRepository


class GeneratedArtifactRepository(TenantRepository[GeneratedArtifact]):
    model = GeneratedArtifact

    async def list_for_engagement(
        self, engagement_target_id: UUID, *, limit: int = 100
    ) -> list[GeneratedArtifact]:
        result = await self._session.execute(
            self._scoped()
            .where(GeneratedArtifact.engagement_target_id == engagement_target_id)
            .order_by(GeneratedArtifact.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars())

    async def recent(self, *, limit: int = 100) -> list[GeneratedArtifact]:
        result = await self._session.execute(
            self._scoped().order_by(GeneratedArtifact.created_at.desc()).limit(limit)
        )
        return list(result.scalars())


class BridgeConfigRepository(TenantRepository[BridgeConfig]):
    model = BridgeConfig

    async def tenant_default(self, kind: str) -> BridgeConfig | None:
        """The org-wide bridge for a kind (scope ``tenant_default``, ``scan_id`` null)."""
        result = await self._session.execute(
            self._scoped().where(
                BridgeConfig.scope == BridgeScope.TENANT_DEFAULT.value,
                BridgeConfig.kind == kind,
            )
        )
        return result.scalar_one_or_none()

    async def for_scan(self, scan_id: UUID, kind: str) -> BridgeConfig | None:
        """A scan-specific bridge, if one is set (scope ``scan``)."""
        result = await self._session.execute(
            self._scoped().where(
                BridgeConfig.scope == BridgeScope.SCAN.value,
                BridgeConfig.scan_id == scan_id,
                BridgeConfig.kind == kind,
            )
        )
        return result.scalar_one_or_none()

    async def effective(self, scan_id: UUID, kind: str) -> BridgeConfig | None:
        """The bridge that applies to a scan: its own if set, else the tenant default.

        An enabled scan-scoped bridge wins; a disabled one still wins (an explicit "off"
        for this scan is not the same as "fall back to the default"). Only the absence of a
        scan-scoped row falls through to the tenant default.
        """
        specific = await self.for_scan(scan_id, kind)
        if specific is not None:
            return specific
        return await self.tenant_default(kind)

    def add_bridge(self, bridge: BridgeConfig) -> BridgeConfig:
        return self.add(bridge)
