"""T146 — session lifetime arithmetic (FR-008, research.md R1).

Two independent limits govern a session, and whichever bites first wins:

* **Idle** — 30 minutes since `last_active_at`. `last_active_at` advances on refresh
  rather than on every request, so the clock costs no extra write on the hot path. The
  one other write is a password change, which re-stamps the session that made it.
* **Absolute** — 30 days since `issued_at`, surviving rotation. This is what stops an
  attacker holding a stolen session indefinitely by refreshing inside every idle
  window; without it, "idle timeout" is not a bound on session lifetime at all.

A third test is not about time passing. A session minted before the user's last
password change is dead whatever its windows say (`predates_password_change`). Explicit
revocation already ends those sessions; the comparison is the second line behind it.

The 15-minute access token and the 30-minute idle window interact deliberately: a user
idle for 15 to 30 minutes refreshes silently and continues; past 30 minutes the refresh
is refused and they re-authenticate.

Kept as pure functions on purpose — session expiry is the kind of arithmetic that is
easy to get subtly wrong and hard to notice, because the failure mode (a window that
never closes) looks exactly like everything working.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.core.config import get_settings


def _as_utc(value: datetime) -> datetime:
    """Treat a naive timestamp as UTC.

    Rows can come back tz-naive depending on the driver path. Interpreting those as
    local time would shift the window by the server's offset and expire sessions early
    or late — silently, and differently per deployment.
    """
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def idle_expiry(last_active_at: datetime) -> datetime:
    """When a session goes stale if nothing further happens."""
    seconds = get_settings().session_idle_timeout_seconds
    return _as_utc(last_active_at) + timedelta(seconds=seconds)


def absolute_expiry(issued_at: datetime) -> datetime:
    """The hard cap, unaffected by activity or rotation."""
    seconds = get_settings().refresh_token_absolute_ttl_seconds
    return _as_utc(issued_at) + timedelta(seconds=seconds)


def is_session_live(
    *,
    last_active_at: datetime,
    issued_at: datetime,
    now: datetime | None = None,
) -> bool:
    """True while both the idle window and the absolute cap still hold."""
    moment = _as_utc(now) if now is not None else datetime.now(UTC)
    return moment <= idle_expiry(last_active_at) and moment <= absolute_expiry(issued_at)


def predates_password_change(*, last_active_at: datetime, password_changed_at: datetime) -> bool:
    """True when the session was last stamped before the user's password changed.

    ``last_active_at`` rather than ``issued_at``, because ``issued_at`` is the *family's*
    start and survives rotation: a session refreshed a minute after a change would still
    carry an ``issued_at`` from before it. ``last_active_at`` is written when each row is
    minted, and the password change re-stamps the caller's own row with the same instant
    it writes to ``password_changed_at``. Equal therefore means "the session that made the
    change", which FR-026 keeps, so the comparison is strict.
    """
    return _as_utc(last_active_at) < _as_utc(password_changed_at)
