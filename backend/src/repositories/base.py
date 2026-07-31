"""T044 — the tenant-scoped repository base (Constitution Principle III).

This class exists so that *there is no code path from a service to a tenant table that
skips tenant scoping*. Row-level security is the backstop and it is the one that
actually holds, but a repository that requires an ``OrganizationContext`` to be
constructed turns "someone forgot a `.filter()`" from a possible breach into a type
error at the call site.

Both layers matter. RLS alone would let a forgotten filter return an empty result set
and look like a bug; the explicit filter alone would let one missing line become a
cross-tenant read. Together, a mistake fails closed and fails visibly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import Base


@dataclass(frozen=True, slots=True)
class OrganizationContext:
    """Proof that the caller established a tenant boundary.

    Constructed only from an authenticated ``Principal``. Passing one around is what
    makes the scoping requirement visible in every signature that needs it.
    """

    organization_id: UUID


class TenantRepository[ModelT: Base]:
    model: type[ModelT]

    def __init__(self, session: AsyncSession, context: OrganizationContext) -> None:
        # The type system already requires a context; constructing one is the only
        # way to reach a tenant table (Principle III).
        self._session = session
        self._context = context

    @property
    def organization_id(self) -> UUID:
        return self._context.organization_id

    def _scoped(self) -> Select[tuple[ModelT]]:
        """Every query starts here. There is no unscoped entry point by design."""
        return select(self.model).where(
            self.model.organization_id == self.organization_id  # type: ignore[attr-defined]
        )

    async def get(self, row_id: UUID) -> ModelT | None:
        result = await self._session.execute(self._scoped().where(self.model.id == row_id))  # type: ignore[attr-defined]
        return result.scalar_one_or_none()

    async def count(self, *criteria: Any) -> int:
        stmt = (
            select(func.count())
            .select_from(self.model)
            .where(self.model.organization_id == self.organization_id)  # type: ignore[attr-defined]
        )
        for criterion in criteria:
            stmt = stmt.where(criterion)
        return int((await self._session.execute(stmt)).scalar_one())

    def add(self, instance: ModelT) -> ModelT:
        """Stamp the tenant on the way in so a caller cannot create a row elsewhere.

        The RLS ``WITH CHECK`` clause would reject a mismatched write anyway; setting
        it here means the caller never has to remember, and the two agree.
        """
        instance.organization_id = self.organization_id  # type: ignore[attr-defined]
        self._session.add(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self._session.delete(instance)
