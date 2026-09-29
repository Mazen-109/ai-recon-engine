"""T084 — grant data access, tenant-scoped by construction.

The same rules `repositories/target.py` follows, with one addition that is specific to
this table: **liveness is derived, never filtered on a stored column**. There is no
`state` column to query, so the `live` filter here is the same expression
:meth:`AuthorizationGrant.state` evaluates in Python — `revoked_at IS NULL AND
effective_from <= now() AND expires_at > now()` — and migration `0009`'s
`resolve_grant_scope_matches` spells it a third time in SQL. Three copies is one more
than anyone wants; the alternative is a stored column that is only reliably true at the
instant it was written, which is the mistake `has_current_verification` exists to avoid
on `targets`.

**Domain scope matching is written here and containment is not.** Ruling D7 sends every
`>>=` question through `ResolutionRepository`, because a containment query written
against a tenant table directly is the version that scans the tenant's whole inventory
for the application role. Domain ancestry is an equality `IN` over `texteq`, which is
leakproof and therefore indexes normally — the same split `TargetRepository` already
makes between `find_by_ancestry` and the resolver functions.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, literal, select, tuple_

from src.core.security import utcnow
from src.models.authorization_grant import AuthorizationGrant, GrantScopeEntry
from src.models.target import Target, TargetKind
from src.repositories.base import TenantRepository


def live_at(moment: datetime) -> ColumnElement[bool]:
    """The SQL half of "this grant authorizes something right now" (FR-041).

    Takes the moment as an argument rather than calling `now()` inside the expression so
    that one request answers with one clock. A query using `func.now()` and a Python
    predicate using :func:`utcnow` can disagree by the width of a round trip, and the
    disagreement shows up as a grant that the list calls live and the resolver refuses.
    """
    return and_(
        AuthorizationGrant.revoked_at.is_(None),
        AuthorizationGrant.effective_from <= moment,
        AuthorizationGrant.expires_at > moment,
    )


class GrantRepository(TenantRepository[AuthorizationGrant]):
    model = AuthorizationGrant

    async def list_page(
        self,
        *,
        state: str = "live",
        limit: int = 25,
        cursor_key: datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[AuthorizationGrant]:
        """One page of grants, newest first (contract `GET /authorization-grants`).

        Organization-scoped rather than project-scoped, which is the whole reason this
        resource sits at the version root: one bug bounty program's scope routinely
        covers targets in several projects, and a grant filed under one of them would be
        invisible from the others.

        The four `state` values are a filter over derived liveness, so `expired` and
        `revoked` are spelled as the complement of `live_at` rather than as their own
        predicates — `revoked` is the one that is genuinely its own column, and the other
        two are windows.
        """
        moment = utcnow()
        stmt = self._scoped()

        if state == "live":
            stmt = stmt.where(live_at(moment))
        elif state == "revoked":
            stmt = stmt.where(AuthorizationGrant.revoked_at.is_not(None))
        elif state == "expired":
            stmt = stmt.where(
                AuthorizationGrant.revoked_at.is_(None), AuthorizationGrant.expires_at <= moment
            )

        if cursor_key is not None and cursor_id is not None:
            # A row-value comparison, matching the ordering below pair for pair — the
            # same construction and the same reason as `TargetRepository.list_page`:
            # ordering on `created_at` alone is not total, and two grants recorded in one
            # transaction share it to the microsecond.
            stmt = stmt.where(
                tuple_(AuthorizationGrant.created_at, AuthorizationGrant.id)
                < tuple_(literal(cursor_key), literal(cursor_id))
            )

        return list(
            (
                await self._session.execute(
                    stmt.order_by(
                        AuthorizationGrant.created_at.desc(), AuthorizationGrant.id.desc()
                    ).limit(limit)
                )
            )
            .scalars()
            .all()
        )

    async def soonest_live_expiry(self) -> datetime | None:
        """When the first live grant stops authorizing, for the expiry-horizon gauge."""
        stmt = (
            select(func.min(AuthorizationGrant.expires_at))
            .where(AuthorizationGrant.organization_id == self.organization_id)
            .where(live_at(utcnow()))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_many(self, grant_ids: Sequence[UUID]) -> dict[UUID, AuthorizationGrant]:
        """The grants behind a page of targets, in one query.

        FR-044 puts the grant's *name* on every list row, so rendering a page of targets
        needs the grants they are attached to. Fetched as a batch rather than per row —
        a page of 25 targets on 25 lazy loads is the N+1 that turns a list into a
        timeout, and inside async SQLAlchemy a lazy load is a `MissingGreenlet` crash
        rather than a slow query.
        """
        if not grant_ids:
            return {}
        rows = (
            await self._session.execute(
                self._scoped().where(AuthorizationGrant.id.in_(list(grant_ids)))
            )
        ).scalars()
        return {row.id: row for row in rows}

    async def scope_entries(self, grant_id: UUID) -> list[GrantScopeEntry]:
        """Everything one grant declares, in a stable order for display."""
        stmt = (
            select(GrantScopeEntry)
            .where(GrantScopeEntry.organization_id == self.organization_id)
            .where(GrantScopeEntry.grant_id == grant_id)
            .order_by(GrantScopeEntry.kind, GrantScopeEntry.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def scope_counts(self, grant_ids: Sequence[UUID]) -> dict[UUID, int]:
        """How many entries each grant declares, for the list row's `scope_count`."""
        if not grant_ids:
            return {}
        rows = await self._session.execute(
            select(GrantScopeEntry.grant_id, func.count())
            .where(GrantScopeEntry.organization_id == self.organization_id)
            .where(GrantScopeEntry.grant_id.in_(list(grant_ids)))
            .group_by(GrantScopeEntry.grant_id)
        )
        return {row[0]: int(row[1]) for row in rows}

    async def attached_target_counts(self, grant_ids: Sequence[UUID]) -> dict[UUID, int]:
        """How many targets stand on each grant.

        Read by revocation to say how many rows it is about to make ineligible, and by
        the detail view so a user can see what a revocation would cost before making one.
        """
        if not grant_ids:
            return {}
        rows = await self._session.execute(
            select(Target.authorization_grant_id, func.count())
            .where(Target.organization_id == self.organization_id)
            .where(Target.authorization_grant_id.in_(list(grant_ids)))
            .group_by(Target.authorization_grant_id)
        )
        return {row[0]: int(row[1]) for row in rows}

    async def attached_targets(self, grant_id: UUID) -> list[Target]:
        """The target rows attached to one grant.

        Amendment reads these to answer T088 — which of them fell outside a narrowed
        scope — and revocation reads them to move their status off `authorized`. Both
        operate on the whole set rather than a page, and the set is bounded by how many
        targets a tenant chose to attach to one engagement.
        """
        stmt = (
            select(Target)
            .where(Target.organization_id == self.organization_id)
            .where(Target.authorization_grant_id == grant_id)
            .order_by(Target.created_at, Target.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def domain_scope_covers(
        self, grant_id: UUID, ancestors: Sequence[str]
    ) -> GrantScopeEntry | None:
        """Whether one grant's scope names this domain or any parent of it (FR-042).

        The ancestor set is `validation.ancestor_domains`, so a scope entry of
        `example.com` covers `admin.example.com` exactly as a verified apex does — the
        consequence `contracts/eligibility.md` spells out under "grants authorize a
        scope, not a target". Stopping before the public suffix is what keeps a program
        scoped to `acme.com` from covering the rest of `.com`.
        """
        if not ancestors:
            return None
        stmt = (
            select(GrantScopeEntry)
            .where(GrantScopeEntry.organization_id == self.organization_id)
            .where(GrantScopeEntry.grant_id == grant_id)
            .where(GrantScopeEntry.kind == TargetKind.DOMAIN)
            .where(GrantScopeEntry.normalized_value.in_(list(ancestors)))
            .order_by(func.length(GrantScopeEntry.normalized_value).desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def live_domain_scope_grant_ids(self, ancestors: Sequence[str]) -> list[UUID]:
        """The **live** grants whose scope covers this domain, nearest ancestor first.

        The resolver's step-3 source for hostnames, and the counterpart of migration
        `0009`'s `resolve_grant_scope_matches` for addresses. Liveness is filtered here
        for the reason that function gives for filtering it there: FR-041 admits no grace
        period, so a revoked or expired grant must not reach a decision at all rather
        than reach one and be discarded by a caller who remembered.
        """
        if not ancestors:
            return []
        stmt = (
            select(GrantScopeEntry.grant_id)
            .join(AuthorizationGrant, AuthorizationGrant.id == GrantScopeEntry.grant_id)
            .where(GrantScopeEntry.organization_id == self.organization_id)
            .where(AuthorizationGrant.organization_id == self.organization_id)
            .where(GrantScopeEntry.kind == TargetKind.DOMAIN)
            .where(GrantScopeEntry.normalized_value.in_(list(ancestors)))
            .where(live_at(utcnow()))
            .order_by(func.length(GrantScopeEntry.normalized_value).desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())
