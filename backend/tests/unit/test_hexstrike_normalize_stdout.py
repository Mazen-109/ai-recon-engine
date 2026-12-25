"""Spec 006 (trial fix #4) — normalizing the *real* HexStrike response shape.

Real HexStrike returns the tool's output on `stdout` as one JSON object per line (given the
JSON-output flags the profile now sends), not a `results` list. These cases are grounded in
responses captured from a real HexStrike run against a throwaway target: nuclei `-jsonl`,
katana JSONL, the target-died empty-stdout success, and a plain-text discovery fallback.
"""

from __future__ import annotations

import json

from src.services.scans.backends.hexstrike.normalize import ObservationKind, normalize

# One nuclei `-jsonl` finding, with the real field names (`template-id`, nested `info`).
_NUCLEI_LINES = [
    {
        "template-id": "swagger-api",
        "info": {"name": "Public Swagger API - Detect", "severity": "info"},
        "type": "http",
        "host": "172.29.0.3:3000",
        "url": "http://172.29.0.3:3000",
        "matched-at": "http://172.29.0.3:3000/api-docs/swagger.json",
    },
    {
        "template-id": "prometheus-metrics",
        "info": {"name": "Prometheus Metrics - Detect", "severity": "medium"},
        "type": "http",
        "host": "172.29.0.3:3000",
        "url": "http://172.29.0.3:3000",
        "matched-at": "http://172.29.0.3:3000/metrics",
    },
]

# katana JSONL: on-target page, an on-target asset, an off-target URL found in JS with no
# response (max-depth), and an off-target host. Only the first two are real crawl results.
_KATANA_LINES = [
    {
        "request": {"method": "GET", "endpoint": "http://172.29.0.3:3000"},
        "response": {"status_code": 200},
    },
    {
        "request": {"method": "GET", "endpoint": "http://172.29.0.3:3000/main.js"},
        "response": {"status_code": 200},
    },
    {"request": {"endpoint": "https://www.youtube.com/watch"}},  # no response → drop
    {
        "request": {"endpoint": "https://www.w3.org/2000/svg"},
        "response": {"status_code": 200},
    },  # off-target host → drop
]


def _stdout_payload(objs: list[dict]) -> dict:
    """The real envelope: tool output on stdout as JSONL, with the success fields."""
    return {
        "stdout": "\n".join(json.dumps(o) for o in objs),
        "stderr": "<banner>",
        "return_code": 0,
        "success": True,
        "timed_out": False,
    }


def test_nuclei_jsonl_stdout_becomes_web_findings() -> None:
    out = normalize(
        "nuclei",
        _stdout_payload(_NUCLEI_LINES),
        evidence_cap=100_000,
        target="http://172.29.0.3:3000",
    )
    assert len(out.observations) == 2
    assert all(o.kind is ObservationKind.WEB_FINDING for o in out.observations)
    first = out.observations[0].data
    assert first["template_id"] == "swagger-api"
    assert first["severity"] == "info"
    assert first["name"] == "Public Swagger API - Detect"
    assert first["matched_at"].endswith("/swagger.json")


def test_nuclei_keeps_matcher_name_so_header_findings_stay_distinct() -> None:
    """ "HTTP Missing Security Headers" emits one finding per header, distinguished only by
    `matcher-name`. Dropping it collapsed them into identical rows; keep it so each header's
    finding is its own observation."""
    lines = [
        {
            "template-id": "http-missing-security-headers",
            "info": {"name": "HTTP Missing Security Headers", "severity": "info"},
            "type": "http",
            "host": "172.29.0.3:3000",
            "url": "http://172.29.0.3:3000",
            "matched-at": "http://172.29.0.3:3000",
            "matcher-name": name,
        }
        for name in ("content-security-policy", "strict-transport-security")
    ]
    out = normalize(
        "nuclei", _stdout_payload(lines), evidence_cap=100_000, target="http://172.29.0.3:3000"
    )
    matchers = [o.data["matcher_name"] for o in out.observations]
    assert matchers == ["content-security-policy", "strict-transport-security"]
    # The two rows are genuinely different now, not identical.
    assert out.observations[0].data != out.observations[1].data


def test_katana_keeps_on_target_entries_and_drops_the_rest() -> None:
    out = normalize(
        "katana",
        _stdout_payload(_KATANA_LINES),
        evidence_cap=100_000,
        target="http://172.29.0.3:3000",
    )
    urls = [o.data["url"] for o in out.observations]
    assert urls == ["http://172.29.0.3:3000", "http://172.29.0.3:3000/main.js"]
    assert all(o.kind is ObservationKind.ASSET for o in out.observations)


def test_a_succeeded_but_empty_stdout_yields_no_observations_not_error() -> None:
    """A target that died mid-run comes back success=true with empty stdout; that is zero
    observations, handled, not a crash."""
    payload = {"stdout": "", "stderr": "", "return_code": 0, "success": True, "timed_out": False}
    out = normalize("nuclei", payload, evidence_cap=10_000, target="http://x")
    assert out.observations == ()


def test_subfinder_plaintext_lines_fall_back_to_values() -> None:
    """If a discovery tool emits bare hostnames (not JSON), each line is still an asset."""
    payload = {"stdout": "a.example.com\nb.example.com\n", "success": True, "return_code": 0}
    out = normalize("subfinder", payload, evidence_cap=10_000, target="example.com")
    assert [o.data["value"] for o in out.observations] == ["a.example.com", "b.example.com"]
    assert all(o.kind is ObservationKind.ASSET for o in out.observations)


def test_stdout_shape_takes_precedence_but_results_still_work() -> None:
    """The contract double still returns a `results` list; that path is unchanged."""
    out = normalize("subfinder", {"results": [{"host": "h.example.com"}]}, evidence_cap=10_000)
    assert len(out.observations) == 1
    assert out.observations[0].data == {"host": "h.example.com"}
