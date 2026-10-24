"""Unit tests for the security primitives (T021-T023) and pagination (T036).

These run without a database because the properties under test are pure: hashing,
digesting, constant-time comparison, expiry arithmetic, and cursor round-tripping.
Every one of them is something a plausible refactor could silently break.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from src.api.errors import ValidationFailedError
from src.api.pagination import MAX_LIMIT, Cursor, normalize_limit
from src.core.ids import new_id
from src.core.security import (
    AccessTokenError,
    build_tenant_token,
    decode_access_token,
    generate_token,
    hash_token,
    is_expired,
    is_not_yet_valid,
    issue_access_token,
    organization_from_tenant_token,
    tokens_equal,
)


class TestTokenMaterial:
    def test_tokens_are_unique_and_long(self) -> None:
        tokens = {generate_token() for _ in range(200)}
        assert len(tokens) == 200
        # 256 bits, url-safe base64 — comfortably above any brute-force concern.
        assert all(len(t) >= 40 for t in tokens)

    def test_hash_is_deterministic_and_hides_the_token(self) -> None:
        token = generate_token()
        digest = hash_token(token)
        assert digest == hash_token(token)
        assert len(digest) == 32
        assert token.encode() not in digest

    def test_different_tokens_hash_differently(self) -> None:
        assert hash_token("a" * 40) != hash_token("b" * 40)

    def test_constant_time_comparison(self) -> None:
        a = hash_token("same")
        assert tokens_equal(a, hash_token("same"))
        assert not tokens_equal(a, hash_token("different"))


class TestTenantTokens:
    """Spec 005 T011 — the `<organization_id>.<secret>` shape refresh, the pending sign-in
    and the recovery cancel link share (research R2)."""

    def test_the_prefix_round_trips(self) -> None:
        organization = uuid4()
        assert organization_from_tenant_token(build_tenant_token(organization)) == organization

    def test_the_secret_half_is_a_full_token(self) -> None:
        _, secret = build_tenant_token(uuid4()).split(".", 1)
        assert len(secret) >= 40

    @pytest.mark.parametrize("value", ["", "no-separator", "not-a-uuid.secret", ".secret"])
    def test_anything_malformed_has_no_organization(self, value: str) -> None:
        assert organization_from_tenant_token(value) is None


class TestClockSkewLeeway:
    """Spec Edge Cases — clock skew must not reject a token that is genuinely valid."""

    def test_clearly_expired_is_expired(self) -> None:
        assert is_expired(datetime.now(UTC) - timedelta(hours=1))

    def test_clearly_valid_is_not_expired(self) -> None:
        assert not is_expired(datetime.now(UTC) + timedelta(hours=1))

    def test_just_past_expiry_is_tolerated_within_leeway(self) -> None:
        """A few seconds of drift between client and server must not lock a user out."""
        assert not is_expired(datetime.now(UTC) - timedelta(seconds=5), leeway_seconds=30)

    def test_beyond_the_leeway_is_still_expired(self) -> None:
        assert is_expired(datetime.now(UTC) - timedelta(seconds=120), leeway_seconds=30)

    def test_naive_datetimes_are_treated_as_utc(self) -> None:
        """Storage is timestamptz, but a naive value must not silently invert the check."""
        naive_past = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=2)
        assert is_expired(naive_past)

    def test_not_yet_valid_respects_leeway(self) -> None:
        assert is_not_yet_valid(datetime.now(UTC) + timedelta(minutes=5))
        assert not is_not_yet_valid(datetime.now(UTC) + timedelta(seconds=5), leeway_seconds=30)


class TestAccessTokens:
    def test_round_trip_preserves_claims(self) -> None:
        user, org, sid = str(uuid4()), str(uuid4()), str(uuid4())
        token, ttl = issue_access_token(
            user_id=user, organization_id=org, session_id=sid, auth_factors=["password"]
        )
        claims = decode_access_token(token)

        assert claims["sub"] == user
        assert claims["org"] == org
        assert claims["sid"] == sid
        assert claims["amr"] == ["password"]
        assert ttl > 0

    def test_organization_is_carried_in_the_token(self) -> None:
        """The tenant boundary travels with the actor and is never re-derived later."""
        org = str(uuid4())
        token, _ = issue_access_token(
            user_id=str(uuid4()), organization_id=org, session_id=str(uuid4()), auth_factors=[]
        )
        assert decode_access_token(token)["org"] == org

    def test_tampered_token_is_rejected(self) -> None:
        token, _ = issue_access_token(
            user_id=str(uuid4()),
            organization_id=str(uuid4()),
            session_id=str(uuid4()),
            auth_factors=[],
        )
        head, payload, signature = token.split(".")
        forged = f"{head}.{payload}.{signature[:-4]}AAAA"
        with pytest.raises(AccessTokenError):
            decode_access_token(forged)

    def test_garbage_is_rejected(self) -> None:
        with pytest.raises(AccessTokenError):
            decode_access_token("not-a-token")

    def test_unsigned_token_is_rejected(self) -> None:
        """`alg: none` is the classic JWT bypass; the decoder pins the algorithm."""
        import base64
        import json

        def b64(data: dict[str, object]) -> str:
            raw = json.dumps(data).encode()
            return base64.urlsafe_b64encode(raw).decode().rstrip("=")

        forged = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': 'x', 'org': 'y'})}."
        with pytest.raises(AccessTokenError):
            decode_access_token(forged)


class TestIdentifiers:
    def test_ids_are_unique(self) -> None:
        assert len({new_id() for _ in range(1000)}) == 1000

    def test_ids_are_version_7(self) -> None:
        assert new_id().version == 7

    def test_ids_are_time_ordered(self) -> None:
        """The property that makes them index well and keeps listings stable."""
        import time

        first = new_id()
        time.sleep(0.01)
        second = new_id()
        assert first < second


class TestPaginationCursor:
    def test_round_trip(self) -> None:
        original = Cursor(occurred_at=datetime.now(UTC), row_id=uuid4())
        decoded = Cursor.decode(original.encode())
        assert decoded.row_id == original.row_id
        assert decoded.occurred_at == original.occurred_at

    def test_cursor_is_opaque(self) -> None:
        cursor = Cursor(occurred_at=datetime.now(UTC), row_id=UUID(int=1))
        assert "|" not in cursor.encode()

    @pytest.mark.parametrize("bad", ["", "!!!!", "Zm9vYmFy", "///"])
    def test_malformed_cursor_is_a_validation_error_not_a_crash(self, bad: str) -> None:
        with pytest.raises(ValidationFailedError):
            Cursor.decode(bad)

    def test_limit_bounds(self) -> None:
        assert normalize_limit(None) > 0
        assert normalize_limit(10) == 10
        with pytest.raises(ValidationFailedError):
            normalize_limit(0)
        with pytest.raises(ValidationFailedError):
            normalize_limit(MAX_LIMIT + 1)
