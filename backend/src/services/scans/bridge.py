"""Configuring a scan's proxy bridge, as one service the web API and the MCP gateway both
call.

Spec 006 US3 introduced the per-scan Burp bridge on the web API; Spec 007 US3 exposes the
same capability over MCP. The upsert, the audit, and the tenant rule (a foreign scan is
``404``, never ``403`` — FR-012) live here so there is exactly one gated path, not two
implementations that could drift.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import NotFoundError, UnprocessableError
from src.models.audit_entry import AuditAction
from src.models.bridge_config import BridgeConfig, BridgeScope
from src.repositories.artifact import BridgeConfigRepository
from src.repositories.base import OrganizationContext
from src.repositories.scan import ScanRepository
from src.schemas.bridge import normalized_proxy_endpoint
from src.services.audit import AuditService

_NO_SCAN = "That scan does not exist."
_BAD_ENDPOINT = "upstream_endpoint must be an http(s) proxy URL with a host."


def normalize_endpoint(raw: str) -> str:
    """The normalized proxy endpoint, or a `422` domain refusal naming the rule — not the
    request-shape `400` a Pydantic validator would raise (see `normalized_proxy_endpoint`)."""
    endpoint = normalized_proxy_endpoint(raw)
    if endpoint is None:
        raise UnprocessableError(
            _BAD_ENDPOINT,
            error_code="bridge_endpoint_invalid",
            rule="bridge_endpoint_invalid",
        )
    return endpoint


async def _audit(
    session: AsyncSession,
    context: OrganizationContext,
    actor_user_id: UUID,
    bridge: BridgeConfig,
) -> None:
    """Record `bridge.configured`. The upstream endpoint is never in the metadata — the
    record says a bridge was set, its scope and whether it is on, not where it points."""
    await AuditService(session).record(
        action=AuditAction.BRIDGE_CONFIGURED,
        organization_id=context.organization_id,
        actor_user_id=actor_user_id,
        resource_type="scan" if bridge.scan_id is not None else "organization",
        resource_id=bridge.scan_id,
        metadata={
            "scope": bridge.scope,
            "scan_id": str(bridge.scan_id) if bridge.scan_id is not None else None,
            "kind": bridge.kind,
            "enabled": bridge.enabled,
        },
    )


async def configure_scan_bridge(
    session: AsyncSession,
    context: OrganizationContext,
    *,
    actor_user_id: UUID,
    scan_id: UUID,
    kind: str,
    upstream_endpoint: str,
    enabled: bool,
) -> BridgeConfig:
    """Set (or update) the per-scan proxy bridge, audited. The endpoint is validated before
    the scan is looked up, so a malformed endpoint is a `422` whether or not the scan exists;
    a scan in another organization is `404`."""
    endpoint = normalize_endpoint(upstream_endpoint)
    scan = await ScanRepository(session, context).get(scan_id)
    if scan is None:
        raise NotFoundError(_NO_SCAN)
    bridges = BridgeConfigRepository(session, context)
    bridge = await bridges.for_scan(scan_id, kind)
    if bridge is None:
        bridge = bridges.add_bridge(
            BridgeConfig(
                scope=BridgeScope.SCAN.value,
                scan_id=scan_id,
                kind=kind,
                upstream_endpoint=endpoint,
                enabled=enabled,
            )
        )
    else:
        bridge.upstream_endpoint = endpoint
        bridge.enabled = enabled
    await session.flush()
    await _audit(session, context, actor_user_id, bridge)
    return bridge
