"""Model registry.

Every model module must be imported here so ``Base.metadata`` is complete for Alembic
and for anything that reflects the schema. ``migrations/env.py`` imports this package for
exactly that reason.

**It had stopped being true, and T020 is where that mattered.** Only ``audit_entry`` was
imported, so ``Base.metadata`` described one of the six tables Spec 001 ships. Nothing
broke, because every migration here is written by hand and nothing calls ``create_all()``
— which is precisely why nobody noticed. Spec 003 then declares eight tables' worth of
constraints and indexes in its models, and a second description of a schema is only worth
having if something compares it to the first. ``tests/integration/test_model_metadata.py``
runs that comparison, and it can only see what this file imports.
"""

from __future__ import annotations

from src.models.audit_entry import (
    ACTION_GROUPS,
    EXECUTION_ACTIONS,
    FACTOR_ACTIONS,
    GRANT_ACTIONS,
    IDENTITY_ACTIONS,
    PROJECT_ACTIONS,
    SCAN_ACTIONS,
    TARGET_ACTIONS,
    AuditAction,
    AuditEntry,
    AuditOutcome,
)
from src.models.authorization_grant import (
    AuthorizationGrant,
    EvidenceKind,
    GrantKind,
    GrantScopeEntry,
)
from src.models.bridge_config import BridgeConfig, BridgeKind, BridgeScope
from src.models.derived_target import DerivedTarget
from src.models.evidence_blob import EvidenceBlob
from src.models.generated_artifact import ArtifactKind, GeneratedArtifact
from src.models.mcp_token import MCPAccessToken
from src.models.observation import Observation, ObservationKind
from src.models.one_time_token import OneTimeToken, TokenPurpose
from src.models.organization import Organization
from src.models.outbound_message import Channel, MessageKind, MessageState, OutboundMessage
from src.models.outbox import InstructionKind, InstructionStatus, OutboxInstruction
from src.models.pending_sign_in import PendingSignIn, SentCodeKind
from src.models.project import Project, ProjectStatus
from src.models.recovery_code import RecoveryCode
from src.models.recovery_request import CancelledBy, RecoveryRequest
from src.models.scan import (
    AttemptOutcome,
    Scan,
    ScanAttempt,
    ScanBasis,
    ScanReason,
    ScanState,
    ScanTransition,
)
from src.models.second_factor import FactorKind, FactorStatus, SecondFactor
from src.models.session import Session
from src.models.target import Target, TargetAttestation, TargetKind, TargetStatus
from src.models.target_exclusion import TargetExclusion
from src.models.target_verification import (
    VerificationAttempt,
    VerificationChallenge,
    VerificationMethod,
    VerificationOutcome,
)
from src.models.user import User

__all__ = [
    "ACTION_GROUPS",
    "EXECUTION_ACTIONS",
    "FACTOR_ACTIONS",
    "GRANT_ACTIONS",
    "IDENTITY_ACTIONS",
    "PROJECT_ACTIONS",
    "SCAN_ACTIONS",
    "TARGET_ACTIONS",
    "ArtifactKind",
    "AttemptOutcome",
    "AuditAction",
    "AuditEntry",
    "AuditOutcome",
    "AuthorizationGrant",
    "BridgeConfig",
    "BridgeKind",
    "BridgeScope",
    "CancelledBy",
    "Channel",
    "DerivedTarget",
    "EvidenceBlob",
    "EvidenceKind",
    "FactorKind",
    "FactorStatus",
    "GeneratedArtifact",
    "GrantKind",
    "GrantScopeEntry",
    "InstructionKind",
    "InstructionStatus",
    "MCPAccessToken",
    "MessageKind",
    "MessageState",
    "Observation",
    "ObservationKind",
    "OneTimeToken",
    "Organization",
    "OutboundMessage",
    "OutboxInstruction",
    "PendingSignIn",
    "Project",
    "ProjectStatus",
    "RecoveryCode",
    "RecoveryRequest",
    "Scan",
    "ScanAttempt",
    "ScanBasis",
    "ScanReason",
    "ScanState",
    "ScanTransition",
    "SecondFactor",
    "SentCodeKind",
    "Session",
    "Target",
    "TargetAttestation",
    "TargetExclusion",
    "TargetKind",
    "TargetStatus",
    "TokenPurpose",
    "User",
    "VerificationAttempt",
    "VerificationChallenge",
    "VerificationMethod",
    "VerificationOutcome",
]
