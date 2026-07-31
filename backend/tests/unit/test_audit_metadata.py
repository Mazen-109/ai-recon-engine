"""T033 — no credential-shaped key can reach ``audit_entries.metadata`` (SC-008).

The audit table is append-only, so anything that lands in it is there forever and
readable by anyone with audit access. That makes the metadata allowlist a durable
disclosure boundary, not a formatting preference.
"""

from __future__ import annotations

import pytest

from src.models.audit_entry import AuditAction
from src.services.audit import (
    METADATA_ALLOWLIST,
    AuditMetadataError,
    sanitize_metadata,
)


class TestAllowlist:
    def test_every_action_has_an_allowlist_entry(self) -> None:
        """A new action without an explicit entry must not silently accept anything."""
        missing = set(AuditAction) - set(METADATA_ALLOWLIST)
        assert not missing, f"actions missing a metadata allowlist: {sorted(missing)}"

    def test_unlisted_keys_are_dropped(self) -> None:
        out = sanitize_metadata(
            AuditAction.PROJECT_CREATED,
            {"project_name": "Acme", "internal_note": "should not persist"},
        )
        assert out == {"project_name": "Acme"}

    def test_listed_keys_survive(self) -> None:
        out = sanitize_metadata(
            AuditAction.PROJECT_RENAMED,
            {"previous_name": "Old", "project_name": "New"},
        )
        assert out == {"previous_name": "Old", "project_name": "New"}

    def test_empty_and_none_are_safe(self) -> None:
        assert sanitize_metadata(AuditAction.AUTH_LOGOUT, None) == {}
        assert sanitize_metadata(AuditAction.AUTH_LOGOUT, {}) == {}


class TestCredentialShapedKeys:
    @pytest.mark.parametrize(
        "key",
        [
            "password",
            "new_password",
            "token",
            "refresh_token",
            "secret",
            "password_hash",
            "credential",
            "authorization",
            "cookie",
            "api_key",
        ],
    )
    def test_credential_shaped_key_raises(self, key: str) -> None:
        """Loud failure, not a silent drop.

        A silent drop would let a careless caller believe it recorded something it
        did not. Raising surfaces the mistake in the test suite instead.
        """
        with pytest.raises(AuditMetadataError):
            sanitize_metadata(AuditAction.PROJECT_CREATED, {key: "whatever"})

    def test_allowlist_itself_contains_no_credential_shaped_keys(self) -> None:
        forbidden = {"password", "token", "secret", "hash", "credential", "cookie", "key"}
        for action, keys in METADATA_ALLOWLIST.items():
            for key in keys:
                assert not any(f in key.lower() for f in forbidden), (
                    f"{action} allowlists credential-shaped key {key!r}"
                )
