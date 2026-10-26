"""T134 — the retention purge, and the boundary of the role that runs it.

Two halves, and the second is the one that would hurt if it were wrong.

**What gets deleted.** Asserted in both directions on every rule. A purge tested only
for "the old row is gone" passes just as happily when it deletes everything, and a
purge that deletes a live session logs a user out for reasons no one can reconstruct.
Every case below therefore pairs a row that must go with a row that must stay.

**What the role can reach.** `recon_maint` exists to be *less* privileged than
`recon_app`, not differently privileged. If it could read `users`, delete a project,
or touch `audit_entries`, the separation would be decorative — a second credential
with the same blast radius is worse than one, because it is one more thing to leak.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.services.maintenance import (
    MaintenanceNotConfiguredError,
    purge_expired_enrollments,
    purge_expired_pending_sign_ins,
    purge_expired_sessions,
    purge_spent_tokens,
    run_purge,
)

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


@pytest.fixture
async def maint_session(configured_environment: None, database_urls: dict[str, str]):
    """A session on the purge role itself — not the owner, not the app role.

    Running the assertions through the same credential the scheduled job uses is the
    point: a purge that only works as superuser is a purge that will not work.
    """
    engine = create_async_engine(database_urls["maintenance"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


async def _make_org_and_user(owner_session: AsyncSession) -> tuple[UUID, UUID]:
    org_id, user_id = uuid4(), uuid4()
    await owner_session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
    await owner_session.execute(
        text(
            "INSERT INTO organizations (id, name, slug, owner_user_id) "
            "VALUES (:id, 'Purge Org', :slug, :owner)"
        ),
        {"id": org_id, "slug": f"purge-{org_id.hex[:8]}", "owner": user_id},
    )
    await owner_session.execute(
        text(
            "INSERT INTO users (id, organization_id, email, email_normalized, password_hash, "
            "status, timezone) VALUES (:id, :org, :email, :email, 'not-a-hash', 'active', 'UTC')"
        ),
        {"id": user_id, "org": org_id, "email": f"purge-{user_id.hex[:8]}@example.com"},
    )
    await owner_session.commit()
    return org_id, user_id


async def _insert_session(
    owner_session: AsyncSession,
    org_id: UUID,
    user_id: UUID,
    *,
    expires_at: datetime,
    revoked_at: datetime | None = None,
    absolute_expires_at: datetime | None = None,
    previous_session_id: UUID | None = None,
) -> UUID:
    session_id = uuid4()
    # `revoked_reason` is derived in Python rather than by a CASE over `:revoked`.
    # Referencing one bind parameter twice leaves asyncpg unable to infer its type
    # ("could not determine data type of parameter"), and the cast belongs on the
    # enum column regardless.
    await owner_session.execute(
        text(
            "INSERT INTO sessions (id, organization_id, user_id, refresh_token_hash, family_id, "
            "previous_session_id, auth_factors, expires_at, absolute_expires_at, revoked_at, "
            "revoked_reason) VALUES (:id, :org, :user, :hash, :family, :prev, "
            "ARRAY['password']::varchar[], :expires, :absolute, :revoked, "
            "CAST(:reason AS session_revoked_reason))"
        ),
        {
            "id": session_id,
            "org": org_id,
            "user": user_id,
            "hash": session_id.bytes + b"\x00" * 16,
            "family": uuid4(),
            "prev": previous_session_id,
            "expires": expires_at,
            "absolute": absolute_expires_at or (expires_at + timedelta(days=30)),
            "revoked": revoked_at,
            "reason": None if revoked_at is None else "logout",
        },
    )
    await owner_session.commit()
    return session_id


async def _insert_token(
    owner_session: AsyncSession,
    org_id: UUID,
    user_id: UUID,
    *,
    expires_at: datetime,
    consumed_at: datetime | None = None,
) -> UUID:
    token_id = uuid4()
    await owner_session.execute(
        text(
            "INSERT INTO one_time_tokens (id, organization_id, user_id, purpose, token_hash, "
            "expires_at, consumed_at) VALUES (:id, :org, :user, 'email_confirmation', :hash, "
            ":expires, :consumed)"
        ),
        {
            "id": token_id,
            "org": org_id,
            "user": user_id,
            "hash": token_id.bytes + b"\xff" * 16,
            "expires": expires_at,
            "consumed": consumed_at,
        },
    )
    await owner_session.commit()
    return token_id


async def _exists(owner_session: AsyncSession, table: str, row_id: UUID) -> bool:
    # `table` is always a literal from this module. The row id is a bind parameter.
    sql = f"SELECT count(*) FROM {table} WHERE id = :id"  # noqa: S608
    found = (await owner_session.execute(text(sql), {"id": row_id})).scalar_one()
    return int(found) > 0


class TestSessionRetention:
    async def test_deletes_long_dead_sessions_and_keeps_live_ones(
        self, owner_session, maint_session
    ) -> None:
        org_id, user_id = await _make_org_and_user(owner_session)

        long_revoked = await _insert_session(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(days=90),
            revoked_at=NOW - timedelta(days=90),
        )
        idle_expired = await _insert_session(
            owner_session, org_id, user_id, expires_at=NOW - timedelta(days=60)
        )
        # Dead, but inside the grace window — forensics may still want it.
        recently_dead = await _insert_session(
            owner_session, org_id, user_id, expires_at=NOW - timedelta(days=2)
        )
        live = await _insert_session(
            owner_session, org_id, user_id, expires_at=NOW + timedelta(minutes=20)
        )

        async with maint_session.begin():
            deleted = await purge_expired_sessions(maint_session, retention_days=30)

        assert deleted >= 2
        assert not await _exists(owner_session, "sessions", long_revoked)
        assert not await _exists(owner_session, "sessions", idle_expired)
        assert await _exists(owner_session, "sessions", recently_dead), (
            "a session dead for two days is inside the 30-day grace window and must "
            "survive — deleting it destroys the record while it is still being read"
        )
        assert await _exists(owner_session, "sessions", live), (
            "a live session was purged; this signs a working user out"
        )

    async def test_a_rotation_chain_does_not_block_the_purge(
        self, owner_session, maint_session
    ) -> None:
        """`previous_session_id` is a self-FK with no ON DELETE.

        Deleting a predecessor while its successor still points at it raises, which
        would abort the entire purge — so one stale rotation chain would stop every
        other row from ever being cleaned up. This is the case that made the role
        need a column-scoped UPDATE.
        """
        org_id, user_id = await _make_org_and_user(owner_session)

        predecessor = await _insert_session(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(days=90),
            revoked_at=NOW - timedelta(days=90),
        )
        successor = await _insert_session(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW + timedelta(minutes=20),
            previous_session_id=predecessor,
        )

        async with maint_session.begin():
            await purge_expired_sessions(maint_session, retention_days=30)

        assert not await _exists(owner_session, "sessions", predecessor)
        assert await _exists(owner_session, "sessions", successor), (
            "the live successor must survive its predecessor being purged"
        )

        orphan_pointer = (
            await owner_session.execute(
                text("SELECT previous_session_id FROM sessions WHERE id = :id"), {"id": successor}
            )
        ).scalar_one()
        assert orphan_pointer is None


class TestTokenRetention:
    async def test_deletes_spent_and_expired_tokens_but_keeps_usable_ones(
        self, owner_session, maint_session
    ) -> None:
        org_id, user_id = await _make_org_and_user(owner_session)

        consumed = await _insert_token(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(days=30),
            consumed_at=NOW - timedelta(days=30),
        )
        # Never clicked — the common case, and equally useless once expired.
        expired_unused = await _insert_token(
            owner_session, org_id, user_id, expires_at=NOW - timedelta(days=30)
        )
        recently_consumed = await _insert_token(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(hours=2),
            consumed_at=NOW - timedelta(hours=1),
        )
        still_valid = await _insert_token(
            owner_session, org_id, user_id, expires_at=NOW + timedelta(hours=12)
        )

        async with maint_session.begin():
            deleted = await purge_spent_tokens(maint_session, retention_days=7)

        assert deleted >= 2
        assert not await _exists(owner_session, "one_time_tokens", consumed)
        assert not await _exists(owner_session, "one_time_tokens", expired_unused)
        assert await _exists(owner_session, "one_time_tokens", recently_consumed)
        assert await _exists(owner_session, "one_time_tokens", still_valid), (
            "an unexpired confirmation link was deleted; the user's email now 404s"
        )


class TestTheRoleIsNarrowerThanTheApplicationRole:
    """`recon_maint` must be strictly less capable than `recon_app`, not merely different."""

    @pytest.mark.parametrize("table", ["users", "projects", "organizations", "audit_entries"])
    async def test_cannot_read_tables_outside_its_job(self, maint_session, table) -> None:
        with pytest.raises(ProgrammingError) as exc:
            await maint_session.execute(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
        assert "permission denied" in str(exc.value).lower()
        await maint_session.rollback()

    async def test_cannot_delete_audit_entries(self, maint_session) -> None:
        """The immutability guarantee SC-006 rests on must not have a second key."""
        with pytest.raises(ProgrammingError) as exc:
            await maint_session.execute(text("DELETE FROM audit_entries"))
        assert "permission denied" in str(exc.value).lower()
        await maint_session.rollback()

    async def test_cannot_revive_a_session_by_clearing_its_revocation(
        self, owner_session, maint_session
    ) -> None:
        """The UPDATE grant is column-scoped to `previous_session_id` on purpose.

        Table-wide UPDATE would let this role clear `revoked_at` or rewrite
        `expires_at` — turning a cleanup credential into one that can resurrect a
        session someone revoked because it was stolen.
        """
        org_id, user_id = await _make_org_and_user(owner_session)
        revoked = await _insert_session(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(minutes=5),
            revoked_at=NOW - timedelta(minutes=5),
        )

        with pytest.raises(ProgrammingError) as exc:
            await maint_session.execute(
                text("UPDATE sessions SET revoked_at = NULL WHERE id = :id"), {"id": revoked}
            )
        assert "permission denied" in str(exc.value).lower()
        await maint_session.rollback()

    async def test_cannot_bypass_row_level_security(self, maint_session) -> None:
        attributes = (
            await maint_session.execute(
                text("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = 'recon_maint'")
            )
        ).first()
        assert attributes == (False, False)


class TestRunPurge:
    async def test_runs_end_to_end_on_the_maintenance_connection(
        self, configured_environment, owner_session
    ) -> None:
        org_id, user_id = await _make_org_and_user(owner_session)
        doomed = await _insert_session(
            owner_session,
            org_id,
            user_id,
            expires_at=NOW - timedelta(days=90),
            revoked_at=NOW - timedelta(days=90),
        )

        result = await run_purge()

        assert result.total >= 1
        assert not await _exists(owner_session, "sessions", doomed)

    async def test_refuses_to_run_without_its_own_credential(
        self, configured_environment, monkeypatch
    ) -> None:
        """Falling back to the application role would defeat the whole separation, and
        a silent no-op would look exactly like a clean database.

        The unset is done by replacing the settings object, **not** by deleting the
        environment variable. `delenv` was the first attempt and it made this test
        depend on the developer's filesystem: pydantic-settings falls back to `.env`,
        so the moment `MAINTENANCE_DATABASE_URL` was added there the variable came
        back and the test failed — on a working tree, not on a bug.
        """
        from src.services import maintenance

        unconfigured = maintenance.get_settings().model_copy(
            update={"maintenance_database_url": None}
        )
        monkeypatch.setattr(maintenance, "get_settings", lambda: unconfigured)

        # `run_purge()`, not `maintenance_engine()`. The factory raising is not the
        # property worth protecting — the scheduled entry point refusing to run is.
        # Asserting on the factory would still pass if someone wrapped the call in
        # `except MaintenanceNotConfiguredError: return PurgeResult(0, 0)`, which is
        # exactly the silent no-op this test's docstring argues against.
        with pytest.raises(MaintenanceNotConfiguredError):
            await run_purge()


# ── Spec 005 T058 — pending sign-ins and unproved enrollments ─────────────────────


async def _insert_pending_sign_in(owner_session, org_id, user_id, *, expires_at) -> UUID:
    row_id = uuid4()
    await owner_session.execute(
        text(
            "INSERT INTO pending_sign_ins (id, organization_id, user_id, token_hash, expires_at)"
            " VALUES (:id, :o, :u, :h, :e)"
        ),
        {"id": row_id, "o": org_id, "u": user_id, "h": row_id.bytes * 2, "e": expires_at},
    )
    await owner_session.commit()
    return row_id


async def _insert_factor(owner_session, org_id, user_id, *, status, expires_at) -> UUID:
    row_id = uuid4()
    await owner_session.execute(
        text(
            "INSERT INTO second_factors (id, organization_id, user_id, kind, status,"
            " sealed_secret, expires_at, proved_at)"
            " VALUES (:id, :o, :u, 'totp', :s, :secret, :e, :p)"
        ),
        {
            "id": row_id,
            "o": org_id,
            "u": user_id,
            "s": status,
            "secret": b"sealed",
            "e": expires_at,
            "p": NOW if status == "active" else None,
        },
    )
    await owner_session.commit()
    return row_id


class TestSecondFactorRetention:
    """Data model: pending sign-ins are purged a day after they expire, and an unproved
    enrollment once it has expired (FR-002). An active factor is never the purge's to touch,
    which the `recon_maint` policy enforces in the database as well (migration 0016)."""

    async def test_pending_sign_ins_go_a_day_after_they_expire(
        self, owner_session, maint_session
    ) -> None:
        # Read now, not the module's `NOW`: that is set at import, which in a full run is
        # twenty minutes before this test, and these offsets are minutes, not days.
        now = datetime.now(UTC)
        org_id, user_id = await _make_org_and_user(owner_session)
        old = await _insert_pending_sign_in(
            owner_session, org_id, user_id, expires_at=now - timedelta(days=2)
        )
        recent = await _insert_pending_sign_in(
            owner_session, org_id, user_id, expires_at=now - timedelta(hours=2)
        )
        live = await _insert_pending_sign_in(
            owner_session, org_id, user_id, expires_at=now + timedelta(minutes=4)
        )

        async with maint_session.begin():
            deleted = await purge_expired_pending_sign_ins(maint_session, retention_days=1)

        assert deleted >= 1
        assert not await _exists(owner_session, "pending_sign_ins", old)
        assert await _exists(owner_session, "pending_sign_ins", recent)
        assert await _exists(owner_session, "pending_sign_ins", live)

    async def test_expired_enrollments_go_and_active_factors_stay(
        self, owner_session, maint_session
    ) -> None:
        # Read now, not the module's `NOW`: that is set at import, which in a full run is
        # twenty minutes before this test, and these offsets are minutes, not days.
        now = datetime.now(UTC)
        org_id, user_id = await _make_org_and_user(owner_session)
        expired = await _insert_factor(
            owner_session, org_id, user_id, status="pending", expires_at=now - timedelta(hours=1)
        )
        other_org, other_user = await _make_org_and_user(owner_session)
        waiting = await _insert_factor(
            owner_session,
            other_org,
            other_user,
            status="pending",
            expires_at=now + timedelta(minutes=10),
        )
        third_org, third_user = await _make_org_and_user(owner_session)
        # An active factor with a past `expires_at` cannot occur, but if one ever did, the
        # purge must still not take it: the predicate says `pending`, and so does the policy.
        active = await _insert_factor(
            owner_session,
            third_org,
            third_user,
            status="active",
            expires_at=now - timedelta(days=1),
        )

        async with maint_session.begin():
            deleted = await purge_expired_enrollments(maint_session)

        assert deleted >= 1
        assert not await _exists(owner_session, "second_factors", expired)
        assert await _exists(owner_session, "second_factors", waiting)
        assert await _exists(owner_session, "second_factors", active)
