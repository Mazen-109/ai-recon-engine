"""Spec 006 — normalize HexStrike tool output into observations + bounded evidence.

Pure logic (no database, no network), so it is unit-testable without the stack. Each tool's
raw payload becomes zero or more typed `NormalizedObservation`s plus at most one
`EvidenceBlob` carrying a size-bounded copy of the raw output. Malformed input yields no
observations rather than raising — a bad tool response must not fail a whole scan — and
oversized evidence is truncated and flagged, never stored unbounded (data-model
`evidence_blobs.truncated`).
"""

from __future__ import annotations

import enum
import json
from dataclasses import dataclass
from typing import Any


class ObservationKind(enum.StrEnum):
    ASSET = "asset"
    HOST = "host"
    DNS_RECORD = "dns_record"
    TECHNOLOGY = "technology"
    OPEN_PORT = "open_port"
    WEB_FINDING = "web_finding"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class NormalizedObservation:
    kind: ObservationKind
    data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class EvidenceBlob:
    content: str
    byte_size: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class Normalized:
    tool: str
    observations: tuple[NormalizedObservation, ...] = ()
    evidence: EvidenceBlob | None = None


# Which observation kind a tool's results map to, and the result list key the backend uses.
_TOOL_KIND: dict[str, ObservationKind] = {
    "subfinder": ObservationKind.ASSET,
    "dnsx": ObservationKind.DNS_RECORD,
    "httpx": ObservationKind.HOST,
    "naabu": ObservationKind.OPEN_PORT,
    "katana": ObservationKind.ASSET,
    "nuclei": ObservationKind.WEB_FINDING,
}


def _evidence(payload: dict[str, Any], cap: int) -> EvidenceBlob:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    encoded = raw.encode("utf-8")
    if len(encoded) <= cap:
        return EvidenceBlob(content=raw, byte_size=len(encoded), truncated=False)
    # Truncate on a UTF-8 boundary and flag; never store beyond the cap.
    clipped = encoded[:cap].decode("utf-8", errors="ignore")
    return EvidenceBlob(content=clipped, byte_size=len(clipped.encode("utf-8")), truncated=True)


def _results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull the list of per-item results from a tool payload, tolerating shape drift."""
    items = payload.get("results")
    if items is None:
        items = payload.get("findings")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def normalize(tool: str, payload: dict[str, Any], *, evidence_cap: int) -> Normalized:
    """Map one tool's raw payload into typed observations plus bounded evidence.

    The client guarantees `payload` is a JSON object before calling; shape *within* it is
    still untrusted and handled defensively by `_results`.
    """
    kind = _TOOL_KIND.get(tool, ObservationKind.OTHER)
    observations: list[NormalizedObservation] = []
    for item in _results(payload):
        observations.append(NormalizedObservation(kind=kind, data=item))

    evidence = _evidence(payload, evidence_cap) if payload else None
    return Normalized(tool=tool, observations=tuple(observations), evidence=evidence)
