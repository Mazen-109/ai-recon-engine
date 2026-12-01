"""Spec 006 T018 — an observation as the API renders it.

The read side of the HexStrike result store: one normalized finding a tool produced during
a scan, carried out with its provenance (the producing tool and the authorization **basis**
in force at dispatch) so a client never has to join back to the scan to answer "what
authorized this" (constitution Principle II).

`kind` is spelled out as a literal set rather than derived from `ObservationKind`, following
`schemas/scan.py`: FastAPI's generated OpenAPI then names every value, and the contract test
compares those values against `specs/006-hexstrike-integration/contracts/openapi.yaml`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

ObservationKindLiteral = Literal[
    "asset", "host", "dns_record", "technology", "open_port", "web_finding", "other"
]


class ObservationResponse(BaseModel):
    id: UUID
    scan_id: UUID
    target_id: UUID
    kind: ObservationKindLiteral
    tool: str
    basis: Literal["ownership", "grant"]
    basis_grant_id: UUID | None = None
    evidence_blob_id: UUID | None = None
    data: dict[str, Any]
    created_at: datetime
