"""Spec 006 T017 — the per-scan intensity cap is enforced in the worker, before dispatch.

A profile names a fixed tool list; `capped_tools` truncates it to
`hexstrike_max_tools_per_scan`. The cap is the platform's decision about how hard one scan
may press a target (FR-019), so it is applied here and never delegated to a tool flag a
backend could ignore. Pure, so it is pinned without the stack.
"""

from __future__ import annotations

from src.core.config import Settings
from src.services.scans.backends.hexstrike.profiles import ScanProfile, tools_for
from src.services.scans.backends.hexstrike.step import capped_tools


def _settings(**overrides: object) -> Settings:
    base = {
        "database_url": "postgresql+asyncpg://recon_app:x@127.0.0.1:1/x",
        "auth_database_url": "postgresql+asyncpg://recon_auth:x@127.0.0.1:1/x",
        "migration_database_url": "postgresql+asyncpg://postgres:x@127.0.0.1:1/x",
        "secret_key": "ci-only-insecure-key-never-used-outside-tests",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_default_cap_admits_the_whole_recon_profile() -> None:
    s = _settings()  # default cap 25, recon has 4 tools
    assert capped_tools(ScanProfile.RECON, s) == tools_for(ScanProfile.RECON)


def test_cap_truncates_to_the_configured_limit() -> None:
    s = _settings(hexstrike_max_tools_per_scan=2)
    capped = capped_tools(ScanProfile.WEB, s)
    assert len(capped) == 2
    # Truncation keeps the profile's leading, declared order — not an arbitrary subset.
    assert capped == tools_for(ScanProfile.WEB)[:2]


def test_cap_never_introduces_a_tool_outside_the_profile() -> None:
    s = _settings(hexstrike_max_tools_per_scan=100)
    for profile in ScanProfile:
        capped = capped_tools(profile, s)
        assert set(capped).issubset(set(tools_for(profile)))
        assert len(capped) == len(tools_for(profile))  # cap above the list is a no-op
