"""T029 — the eligibility answer, with every inclusion rule still closed.

`contracts/eligibility.md` is what this file implements, and that contract was written
before either of its callers existed. What lands now is the **shape** and the **order**:
the `Decision` Spec 004's dispatcher records per send, the evaluation sequence the
contract fixes, and the fail-closed default. Every rule that could return
``eligible: True`` is stubbed to "nothing matched", and each user story enables exactly
one of them — T073 (verified domains and D1 inheritance), T089 (grants), T101
(exclusions), T113 (project archival), T120 (range containment).

**Stubbing to deny is what keeps the stories independent.** A rule that has not shipped
makes its own path unreachable, never wrong: the answer for a candidate the resolver
cannot yet reason about is the same answer it gives for a candidate nothing covers. The
alternative — enabling inclusion now and tightening it later — would ship a window in
which the resolver said yes for reasons no story had tested.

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

from src.repositories.base import OrganizationContext
from src.repositories.resolution import DenylistedCandidateError, ResolutionRepository
from src.services.targets import denylist
from src.services.targets.denylist import DenylistEntry, IPAddress, IPNetwork
from src.services.targets.validation import TargetKind, TargetRefusedError, normalize_domain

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

    The `ResolutionRepository` is held from construction even though the stubbed steps do
    not query yet — it is the D7 boundary every containment lookup must travel through,
    and giving each story a repository already scoped to this tenant is what stops one of
    them reaching for a session and writing its own ``>>=``.
    """

    def __init__(self, session: AsyncSession, context: OrganizationContext) -> None:
        # The context is not kept beside the repository, only inside it. Two copies of
        # "which tenant is this" can disagree; one cannot, and `self._resolution` is the
        # only thing here that will ever read a tenant table.
        self._resolution = ResolutionRepository(session, context)

    async def resolve(self, candidate: str) -> Decision:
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
        """Step 2 — organization-wide exclusions. **Enabled by T101.**

        Stubbed to "nothing is excluded", which is safe only because step 3 is stubbed to
        "nothing is included": the two must be enabled in this order, or an exclusion that
        does not run yet would let an inclusion through.
        """
        return None

    async def _inclusion_step(self, candidate: Candidate) -> Decision | None:
        """Steps 3-5 — in scope, then authorized, then not suspended.

        **Enabled by T073 (verified domains, D1 inheritance), T089 (grants) and T120
        (range containment)**, each with the basis and status checks its own reasons need.
        Stubbed to "nothing matched" so the caller falls through to `no_matching_target`.

        Steps 4 and 5 arrive with the rules that need them rather than as empty bodies
        here: *being in scope* and *being authorized* are separate questions, and an empty
        step-4 that returns nothing is indistinguishable from a step-4 that approves.
        """
        return None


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
        return Candidate(raw=value, kind="range", network=ip_network(value, strict=True))

    try:
        parsed_address = ip_address(value)
    except ValueError:
        return Candidate(raw=value, kind="domain", hostname=normalize_domain(value))
    return Candidate(raw=value, kind="address", address=parsed_address)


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
