"""Immediate access-token revocation.

**Design note — a reconciliation made during implementation.**

research.md R1 chose short-lived stateless access tokens and accepted that "a revoked
session dies within one access-token lifetime". But FR-009 says sessions end *when*
the password changes, and quickstart.md Scenario 6 asserts the other browser's token
is rejected immediately, not within fifteen minutes. Those cannot both be satisfied
by a purely stateless token.

Three options were considered:

1. Accept the 15-minute window and weaken the quickstart assertion. Rejected: for a
   security product, "your stolen session keeps working for a quarter of an hour
   after you change your password" is precisely the property a user changes their
   password to avoid.
2. Look the session up in PostgreSQL on every request. Correct but adds a database
   round trip to every authenticated call — the cost R1 chose stateless tokens to
   avoid.
3. **A bounded revocation cache in Redis (this module).** Two key shapes, both with a
   TTL equal to the access-token lifetime, because a token older than that is expired
   anyway. The set therefore stays small no matter how long the service runs.

Option 3 keeps the stateless fast path (one Redis GET, sub-millisecond, against a
dependency the platform already requires) and makes FR-009 literally true. The
15-minute window in R1 is superseded.
"""

from __future__ import annotations

from uuid import UUID

import redis.asyncio as redis

from src.core.config import get_settings
from src.core.rate_limit import get_redis


def _session_key(*, organization_id: UUID, session_id: UUID) -> str:
    return f"revoked:{organization_id}:session:{session_id}"


def _user_cutoff_key(*, organization_id: UUID, user_id: UUID) -> str:
    return f"revoked:{organization_id}:user-before:{user_id}"


class RevocationCache:
    """T168 — every key is tenant-namespaced (Constitution III).

    The organization prefix buys nothing against collision: both ids are UUIDs and
    two tenants cannot share one. It is here because III admits no exception, and
    because the alternative is a cache whose keys are addressable by an id alone —
    the same shape as the unscoped query this project rejects at the repository
    layer. Every caller already holds the organization, so the prefix costs a
    parameter.
    """

    def __init__(self, client: redis.Redis | None = None) -> None:
        self._redis = client

    @property
    def redis(self) -> redis.Redis:
        return self._redis or get_redis()

    async def revoke_session(self, *, organization_id: UUID, session_id: UUID) -> None:
        """Individual sign-out or a user ending one session from the settings page."""
        ttl = get_settings().access_token_ttl_seconds
        await self.redis.set(
            _session_key(organization_id=organization_id, session_id=session_id), "1", ex=ttl
        )

    async def revoke_user_before(
        self, *, organization_id: UUID, user_id: UUID, issued_before: int
    ) -> None:
        """Invalidate every access token this user holds that was issued before now.

        Used on password change and password reset (FR-009). Storing a cutoff rather
        than enumerating session ids means a session created concurrently with the
        password change is also caught — enumeration has a race here, a cutoff does
        not.
        """
        ttl = get_settings().access_token_ttl_seconds
        await self.redis.set(
            _user_cutoff_key(organization_id=organization_id, user_id=user_id),
            str(issued_before),
            ex=ttl,
        )

    async def is_revoked(
        self, *, organization_id: UUID, session_id: UUID, user_id: UUID, issued_at: int
    ) -> bool:
        pipe = self.redis.pipeline()
        pipe.get(_session_key(organization_id=organization_id, session_id=session_id))
        pipe.get(_user_cutoff_key(organization_id=organization_id, user_id=user_id))
        session_flag, cutoff = await pipe.execute()

        if session_flag is not None:
            return True
        if cutoff is not None:
            try:
                # `<` not `<=`: a token minted in the same second as the password
                # change is the caller's own new session and must survive.
                return issued_at < int(cutoff)
            except (TypeError, ValueError):
                return False
        return False


_cache: RevocationCache | None = None


def get_revocation_cache() -> RevocationCache:
    global _cache
    if _cache is None:
        _cache = RevocationCache()
    return _cache
