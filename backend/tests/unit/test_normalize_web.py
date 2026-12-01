"""Spec 006 T022 — the web profile's tools normalize to the right observation kinds.

`normalize` is one pure, total function shared by every profile (its totality and evidence
bounding are pinned in `test_hexstrike_normalize.py`). This file pins the part US2 adds: the
two tools the `web` profile runs beyond recon — `katana` (crawled assets/endpoints) and
`nuclei` (templated web findings) — land as the kinds the results store and the Spec 007
workspace will group on, and the same defensive handling of malformed input applies.
"""

from __future__ import annotations

from src.services.scans.backends.hexstrike.normalize import ObservationKind, normalize


def test_katana_endpoints_are_assets() -> None:
    out = normalize(
        "katana",
        {"results": [{"endpoint": "https://x.example.com/login"}, {"endpoint": "/admin"}]},
        evidence_cap=10_000,
    )
    assert out.tool == "katana"
    assert len(out.observations) == 2
    assert all(o.kind is ObservationKind.ASSET for o in out.observations)


def test_nuclei_findings_are_web_findings() -> None:
    out = normalize(
        "nuclei",
        {"findings": [{"template-id": "CVE-2024-0001", "severity": "high"}]},
        evidence_cap=10_000,
    )
    assert len(out.observations) == 1
    assert out.observations[0].kind is ObservationKind.WEB_FINDING
    assert out.observations[0].data["severity"] == "high"


def test_web_tools_tolerate_malformed_output() -> None:
    # A bad web-tool response must not fail the scan: no observations, no raise.
    assert normalize("nuclei", {"findings": "nope"}, evidence_cap=10_000).observations == ()
    assert normalize("katana", {}, evidence_cap=10_000).observations == ()
