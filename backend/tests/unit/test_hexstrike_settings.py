"""Spec 006 T002 — pin the HexStrike settings so a careless edit is a failing test."""

from __future__ import annotations

from src.core.config import Settings


def _settings(**overrides: object) -> Settings:
    base = {
        "database_url": "postgresql+asyncpg://recon_app:x@127.0.0.1:1/x",
        "auth_database_url": "postgresql+asyncpg://recon_auth:x@127.0.0.1:1/x",
        "migration_database_url": "postgresql+asyncpg://postgres:x@127.0.0.1:1/x",
        "secret_key": "ci-only-insecure-key-never-used-outside-tests",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_defaults_are_conservative() -> None:
    s = _settings()
    assert s.hexstrike_base_url == ""  # disabled unless configured
    assert s.hexstrike_token is None
    assert s.hexstrike_tool_timeout_seconds == 120.0
    assert s.hexstrike_health_timeout_seconds == 5.0
    assert s.hexstrike_evidence_max_bytes == 1_048_576
    assert s.hexstrike_max_tools_per_scan == 25
    assert s.hexstrike_payload_max_bytes == 5_242_880


def test_token_is_secret_and_not_rendered() -> None:
    s = _settings(hexstrike_token="super-secret-token")
    # A SecretStr never renders its value in logs/repr.
    assert "super-secret-token" not in repr(s)
    assert s.hexstrike_token is not None
    assert s.hexstrike_token.get_secret_value() == "super-secret-token"
