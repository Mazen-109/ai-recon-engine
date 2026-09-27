"""T068, T071, T074 — the ownership basis: issue a challenge, then judge an attempt.

This is the first thing in the product that can answer *yes* to "may we send traffic
here". Everything up to now recorded claims; a verified domain is a claim the tenant
proved, and `eligibility.py` turns it into `basis: "ownership"` on the strength of the
two rows this module writes.

**One live challenge per target, arbitrated by the database.** Two concurrent issue
requests can both pass a service check and only one can pass a unique index, so the
service guard here exists to produce a clean 409 for the ordinary case and the
`IntegrityError` catch exists because the guard cannot be trusted under concurrency —
the same division `lifecycle.py` makes for duplicate values. The index is
`ux_challenges_one_live`, and **its predicate is narrower than the rule it stands for**:
`WHERE consumed_at IS NULL AND expires_at > now()` is not creatable, because `now()` is
not immutable, so the index ignores expiry and an expired-but-unconsumed challenge holds
the slot forever. Issuance therefore retires stale rows before inserting. That is not a
tidy-up; without it, reissuing after a timeout fails with a duplicate key and the user is
locked out of the only affordance that would fix their problem.

**A refused check still writes.** FR-023 requires the refusal to perform no outbound
lookup *and* the attempt to be recorded, and those two pull against the request
transaction: the handler raises 429, which rolls back everything the request wrote,
including the record of the refusal. So the rate-limited path commits through
`durable_tenant_transaction` — the same mechanism, and the same reasoning, as a throttled
sign-in in `services/authentication.py`. A rate limit nobody can audit is a rate limit
that cannot be shown to have worked.

**The token is written to exactly two places and neither of them is a log.**
`verification_challenges.token` holds it and the response discloses it once; every other
surface is closed structurally rather than by discipline. `VerificationAttempt` has no
column it would fit in, the audit allowlist admits neither `token` nor `expected_record`
(which contains it) nor `observed_evidence` (which *is* it on a successful check), and
:func:`_redact` strips it from evidence on the way to the database — because a user who
published `recon-verify=<token>` with a trailing character produces a mismatch whose
evidence quotes the token back. That last one is the difference between a guarantee and
an argument about the far end's cooperation.

**Expiry is evaluated when the question is asked, not by a clock.** FR-024's answer lives
in `Target.has_current_verification`, so a proof that lapsed a second ago authorizes
nothing a second later, with no scheduler in the path. The stored `status` column
therefore lags — it still reads `verified` on a target whose proof is spent — and that is
a stated limitation rather than an oversight: `ck_targets_verified_at_consistent` ties
`verified_at` and `status` together, so writing the transition means writing both, which
belongs in a maintenance sweep with the grants to do it. What matters is that no path to
`eligible: true` consults the lagging column.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, RateLimitedError
from src.core import metrics
from src.core.config import get_settings
from src.core.db import durable_tenant_transaction
from src.core.ids import new_id
from src.core.rate_limit import AuthThrottle, get_throttle
from src.core.security import generate_token, utcnow
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.target import Target, TargetKind, TargetStatus
from src.models.target_verification import (
    VerificationAttempt,
    VerificationChallenge,
    VerificationMethod,
    VerificationOutcome,
)
from src.repositories.base import OrganizationContext
from src.repositories.project import ProjectRepository
from src.repositories.target import TargetRepository
from src.services.audit import AuditService
from src.services.targets import checkers
from src.services.targets.levels import publish_inventory

log = structlog.get_logger(__name__)

_NOT_A_DOMAIN = (
    "Only domain targets can be verified by ownership. An address or range reaches "
    "scan-eligibility through an authorization grant."
)
_ALREADY_LIVE = "A verification challenge is already live for this target."


@dataclass(frozen=True, slots=True)
class IssuedChallenge:
    """A challenge as the caller renders it (contract `Challenge`).

    Carries `record_name` rather than leaving the route to derive it. The route would need
    the target's hostname to do that, which is a second lookup for a value this service
    already held — and a second lookup is a second chance to render the instruction for a
    different name than the one the token was issued against.
    """

    id: UUID
    method: VerificationMethod
    expected_record: str
    record_name: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One attempt, as the caller renders it (contract `VerificationResult`).

    ``target_status`` is the status *this attempt produced*, so it is set only when this
    process performed the check. Reading a historical attempt back leaves it `None` rather
    than stamping today's status onto it: the contract calls the field "the target's status
    after this attempt", and the row does not record that — a target verified in March and
    unverified since would otherwise have every one of its past attempts claim the current
    answer, which is a fact about now presented as a fact about then.
    """

    method: VerificationMethod
    outcome: VerificationOutcome
    observed_evidence: str | None
    attempted_at: datetime
    target_status: TargetStatus | None = None


