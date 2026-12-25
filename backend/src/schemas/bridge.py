"""Spec 006 US3 — the Burp proxy bridge as the API takes and renders it.

A bridge routes a web scan's proxy-aware traffic through operator-controlled infrastructure
(a Burp Suite upstream). It is set per scan, or as a tenant default that every scan inherits
unless it names its own. The `upstream_endpoint` is operator infrastructure, not a scan
target, so it is not denylist-checked — but it must be a well-formed proxy URL, validated
here rather than discovered when a tool call fails.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel

BridgeKindLiteral = Literal["burp"]
BridgeScopeLiteral = Literal["tenant_default", "scan"]


def normalized_proxy_endpoint(value: str) -> str | None:
    """The trimmed endpoint if it is a well-formed http(s) proxy URL, else ``None``.

    A proxy endpoint, not a target: an http(s) scheme and a host are all this layer checks.
    Kept a pure parser rather than a Pydantic ``field_validator`` so the handler can turn a
    bad value into a **domain** refusal (``422`` with a ``rule``), the shape the contract
    documents — a validator's ``ValueError`` would surface as the generic request-shape
    ``400`` instead. Validated at configuration time, never discovered as a tool failure
    mid-scan.
    """
    trimmed = value.strip()
    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return trimmed


class BridgeConfigRequest(BaseModel):
    """Set (or update) a bridge. `enabled=false` is an explicit off, not a removal."""

    kind: BridgeKindLiteral = "burp"
    upstream_endpoint: str
    enabled: bool = True


class BridgeConfigResponse(BaseModel):
    id: UUID
    scope: BridgeScopeLiteral
    scan_id: UUID | None = None
    kind: BridgeKindLiteral
    upstream_endpoint: str
    enabled: bool
    created_at: datetime
