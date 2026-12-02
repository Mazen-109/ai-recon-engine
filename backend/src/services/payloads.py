"""Spec 006 US4 — MSFVenom payload generation, gated by the engagement's authorization basis.

The one rule that makes this safe is the same one that gates every scan (constitution
Principle II): a payload is generated **only** for an engagement — a target — that resolves,
at the instant of the request, to a valid, in-scope, unexpired basis. The basis check runs
before the backend is ever called, and the basis is retained on the artifact so "what
authorized this payload" is answerable per row (FR-010, FR-034).

Unlike recon, this is a synchronous request path, not a worker step: there is no lease and no
retry lifecycle, so the handler calls the isolated backend directly and maps its three
outcomes — generated, refused for want of a basis, backend unavailable — to the audit trail
and the HTTP response. Network I/O still never holds a database transaction open: the backend
call happens between the basis check and the single persisting flush.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import NotFoundError, ServiceUnavailableError, UnprocessableError
from src.core import metrics
from src.core.config import Settings, get_settings
from src.core.db import durable_tenant_transaction
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.generated_artifact import ArtifactKind, GeneratedArtifact
from src.repositories.artifact import GeneratedArtifactRepository
from src.repositories.base import OrganizationContext
from src.repositories.target import TargetRepository
from src.services.audit import AuditService
from src.services.scans.backends.hexstrike.client import HexStrikeClient, HexStrikeError
from src.services.scans.backends.hexstrike.step import (
    ClientFactory,
    default_client_factory,
    get_client_factory,
)
from src.services.scans.dispatch import target_value
from src.services.targets.eligibility import EligibilityResolver

log = structlog.get_logger(__name__)

_NO_TARGET = "That engagement target does not exist."
_NO_BASIS = "No valid authorization basis for this engagement."
_UNAVAILABLE = "The payload backend is unavailable."


@dataclass(frozen=True, slots=True)
class PayloadRequest:
    """The validated request, independent of the HTTP schema the handler received."""

    engagement_target_id: UUID
    payload: str
    output_format: str
    options: dict[str, str]


async def _record_failure(
    context: OrganizationContext,
    actor_user_id: UUID,
    resource_id: UUID,
    metadata: dict[str, Any],
) -> None:
    """`payload.failed` in its own committed transaction (the `scan.refused` pattern).

    The caller raises next, which rolls the request back; a refusal that left no record
    would be the one decision an incident responder most needs and could not find. The
    `payload.requested` entry written in the request transaction rolls back with it, so this
    durable entry — carrying the engagement, the reason, and the basis-less outcome — is the
    standing record of the refused attempt (FR-033).
    """
    outcome = "unavailable" if metadata.get("reason") == "backend_unavailable" else "refused"
    metrics.increment(metrics.HEXSTRIKE_PAYLOAD_OUTCOMES, labels={"outcome": outcome})
    async with durable_tenant_transaction(context.organization_id) as db:
        await AuditService(db).record(
            action=AuditAction.PAYLOAD_FAILED,
            organization_id=context.organization_id,
            actor_user_id=actor_user_id,
            outcome=AuditOutcome.FAILURE,
            resource_type="target",
            resource_id=resource_id,
            metadata=metadata,
        )


def _resolve_client_factory(settings: Settings, factory: ClientFactory | None) -> ClientFactory:
    """The injected factory, else the process-wide test override, else a real client.

    The same seam the worker uses (`run_recon`), so a test installs a transport double with
    `set_client_factory` and no live offensive host is contacted (Principle IV).
    """
    return factory or get_client_factory() or default_client_factory(settings)


async def generate_payload(
    session: AsyncSession,
    context: OrganizationContext,
    *,
    actor_user_id: UUID,
    request: PayloadRequest,
    settings: Settings | None = None,
    client_factory: ClientFactory | None = None,
) -> GeneratedArtifact:
    """Gate on the engagement's basis, generate, and retain — or refuse and retain nothing.

    Raises `NotFoundError` for an engagement in another organization (never `403`, FR-012),
    `UnprocessableError` when the engagement has no valid basis (audited `payload.failed`),
    and `ServiceUnavailableError` when the isolated backend cannot be reached.
    """
    settings = settings or get_settings()
    audit = AuditService(session)
    targets = TargetRepository(session, context)

    target = await targets.get(request.engagement_target_id)
    if target is None:
        raise NotFoundError(_NO_TARGET)

    base_metadata: dict[str, object] = {
        "engagement_target_id": str(target.id),
        "project_id": str(target.project_id),
        "kind": ArtifactKind.MSFVENOM_PAYLOAD.value,
        "payload_format": request.output_format,
    }
    await audit.record(
        action=AuditAction.PAYLOAD_REQUESTED,
        organization_id=context.organization_id,
        actor_user_id=actor_user_id,
        resource_type="target",
        resource_id=target.id,
        metadata=base_metadata,
    )

    decision = await EligibilityResolver(session, context).resolve(target_value(target))
    if not decision.eligible or decision.basis is None:
        await _record_failure(
            context,
            actor_user_id,
            target.id,
            {**base_metadata, "reason": "no_basis", "eligibility_reason": decision.reason.value},
        )
        raise UnprocessableError(
            _NO_BASIS, error_code="payload_basis_invalid", rule="payload_basis_invalid"
        )

    parameters: dict[str, Any] = {
        "payload": request.payload,
        "format": request.output_format,
        "options": request.options,
    }
    try:
        async with _resolve_client_factory(settings, client_factory)() as client:
            content = await _generate(client, parameters, cap=settings.hexstrike_payload_max_bytes)
    except HexStrikeError as exc:
        log.warning("payload.backend_unavailable", error=str(exc))
        await _record_failure(
            context, actor_user_id, target.id, {**base_metadata, "reason": "backend_unavailable"}
        )
        raise ServiceUnavailableError(
            _UNAVAILABLE,
            error_code="payload_backend_unavailable",
            rule="payload_backend_unavailable",
        ) from exc

    artifact = GeneratedArtifactRepository(session, context).add(
        GeneratedArtifact(
            project_id=target.project_id,
            engagement_target_id=target.id,
            kind=ArtifactKind.MSFVENOM_PAYLOAD.value,
            parameters=parameters,
            basis=decision.basis.value,
            basis_grant_id=decision.basis_grant_id,
            content=content,
            byte_size=len(content.encode("utf-8")),
            created_by_user_id=actor_user_id,
        )
    )
    await session.flush()
    metrics.increment(metrics.HEXSTRIKE_PAYLOAD_OUTCOMES, labels={"outcome": "generated"})
    await audit.record(
        action=AuditAction.PAYLOAD_GENERATED,
        organization_id=context.organization_id,
        actor_user_id=actor_user_id,
        resource_type="generated_artifact",
        resource_id=artifact.id,
        metadata={
            **base_metadata,
            "basis": decision.basis.value,
            "basis_grant_id": str(decision.basis_grant_id) if decision.basis_grant_id else None,
            "byte_size": artifact.byte_size,
        },
    )
    return artifact


async def _generate(client: HexStrikeClient, parameters: dict[str, Any], *, cap: int) -> str:
    """Call the backend and return the payload content, rejecting an over-cap result.

    A payload is retained whole or not at all — a truncated binary is useless and dangerous,
    so an over-cap result is a `HexStrikeError` (mapped to backend-unavailable) rather than a
    silently shortened artifact.
    """
    data = await client.generate_payload(parameters)
    raw = data.get("payload")
    if not isinstance(raw, str) or not raw:
        raise HexStrikeError("payload backend returned no content")
    if len(raw.encode("utf-8")) > cap:
        raise HexStrikeError("generated payload exceeds the retained-artifact size cap")
    return raw
