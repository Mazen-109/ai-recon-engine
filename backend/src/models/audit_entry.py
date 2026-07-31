"""T029 — the append-only audit trail.

``AuditAction`` is the machine-readable form of the 16-row CR-Audit table in
``spec.md``. It is an enum rather than free strings so that T066 and T132 can assert
against the *enumerated list* instead of a count — counts drift silently, enums do
not compile when they disagree.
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
    """The 16 auditable actions. Order matches the CR-Audit table in spec.md."""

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

PROJECT_ACTIONS: frozenset[AuditAction] = frozenset(AuditAction) - IDENTITY_ACTIONS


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
