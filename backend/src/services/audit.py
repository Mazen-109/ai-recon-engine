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
        Spec 010 adds team members. `tests/security/test_activity_scoping.py` asserts it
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
