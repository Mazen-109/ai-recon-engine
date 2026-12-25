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
from urllib.parse import urlsplit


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


def _host(value: str | None) -> str | None:
    """The lowercase hostname of a target or URL, port and scheme stripped, or None."""
    if not value:
        return None
    text = value.strip()
    parts = urlsplit(text if "//" in text else f"//{text}")
    return (parts.hostname or "").lower() or None


def _results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull the list of per-item results from a structured payload, tolerating shape drift.

    This is the pre-stdout shape (a `results`/`findings` list) that the contract test double
    and older backend builds return. Real HexStrike returns tool output on `stdout`; that path
    is handled by `_stdout_items`.
    """
    items = payload.get("results")
    if items is None:
        items = payload.get("findings")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _nuclei(obj: dict[str, Any]) -> dict[str, Any]:
    """One nuclei `-jsonl` finding → the fields worth keeping (full record is in evidence)."""
    info = obj.get("info")
    if not isinstance(info, dict):
        info = {}
    return {
        "template_id": obj.get("template-id"),
        # The matcher that fired within the template. Templates like "HTTP Missing Security
        # Headers" emit one finding per header and distinguish them *only* by matcher-name, so
        # dropping it collapsed several real findings into identical rows — keep it.
        "matcher_name": obj.get("matcher-name"),
        "name": info.get("name"),
        "severity": info.get("severity"),
        "type": obj.get("type"),
        "matched_at": obj.get("matched-at"),
        "url": obj.get("url"),
        "host": obj.get("host"),
    }


def _katana(obj: dict[str, Any], target_host: str | None) -> dict[str, Any] | None:
    """One katana JSONL crawl entry → an asset, or None to drop it.

    Katana lists off-target URLs it found in JavaScript (e.g. a CDN or docs host) with no
    response and "max depth reached"; it did not fetch them. Those are dropped: an entry is
    kept only if it carries a response and its host matches the scanned target.
    """
    request = obj.get("request")
    if not isinstance(request, dict):
        request = {}
    endpoint = request.get("endpoint")
    response = obj.get("response")
    if not isinstance(response, dict) or not isinstance(endpoint, str):
        return None
    if target_host is not None and _host(endpoint) != target_host:
        return None
    return {
        "url": endpoint,
        "method": request.get("method"),
        "status_code": response.get("status_code"),
    }


def _httpx(obj: dict[str, Any]) -> dict[str, Any]:
    """One httpx `-json` probe → a live host. (httpx runs on the backend only once the
    httpx-toolkit binary issue is resolved there; the mapping is ready for when it does.)"""
    return {
        "url": obj.get("url"),
        "host": obj.get("host"),
        "status_code": obj.get("status_code"),
        "title": obj.get("title"),
        "webserver": obj.get("webserver"),
        "tech": obj.get("tech"),
    }


def _map_line(tool: str, line: str, target_host: str | None) -> dict[str, Any] | None:
    """Map one stdout line (JSON object, or a bare value for a plain-text tool) to an
    observation's data, or None to drop it."""
    try:
        parsed: Any = json.loads(line)
    except ValueError:
        parsed = line.strip()  # a tool that prints bare values (e.g. a hostname per line)
    if isinstance(parsed, dict):
        if tool == "nuclei":
            return _nuclei(parsed)
        if tool == "katana":
            return _katana(parsed, target_host)
        if tool == "httpx":
            return _httpx(parsed)
        if tool == "subfinder":
            return {"host": parsed.get("host")}
        return parsed
    return {"value": parsed} if parsed else None


def _stdout_items(
    tool: str, payload: dict[str, Any], target_host: str | None
) -> list[dict[str, Any]]:
    """Parse the tool's `stdout` as one JSON object per line (what the JSON-output flags
    produce), mapping each to observation data. Empty for a non-stdout payload."""
    stdout = payload.get("stdout")
    if not isinstance(stdout, str) or not stdout.strip():
        return []
    items: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        data = _map_line(tool, line, target_host)
        if data is not None:
            items.append(data)
    return items


def normalize(
    tool: str, payload: dict[str, Any], *, evidence_cap: int, target: str | None = None
) -> Normalized:
    """Map one tool's raw payload into typed observations plus bounded evidence.

    Real HexStrike returns the tool's output on `stdout` (JSONL, given the JSON-output flags);
    the contract double and older builds return a `results`/`findings` list. Both are handled,
    stdout first. The client guarantees `payload` is a JSON object; shape *within* it is still
    untrusted and handled defensively. `target` scopes katana's on-target filter.
    """
    kind = _TOOL_KIND.get(tool, ObservationKind.OTHER)
    target_host = _host(target)
    items = _stdout_items(tool, payload, target_host) or _results(payload)
    observations = [NormalizedObservation(kind=kind, data=item) for item in items]
    evidence = _evidence(payload, evidence_cap) if payload else None
    return Normalized(tool=tool, observations=tuple(observations), evidence=evidence)
