"""T032 — audit writes.

Two properties are non-negotiable (Constitution Principle VI, research.md R5):

* **Same transaction as the action.** An action and its audit record cannot diverge:
  a rolled-back project deletion leaves no misleading entry, and a successful one
  cannot be missing its record. The cost is that an audit failure fails the request —
  the correct direction for a security product, where an unaudited action is worse
  than a failed one.
* **Allowlisted metadata.** ``metadata`` is populated from a per-action allowlist,
  never from a request body. Anything else is a slow leak of whatever the caller
  happened to send (FR-032, SC-008).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final
from uuid import UUID

import structlog
from sqlalchemy import literal, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics
from src.core.correlation import get_correlation_id
from src.core.ids import new_id
from src.models.audit_entry import AuditAction, AuditEntry, AuditOutcome

log = structlog.get_logger(__name__)

#: Keys permitted in ``metadata``, per action. Anything not listed is dropped.
#: Deliberately small: every addition is a decision about what is safe to persist
#: forever in a table nothing can edit.
METADATA_ALLOWLIST: Final[dict[AuditAction, frozenset[str]]] = {
    AuditAction.USER_REGISTERED: frozenset({"organization_slug"}),
    AuditAction.USER_EMAIL_CONFIRMED: frozenset(),
    AuditAction.AUTH_LOGIN_SUCCEEDED: frozenset({"auth_factors"}),
    AuditAction.AUTH_LOGIN_FAILED: frozenset({"reason"}),
    AuditAction.AUTH_LOGOUT: frozenset(),
    AuditAction.AUTH_THROTTLED: frozenset({"scope", "retry_after_seconds"}),
    AuditAction.AUTH_PASSWORD_CHANGED: frozenset({"sessions_revoked"}),
    AuditAction.AUTH_PASSWORD_RESET_REQUESTED: frozenset(),
    AuditAction.AUTH_PASSWORD_RESET_COMPLETED: frozenset({"sessions_revoked"}),
    AuditAction.SESSION_REVOKED: frozenset({"reason"}),
    AuditAction.SESSION_REUSE_DETECTED: frozenset({"family_sessions_revoked"}),
    AuditAction.PROJECT_CREATED: frozenset({"project_name"}),
    AuditAction.PROJECT_RENAMED: frozenset({"previous_name", "project_name"}),
    AuditAction.PROJECT_ARCHIVED: frozenset({"project_name"}),
    AuditAction.PROJECT_RESTORED: frozenset({"project_name"}),
    AuditAction.PROJECT_DELETED: frozenset({"project_name"}),
    # ── Spec 003 (T025) ────────────────────────────────────────────────────────────
    #
    # **This is where "never the token" is enforced, and not at the call sites.** A call
    # site can be forgotten; a default-deny allowlist cannot be. Two verification keys
    # are conspicuously absent and their absence is the rule: `token` is the secret
    # itself, and **`expected_record` contains it** — it renders as
    # `recon-verify=<token>`, so a key that reads like an instruction is a key that
    # carries a credential. `observed_evidence` is out for the mirror-image reason: it is
    # whatever was found at the far end, which is the token itself on every successful
    # attempt.
    #
    # The two exclusions fail differently and deliberately. `token` is caught loudly by
    # `_FORBIDDEN_KEY_FRAGMENTS` below, because a call site naming it is a mistake worth
    # a stack trace. The other two are dropped quietly by this allowlist, because they
    # are plausible things to want in a log and the right answer is simply "not in the
    # permanent record" rather than a crash on a legitimate-looking call.
    AuditAction.TARGET_CREATED: frozenset(
        {"target_kind", "statement_version", "attested_by_user_id"}
    ),
    AuditAction.TARGET_UPDATED: frozenset({"changed_fields", "version"}),
    AuditAction.TARGET_RETIRED: frozenset({"retired_from_status"}),
    AuditAction.TARGET_RESTORED: frozenset({"restored_to_status", "basis_still_live"}),
    # The row is hard-deleted, so this entry is the only trace left — the same argument
    # `project.deleted` makes for carrying the name. The **normalized** value, not the
    # raw one: a confusable is worth displaying beside the original in the UI and is not
    # worth preserving forever in a record an incident responder reads under pressure.
    AuditAction.TARGET_DELETED: frozenset({"target_kind", "normalized_value"}),
    AuditAction.TARGET_EXCLUSION_ADDED: frozenset({"exclusion_id", "owner"}),
    AuditAction.TARGET_EXCLUSION_REMOVED: frozenset({"exclusion_id", "owner"}),
    AuditAction.TARGET_VERIFICATION_ISSUED: frozenset({"method"}),
    AuditAction.TARGET_VERIFICATION_ATTEMPTED: frozenset({"method", "outcome"}),
    # `evidence_ref` is absent: FR-040 requires the artifact to be retained, and the
    # grant row is where it is retained. Copying a storage key or a program URL into an
    # append-only table adds a second, uneditable copy of a reference that may later need
    # to be rotated or withdrawn.
    AuditAction.GRANT_RECORDED: frozenset({"grant_kind", "evidence_kind", "scope_entries"}),
    AuditAction.GRANT_AMENDED: frozenset({"changed_fields", "scope_entries"}),
    AuditAction.GRANT_REVOKED: frozenset({"grant_kind", "attached_targets"}),
    # `grant_id` rather than `authorization_grant_id`, and not only for brevity: the
    # forbidden-fragment check below matches "authorization", so the column's own name
    # would raise here. Worth knowing before someone reaches for the obvious spelling.
    AuditAction.GRANT_TARGET_ATTACHED: frozenset({"grant_id", "target_id"}),
    AuditAction.GRANT_TARGET_DETACHED: frozenset({"grant_id", "target_id", "reason"}),
    # ── Spec 004 (T019) ────────────────────────────────────────────────────────────
    #
    # The basis travels with every scan entry, not only with the creation. FR-034 as
    # clarified deletes a scan row with its target, and requires the audit entries alone
    # to say which basis authorized it — so each entry must be able to stand without
    # its scan. `originating_user_id` names the person behind an outcome the system
    # recorded (`actor_user_id` is NULL then). No target *value* appears: the target id
    # is enough to correlate, and `target.deleted` already records the normalized value
    # once, which is where the permanent record of what was scanned belongs.
    **{
        action: frozenset(
            {
                "target_id",
                "project_id",
                "basis",
                "basis_grant_id",
                "reason",
                "eligibility_reason",
                "retry_of_scan_id",
                "originating_user_id",
            }
        )
        for action in (
            AuditAction.SCAN_CREATED,
            AuditAction.SCAN_REFUSED,
            AuditAction.SCAN_CANCELLED,
            AuditAction.SCAN_RETRIED,
            AuditAction.SCAN_SUCCEEDED,
            AuditAction.SCAN_FAILED,
            AuditAction.SCAN_BLOCKED,
        )
    },
    # ── Spec 006 (T016) ────────────────────────────────────────────────────────────
    #
    # The HexStrike step's own events. They carry the same basis-bearing scan keys as the
    # Spec 004 entries — so `scan.dispatched` alone answers "which basis authorized this
    # traffic" — plus the descriptors of *what ran*: the `profile` and the run/fail counts.
    # No tool output, no target value, no payload: those live in `observations` and
    # `evidence_blobs`, not in a permanent append-only record.
    AuditAction.SCAN_DISPATCHED: frozenset(
        {
            "target_id",
            "project_id",
            "basis",
            "basis_grant_id",
            "originating_user_id",
            "profile",
            "tools_ran",
            "tools_failed",
            # US2: how many tools the intelligence layer selected to run, and how many names
            # it returned that the profile refused (outside its list — the command path
            # among them). Counts only; the tool names live in the attempt, not this record.
            "tools_selected",
            "tools_refused",
        }
    ),
    AuditAction.SCAN_EXPIRY_STOPPED: frozenset(
        {
            "target_id",
            "project_id",
            "basis",
            "basis_grant_id",
            "originating_user_id",
            "eligibility_reason",
        }
    ),
    # US3 — who set which bridge, where, and whether it is on. The upstream endpoint is
    # operator infrastructure, not a secret, but it is not recorded here: the audit says a
    # bridge was configured, not its address (that lives on `bridge_configs`).
    AuditAction.BRIDGE_CONFIGURED: frozenset(
        {
            "scope",
            "scan_id",
            "kind",
            "enabled",
        }
    ),
    # US4 — MSFVenom payload generation. The authorization basis rides on every entry for
    # the same reason it does on a scan: FR-034 requires the record to say what authorized
    # the artifact even after the artifact row is gone. `engagement_target_id` and
    # `project_id` correlate; `kind` and `payload_format` say what shape it was; `byte_size`
    # is the retained size. No payload content, no msfvenom options (an option such as LHOST
    # is operator infrastructure, but the permanent record does not need it), no target
    # value. `payload_format` rather than `format` only for clarity; neither is credential-
    # shaped. `reason`/`eligibility_reason` carry a refusal's cause on `payload.failed`.
    **{
        action: frozenset(
            {
                "engagement_target_id",
                "project_id",
                "kind",
                "payload_format",
                "basis",
                "basis_grant_id",
                "byte_size",
                "reason",
                "eligibility_reason",
            }
        )
        for action in (
            AuditAction.PAYLOAD_REQUESTED,
            AuditAction.PAYLOAD_GENERATED,
            AuditAction.PAYLOAD_FAILED,
        )
    },
    # Spec 005, data-model.md §Audit actions. No code, secret, phone number or digest.
    AuditAction.MFA_ENROLLMENT_STARTED: frozenset({"kind"}),
    AuditAction.MFA_FACTOR_ACTIVATED: frozenset({"kind", "sessions_revoked"}),
    AuditAction.MFA_FACTOR_REPLACED: frozenset({"kind", "sessions_revoked"}),
    AuditAction.MFA_FACTOR_REMOVED: frozenset({"kind", "sessions_revoked", "cascaded"}),
    AuditAction.MFA_CHALLENGE_SUCCEEDED: frozenset({"method"}),
    AuditAction.MFA_CHALLENGE_FAILED: frozenset({"method"}),
    AuditAction.MFA_THROTTLED: frozenset({"scope"}),
    AuditAction.MFA_CODE_SEND_LIMITED: frozenset({"channel"}),
    AuditAction.MFA_RECOVERY_CODE_USED: frozenset({"remaining"}),
    AuditAction.MFA_RECOVERY_CODES_REGENERATED: frozenset(),
    AuditAction.MFA_REAUTHENTICATED: frozenset({"factors"}),
    AuditAction.RECOVERY_STARTED: frozenset({"effective_at"}),
    AuditAction.RECOVERY_REMINDED: frozenset(),
    AuditAction.RECOVERY_CANCELLED: frozenset({"cancelled_by"}),
    AuditAction.RECOVERY_COMPLETED: frozenset({"factors_removed", "sessions_revoked"}),
    # Spec 007, data-model.md §Audit actions. The token id rides in the entry's `resource_id`
    # and the user in `actor_user_id`, not here — so no `token`-shaped key reaches metadata
    # (the allowlist self-test forbids the fragment). The `prefix` is non-secret by
    # construction; the secret and its hash are never placed anywhere.
    AuditAction.MCP_TOKEN_ISSUED: frozenset({"prefix", "name", "expires_at"}),
    AuditAction.MCP_TOKEN_REVOKED: frozenset({"prefix"}),
    AuditAction.MCP_SESSION_AUTHENTICATED: frozenset({"prefix"}),
}

#: Belt-and-braces: even an allowlisted key is rejected if it looks credential-shaped.
#: The allowlist should already prevent this; the check exists so a careless future
#: addition fails loudly in tests rather than quietly in production.
_FORBIDDEN_KEY_FRAGMENTS: Final[frozenset[str]] = frozenset(
    {"password", "token", "secret", "hash", "credential", "authorization", "cookie", "key"}
)


class AuditMetadataError(ValueError):
    """Raised when metadata contains a key that must never be persisted."""


def sanitize_metadata(action: AuditAction, raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    allowed = METADATA_ALLOWLIST.get(action, frozenset())
    result: dict[str, Any] = {}
    for key, value in raw.items():
        lowered = key.lower()
        if any(fragment in lowered for fragment in _FORBIDDEN_KEY_FRAGMENTS):
            raise AuditMetadataError(
                f"metadata key {key!r} is credential-shaped and must never be audited"
            )
        if key in allowed:
            result[key] = value
    return result


class AuditService:
    """Writes audit entries on the caller's session, inside the caller's transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        action: AuditAction,
        organization_id: UUID,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        actor_user_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: UUID | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
        correlation_id: UUID | None = None,
    ) -> AuditEntry:
        cid = correlation_id or _current_correlation_uuid()
        entry = AuditEntry(
            id=new_id(),
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            correlation_id=cid,
            ip_address=ip_address,
            user_agent=(user_agent or None) and user_agent[:512],
            audit_metadata=sanitize_metadata(action, metadata),
        )
        self._session.add(entry)
        # T167 — the module docstring calls the same-transaction write an accepted
        # cost on the request's critical path. This is what keeps it an observed cost
        # rather than an assumed one; `AUDIT_WRITE_DURATION` existed for it from
        # Phase 2 and was never recorded.
        with metrics.timed(metrics.AUDIT_WRITE_DURATION):
            # Flush, not commit: the entry lands in the same transaction as the action
            # it records, and commits or rolls back with it.
            await self._session.flush()
        # T125 — one structured line per audited action, which is every state change the
        # target, verification, grant and exclusion services make. Emitted here rather than
        # at each call site for the reason the allowlist above is enforced here: a call
        # site can be forgotten. The request id, organization and user ride on the
        # contextvars `bind_request_context` set, so they are not repeated as arguments.
        # Only the *sanitized* metadata is logged, which is what keeps the challenge
        # token, the observed evidence and the grant's evidence reference out of it.
        log.info(
            "audit_recorded",
            action=action.value,
            outcome=outcome.value,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            **{f"meta_{key}": value for key, value in entry.audit_metadata.items()},
        )
        return entry

    async def list_for_user(
        self,
        *,
        user_id: UUID,
        limit: int = 25,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> list[AuditEntry]:
        """T117 — security activity for one user (FR-028).

        **Two scopes, and only one is enforced by the database.** RLS confines this to the
        caller's organization, so a wrong ``user_id`` cannot reach across tenants. It does
        *not* confine it within one: `actor_user_id` is the only thing separating two
        members of the same organization. Spec 001 creates exactly one user per
        organization, so dropping that predicate today would change nothing observable —
        and would become every colleague reading each other's sign-in history the moment
        Spec 011 adds team members. `tests/security/test_activity_scoping.py` asserts it
        against a directly-inserted second user for that reason.

        **The cursor is a row value, replacing an `id < before_id` filter that had no
        callers and did not match the ordering.** Entries are ordered
        ``(occurred_at DESC, id DESC)``, and several rows share a timestamp routinely —
        a sign-in writes `auth.login_succeeded` and `session.issued` in one transaction.
        Comparing ids alone lets a page boundary falling between two such rows repeat one
        and skip another. Same defect the project listing avoids, and the reason
        `Cursor` in `api/pagination.py` carries both halves of the sort key.
        """
        stmt = (
            select(AuditEntry)
            .where(AuditEntry.actor_user_id == user_id)
            .order_by(AuditEntry.occurred_at.desc(), AuditEntry.id.desc())
            .limit(limit)
        )
        if cursor is not None:
            occurred_at, row_id = cursor
            stmt = stmt.where(
                tuple_(AuditEntry.occurred_at, AuditEntry.id)
                < tuple_(literal(occurred_at), literal(row_id))
            )
        return list((await self._session.execute(stmt)).scalars().all())


def _current_correlation_uuid() -> UUID:
    raw = get_correlation_id()
    if raw is None:
        return new_id()
    try:
        return UUID(raw)
    except ValueError:
        return new_id()
