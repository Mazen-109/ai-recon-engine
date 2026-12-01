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

from pydantic import BaseModel, field_validator

BridgeKindLiteral = Literal["burp"]
BridgeScopeLiteral = Literal["tenant_default", "scan"]


class BridgeConfigRequest(BaseModel):
    """Set (or update) a bridge. `enabled=false` is an explicit off, not a removal."""

    kind: BridgeKindLiteral = "burp"
    upstream_endpoint: str
    enabled: bool = True

    @field_validator("upstream_endpoint")
    @classmethod
    def _looks_like_a_proxy_url(cls, value: str) -> str:
        # A proxy endpoint, not a target: an http(s) scheme and a host are all this layer
        # checks. Validated here so a malformed endpoint is a 422 at configuration time,
        # not a tool failure mid-scan.
        trimmed = value.strip()
        parsed = urlparse(trimmed)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("upstream_endpoint must be an http(s) proxy URL with a host")
        return trimmed


class BridgeConfigResponse(BaseModel):
    id: UUID
    scope: BridgeScopeLiteral
    scan_id: UUID | None = None
    kind: BridgeKindLiteral
    upstream_endpoint: str
    enabled: bool
    created_at: datetime
