"""Model registry.

Every model module must be imported here so ``Base.metadata`` is complete for Alembic
autogenerate and for anything that reflects the schema.
"""

from __future__ import annotations

from src.models.audit_entry import (
    IDENTITY_ACTIONS,
    PROJECT_ACTIONS,
    AuditAction,
    AuditEntry,
    AuditOutcome,
)

__all__ = [
    "IDENTITY_ACTIONS",
    "PROJECT_ACTIONS",
    "AuditAction",
    "AuditEntry",
    "AuditOutcome",
]
