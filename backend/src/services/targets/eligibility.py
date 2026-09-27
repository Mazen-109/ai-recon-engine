"""T029, T073 — the eligibility answer. **One rule here can now say yes.**

`contracts/eligibility.md` is what this file implements, and that contract was written
before either of its callers existed. T029 landed the **shape** and the **order**: the
`Decision` Spec 004's dispatcher records per send, the evaluation sequence the contract
fixes, and the fail-closed default. Each user story then enables one rule — T036 (exact
match, and the FR-046 refusal that goes with it), T073 (verified domains and D1
inheritance), T089 (grants), T101 (exclusions), T113 (retirement and project archival),
T120 (range containment).

**T113 closed a hole rather than adding a rule, and it is worth naming.** Step 3's lookup
returns retired rows deliberately, so that a retired target answers `target_retired`
rather than `no_matching_target` — those are different facts. But step 5 did not exist
yet, and step 4 returns on the first authorization it finds, so from T073 until now a
**retired target holding a current proof authorized traffic**. The row said `retired`,
the list hid it, `scan_eligible` on the row said false, and the resolver — the only one
of the four that Spec 004 will consult — said yes. Every part of the system that a user
can see agreed with the user; the part nothing renders did not.

**Stubbing to deny is what keeps the stories independent.** A rule that has not shipped
makes its own path unreachable, never wrong: the answer for a candidate the resolver
cannot yet reason about is the same answer it gives for a candidate nothing covers. The
alternative — enabling inclusion now and tightening it later — would ship a window in
which the resolver said yes for reasons no story had tested.

**US1 is the exception that proves the rule, and it says no too.** T036 enabled step 3's
exact match specifically so step 4 could refuse: an attested target must answer
`no_authorization_basis`, not `no_matching_target`, because "you never claimed this host"
and "you claimed it and nothing authorizes it" are different facts that a user fixes
differently. FR-046 is the MVP's central safety claim, and until something can *match*,
there is nothing for it to refuse.

**T089 adds the second basis and reads no status column either.** A grant authorizes when
it is live *now* and its declared scope covers the candidate — two conditions asked at the
instant of the question, neither of which `targets.status = 'authorized'` can answer.
Narrowing a grant's scope changes no target row at all, so a resolver that consulted the
column would keep authorizing every host the old scope used to cover.

**T073 is the first rule that authorizes anything, and it deliberately reads no status
column.** A verified domain is one whose `verified_at` is set and whose
`verification_expires_at` is still ahead — `Target.has_current_verification`, asked at the
instant of the question. `status = 'verified'` would be the obvious predicate and it is
the wrong one: nothing acts when a proof lapses, so that column is only reliably true at
the moment it was written, and a resolver reading it would authorize traffic on a proof
that expired months ago. This is the one place where the denormalized answer and the
computed one must not be allowed to agree by accident.

**Order is expressed as a sequence, not as nesting**, because the contract makes order
part of the answer: the denylist outranks everything a tenant stored, and an exclusion
outranks every inclusion path. A step added in the wrong place is the one mistake here
that produces a *wrong* authorization rather than a missing one, so the steps are a tuple
a reader can check against the contract's numbered list in one glance.

**This module never writes.** The audit record of a refusal belongs to the caller, which
is the layer that knows what it was trying to do.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from ipaddress import ip_address, ip_network
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics
from src.models.target import Target, TargetKind
from src.repositories.base import OrganizationContext
from src.repositories.exclusion import ExclusionRepository
from src.repositories.grant import GrantRepository
from src.repositories.project import ProjectRepository
from src.repositories.resolution import DenylistedCandidateError, ResolutionRepository
from src.repositories.target import TargetRepository
from src.services.targets import denylist
from src.services.targets.denylist import DenylistEntry, IPAddress, IPNetwork
from src.services.targets.validation import (
    TargetRefusedError,
    ancestor_domains,
    normalize_domain,
)

log = structlog.get_logger(__name__)


class Reason(StrEnum):
    """Why the answer is what it is — present even when it is yes (FR-029).

    Every member is a row of the table in `contracts/eligibility.md`, and
    `tests/unit/test_eligibility_contract.py` fails if the two ever disagree. A refusal
    reason that exists only in code is one a dispatcher can record and nobody can look up.
    """

    VERIFIED_DOMAIN = "verified_domain"
    GRANT_AUTHORIZED = "grant_authorized"
    EXCLUDED = "excluded"
    NO_MATCHING_TARGET = "no_matching_target"
    NO_AUTHORIZATION_BASIS = "no_authorization_basis"
    TARGET_UNVERIFIED = "target_unverified"
    GRANT_EXPIRED = "grant_expired"
    GRANT_REVOKED = "grant_revoked"
    OUTSIDE_GRANT_SCOPE = "outside_grant_scope"
    VERIFICATION_EXPIRED = "verification_expired"
    TARGET_RETIRED = "target_retired"
    PROJECT_ARCHIVED = "project_archived"
    DENYLISTED = "denylisted"
    RESOLUTION_FAILED = "resolution_failed"


class Basis(StrEnum):
    """What authorized the traffic, per Principle II v1.1.0 — never "an attestation"."""

    OWNERSHIP = "ownership"
    GRANT = "grant"


#: The only two ways to reach ``eligible: True``. Kept as data rather than as a habit of
#: writing ``eligible=True`` correctly, because :meth:`Decision.allow` consults it: the
#: ✅/❌ column of the contract's table is executable here rather than decorative.
ELIGIBLE_REASONS: frozenset[Reason] = frozenset({Reason.VERIFIED_DOMAIN, Reason.GRANT_AUTHORIZED})


@dataclass(frozen=True, slots=True)
class Decision:
    """The answer, in the shape `contracts/eligibility.md` fixes.

    Constructed through :meth:`allow` and :meth:`deny` rather than directly. The split is
    the point: `deny` **cannot express a basis**, so the failure mode FR-046 exists to
    prevent — something that is not an authorization quietly travelling as one — is not
    reachable by getting an argument wrong.
    """

    eligible: bool
    reason: Reason
    matched_target_id: UUID | None = None
    basis: Basis | None = None
    basis_grant_id: UUID | None = None

    @classmethod
    def allow(
        cls,
        reason: Reason,
        *,
        matched_target_id: UUID,
        basis: Basis,
        basis_grant_id: UUID | None = None,
    ) -> Decision:
        """Authorize, naming both the target that decided it and what authorized it.

        ``matched_target_id`` and ``basis`` are required keywords because FR-044 has to be
        answerable per dispatch: a yes that cannot say *which target* and *on what
        authority* is not reviewable, and reviewability is the whole product.
        """
        if reason not in ELIGIBLE_REASONS:
            raise ValueError(f"{reason} is a refusal reason and cannot authorize traffic")
        if basis is Basis.GRANT and basis_grant_id is None:
            raise ValueError("a grant basis must name the grant that authorized it")
        return cls(
            eligible=True,
            reason=reason,
            matched_target_id=matched_target_id,
            basis=basis,
            basis_grant_id=basis_grant_id,
        )

    @classmethod
    def deny(cls, reason: Reason, *, matched_target_id: UUID | None = None) -> Decision:
        """Refuse, optionally naming the target that decided it.

        ``matched_target_id`` is the *deciding* target — the exclusion's target when
        denied by exclusion — not merely one that happened to match.
        """
        if reason in ELIGIBLE_REASONS:
            raise ValueError(f"{reason} authorizes traffic and cannot be a refusal")
        return cls(eligible=False, reason=reason, matched_target_id=matched_target_id)


@dataclass(frozen=True, slots=True)
class Candidate:
    """A parsed candidate: exactly one of the three shapes the contract names.

    Not a stored row in either direction (rulings D1, D3, D4) — the resolver answers about
    hosts, and a host may be authorized by a target it was never entered under.
    """

    raw: str
    kind: TargetKind
    hostname: str | None = None
    address: IPAddress | None = None
    network: IPNetwork | None = None


_Step = Callable[[Candidate], Awaitable[Decision | None]]


class EligibilityResolver:
    """One organization's answer to "may we send traffic to this host?".

    Organization-scoped like every other read, and for a reason research R4 records as a
    corrected mistake: two organizations may legitimately claim the same domain, so a
    global resolver would either leak that or apply the wrong tenant's exclusions.

    Five repositories, and the split is ruling D7's. `TargetRepository`,
    `GrantRepository` and `ExclusionRepository` answer equality and ancestry — which
    target *is* this value, which grant *names* it, which exclusion sits above it — and
    `ResolutionRepository` answers containment through the `SECURITY DEFINER` boundary.
    Giving each story a repository already scoped to this tenant is what stops one of them
    reaching for a session and writing its own ``>>=``, which is the version that scans
    the tenant's whole inventory.
    """

    def __init__(self, session: AsyncSession, context: OrganizationContext) -> None:
        # The context is not kept beside the repositories, only inside them. Two copies of
        # "which tenant is this" can disagree; one cannot, and these three are the only
        # things here that will ever read a tenant table.
        self._resolution = ResolutionRepository(session, context)
        self._targets = TargetRepository(session, context)
        self._grants = GrantRepository(session, context)
        self._exclusions = ExclusionRepository(session, context)
        # T113. Step 5's other half: a target's own retirement is on the row, and its
        # project's archival is not — FR-035 suspends an inventory by changing one row
        # somewhere else, which is precisely why it cannot be read off the target.
        self._projects = ProjectRepository(session, context)

    async def resolve(self, candidate: str) -> Decision:
        """Answer for one candidate, and count the answer (T126).

        Counted here rather than at each `return` in :meth:`_decide`, so a refusal path
        added later is counted without anyone remembering to.
        """
        decision = await self._decide(candidate)
        metrics.increment(
            metrics.ELIGIBILITY_DECISIONS,
            labels={"eligible": str(decision.eligible).lower(), "reason": decision.reason.value},
        )
        return decision

    async def _decide(self, candidate: str) -> Decision:
        """Answer for one candidate. Never raises, never optimistic.

        Two failure directions arrive here and they are different facts. A candidate this
        service cannot parse is *not covered by anything* — nothing in the tenant's scope
        can match a value that is not a host. A step that fails is `resolution_failed`:
        the answer is unknown, and unknown resolves to ineligible. Reporting the second as
        the first would let a database outage enter an audit trail as "no authorization",
        which reads as a tenant fact rather than an operational one.
        """
        try:
            parsed = _parse_candidate(candidate)
        except (TargetRefusedError, ValueError) as exc:
            log.info("eligibility_candidate_not_understood", error=str(exc))
            return Decision.deny(Reason.NO_MATCHING_TARGET)

        steps: tuple[_Step, ...] = (
            self._denylist_step,  # 1 — reserved space, before any tenant data is read
            self._exclusion_step,  # 2 — organization-wide, absolute precedence
            self._inclusion_step,  # 3-5 — in scope, then authorized, then not suspended
        )
        try:
            for step in steps:
                decision = await step(parsed)
                if decision is not None:
                    return decision
        except DenylistedCandidateError as exc:
            # Unreachable while step 1 runs first, which is exactly why it is handled:
            # the repository refuses reserved space at the boundary as well, and a future
            # reordering must lose the *speed* of the early check, never the answer.
            log.warning("eligibility_denylisted_at_the_boundary", rule=exc.entry.rule)
            return Decision.deny(Reason.DENYLISTED)
        except Exception:
            log.exception("eligibility_resolution_failed", kind=parsed.kind)
            return Decision.deny(Reason.RESOLUTION_FAILED)

        return Decision.deny(Reason.NO_MATCHING_TARGET)

    async def _denylist_step(self, candidate: Candidate) -> Decision | None:
        """Step 1 — reserved and critical-infrastructure space (R2/R3).

        Non-overridable and checked before anything tenant-owned, so the answer for
        `127.0.0.1` cannot depend on what a tenant stored. Creation already refuses these
        values; this is the second line for a row that predates a rule, or for a name that
        has since started resolving into reserved space.
        """
        entry = _denylist_entry(candidate)
        if entry is None:
            return None
        log.info("eligibility_denylisted", rule=entry.rule, block=str(entry.network))
        return Decision.deny(Reason.DENYLISTED)

    async def _exclusion_step(self, candidate: Candidate) -> Decision | None:
        """Step 2 — organization-wide exclusions (T101). **The only step that can say no
        to something a later step would have said yes to.**

        Three properties, each of which has a way of being lost:

        *Organization-wide.* Both lookups are scoped to the tenant and to nothing else —
        not to the target that would otherwise include the candidate. A host excluded
        under target A and included by target B's inheritance is ineligible (FR-013),
        because the alternative lets the narrowing be undone by adding a second target.

        *Both levels, one answer.* A target's exclusion and a grant's published
        out-of-scope list arrive in one result set and neither outranks the other
        (FR-043).

        *Denial is the fail-closed direction, so it uses the wider operator.* Inclusion
        asks `>>=` — a scope authorizes a range only if it covers the whole of it —
        while exclusion asks `&&`, so a range candidate that merely *overlaps* an
        exclusion is refused. The two are identical for an address candidate, which is
        why the distinction only shows up on a range: answering yes for a `/16` because
        the excluded `/24` inside it is not the whole block would authorize traffic to
        every host the tenant carved out.

        **Neither lookup filters by the owner's state**, and that is the third property
        rather than an omission. A retired target's carve-out still denies, and so does a
        revoked or expired grant's out-of-scope list. Filtering them would mean a
        narrowing lapses on its own — scope widening by the passage of time, which is the
        one direction this system must never move by itself. Removing a carve-out is an
        act a user performs and an audit entry records; a grant expiring is not.

        The deciding row is the exclusion's target where there is one — the target a user
        would go and look at (`contracts/eligibility.md`). A grant-level exclusion names
        no target, and `matched_target_id` is honestly null rather than pointed at
        whatever happened to match.
        """
        if candidate.hostname is not None:
            rows = await self._exclusions.find_by_ancestry(ancestor_domains(candidate.hostname))
            target_ids = [row.target_id for row in rows]
        else:
            subject = candidate.address if candidate.address is not None else candidate.network
            if subject is None:  # pragma: no cover — a candidate is one of the three shapes
                return None
            matches = await self._resolution.exclusions_containing(subject)
            target_ids = [match.target_id for match in matches]
        if not target_ids:
            return None

        deciding = next((target_id for target_id in target_ids if target_id is not None), None)
        log.info("eligibility_excluded", kind=candidate.kind, matched_target_id=str(deciding))
        return Decision.deny(Reason.EXCLUDED, matched_target_id=deciding)

    async def _inclusion_step(self, candidate: Candidate) -> Decision | None:
        """Steps 3-5 — in scope, then authorized, then not suspended.

        **Step 3 reads a hostname candidate against its whole ancestry** (ruling D1,
        T073), and a discovered host against its parents (FR-010, T073a). Address
        containment is T120's. Grant scope arrived at T089 and is read in step 4 rather
        than here, which is a deliberate reading of the contract: `matched_target_id` is
        required on every `allow`, so a scope entry cannot decide an answer on its own —
        it can only supply the *basis* for a target that already matched.

        **Step 4 is where FR-046 lives.** A target that matched but carries no basis is
        `no_authorization_basis` — a materially different fact from "nothing covers this
        candidate". It is kept a separate step from step 3 rather than folded into the
        query, because *being in scope* and *being authorized* are different questions and
        collapsing them is how an attestation quietly becomes a basis.

        **Step 5 (T113) runs before step 4, not after it, and the contract's numbering is
        about precedence rather than sequence.** Written in the listed order it would be a
        rule that never fires: step 4 *returns* on the first authorization it finds, so a
        retired target holding a current proof would already have authorized the traffic
        by the time anything looked at its status. Suspended rows are removed from the
        match set instead, which is the same answer for every case the contract names and
        the correct one for the case it does not.

        Suspension is a property of the row, so it filters rather than decides: a
        candidate covered by a retired target *and* by a live one is eligible through the
        live one. The refusal is only reached when suspension is why nothing is left, and
        it names the nearest match — the row the user would go and look at.
        """
        matches = await self._matching_targets(candidate)
        if not matches:
            return None

        suspended = await self._suspensions(matches)
        live = [target for target in matches if target.id not in suspended]
        if not live:
            reason = suspended[matches[0].id]
            log.info("eligibility_suspended", reason=reason, matched_target_id=str(matches[0].id))
            return Decision.deny(reason, matched_target_id=matches[0].id)
        return await self._basis_step(candidate, live)

    async def _suspensions(self, matches: list[Target]) -> dict[UUID, Reason]:
        """Step 5 — which of these targets cannot authorize anything, and why (FR-035).

        Retirement outranks archival where a row is both, because it is the more specific
        fact and the one whose fix is nearer to hand: restoring a target is a click on the
        row in front of the user, and unarchiving a project changes the state of
        everything else inside it.

        Project statuses are fetched in one query for the whole match set — see
        `ProjectRepository.archived_ids` for why a lookup per target would be an N+1 on
        the path Spec 004 walks once per dispatch.
        """
        archived = await self._projects.archived_ids(
            [target.project_id for target in matches if not target.is_retired]
        )
        return {
            target.id: (Reason.TARGET_RETIRED if target.is_retired else Reason.PROJECT_ARCHIVED)
            for target in matches
            if target.is_retired or target.project_id in archived
        }

    async def _basis_step(self, candidate: Candidate, matches: list[Target]) -> Decision:
        """Step 4 — what authorizes this, if anything.

        Reads the matches in the order step 3 produced them, which is nearest-first, and
        takes the **first authorization it finds** rather than the first match. That
        distinction is the whole of ruling D1 in one line, and getting it wrong is worse
        than it looks: with a verified `example.com` and a separately-entered, unverified
        `admin.example.com`, deciding on the nearest row alone refuses the subdomain —
        so *entering* a host would make it less scannable than not entering it, and the
        user's fix would be to delete the target they added for clarity. Narrowing scope
        is what an exclusion is for, and an exclusion has already run two steps above
        this one.

        **T089 adds the second basis, and it is asked about the candidate rather than
        about the target.** A grant attached to `acme.com` authorizes `api.acme.com` only
        if the grant's *scope* reaches that far — so the question is "does a live grant
        cover this candidate", asked once, and the matched target's attachment is what
        decides which grant gets to answer for it. Checking the attachment alone would
        make FR-042 unenforceable after the fact: narrowing a scope changes no target row,
        and a resolver reading `authorization_grant_id` and stopping would keep
        authorizing every host the old scope used to cover.

        The refusal, when there is one, comes from the nearest match — the target the user
        would go and look at — and it is the most specific true thing available.
        `verification_expired` beats `no_authorization_basis` wherever a proof once
        existed, `grant_revoked` and `grant_expired` beat both wherever a grant is
        attached, and `outside_grant_scope` is the answer when the grant is live and
        simply does not reach this host. Each names a different next action, which is why
        the contract lists them separately rather than collapsing them into one refusal.
        """
        live_grant_ids = await self._live_scope_grant_ids(candidate)

        for target in matches:
            if target.has_current_verification:
                return Decision.allow(
                    Reason.VERIFIED_DOMAIN,
                    matched_target_id=target.id,
                    basis=Basis.OWNERSHIP,
                )
            grant_id = target.authorization_grant_id
            if grant_id is not None and grant_id in live_grant_ids:
                return Decision.allow(
                    Reason.GRANT_AUTHORIZED,
                    matched_target_id=target.id,
                    basis=Basis.GRANT,
                    basis_grant_id=grant_id,
                )

        lapsed = next((target for target in matches if target.verified_at is not None), None)
        if lapsed is not None:
            return Decision.deny(Reason.VERIFICATION_EXPIRED, matched_target_id=lapsed.id)

        attached = next(
            (target for target in matches if target.authorization_grant_id is not None), None
        )
        if attached is not None:
            return await self._refuse_grant(attached, live_grant_ids)

        # `no_authorization_basis` rather than `target_unverified`, and the contract lists
        # both. The two describe the same row — a domain nobody proved — and FR-046 is the
        # fact worth stating, because it is the one that is true of *every* kind: an
        # address target can never be verified at all (FR-026), so a reason naming
        # verification would be unanswerable advice for a third of the inventory.
        return Decision.deny(Reason.NO_AUTHORIZATION_BASIS, matched_target_id=matches[0].id)

    async def _refuse_grant(self, target: Target, live_grant_ids: set[UUID]) -> Decision:
        """Why an attached grant did not authorize this candidate (FR-041, FR-042).

        Three distinct facts, and the row is read to tell them apart because the scope
        lookup above cannot: it returns only live grants, so a grant absent from it is
        revoked, expired, or simply out of scope, and those are indistinguishable from
        the absence alone. One extra read on a refusal path buys a user the difference
        between "get the engagement reinstated", "get it renewed", and "this host was
        never in the program".
        """
        grant = await self._grants.get(target.authorization_grant_id)  # type: ignore[arg-type]
        if grant is None:
            # The row is gone under a `RESTRICT` foreign key, which is unreachable while
            # the constraint holds. Answered rather than raised: a resolver that trusted
            # an invariant would fail open the day it did not.
            log.warning("eligibility_attached_grant_missing", target_id=str(target.id))
            return Decision.deny(Reason.NO_AUTHORIZATION_BASIS, matched_target_id=target.id)
        if grant.is_revoked:
            return Decision.deny(Reason.GRANT_REVOKED, matched_target_id=target.id)
        if not grant.is_live:
            return Decision.deny(Reason.GRANT_EXPIRED, matched_target_id=target.id)
        return Decision.deny(Reason.OUTSIDE_GRANT_SCOPE, matched_target_id=target.id)

    async def _live_scope_grant_ids(self, candidate: Candidate) -> set[UUID]:
        """Every live grant whose declared scope covers this candidate.

        Two lookups because there are two shapes of scope entry, and the split is ruling
        D7's rather than a convenience. A domain is ancestry over an indexed equality —
        `texteq` is leakproof, so it indexes normally for the application role — and an
        address or range is containment through the `SECURITY DEFINER` boundary, which is
        the only place `>>=` is written.
        """
        if candidate.hostname is not None:
            return set(
                await self._grants.live_domain_scope_grant_ids(ancestor_domains(candidate.hostname))
            )
        target = candidate.address if candidate.address is not None else candidate.network
        if target is None:  # pragma: no cover — a candidate is one of the three shapes
            return set()
        return {match.grant_id for match in await self._resolution.grant_scope_containing(target)}

    async def _matching_targets(self, candidate: Candidate) -> list[Target]:
        """Step 3's sources, nearest first, stopping at the first that answers.

        **A hostname needs no separate exact-match query**, and noticing that removed one:
        `ancestor_domains` yields the candidate itself as its first element, so the
        ancestry lookup already contains the exact row and returns it first. Running both
        would be two queries producing an overlapping list that then had to be
        de-duplicated without disturbing the ordering the basis step depends on.

        Derived hosts are consulted only when nothing in the ancestry matched. A discovered
        host that is *also* a stored target is decided as a target — it has an attestation
        and a lifecycle of its own, and inheritance is the answer for hosts that have
        neither.
        """
        if candidate.hostname is not None:
            ancestry = await self._targets.find_by_ancestry(ancestor_domains(candidate.hostname))
            if ancestry:
                return ancestry
            return await self._targets.find_derived_parents(candidate.hostname)
        return await self._containment_matches(candidate)

    async def _containment_matches(self, candidate: Candidate) -> list[Target]:
        """T120 — address and range targets that *contain* this candidate, nearest first.

        **This replaced an exact-match lookup rather than joining it.** Through US1 to
        US6 the answer here was `find_by_value`, an equality test on the typed column,
        and the deferral was recorded in the suite: an address inside a stored range
        resolved `no_matching_target` while every other surface said the target existed
        and was in scope. `resolve_target_matches` asks `t.address >>= candidate` as well
        as `t.network >>= candidate`, and `>>=` is equality for a host address — so
        containment subsumes the old query exactly, and keeping both would have been two
        round trips producing an overlapping list to de-duplicate.

        **Ordered by prefix length, descending, and the ordering is load-bearing.**
        `_basis_step` walks these in order and takes the first *authorization* it finds,
        so "nearest" has to mean something. For a hostname that is the ancestry walk;
        here it is specificity, and without an explicit sort it would mean "whichever row
        the planner returned first" — an answer that is right until an index is added.
        With a `/22` carrying no basis and a `/24` inside it carrying one, an unordered
        match set decides between `no_authorization_basis` and `grant_authorized` by luck.

        `created_at` then `id` break ties, which is `find_by_value`'s ordering and is kept
        so two targets holding the identical block resolve the same way every time.

        Two queries rather than one: the D7 boundary returns ids, and the rows come back
        through ordinary RLS. `find_by_ids` says why that split is the right one.
        """
        subject = candidate.address if candidate.address is not None else candidate.network
        if subject is None:  # pragma: no cover — a candidate is one of the three shapes
            return []

        matches = await self._resolution.targets_containing(subject)
        targets = await self._targets.find_by_ids([match.target_id for match in matches])
        return sorted(
            targets, key=lambda target: (-_specificity(target), target.created_at, target.id)
        )


def _specificity(target: Target) -> int:
    """How tightly a stored row covers a candidate it matched — its prefix length.

    A host address is its family's maximum (32 or 128), which correctly ranks an exact
    address match above every range containing it. Families never mix: Postgres answers
    `>>=` false across them, so a match set is all-IPv4 or all-IPv6 and the numbers are
    always comparable.

    `-1` for a domain row, which is unreachable — this is only called on the containment
    path — and is the fail-safe direction anyway: a row with no network sorts last rather
    than silently winning the basis.
    """
    if target.network is not None:
        return ip_network(target.network).prefixlen
    if target.address is not None:
        return ip_address(target.address).max_prefixlen
    return -1


def _parse_candidate(raw: str) -> Candidate:
    """Read a candidate as a range, an address, or a hostname — in that order.

    The order is forced by the syntax rather than chosen: a `/` can only be a CIDR prefix
    here, and an all-numeric dotted quad is an address rather than a name. ``strict=True``
    on the network is deliberate — `1.1.1.5/24` is a question about a range the caller did
    not name, and silently widening it to `1.1.1.0/24` would answer about 256 hosts when
    one was asked about.
    """
    value = raw.strip()
    if not value:
        raise ValueError("empty candidate")

    if "/" in value:
        return Candidate(raw=value, kind=TargetKind.RANGE, network=ip_network(value, strict=True))

    try:
        parsed_address = ip_address(value)
    except ValueError:
        return Candidate(raw=value, kind=TargetKind.DOMAIN, hostname=normalize_domain(value))
    return Candidate(raw=value, kind=TargetKind.ADDRESS, address=parsed_address)


def _denylist_entry(candidate: Candidate) -> DenylistEntry | None:
    """The reserved block this candidate falls in, if any.

    A **hostname is not checked here, and that is not an omission**: a name has no address
    until something resolves it, and resolution belongs to dispatch time. Spec 004
    re-applies the denylist to whatever the name resolved to, which is the check that
    catches a target quietly repointed at `127.0.0.1`.

    A range is checked for *overlap* as well as containment, because FR-005's case is a
    range with clean flags that reaches into reserved space — `203.0.112.0/23` is globally
    routable by its own address and contains the whole of TEST-NET-3.
    """
    if candidate.address is not None:
        return denylist.entry_for_address(candidate.address)
    if candidate.network is not None:
        return denylist.containing_entry(candidate.network) or denylist.overlapping_entry(
            candidate.network
        )
    return None
