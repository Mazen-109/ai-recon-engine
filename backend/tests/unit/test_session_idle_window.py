"""T144 — session idle window (FR-008, clarified 2026-07-29).

A session expires after **30 minutes of inactivity**, with a 30-day absolute cap that
survives rotation.

Both directions are asserted deliberately. A test that only proves "31 minutes is
expired" passes just as happily against a timeout that fires at one second as against
one that fires at thirty minutes — and a timeout that never fires is the failure mode
that actually ships, because nothing user-visible goes wrong.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.core.config import get_settings
from src.core.session_policy import (
    absolute_expiry,
    idle_expiry,
    is_session_live,
    predates_password_change,
)

IDLE_MINUTES = 30
ABSOLUTE_DAYS = 30


def _at(minutes_ago: float = 0, days_ago: float = 0) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes_ago, days=days_ago)


class TestConfiguredPolicy:
    def test_idle_timeout_is_thirty_minutes(self) -> None:
        assert get_settings().session_idle_timeout_seconds == IDLE_MINUTES * 60

    def test_absolute_cap_is_thirty_days(self) -> None:
        assert get_settings().refresh_token_absolute_ttl_seconds == ABSOLUTE_DAYS * 24 * 3600

    def test_no_fourteen_day_idle_rule_survives(self) -> None:
        """The superseded 14-day refresh lifetime is a *different* rule, not a looser
        version of this one. Leaving both would mean two expiry semantics in one
        codebase and no way to tell which governs.
        """
        s = get_settings()
        assert not hasattr(s, "refresh_token_ttl_seconds"), (
            "refresh_token_ttl_seconds is superseded by session_idle_timeout_seconds"
        )


class TestIdleWindow:
    def test_session_idle_for_twentynine_minutes_is_live(self) -> None:
        assert is_session_live(last_active_at=_at(minutes_ago=29), issued_at=_at(minutes_ago=29))

    def test_session_idle_for_thirtyone_minutes_is_expired(self) -> None:
        assert not is_session_live(
            last_active_at=_at(minutes_ago=31), issued_at=_at(minutes_ago=31)
        )

    def test_boundary_is_thirty_minutes(self) -> None:
        assert is_session_live(
            last_active_at=_at(minutes_ago=29.5), issued_at=_at(minutes_ago=29.5)
        )
        assert not is_session_live(
            last_active_at=_at(minutes_ago=30.5), issued_at=_at(minutes_ago=30.5)
        )

    def test_idle_expiry_is_last_active_plus_thirty_minutes(self) -> None:
        last_active = datetime(2026, 7, 29, 12, 0, tzinfo=UTC)
        assert idle_expiry(last_active) == datetime(2026, 7, 29, 12, 30, tzinfo=UTC)

    def test_activity_extends_the_window(self) -> None:
        """A session active 40 minutes ago but refreshed 5 minutes ago is live.

        `last_active_at` advances on refresh, so a working user is never logged out
        mid-task; only genuine inactivity expires a session.
        """
        assert is_session_live(last_active_at=_at(minutes_ago=5), issued_at=_at(minutes_ago=40))


class TestAbsoluteCap:
    def test_continuously_active_session_still_dies_at_thirty_days(self) -> None:
        """The cap is what stops an attacker holding a stolen session forever by
        refreshing it inside every idle window.
        """
        assert not is_session_live(last_active_at=_at(minutes_ago=1), issued_at=_at(days_ago=31))

    def test_session_just_under_the_cap_is_live(self) -> None:
        assert is_session_live(last_active_at=_at(minutes_ago=1), issued_at=_at(days_ago=29))

    def test_absolute_expiry_is_issued_at_plus_thirty_days(self) -> None:
        issued = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
        assert absolute_expiry(issued) == datetime(2026, 7, 31, 12, 0, tzinfo=UTC)

    def test_whichever_limit_bites_first_governs(self) -> None:
        # Idle breached, absolute fine.
        assert not is_session_live(last_active_at=_at(minutes_ago=45), issued_at=_at(days_ago=1))
        # Absolute breached, idle fine.
        assert not is_session_live(last_active_at=_at(minutes_ago=1), issued_at=_at(days_ago=40))


class TestPasswordChangeComparison:
    """Strict on purpose: the change re-stamps the caller's session with the same instant
    it writes to `password_changed_at`, so equal is the session FR-026 keeps."""

    def test_a_session_stamped_before_the_change_predates_it(self) -> None:
        changed = _at()
        assert predates_password_change(
            last_active_at=changed - timedelta(microseconds=1), password_changed_at=changed
        )

    def test_the_session_stamped_with_the_change_does_not(self) -> None:
        changed = _at()
        assert not predates_password_change(last_active_at=changed, password_changed_at=changed)

    def test_a_session_minted_after_the_change_does_not(self) -> None:
        changed = _at(minutes_ago=1)
        assert not predates_password_change(last_active_at=_at(), password_changed_at=changed)

    def test_a_naive_stamp_is_read_as_utc(self) -> None:
        changed = _at()
        naive_before = (changed - timedelta(minutes=1)).replace(tzinfo=None)
        assert predates_password_change(last_active_at=naive_before, password_changed_at=changed)


class TestRevocationReasons:
    """Finding N4 — rotation must be distinguishable from a sign-out."""

    def test_rotated_is_a_distinct_reason(self) -> None:
        from src.models.session import RevokedReason

        assert RevokedReason.ROTATED != RevokedReason.LOGOUT
        assert RevokedReason.ROTATED.value == "rotated"

    def test_model_enum_matches_the_migration(self) -> None:
        """The two drifted before: the model declared reasons the database never had.

        Comparing them here means adding a value in one place and not the other fails
        in the fast tier rather than as a constraint violation at runtime.
        """
        import importlib.util
        from pathlib import Path

        from src.models.session import RevokedReason

        migration = (
            Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0003_identity.py"
        )
        spec = importlib.util.spec_from_file_location("m0003", migration)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        # Spec 005's `0016` added two labels; the migrations together are the type.
        later = migration.with_name("0016_second_factors.py")
        spec16 = importlib.util.spec_from_file_location("m0016", later)
        assert spec16 is not None and spec16.loader is not None
        module16 = importlib.util.module_from_spec(spec16)
        spec16.loader.exec_module(module16)

        assert set(module.REVOKED_REASON) | set(module16.NEW_REVOKED_REASONS) == {
            r.value for r in RevokedReason
        }


class TestNaiveDatetimes:
    def test_naive_timestamps_are_treated_as_utc(self) -> None:
        """Rows read back from PostgreSQL can arrive tz-naive depending on the driver
        path; treating them as local time would shift the window by the server's
        offset and silently expire sessions early or late.
        """
        naive = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)
        assert is_session_live(last_active_at=naive, issued_at=naive)

    @pytest.mark.parametrize("minutes", [31, 60, 24 * 60])
    def test_naive_expired_timestamps_still_expire(self, minutes: int) -> None:
        naive = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=minutes)
        assert not is_session_live(last_active_at=naive, issued_at=naive)
