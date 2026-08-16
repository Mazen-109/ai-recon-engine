"""T099 — reads over `target_exclusions`, at both levels a scope can be narrowed from.

Two things are deliberately **not** here.

Containment is not: `network >>= candidate` is `repositories/resolution.py`'s and ruling
D7's, and a second copy written against this table would be the RLS-filtered version that
scans the tenant's whole exclusion set while reading identically (T017's finding). What
lives here is everything that is answered by equality — the ancestry lookup, the two list
endpoints, the counts a list row displays, and the duplicate check.

The *decision* is not either. This returns rows; whether a row makes a candidate
ineligible is `services/targets/eligibility.py`, one step above.

The one method the resolver calls, :meth:`find_by_ancestry`, is organization-wide rather
than target-scoped, and that is FR-013 rather than an optimization: precedence is
evaluated over the organization, so a host excluded under target A must be found while
resolving a candidate that matched target B.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, func, select

from src.models.target import TargetKind
from src.models.target_exclusion import TargetExclusion
from src.repositories.base import TenantRepository


class ExclusionRepository(TenantRepository[TargetExclusion]):
    model = TargetExclusion

    async def for_target(self, target_id: UUID) -> list[TargetExclusion]:
        """One target's exclusions, in a stable order for display (FR-015)."""
        return await self._owned(TargetExclusion.target_id == target_id)

    async def for_grant(self, grant_id: UUID) -> list[TargetExclusion]:
        """One grant's published out-of-scope list (FR-043)."""
        return await self._owned(TargetExclusion.grant_id == grant_id)

    async def counts_for_targets(self, target_ids: Sequence[UUID]) -> dict[UUID, int]:
        """How many exclusions each target carries, for the list row's `exclusion_count`.

        Batched for the reason `GrantRepository.get_many` gives: FR-015 puts the count on
        every row, and a count per row is the N+1 that turns a list into a timeout — and
        inside async SQLAlchemy a lazy load is a `MissingGreenlet` crash rather than a
        slow query.

        Grant-level exclusions are **not** counted here. They narrow the same
        organization, but they are not *this target's* exclusions, and a count that mixed
        the two would send a user to a detail screen that does not list what it promised.
        """
        if not target_ids:
            return {}
        rows = await self._session.execute(
            select(TargetExclusion.target_id, func.count())
            .where(TargetExclusion.organization_id == self.organization_id)
            .where(TargetExclusion.target_id.in_(list(target_ids)))
            .group_by(TargetExclusion.target_id)
        )
        return {row[0]: int(row[1]) for row in rows}

    async def find_by_ancestry(self, ancestors: Sequence[str]) -> list[TargetExclusion]:
        """Domain exclusions matching the candidate or any name above it (step 2).

        **An exclusion inherits downwards exactly as an inclusion does.** Excluding
        `legacy.example.com` covers `db.legacy.example.com`, because the alternative makes
        the narrowing defeatable by naming a deeper host — the same defeat FR-013's
        organization-wide precedence closes from the other direction.

        The ancestor set is `validation.ancestor_domains`, so it stops before the public
        suffix and the `IN` list is short. `texteq` is leakproof, which is why this one
        indexes normally under RLS while containment cannot (data-model.md).

        **Ordered most specific first** so the deciding row is the nearest exclusion; the
        answer is the same either way, but `matched_target_id` names the target a user
        would go and look at.
        """
        if not ancestors:
            return []
        stmt = (
            self._scoped()
            .where(TargetExclusion.kind == TargetKind.DOMAIN)
            .where(TargetExclusion.normalized_value.in_(list(ancestors)))
            .order_by(
                func.length(TargetExclusion.normalized_value).desc(),
                TargetExclusion.created_at,
                TargetExclusion.id,
            )
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_duplicate(
        self,
        *,
        target_id: UUID | None,
        grant_id: UUID | None,
        kind: TargetKind,
        value: str,
    ) -> TargetExclusion | None:
        """The collision `ux_exclusions_target_value` / `_grant_value` would see.

        Advisory, like every other duplicate check in this service: the index arbitrates
        under concurrency and the caller catches its verdict. Checking without catching
        would surface an integrity error as a 500 on a request the user was told about.
        """
        column = (
            TargetExclusion.normalized_value
            if kind is TargetKind.DOMAIN
            else TargetExclusion.network
        )
        owner = (
            TargetExclusion.target_id == target_id
            if target_id is not None
            else TargetExclusion.grant_id == grant_id
        )
        stmt = (
            self._scoped().where(owner).where(TargetExclusion.kind == kind).where(column == value)
        )
        return (await self._session.execute(stmt)).scalars().first()

    async def _owned(self, owner: ColumnElement[bool]) -> list[TargetExclusion]:
        stmt = self._scoped().where(owner).order_by(TargetExclusion.created_at, TargetExclusion.id)
        return list((await self._session.execute(stmt)).scalars().all())
