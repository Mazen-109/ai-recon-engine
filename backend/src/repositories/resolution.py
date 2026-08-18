"""D7 — the one place containment SQL is written.

Every containment and label question the resolver asks goes through migration `0009`'s
`SECURITY DEFINER` functions, and every call to those functions goes through here. That
is deliberate: a `SECURITY DEFINER` boundary is only as narrow as the number of places
that can reach it, and a second copy of `network >>= …` written directly against
`targets` would silently be the slow, RLS-filtered version again (T017's finding) while
looking identical to a reader.

**This is not the eligibility resolver.** It returns matches, not decisions. Whether a
match makes a candidate scannable — the denylist, exclusion precedence, grant scope,
project archival, the fail-closed default — is `services/targets/eligibility.py` (T029)
and its `Decision` shape. What lives here is the data access those rules need, with the
tenant boundary made explicit in every signature the way `TenantRepository` does for
ordinary CRUD.

The denylist guard below is the one exception, and it is a precondition rather than a
policy: reserved space can never be eligible under any basis, so the privileged path
must not be asked about it at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.repositories.base import OrganizationContext
from src.services.targets.denylist import (
    DenylistEntry,
    containing_entry,
    entry_for_address,
    overlapping_entry,
)

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network


class DenylistedCandidateError(Exception):
    """Raised rather than answered: the caller asked about reserved space.

    `contracts/eligibility.md` puts the denylist at step 1, before any tenant data is
    read, so that the answer for `127.0.0.1` cannot depend on what a tenant stored. This
    guard enforces the *ordering* at the boundary; the refusal reason a user sees is
    still produced by the eligibility resolver, from `entry.rule`.
    """

    def __init__(self, entry: DenylistEntry) -> None:
        super().__init__(f"candidate is in reserved space: {entry.rule}")
        self.entry = entry


@dataclass(frozen=True, slots=True)
class TargetMatch:
    """A stored target whose address or range contains the candidate."""

    target_id: UUID
    project_id: UUID
    kind: str
    status: str
    authorization_grant_id: UUID | None


@dataclass(frozen=True, slots=True)
class GrantScopeMatch:
    """A scope entry of a **live** grant containing the candidate.

    Expired and revoked grants are filtered inside the function, so a match here is
    always a basis that is currently in force (FR-041).
    """

    grant_id: UUID
    scope_entry_id: UUID


@dataclass(frozen=True, slots=True)
class ExclusionMatch:
    """A target-level or grant-level exclusion containing the candidate.

    Exactly one of `target_id` / `grant_id` is set, by `ck_exclusions_one_owner`. Neither
    level outranks the other — FR-013 is absolute and organization-wide — so both arrive
    in one result set.
    """

    exclusion_id: UUID
    target_id: UUID | None
    grant_id: UUID | None


_TARGET_MATCHES = text(
    "SELECT target_id, project_id, kind, status, authorization_grant_id"
    "  FROM public.resolve_target_matches(CAST(:org AS uuid), CAST(:candidate AS inet))"
)
_GRANT_SCOPE_MATCHES = text(
    "SELECT grant_id, scope_entry_id"
    "  FROM public.resolve_grant_scope_matches(CAST(:org AS uuid), CAST(:candidate AS inet))"
)
_EXCLUSION_MATCHES = text(
    "SELECT exclusion_id, target_id, grant_id"
    "  FROM public.resolve_exclusion_matches(CAST(:org AS uuid), CAST(:candidate AS inet))"
)
_LABELLED_TARGETS = text(
    "SELECT target_id FROM public.resolve_labelled_target_ids("
    " CAST(:org AS uuid), CAST(:project AS uuid), CAST(:labels AS character varying[]))"
)


class ResolutionRepository:
    """Containment lookups for one organization, through the D7 boundary.

    Takes an `OrganizationContext` for the same reason `TenantRepository` does — the
    scoping requirement is visible in the constructor rather than remembered at each call
    site — and passes its id to every function. The session must already carry the tenant
    context: the functions compare the argument against it and return nothing if they
    disagree, so an unbound session resolves to empty rather than to everything.
    """

    def __init__(self, session: AsyncSession, context: OrganizationContext) -> None:
        self._session = session
        self._context = context

    @property
    def organization_id(self) -> UUID:
        return self._context.organization_id

    async def targets_containing(self, candidate: IPAddress | IPNetwork) -> list[TargetMatch]:
        """Targets whose `address` or `network` contains `candidate` (FR-005, T120).

        **`>>=` — contains or equals — and the narrower operator is the right one here.**
        This answers an *inclusion* question, so a stored `/24` authorizes a candidate
        only if it covers the whole of it. `exclusions_containing` asks `&&` for the
        opposite reason, and migration `0011` exists because the two were once the same
        function; the docstring there has the argument.

        Takes a network as well as an address from T120, which is the caller the note
        below waited for. The two shapes ask genuinely different questions: an address
        candidate is "is this host in something I may scan", a network candidate is "may I
        sweep this whole block", and `>>=` answers both without a second operator because
        an address is a `/32` that contains only itself.

        **This subsumes the exact-match lookup it replaced.** `t.address >>= candidate` is
        equality for a host address, and a stored range equal to a range candidate
        contains it — so wiring containment in did not add a second query beside the old
        one, it deleted the old one. Retired rows are still returned: the function filters
        by tenant, never by status, so step 5 can answer `target_retired` rather than
        `no_matching_target`.
        """
        self._refuse_denylisted(candidate)
        rows = await self._session.execute(
            _TARGET_MATCHES, {"org": self.organization_id, "candidate": str(candidate)}
        )
        return [
            TargetMatch(
                target_id=row[0],
                project_id=row[1],
                kind=str(row[2]),
                status=str(row[3]),
                authorization_grant_id=row[4],
            )
            for row in rows
        ]

    async def grant_scope_containing(
        self, candidate: IPAddress | IPNetwork
    ) -> list[GrantScopeMatch]:
        """Scope entries of live grants that contain `candidate` (FR-042).

        **The only one of these that takes a network as well as an address**, and the
        asymmetry is deliberate rather than an oversight in the other three. A program
        publishes a netblock as its scope and a tenant enters that same netblock as a
        range target, so the question "is this range inside the declared scope" is asked
        on every attach and on every resolve of a range candidate. `>>=` is "contains or
        equals", so the identical-block case answers yes without a second operator.

        It stopped being the only one at T120, which gave `targets_containing` the caller
        this note was waiting for. `targets_with_labels` never takes either — a label is
        not an address.
        """
        self._refuse_denylisted(candidate)
        rows = await self._session.execute(
            _GRANT_SCOPE_MATCHES, {"org": self.organization_id, "candidate": str(candidate)}
        )
        return [GrantScopeMatch(grant_id=row[0], scope_entry_id=row[1]) for row in rows]

    async def exclusions_containing(self, candidate: IPAddress | IPNetwork) -> list[ExclusionMatch]:
        """Exclusions at either level that **overlap** `candidate` (FR-013, FR-043).

        The name is kept from `0009` and the method is still the exclusion lookup, but
        migration `0011` widened the operator behind it from `>>=` to `&&`, so the
        docstring has to say overlap or it would describe the wrong answer for a range.
        The two agree exactly for an address; they differ where the candidate is itself a
        network, and there the wider one is the fail-closed one — a `/16` with a carved-out
        `/24` inside it must not resolve eligible.

        Takes a network as well as an address for that reason, which makes it the second
        of these to do so. `targets_containing` stays address-only until T120 gives it a
        caller: it answers an *inclusion* question, where full containment is the correct
        and narrower test.
        """
        self._refuse_denylisted(candidate)
        rows = await self._session.execute(
            _EXCLUSION_MATCHES, {"org": self.organization_id, "candidate": str(candidate)}
        )
        return [
            ExclusionMatch(exclusion_id=row[0], target_id=row[1], grant_id=row[2]) for row in rows
        ]

    async def targets_with_labels(self, project_id: UUID, labels: list[str]) -> list[UUID]:
        """Targets in `project_id` carrying **every** label given (FR-037).

        Containment, not intersection: two labels means the target has both. No denylist
        guard — a label is not an address, and nothing here reaches the network.
        """
        rows = await self._session.execute(
            _LABELLED_TARGETS,
            {"org": self.organization_id, "project": project_id, "labels": labels},
        )
        return [row[0] for row in rows]

    def _refuse_denylisted(self, candidate: IPAddress | IPNetwork) -> None:
        """The precondition, for whichever of the two shapes arrived.

        A network is checked for *overlap* as well as containment, which is the same
        pairing `services/targets/validation.py` uses and exists for the same measured
        reason: `203.0.112.0/23` carries globally-routable flags and contains the whole
        of TEST-NET-3, so a check that only asked whether the block sits inside reserved
        space would let it through (research R3).
        """
        if isinstance(candidate, IPv4Network | IPv6Network):
            entry = containing_entry(candidate) or overlapping_entry(candidate)
        else:
            entry = entry_for_address(candidate)
        if entry is not None:
            raise DenylistedCandidateError(entry)
