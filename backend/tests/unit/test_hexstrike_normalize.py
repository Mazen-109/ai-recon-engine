"""Spec 006 T019/T022 — normalization is pure and total: malformed input yields no
observations rather than raising, and oversized evidence is truncated and flagged."""

from __future__ import annotations

from src.services.scans.backends.hexstrike.normalize import (
    ObservationKind,
    normalize,
)


def test_recon_results_map_to_kind() -> None:
    out = normalize(
        "subfinder",
        {"results": [{"host": "a.example.com"}, {"host": "b.example.com"}]},
        evidence_cap=10_000,
    )
    assert out.tool == "subfinder"
    assert len(out.observations) == 2
    assert all(o.kind is ObservationKind.ASSET for o in out.observations)
    assert out.observations[0].data == {"host": "a.example.com"}


def test_unknown_tool_falls_back_to_other() -> None:
    out = normalize("mystery", {"results": [{"x": 1}]}, evidence_cap=10_000)
    assert out.observations[0].kind is ObservationKind.OTHER


def test_findings_key_is_accepted() -> None:
    out = normalize("nuclei", {"findings": [{"template": "cve"}]}, evidence_cap=10_000)
    assert len(out.observations) == 1
    assert out.observations[0].kind is ObservationKind.WEB_FINDING


def test_malformed_payload_yields_no_observations_not_error() -> None:
    assert normalize("subfinder", {}, evidence_cap=10_000).observations == ()
    assert normalize("subfinder", {"results": "nope"}, evidence_cap=10_000).observations == ()
    # non-dict items are dropped, dict items kept
    out = normalize("subfinder", {"results": ["x", {"host": "h"}]}, evidence_cap=10_000)
    assert len(out.observations) == 1


def test_oversized_evidence_is_truncated_and_flagged() -> None:
    big = {"results": [{"blob": "A" * 5000}]}
    out = normalize("httpx", big, evidence_cap=1024)
    assert out.evidence is not None
    assert out.evidence.truncated is True
    assert out.evidence.byte_size <= 1024


def test_small_evidence_is_not_truncated() -> None:
    out = normalize("httpx", {"results": [{"ok": True}]}, evidence_cap=10_000)
    assert out.evidence is not None
    assert out.evidence.truncated is False
