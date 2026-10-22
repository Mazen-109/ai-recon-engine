"""T026 — target data access, tenant-scoped by construction.

Every query starts from `TenantRepository._scoped()`, so there is no path to a target row
that does not carry the organization predicate. RLS is still the backstop; this layer is
what makes the requirement visible in the signature (Principle III).

The list query landed at T053, with the label filter at T053a. Everything else here is what
the schema needed before any user story ran: reading a target, deciding whether one already
exists, and removing one.

A `count_by_status` was written here first, mirroring the one `ProjectRepository` has, and
then removed: it had no caller, and an unexercised method reads as a supported operation to
the next caller. It came back at T126 with one — the `targets_by_status` gauge.

**Containment lookups are not here either, and that is a rule rather than an omission.**
Anything asking "which targets contain this candidate" goes through `ResolutionRepository`
in `repositories/resolution.py`, which reaches migration `0009`'s `SECURITY DEFINER`
functions. A containment query written against `targets` directly is the version that
scans the tenant's whole inventory for the application role — see ruling D7.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, literal, select, tuple_
from sqlalchemy.engine import CursorResult

from src.models.derived_target import DerivedTarget
from src.models.target import Target, TargetKind, TargetStatus
from src.repositories.base import TenantRepository


def index_value() -> ColumnElement[str]:
    """The value expression `ux_targets_project_value` is built on.

    Spelled to match migration `0008` character for character —
    `COALESCE(normalized_value, host(address), text(network))` — for the reason
    `normalize_name` gives in `repositories/project.py`, and with sharper consequences
    here. If this drifts from the index, the application decides a target is new, the
    insert hits the index, and the user is told a value they were just offered is a
    duplicate — reported as a 500 on an operation that had already been accepted.

    One column holds a value per kind (`ck_targets_kind_value_consistent`), so exactly one
    branch of the COALESCE is non-null on any row and the expression is total.
    """
    return func.coalesce(
        Target.normalized_value,
        func.host(Target.address),
        func.text(Target.network),
    )


def canonical_value(kind: TargetKind, *, normalized: Any, address: Any, network: Any) -> str:
    """The Python side of the same expression, for comparing against a stored row.

    The three forms have to agree with what PostgreSQL produces, and they do for a reason
    worth stating rather than trusting: `host(inet)` renders an address without its
    prefix, which is `str(ip_address)`; `text(cidr)` renders `network/prefix`, which is
    `str(ip_network)`. Both are already the forms the validation core produces, so the
    correspondence holds — and `test_target_repository.py` asserts it against the database
    rather than leaving it as this paragraph.

    **The arguments are typed `Any` and coerced, which is not laziness.** A `Target` read
    back from the database carries `IPv4Network`/`IPv4Address` objects in those columns —
    asyncpg maps `inet` and `cidr` to `ipaddress` types regardless of what the model
    annotates — while the same fields hold plain strings on a row this process just built.
    Both spellings reach this function, and `str()` renders them identically, so coercing
    here is what stops the caller having to know which side of a flush it is on.
    """
    value = {
        TargetKind.DOMAIN: normalized,
        TargetKind.ADDRESS: address,
        TargetKind.RANGE: network,
    }[kind]
    if value is None:
        msg = f"a {kind.value} target carries no value for the uniqueness comparison"
        raise ValueError(msg)
    return str(value)


def sort_key(target: Target, sort: str) -> str:
    """The cursor key for a row `list_page` returned.

    Beside the query rather than at the boundary, and deliberately spelled through
    `canonical_value` — the same expression the `value` ordering sorts by. The two halves
    of a cursor comparison living in different modules is how a sort key and the position
    that describes it drift apart, and the drift is invisible: paging still works, it just
    compares the wrong column and skips a row at each boundary.
    """
    if sort == "value":
        return canonical_value(
            target.kind,
            normalized=target.normalized_value,
            address=target.address,
            network=target.network,
        )
    return target.created_at.isoformat()


class TargetRepository(TenantRepository[Target]):
    model = Target

    async def get_live(self, target_id: UUID) -> Target | None:
        """A target that has not been retired.

        The counterpart of `ProjectRepository.get_active`. Retirement is reversible, so
        this returns `None` rather than raising: a retired target still exists, is still
        readable by the detail endpoint, and is restorable — it is only absent from the
        operations that act on live targets.
        """
        row = await self.get(target_id)
        return row if row is not None and not row.is_retired else None

    async def find_duplicate(
        self,
        *,
        project_id: UUID,
        kind: TargetKind,
        value: str,
        exclude_id: UUID | None = None,
    ) -> Target | None:
        """Locate the collision the unique index would see (FR-006).

        Checked in the application as well as the database so the common case returns a
        clean 409 rather than an integrity error — the same division `projects` makes,
        with the database remaining the arbiter under concurrency.

        **Scoped to the project, and retired rows are excluded**, because both are
        properties of the index rather than of this method: FR-006 is per-project and the
        spec permits the same value in two projects, and FR-033 frees the value on
        retirement. Adding an organization-wide check here would refuse writes the
        database accepts, which is the same defect as missing one, pointing the other way.
        """
        stmt = (
            self._scoped()
            .where(Target.project_id == project_id)
            .where(Target.kind == kind)
            .where(index_value() == value)
            .where(Target.status != TargetStatus.RETIRED)
        )
        if exclude_id is not None:
            stmt = stmt.where(Target.id != exclude_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def find_by_ids(self, target_ids: Sequence[UUID]) -> list[Target]:
        """T120 — the rows behind a containment match, in one query.

        **This replaced `find_by_value`, which T120 made unreachable.** That method was
        resolver step 3's exact-match lookup for addresses and ranges from T036 until this
        phase; `>>=` is equality for a host address and contains-or-equals for a block, so
        `ResolutionRepository.targets_containing` answers everything it answered and more.
        Two ways to perform step 3 would be two chances to disagree about what a match is,
        on the one query whose answer decides whether traffic is authorized — the argument
        `require_version` makes about conflict detection, applied to matching.

        The property it documented survives the deletion and is worth restating, because
        it is the non-obvious one: **retired rows come back deliberately**. The contract
        matches at step 3 and refuses at step 5, so a retired target is a match carrying a
        reason (`target_retired`) rather than an absence — filtering it out here would
        answer `no_matching_target`, which claims the organization never named the host at
        all. Nothing below filters by status, and that is not an omission.

        Organization-wide rather than per-project, for the reason the old method gave:
        uniqueness is a per-project rule, but eligibility asks whether *this organization*
        may scan a host, and two of its projects may legitimately both name it.

        `ResolutionRepository` answers containment through the `SECURITY DEFINER`
        boundary and returns ids with a handful of columns, which is the right shape for
        that boundary: widening the function's return type to everything the resolver
        might one day read would put the whole `targets` row behind a privileged path.
        The resolver needs the full row — `has_current_verification` compares two
        timestamps, `is_retired` reads a status — so it re-reads them here, through
        ordinary RLS, where the tenant boundary is the database's rather than an
        argument's.

        **Empty in, empty out, without a query.** `WHERE id IN ()` is legal SQL and a
        wasted round trip on the commonest path there is: most candidates match nothing.

        Ordering is the caller's, not this method's, and deliberately so — the resolver
        orders by containment specificity, which is a fact about the *candidate* and
        cannot be expressed as an ORDER BY over these rows alone.
        """
        if not target_ids:
            return []
        stmt = self._scoped().where(Target.id.in_(list(target_ids)))
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_by_ancestry(self, ancestors: Sequence[str]) -> list[Target]:
        """T073 — domain targets matching any name above the candidate (ruling D1).

        The set comes from `validation.ancestor_domains`, which stops before the public
        suffix, so the `IN` list is short and never contains a name nobody can own. One
        indexed lookup against `ix_targets_org_normalized` rather than a query per label:
        ten round trips to answer one question would be the cost paid on every dispatch.

        **Ordered most specific first**, and that ordering is load-bearing rather than
        cosmetic. A tenant can hold both `example.com` and `admin.example.com`, and the
        answer must be decided by the nearer one — otherwise verifying an apex would let
        it speak for a subdomain that was separately entered and separately unverified.
        `length` descending is a proxy for depth that cannot disagree with it here: every
        member of the set is a suffix of the candidate, so a longer one has strictly more
        labels.
        """
        if not ancestors:
            return []
        stmt = (
            self._scoped()
            .where(Target.kind == TargetKind.DOMAIN)
            .where(Target.normalized_value.in_(list(ancestors)))
            .order_by(func.length(Target.normalized_value).desc(), Target.created_at, Target.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_derived_parents(self, normalized: str) -> list[Target]:
        """T073a — the targets a discovered host hangs off (FR-010, FR-011).

        A derived row carries no authorization of its own, so this returns its *parents*
        and the resolver answers from them. Everything that makes a parent ineligible —
        unverification, retirement, deletion, exclusion, project archival — therefore
        reaches the derived host through the same code that decides the parent, with no
        second copy of the rules to keep in step. `ON DELETE CASCADE` closes the one case
        code cannot: a deleted parent takes its derived rows with it.

        **Nothing in Spec 003 writes to `derived_targets`** (plan Gate I, T124), so this
        path is exercised by fixture-inserted rows alone. That is the point of defining
        the storage now: Spec 006 arrives to a resolver that already answers for hosts
        nobody entered, rather than to one that has to be reshaped first.
        """
        stmt = (
            self._scoped()
            .join(DerivedTarget, DerivedTarget.parent_target_id == Target.id)
            .where(DerivedTarget.organization_id == self.organization_id)
            .where(DerivedTarget.normalized_value == normalized)
            .order_by(Target.created_at, Target.id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_page(
        self,
        *,
        project_id: UUID,
        statuses: Sequence[TargetStatus] | None = None,
        kind: TargetKind | None = None,
        label: str | None = None,
        sort: str = "created_at",
        order: str = "desc",
        limit: int = 25,
        cursor_key: str | datetime | None = None,
        cursor_id: UUID | None = None,
    ) -> list[Target]:
        """T053 — one page of a project's targets, ordered totally (FR-016, FR-017).

        **The ordering is always a pair**, `(sort key, id)`, and the cursor is a row-value
        comparison against that same pair. Ordering on the key alone is not total: two
        targets created in the same transaction share `created_at` to the microsecond, and
        a page boundary falling between them repeats or skips a row. The tiebreak is what
        makes the comparison and the ordering describe the same sequence — drop it and
        FR-017's guarantee is gone with nothing failing.

        **Absent `statuses` means every status except `retired`** (FR-031). Expressed here
        rather than as a second `include_retired` parameter, because two parameters
        competing for one meaning is how a caller ends up asking for retired rows *and*
        excluding them.

        The `label` filter is array containment against `targets.labels`, which is what
        `gin_targets_labels` answers; no btree can. It is never matched across
        organizations — the query is already org- and project-scoped and RLS backstops it,
        which is the whole of what "labels are organization-scoped" (FR-037) means now that
        they are a column rather than a table.
        """
        stmt = self._scoped().where(Target.project_id == project_id)

        if statuses:
            stmt = stmt.where(Target.status.in_(statuses))
        else:
            stmt = stmt.where(Target.status != TargetStatus.RETIRED)
        if kind is not None:
            stmt = stmt.where(Target.kind == kind)
        if label is not None:
            # `contains` emits `labels @> ARRAY[:label]` — exact membership, index-backed.
            # An `ILIKE` over `array_to_string` would match `prod` inside `production` and
            # lose the index in the same edit.
            stmt = stmt.where(Target.labels.contains([label]))

        sort_column = index_value() if sort == "value" else Target.created_at
        descending = order != "asc"

        if cursor_key is not None and cursor_id is not None:
            # A row-value comparison rather than two ANDed predicates: `tuple_()` emits
            # `(key, id) < (:key, :id)`, which is exactly the ordering below. The
            # equivalent `key < :key OR (key = :key AND id < :id)` hides that
            # correspondence, and is the form people get subtly wrong when a third sort
            # key arrives.
            position = tuple_(sort_column, Target.id)
            bound = tuple_(literal(cursor_key), literal(cursor_id))
            stmt = stmt.where(position < bound if descending else position > bound)

        ordering = (
            (sort_column.desc(), Target.id.desc())
            if descending
            else (sort_column.asc(), Target.id.asc())
        )
        stmt = stmt.order_by(*ordering).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_by_status(self) -> dict[str, int]:
        """The organization's inventory by status, for the `targets_by_status` gauge."""
        stmt = (
            select(Target.status, func.count())
            .where(Target.organization_id == self.organization_id)
            .group_by(Target.status)
        )
        rows = (await self._session.execute(stmt)).all()
        return {TargetStatus(status).value: int(count) for status, count in rows}

    async def delete_if_present(self, target_id: UUID) -> bool:
        """Delete by id, reporting whether this call was the one that removed it.

        Still tenant-scoped: the predicate carries `organization_id` and RLS backs it.
        The boolean lets the caller tell "I deleted it" from "it was already gone", which
        two concurrent tabs need and an ORM delete cannot express.

        Deleting a target with an attached grant is permitted — `ON DELETE RESTRICT` runs
        the other way, protecting the *grant* from disappearing under a target that stands
        on it. The attestation and any exclusions, challenges, attempts and derived hosts
        cascade; the audit entry is what survives (FR-022).
        """
        result = cast(
            "CursorResult[Any]",
            await self._session.execute(
                delete(Target).where(
                    Target.id == target_id,
                    Target.organization_id == self.organization_id,
                )
            ),
        )
        return bool(result.rowcount)