def _redact(evidence: str, token: str) -> str:
    """Remove the issued token from evidence before it is persisted.

    The far end decides what evidence contains, so "never the token" cannot be a property
    of the checkers — a TXT record holding `recon-verify=<token>-extra` fails the
    comparison and quotes the secret back as the thing that was found. One substitution at
    the single point where evidence becomes a row is what turns Principle VI's rule here
    from a convention into a fact.
    """
    return evidence.replace(token, "«token»")


class VerificationService:
    def __init__(
        self,
        session: AsyncSession,
        context: OrganizationContext,
        *,
        actor_user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
        throttle: AuthThrottle | None = None,
    ) -> None:
        self._db = session
        self._repo = TargetRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._audit = AuditService(session)
        self._organization_id = context.organization_id
        self._actor = actor_user_id
        self._ip = ip_address
        self._ua = user_agent
        self._throttle = throttle or get_throttle()

    # ── issue (T068) ──────────────────────────────────────────────────────────

    async def issue(
        self, *, project_id: UUID, target_id: UUID, method: VerificationMethod
    ) -> IssuedChallenge:
        """Mint a challenge and return the record the user must publish (FR-021)."""
        target = await self._live_domain_target(project_id=project_id, target_id=target_id)

        # Retire anything unconsumed that has already expired — see the module docstring
        # on why the index cannot do this itself.
        await self._db.execute(
            update(VerificationChallenge)
            .where(VerificationChallenge.target_id == target.id)
            .where(VerificationChallenge.consumed_at.is_(None))
            .where(VerificationChallenge.expires_at <= utcnow())
            .values(consumed_at=utcnow())
        )

        if await self._live_challenge(target.id) is not None:
            raise ConflictError(_ALREADY_LIVE, rule="challenge_already_live")

        settings = get_settings()
        issued_at = utcnow()
        token = generate_token()
        challenge = VerificationChallenge(
            id=new_id(),
            organization_id=self._organization_id,
            target_id=target.id,
            method=method,
            token=token,
            expected_record=checkers.expected_record(token),
            issued_at=issued_at,
            expires_at=issued_at + timedelta(hours=settings.verification_challenge_ttl_hours),
        )
        self._db.add(challenge)
        try:
            await self._db.flush()
        except IntegrityError as exc:
            # The concurrent issuer that passed the guard above at the same instant.
            if "ux_challenges_one_live" in str(exc.orig):
                log.info("verification_challenge_conflict_at_database")
                raise ConflictError(_ALREADY_LIVE, rule="challenge_already_live") from exc
            raise

        await self._audit.record(
            action=AuditAction.TARGET_VERIFICATION_ISSUED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"method": method.value},
        )
        return IssuedChallenge(
            id=challenge.id,
            method=method,
            expected_record=challenge.expected_record,
            record_name=checkers.record_name(method, _hostname(target)),
            expires_at=challenge.expires_at,
        )

    # ── check (T069-T071) ─────────────────────────────────────────────────────

    async def check(self, *, project_id: UUID, target_id: UUID) -> CheckResult:
        """Perform the lookup, record the attempt, and move the target (FR-022).

        **A failed proof is a successful request.** The outcome is the answer, not an
        error status: a user whose record has not propagated needs to be told which of
        four things happened, and four distinct HTTP failures would be four things a
        client has to map back into the vocabulary the contract already defines.
        """
        target = await self._live_domain_target(project_id=project_id, target_id=target_id)

        challenge = await self._live_challenge(target.id)
        if challenge is None:
            # Deliberately the same answer as an unknown target. There is nothing to
            # check, and distinguishing "no challenge" from "no such target" here would
            # be the one place in this resource that confirms an identifier.
            raise NotFoundError("There is no live verification challenge for that target.")

        allowed = await self._throttle.check_verification(
            target_id=target.id, organization_id=self._organization_id
        )
        if not allowed.allowed:
            await self._record_refusal(challenge=challenge, scope=allowed.scope)
            raise RateLimitedError(
                "Too many verification checks. Wait before checking again.",
                retry_after=allowed.retry_after_seconds,
            )

        observation = await checkers.CHECKERS[challenge.method](
            hostname=_hostname(target), token=challenge.token
        )
        evidence = observation.observed_evidence
        attempt = self._add_attempt(
            challenge=challenge,
            outcome=observation.outcome,
            evidence=None if evidence is None else _redact(evidence, challenge.token),
        )
        self._apply(target=target, challenge=challenge, outcome=observation.outcome)
        await self._db.flush()

        await self._audit_attempt(target_id=target.id, challenge=challenge, attempt=attempt)
        await publish_inventory(self._repo)
        return CheckResult(
            method=challenge.method,
            outcome=observation.outcome,
            observed_evidence=attempt.observed_evidence,
            attempted_at=attempt.attempted_at,
            target_status=target.status,
        )

    async def recent_attempts(self, target_id: UUID, *, limit: int = 5) -> list[CheckResult]:
        """The history FR-018 requires the detail view to show.

        History rather than a latest-outcome column, because "never tried" and "tried and
        failed twice" are different situations and only a table can tell them apart —
        which is the argument `data-model.md` makes for the attempts table existing at
        all.
        """
        rows = (
            await self._db.execute(
                select(VerificationAttempt)
                .where(VerificationAttempt.target_id == target_id)
                .order_by(VerificationAttempt.attempted_at.desc())
                .limit(limit)
            )
        ).scalars()
        return [
            CheckResult(
                method=row.method,
                outcome=row.outcome,
                observed_evidence=row.observed_evidence,
                attempted_at=row.attempted_at,
            )
            for row in rows
        ]

    # ── internals ─────────────────────────────────────────────────────────────

    async def _live_domain_target(self, *, project_id: UUID, target_id: UUID) -> Target:
        """Resolve the target, refusing the two things that are not 404s.

        The project is resolved first for the reason every other target operation gives:
        a project belonging to another organization must be *not found*, because a 403
        confirms the identifier is real (FR-012).

        `get_live` rather than `get`: retirement suspends the operations that act on a
        target, and issuing a challenge for a retired target would be minting a live
        secret for a row nothing can currently scan.

        The kind check is a **409, not a 404** — ruling D2 and FR-026. The target exists
        and the operation does not apply to it, and telling an address owner "not found"
        would send them looking for a target that is on their screen.
        """
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")

        target = await self._repo.get_live(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError("That target does not exist.")
        if target.kind is not TargetKind.DOMAIN:
            raise ConflictError(_NOT_A_DOMAIN, rule="verification_not_applicable")
        return target

    async def _live_challenge(self, target_id: UUID) -> VerificationChallenge | None:
        """Unconsumed **and** unexpired — the half of the rule the index cannot hold."""
        return (
            await self._db.execute(
                select(VerificationChallenge)
                .where(VerificationChallenge.target_id == target_id)
                .where(VerificationChallenge.consumed_at.is_(None))
                .where(VerificationChallenge.expires_at > utcnow())
                .order_by(VerificationChallenge.issued_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    def _add_attempt(
        self,
        *,
        challenge: VerificationChallenge,
        outcome: VerificationOutcome,
        evidence: str | None,
        session: AsyncSession | None = None,
    ) -> VerificationAttempt:
        """The attempt row. The target comes from the challenge, not from a fourth argument.

        `session` exists for one caller — the rate-limit refusal, which writes on a
        transaction that outlives the 429 it is about to raise (see `_record_refusal`).
        """
        attempt = VerificationAttempt(
            id=new_id(),
            organization_id=self._organization_id,
            target_id=challenge.target_id,
            challenge_id=challenge.id,
            method=challenge.method,
            outcome=outcome,
            observed_evidence=evidence,
            attempted_at=utcnow(),
        )
        (session or self._db).add(attempt)
        return attempt

    async def _audit_attempt(
        self, *, target_id: UUID, challenge: VerificationChallenge, attempt: VerificationAttempt
    ) -> None:
        """T074. The outcome travels in metadata; the allowlist keeps the token out."""
        await self._audit.record(
            action=AuditAction.TARGET_VERIFICATION_ATTEMPTED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            outcome=(
                AuditOutcome.SUCCESS
                if attempt.outcome is VerificationOutcome.SUCCEEDED
                else AuditOutcome.FAILURE
            ),
            resource_type="target",
            resource_id=target_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"method": challenge.method.value, "outcome": attempt.outcome.value},
        )
        log.info(
            "verification_attempted",
            target_id=str(target_id),
            method=challenge.method.value,
            outcome=attempt.outcome.value,
        )
        metrics.increment(
            metrics.VERIFICATION_ATTEMPTS,
            labels={"method": challenge.method.value, "outcome": attempt.outcome.value},
        )

    def _apply(
        self, *, target: Target, challenge: VerificationChallenge, outcome: VerificationOutcome
    ) -> None:
        """Move the target and spend the challenge (FR-022).

        A success sets `status`, `verified_at` and `verification_expires_at` together
        because `ck_targets_verified_at_consistent` requires it — the schema will not hold
        a proof whose status disagrees with it, which is also why an ownership proof on a
        grant-authorized target supersedes the grant as the basis of record rather than
        sitting quietly beside it.

        A failure sets `verification_failed`, which exists precisely so that "nobody has
        tried" stays distinguishable from "we tried and it did not work".
        """
        if outcome is VerificationOutcome.SUCCEEDED:
            verified_at = utcnow()
            target.status = TargetStatus.VERIFIED
            target.verified_at = verified_at
            target.verification_expires_at = verified_at + timedelta(
                days=get_settings().target_verification_validity_days
            )
            challenge.consumed_at = verified_at
        else:
            # The challenge stays live: a user who has not published yet must be able to
            # try again without reissuing, which is the whole shape of this flow.
            target.status = TargetStatus.VERIFICATION_FAILED
            target.verified_at = None
            target.verification_expires_at = None
        target.version += 1

    async def _record_refusal(self, *, challenge: VerificationChallenge, scope: str) -> None:
        """FR-023's audit half, in a transaction that survives the 429 above it."""
        async with durable_tenant_transaction(self._organization_id) as durable:
            self._add_attempt(
                challenge=challenge,
                outcome=VerificationOutcome.REFUSED_RATE_LIMIT,
                evidence=f"refused before any lookup ({scope} limit)",
                session=durable,
            )
            await AuditService(durable).record(
                action=AuditAction.TARGET_VERIFICATION_ATTEMPTED,
                organization_id=self._organization_id,
                actor_user_id=self._actor,
                outcome=AuditOutcome.FAILURE,
                resource_type="target",
                resource_id=challenge.target_id,
                ip_address=self._ip,
                user_agent=self._ua,
                metadata={
                    "method": challenge.method.value,
                    "outcome": VerificationOutcome.REFUSED_RATE_LIMIT.value,
                },
            )
        log.warning("verification_rate_limited", target_id=str(challenge.target_id), scope=scope)
        metrics.increment(
            metrics.VERIFICATION_ATTEMPTS,
            labels={
                "method": challenge.method.value,
                "outcome": VerificationOutcome.REFUSED_RATE_LIMIT.value,
            },
        )


def _hostname(target: Target) -> str:
    """The name to look the proof up under.

    `normalized_value` is nullable on the model because address and range targets do not
    carry one, and `ck_targets_kind_value_consistent` guarantees a domain target does.
    That makes this unreachable — which is why it raises rather than substituting `""`:
    the empty-string version issues a challenge for `_recon-verify.` and tells the user to
    publish it, turning a broken invariant into instructions that cannot work. Same
    treatment `lifecycle.get_detail` gives a target with no attestation.
    """
    if target.normalized_value is None:
        log.error("target_domain_without_normalized_value", target_id=str(target.id))
        msg = f"domain target {target.id} has no normalized value"
        raise RuntimeError(msg)
    return target.normalized_value


def discard_verification(target: Target) -> bool:
    """FR-025 — a proof is bound to the value that was proven.

    Editing a target's value discards its verification outright: the tenant proved
    control of `example.com`, and nothing about that proof says anything about the name
    they changed it to. Returning it to `unverified` rather than `verification_failed` is
    the honest state — nobody has tried to verify *this* value, and a failure would claim
    an attempt that never happened.

    **This ships before its caller.** The value edit is `PATCH /targets/{id}` (T104-T106),
    and putting the rule here now means the endpoint inherits it rather than
    re-remembering it; the alternative — write the endpoint first and add the discard when
    someone notices — is how a verified target ends up carrying a proof of a name it no
    longer holds. Returns whether anything was discarded, so the caller can include it in
    the audit entry for the edit.
    """
    if target.verified_at is None and target.status is not TargetStatus.VERIFICATION_FAILED:
        return False
    target.status = TargetStatus.UNVERIFIED
    target.verified_at = None
    target.verification_expires_at = None
    return True
