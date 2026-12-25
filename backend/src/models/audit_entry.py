"""T029 — the append-only audit trail.

``AuditAction`` is the machine-readable form of the CR-Audit table in Spec 001's
``spec.md``, extended by T025 with the fourteen actions Spec 003's ``data-model.md``
enumerates. It is an enum rather than free strings so that T066 and T132 can assert
against the *enumerated list* instead of a count — counts drift silently, enums do
not compile when they disagree.

**The groupings below are explicit, and one of them used to be a complement.**
``PROJECT_ACTIONS`` was ``frozenset(AuditAction) - IDENTITY_ACTIONS``, which was correct
while the enum held exactly two groups and became wrong the moment T025 added a third:
all fourteen target and grant actions would have joined it silently, and
``test_audit_projects.py`` asserts that every member of that set is emitted by driving
the project endpoints. A subtraction cannot tell "not identity" from "project"; it only
looked like it could because there was nothing else to be. Every group is now written
out, and ``test_audit_grouping`` asserts the four partition the enum exactly — so an
action added to none of them fails a test instead of being adopted by whichever set was
defined by exclusion.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Uuid

from src.core.db import Base
from src.core.ids import new_id


class AuditAction(enum.StrEnum):
    """The 61 auditable actions.

    Items 1-16 are Spec 001's CR-Audit table, in its order. The next fourteen are Spec
    003's, then Spec 004's seven, Spec 005's fifteen, and Spec 006's six — each in the
    order its `data-model.md` §Audit actions lists them.
    """

    # Identity — CR-Audit items 1-11
    USER_REGISTERED = "user.registered"
    USER_EMAIL_CONFIRMED = "user.email_confirmed"
    AUTH_LOGIN_SUCCEEDED = "auth.login_succeeded"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    AUTH_LOGOUT = "auth.logout"
    AUTH_THROTTLED = "auth.throttled"
    AUTH_PASSWORD_CHANGED = "auth.password_changed"
    AUTH_PASSWORD_RESET_REQUESTED = "auth.password_reset_requested"
    AUTH_PASSWORD_RESET_COMPLETED = "auth.password_reset_completed"
    SESSION_REVOKED = "session.revoked"
    SESSION_REUSE_DETECTED = "session.reuse_detected"

    # Projects — CR-Audit items 12-16
    PROJECT_CREATED = "project.created"
    PROJECT_RENAMED = "project.renamed"
    PROJECT_ARCHIVED = "project.archived"
    PROJECT_RESTORED = "project.restored"
    PROJECT_DELETED = "project.deleted"

    # Targets — Spec 003, data-model.md §Audit actions
    TARGET_CREATED = "target.created"
    TARGET_UPDATED = "target.updated"
    TARGET_RETIRED = "target.retired"
    TARGET_RESTORED = "target.restored"
    TARGET_DELETED = "target.deleted"
    TARGET_EXCLUSION_ADDED = "target.exclusion_added"
    TARGET_EXCLUSION_REMOVED = "target.exclusion_removed"
    TARGET_VERIFICATION_ISSUED = "target.verification_issued"
    TARGET_VERIFICATION_ATTEMPTED = "target.verification_attempted"

    # Authorization grants — Spec 003, the second basis (ruling D4)
    GRANT_RECORDED = "grant.recorded"
    GRANT_AMENDED = "grant.amended"
    GRANT_REVOKED = "grant.revoked"
    GRANT_TARGET_ATTACHED = "grant.target_attached"
    GRANT_TARGET_DETACHED = "grant.target_detached"

    # Scans — Spec 004, data-model.md §Audit actions
    SCAN_CREATED = "scan.created"
    SCAN_REFUSED = "scan.refused"
    SCAN_CANCELLED = "scan.cancelled"
    SCAN_RETRIED = "scan.retried"
    SCAN_SUCCEEDED = "scan.succeeded"
    SCAN_FAILED = "scan.failed"
    SCAN_BLOCKED = "scan.blocked"

    # Second factors — Spec 005, data-model.md §Audit actions
    MFA_ENROLLMENT_STARTED = "mfa.enrollment_started"
    MFA_FACTOR_ACTIVATED = "mfa.factor_activated"
    MFA_FACTOR_REPLACED = "mfa.factor_replaced"
    MFA_FACTOR_REMOVED = "mfa.factor_removed"
    MFA_CHALLENGE_SUCCEEDED = "mfa.challenge_succeeded"
    MFA_CHALLENGE_FAILED = "mfa.challenge_failed"
    MFA_THROTTLED = "mfa.throttled"
    MFA_CODE_SEND_LIMITED = "mfa.code_send_limited"
    MFA_RECOVERY_CODE_USED = "mfa.recovery_code_used"
    MFA_RECOVERY_CODES_REGENERATED = "mfa.recovery_codes_regenerated"
    MFA_REAUTHENTICATED = "mfa.reauthenticated"
    RECOVERY_STARTED = "recovery.started"
    RECOVERY_REMINDED = "recovery.reminded"
    RECOVERY_CANCELLED = "recovery.cancelled"
    RECOVERY_COMPLETED = "recovery.completed"

    # HexStrike execution backend — Spec 006, data-model.md §Audit actions
    SCAN_DISPATCHED = "scan.dispatched"
    SCAN_EXPIRY_STOPPED = "scan.expiry_stopped"
    BRIDGE_CONFIGURED = "bridge.configured"
    # US4 — MSFVenom payload generation. The attempt, the artifact, and the refusal.
    PAYLOAD_REQUESTED = "payload.requested"
    PAYLOAD_GENERATED = "payload.generated"
    PAYLOAD_FAILED = "payload.failed"
    # Spec 007 — the MCP access path. Token lifecycle and session authentication.
    MCP_TOKEN_ISSUED = "mcp_token.issued"
    MCP_TOKEN_REVOKED = "mcp_token.revoked"
    MCP_SESSION_AUTHENTICATED = "mcp.session.authenticated"


#: The subset surfaced by `GET /me/security-activity` and asserted by T066.
IDENTITY_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.USER_REGISTERED,
        AuditAction.USER_EMAIL_CONFIRMED,
        AuditAction.AUTH_LOGIN_SUCCEEDED,
        AuditAction.AUTH_LOGIN_FAILED,
        AuditAction.AUTH_LOGOUT,
        AuditAction.AUTH_THROTTLED,
        AuditAction.AUTH_PASSWORD_CHANGED,
        AuditAction.AUTH_PASSWORD_RESET_REQUESTED,
        AuditAction.AUTH_PASSWORD_RESET_COMPLETED,
        AuditAction.SESSION_REVOKED,
        AuditAction.SESSION_REUSE_DETECTED,
    }
)

#: CR-Audit items 12-16. **Written out rather than derived** — see the module docstring
#: for what the subtraction this replaces would have done to T025's fourteen.
PROJECT_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.PROJECT_CREATED,
        AuditAction.PROJECT_RENAMED,
        AuditAction.PROJECT_ARCHIVED,
        AuditAction.PROJECT_RESTORED,
        AuditAction.PROJECT_DELETED,
    }
)

TARGET_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.TARGET_CREATED,
        AuditAction.TARGET_UPDATED,
        AuditAction.TARGET_RETIRED,
        AuditAction.TARGET_RESTORED,
        AuditAction.TARGET_DELETED,
        AuditAction.TARGET_EXCLUSION_ADDED,
        AuditAction.TARGET_EXCLUSION_REMOVED,
        AuditAction.TARGET_VERIFICATION_ISSUED,
        AuditAction.TARGET_VERIFICATION_ATTEMPTED,
    }
)

GRANT_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.GRANT_RECORDED,
        AuditAction.GRANT_AMENDED,
        AuditAction.GRANT_REVOKED,
        AuditAction.GRANT_TARGET_ATTACHED,
        AuditAction.GRANT_TARGET_DETACHED,
    }
)

#: Spec 004. The four terminal outcomes are written by `lifecycle.apply_transition`, in the
#: transaction that makes them true, so no terminal path can skip its entry (T023).
SCAN_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.SCAN_CREATED,
        AuditAction.SCAN_REFUSED,
        AuditAction.SCAN_CANCELLED,
        AuditAction.SCAN_RETRIED,
        AuditAction.SCAN_SUCCEEDED,
        AuditAction.SCAN_FAILED,
        AuditAction.SCAN_BLOCKED,
    }
)

#: Spec 005. A group of its own rather than part of `IDENTITY_ACTIONS`, which
#: `test_audit_auth.py` requires Spec 001's flows to produce in full; these come from
#: flows Spec 005 builds story by story.
FACTOR_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.MFA_ENROLLMENT_STARTED,
        AuditAction.MFA_FACTOR_ACTIVATED,
        AuditAction.MFA_FACTOR_REPLACED,
        AuditAction.MFA_FACTOR_REMOVED,
        AuditAction.MFA_CHALLENGE_SUCCEEDED,
        AuditAction.MFA_CHALLENGE_FAILED,
        AuditAction.MFA_THROTTLED,
        AuditAction.MFA_CODE_SEND_LIMITED,
        AuditAction.MFA_RECOVERY_CODE_USED,
        AuditAction.MFA_RECOVERY_CODES_REGENERATED,
        AuditAction.MFA_REAUTHENTICATED,
        AuditAction.RECOVERY_STARTED,
        AuditAction.RECOVERY_REMINDED,
        AuditAction.RECOVERY_CANCELLED,
        AuditAction.RECOVERY_COMPLETED,
    }
)

#: Spec 006. The HexStrike execution backend's own events, written by the worker's step
#: rather than by a state transition or an API endpoint — a group of their own so the
#: partition stays honest and `SCAN_ACTIONS` keeps meaning "Spec 004's seven terminal/
#: creation events" that the scan-audit coverage tests drive through the API.
EXECUTION_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.SCAN_DISPATCHED,
        AuditAction.SCAN_EXPIRY_STOPPED,
        # US3 — a Burp proxy bridge was set for a scan or as the tenant default. Written by
        # the API endpoint, not a worker step, but it belongs with the execution backend's
        # events: it governs how a scan's traffic is routed.
        AuditAction.BRIDGE_CONFIGURED,
    }
)

#: Spec 006 US4. MSFVenom payload generation, written by the payloads API endpoint. A group
#: of their own rather than part of `EXECUTION_ACTIONS`: those are scan-traffic events, these
#: are offensive-artifact generation, and the partition stays honest when each names what it
#: is. The three are the attempt, the retained artifact, and the no-basis refusal.
PAYLOAD_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.PAYLOAD_REQUESTED,
        AuditAction.PAYLOAD_GENERATED,
        AuditAction.PAYLOAD_FAILED,
    }
)

#: Spec 007. The MCP access path's own events: a token issued or revoked (written by the
#: token web API) and a session authenticating with one (written when an MCP client connects).
#: A group of their own — they are identity/credential events for the MCP path, not scan
#: traffic or artifact generation, so the partition stays honest when each names what it is.
MCP_ACTIONS: frozenset[AuditAction] = frozenset(
    {
        AuditAction.MCP_TOKEN_ISSUED,
        AuditAction.MCP_TOKEN_REVOKED,
        AuditAction.MCP_SESSION_AUTHENTICATED,
    }
)

#: The groups, for the partition assertion. Named here so a group added later has one
#: place to register rather than three tests to remember.
ACTION_GROUPS: frozenset[frozenset[AuditAction]] = frozenset(
    {
        IDENTITY_ACTIONS,
        PROJECT_ACTIONS,
        TARGET_ACTIONS,
        GRANT_ACTIONS,
        SCAN_ACTIONS,
        FACTOR_ACTIONS,
        EXECUTION_ACTIONS,
        PAYLOAD_ACTIONS,
        MCP_ACTIONS,
    }
)


class AuditOutcome(enum.StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"


class AuditEntry(Base):
    __tablename__ = "audit_entries"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    #: Null for anonymous actions — a failed sign-in for an address that does not
    #: resolve to a user still deserves an entry.
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[AuditAction] = mapped_column(
        SAEnum(AuditAction, name="audit_action", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    resource_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resource_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    outcome: Mapped[AuditOutcome] = mapped_column(
        SAEnum(AuditOutcome, name="audit_outcome", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    correlation_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    #: Populated from a per-action allowlist only — never from a request body.
    #: See ``AuditService`` and the test at tests/unit/test_audit_metadata.py.
    audit_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_audit_entries_org_occurred", "organization_id", "occurred_at"),
        Index("ix_audit_entries_actor_occurred", "actor_user_id", "occurred_at"),
        Index("ix_audit_entries_correlation", "correlation_id"),
    )
