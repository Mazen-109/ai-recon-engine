"""Spec 005 T012 — migration 0016, asserted against a real PostgreSQL before it exists.

Every assertion is about what the **database** refuses or allows, for the reason
`test_targets_schema.py` gives: a CHECK holds for every caller, a service rule only for the
callers that went through the service. Three rules here carry security weight and would
otherwise rest on application code alone:

* one active factor of each kind, and one enrollment in progress (D8, spec Edge Cases);
* one pending recovery per account, so a second start cannot restart the wait (FR-034);
* the retention role can delete a **pending** enrollment and never an **active** factor.

The NULL cases are asserted explicitly, as that file explains: a CHECK that evaluates to
UNKNOWN passes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

TABLES = ("second_factors", "recovery_codes", "pending_sign_ins", "recovery_requests")
NOW = datetime.now(UTC)


@pytest.fixture
async def tenant(configured_environment: None, owner_session: AsyncSession) -> dict[str, UUID]:
    """An organization and its user, arranged on the owner connection (no tenant context
    exists yet), in the order `test_targets_schema.py` uses."""
    org_id, user_id = uuid4(), uuid4()
    await owner_session.execute(
        text(
            "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :owner)"
        ),
        {"id": org_id, "n": f"org-{org_id.hex[:8]}", "owner": user_id},
    )
    await owner_session.execute(
        text(
            "INSERT INTO users (id, organization_id, email, email_normalized, password_hash,"
            " status, timezone) VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
        ),
        {"id": user_id, "org": org_id, "e": f"u-{user_id.hex[:8]}@example.com"},
    )
    await owner_session.commit()
    return {"organization_id": org_id, "user_id": user_id}


async def _factor(session: AsyncSession, tenant: dict[str, UUID], **overrides: object) -> UUID:
    row: dict[str, object] = {
        "id": uuid4(),
        "org": tenant["organization_id"],
        "user": tenant["user_id"],
        "kind": "totp",
        "status": "active",
        "secret": b"sealed",
        "phone": None,
        "digits": None,
        "expires": None,
        "proved": NOW,
    }
    row.update(overrides)
    await session.execute(
        text(
            "INSERT INTO second_factors (id, organization_id, user_id, kind, status,"
            " sealed_secret, sealed_phone, phone_last_digits, expires_at, proved_at)"
            " VALUES (:id, :org, :user, :kind, :status, :secret, :phone, :digits,"
            " :expires, :proved)"
        ),
        row,
    )
    return row["id"]  # type: ignore[return-value]


async def _refused(session: AsyncSession, coro: object) -> None:
    with pytest.raises(IntegrityError):
        await coro  # type: ignore[misc]
    await session.rollback()


class TestTablesAreTenantTables:
    @pytest.mark.parametrize("table", TABLES)
    async def test_rls_is_enabled_and_forced(
        self, table: str, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        row = (
            await owner_session.execute(
                text(
                    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE relname = :t AND relkind = 'r'"
                ),
                {"t": table},
            )
        ).one()
        assert row == (True, True), f"{table}: RLS enabled={row[0]} forced={row[1]}"

    @pytest.mark.parametrize("table", TABLES)
    async def test_organization_id_is_not_null(
        self, table: str, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        nullable = (
            await owner_session.execute(
                text(
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = :t AND column_name = 'organization_id'"
                ),
                {"t": table},
            )
        ).scalar_one()
        assert nullable == "NO"


class TestSecondFactorConstraints:
    async def test_an_authenticator_needs_a_secret(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, _factor(owner_session, tenant, secret=None))

    async def test_only_an_authenticator_has_a_secret(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, _factor(owner_session, tenant, kind="email_code"))

    async def test_an_sms_factor_needs_a_phone_and_its_digits(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(
            owner_session,
            _factor(owner_session, tenant, kind="sms_code", secret=None, phone=b"sealed"),
        )

    async def test_two_active_factors_of_one_kind_are_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _factor(owner_session, tenant)
        await owner_session.commit()
        await _refused(owner_session, _factor(owner_session, tenant))

    async def test_two_enrollments_of_one_kind_are_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        pending = {"status": "pending", "expires": NOW + timedelta(minutes=15), "proved": None}
        await _factor(owner_session, tenant, **pending)
        await owner_session.commit()
        await _refused(owner_session, _factor(owner_session, tenant, **pending))

    async def test_one_active_and_one_pending_of_a_kind_coexist(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        """A replacement (US3) is a pending row beside the active one it will replace."""
        await _factor(owner_session, tenant)
        await _factor(
            owner_session,
            tenant,
            status="pending",
            expires=NOW + timedelta(minutes=15),
            proved=None,
        )
        await owner_session.commit()

    async def test_a_pending_row_needs_an_expiry(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, _factor(owner_session, tenant, status="pending", proved=None))

    async def test_an_active_row_needs_its_proof_time(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, _factor(owner_session, tenant, proved=None))

    async def test_an_unknown_kind_is_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, _factor(owner_session, tenant, kind="webauthn"))


class TestRecoveryRequestConstraints:
    async def _request(
        self, session: AsyncSession, tenant: dict[str, UUID], **overrides: object
    ) -> None:
        row: dict[str, object] = {
            "id": uuid4(),
            "org": tenant["organization_id"],
            "user": tenant["user_id"],
            "hash": uuid4().bytes,
            "started": NOW,
            "effective": NOW + timedelta(days=7),
            "cancelled_at": None,
            "cancelled_by": None,
        }
        row.update(overrides)
        await session.execute(
            text(
                "INSERT INTO recovery_requests (id, organization_id, user_id,"
                " cancel_token_hash, started_at, effective_at, cancelled_at, cancelled_by)"
                " VALUES (:id, :org, :user, :hash, :started, :effective, :cancelled_at,"
                " :cancelled_by)"
            ),
            row,
        )

    async def test_a_second_pending_recovery_is_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await self._request(owner_session, tenant)
        await owner_session.commit()
        await _refused(owner_session, self._request(owner_session, tenant))

    async def test_a_new_recovery_after_a_cancelled_one_is_allowed(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await self._request(owner_session, tenant, cancelled_at=NOW, cancelled_by="session")
        await self._request(owner_session, tenant)
        await owner_session.commit()

    async def test_a_cancel_without_who_is_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, self._request(owner_session, tenant, cancelled_at=NOW))

    async def test_the_wait_must_be_positive(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(owner_session, self._request(owner_session, tenant, effective=NOW))


class TestPendingSignInConstraints:
    async def test_completed_and_voided_together_are_refused(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        await _refused(
            owner_session,
            owner_session.execute(
                text(
                    "INSERT INTO pending_sign_ins (id, organization_id, user_id, token_hash,"
                    " expires_at, completed_at, voided_at)"
                    " VALUES (:id, :org, :user, :hash, :exp, now(), now())"
                ),
                {
                    "id": uuid4(),
                    "org": tenant["organization_id"],
                    "user": tenant["user_id"],
                    "hash": uuid4().bytes,
                    "exp": NOW + timedelta(minutes=5),
                },
            ),
        )


class TestChangesToExistingTables:
    async def test_sessions_carry_a_reauthentication_time(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        nullable = (
            await owner_session.execute(
                text(
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'sessions' AND column_name = 'reauthenticated_at'"
                )
            )
        ).scalar_one()
        assert nullable == "YES"

    async def test_existing_messages_default_to_the_email_channel(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        default = (
            await owner_session.execute(
                text(
                    "SELECT column_default FROM information_schema.columns "
                    "WHERE table_name = 'outbound_messages' AND column_name = 'channel'"
                )
            )
        ).scalar_one()
        assert "email" in str(default)

    async def test_new_revocation_reasons_exist(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        labels = set(
            (
                await owner_session.execute(
                    text(
                        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid"
                        " WHERE t.typname = 'session_revoked_reason'"
                    )
                )
            ).scalars()
        )
        assert {"factor_change", "recovery_completed"} <= labels


class TestGrants:
    @pytest.mark.parametrize(
        ("table", "privilege", "expected"),
        [
            ("second_factors", "DELETE", True),
            ("recovery_codes", "DELETE", True),
            # Ended by UPDATE, and kept as the record: the application never deletes them.
            ("pending_sign_ins", "DELETE", False),
            ("recovery_requests", "DELETE", False),
            ("recovery_requests", "UPDATE", True),
        ],
    )
    async def test_the_application_role(
        self,
        table: str,
        privilege: str,
        expected: bool,
        tenant: dict[str, UUID],
        owner_session: AsyncSession,
    ) -> None:
        held = (
            await owner_session.execute(
                text("SELECT has_table_privilege('recon_app', :t, :p)"),
                {"t": table, "p": privilege},
            )
        ).scalar_one()
        assert held is expected

    async def test_the_retention_role_deletes_pending_enrollments_and_never_active_factors(
        self, tenant: dict[str, UUID], owner_session: AsyncSession
    ) -> None:
        active = await _factor(owner_session, tenant)
        pending = await _factor(
            owner_session,
            tenant,
            kind="email_code",
            secret=None,
            status="pending",
            expires=NOW - timedelta(minutes=1),
            proved=None,
        )
        await owner_session.commit()

        async with role_sessions("maintenance_database_url")() as maint:
            deleted = (
                (
                    await maint.execute(
                        text("DELETE FROM second_factors WHERE id = ANY(:ids) RETURNING id"),
                        {"ids": [active, pending]},
                    )
                )
                .scalars()
                .all()
            )
            await maint.commit()

        assert deleted == [pending], "the retention role removed an active factor"
        survivors = (
            (
                await owner_session.execute(
                    text("SELECT id FROM second_factors WHERE id = :id"), {"id": active}
                )
            )
            .scalars()
            .all()
        )
        assert survivors == [active]
