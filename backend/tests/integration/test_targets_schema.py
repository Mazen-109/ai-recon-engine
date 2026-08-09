"""T014 — the lifecycle rules of `targets`, asserted against a real PostgreSQL.

Written before migration 0008 exists. Every assertion here is about what the *database*
refuses, not what the service refuses, which is the argument `0005_projects.py` already
makes: a CHECK holds for any caller, and a service-layer rule holds only for the callers
that went through the service.

**The retirement rules are the reason this file is long.** `retired_from_status` was added
after the state machine and the constraints were found to contradict each other — the
machine promised that restore returns a verified target to verified, while
`ck_targets_verified_at_consistent` forced `verified_at` to NULL the moment the status
became `retired`, destroying the proof it promised to keep. The constraints below are the
amended shape, and the NULL cases are asserted explicitly: a CHECK that evaluates to
UNKNOWN *passes*, so a nullable column compared with `<>` admits exactly the rows it was
written to reject, and looks identical to a constraint that worked.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

TARGET_STATUSES = ("unverified", "verified", "verification_failed", "authorized", "retired")
TARGET_KINDS = ("domain", "address", "range")
GRANT_KINDS = ("bounty_program", "pentest_engagement", "customer_authorization")
EVIDENCE_KINDS = ("url", "document")
VERIFICATION_METHODS = ("dns_txt", "http_file")
VERIFICATION_OUTCOMES = (
    "succeeded",
    "record_absent",
    "record_mismatch",
    "lookup_failed",
    "refused_rate_limit",
)


async def _enum_labels(session: AsyncSession, name: str) -> tuple[str, ...]:
    rows = await session.execute(
        text(
            "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = :name ORDER BY e.enumsortorder"
        ),
        {"name": name},
    )
    return tuple(row[0] for row in rows)


@pytest.fixture
async def tenant(owner_session: AsyncSession) -> dict[str, object]:
    """An organization, a user and a project to hang targets off.

    Arranged on the owner connection because these rows predate any tenant context, which
    is the same reason `owner_session` exists for the rest of the suite.
    """
    org_id, user_id, project_id = uuid4(), uuid4(), uuid4()
    # `organizations.owner_user_id` and `users.organization_id` reference each other, so
    # the owner id is minted before either row exists — the same order
    # test_migration_downgrade.py uses to seed its round-trip fixture.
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
    await owner_session.execute(
        text(
            "INSERT INTO projects (id, organization_id, name, status, created_by_user_id,"
            " created_at, updated_at)"
            " VALUES (:id, :org, :n, 'active', :u, now(), now())"
        ),
        {"id": project_id, "org": org_id, "n": f"p-{project_id.hex[:8]}", "u": user_id},
    )
    await owner_session.commit()
    return {"organization_id": org_id, "user_id": user_id, "project_id": project_id}


async def _insert_target(
    session: AsyncSession, tenant: dict[str, object], **overrides: object
) -> None:
    row: dict[str, object] = {
        "id": uuid4(),
        "organization_id": tenant["organization_id"],
        "project_id": tenant["project_id"],
        "kind": "domain",
        "raw_value": f"fixture-{uuid4().hex[:10]}.com",
        "normalized_value": f"fixture-{uuid4().hex[:10]}.com",
        "address": None,
        "network": None,
        "status": "unverified",
        "verified_at": None,
        "verification_expires_at": None,
        "retired_at": None,
        "retired_from_status": None,
        "note": None,
        "labels": [],
        "created_by_user_id": tenant["user_id"],
    }
    row.update(overrides)
    await session.execute(
        text(
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, address, network, status, verified_at,"
            " verification_expires_at, retired_at, retired_from_status, note, labels,"
            " created_by_user_id, created_at, updated_at)"
            " VALUES (:id, :organization_id, :project_id, :kind, :raw_value,"
            " :normalized_value, :address, :network, :status, :verified_at,"
            " :verification_expires_at, :retired_at, :retired_from_status, :note, :labels,"
            " :created_by_user_id, now(), now())"
        ),
        row,
    )


class TestEnums:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("target_kind", TARGET_KINDS),
            ("target_status", TARGET_STATUSES),
            ("grant_kind", GRANT_KINDS),
            ("evidence_kind", EVIDENCE_KINDS),
            ("verification_method", VERIFICATION_METHODS),
            ("verification_outcome", VERIFICATION_OUTCOMES),
        ],
    )
    async def test_the_enum_exists_with_exactly_these_labels(
        self, app_session: AsyncSession, name: str, expected: tuple[str, ...]
    ) -> None:
        # Set equality, not order: `enumsortorder` is an implementation detail, but a
        # missing or extra label is a contract change that reaches the API as a value
        # the OpenAPI enum does not list.
        assert set(await _enum_labels(app_session, name)) == set(expected)


class TestKindValueConsistency:
    @pytest.mark.parametrize(
        ("kind", "columns"),
        [
            ("domain", {"normalized_value": "ok-fixture.com"}),
            ("address", {"normalized_value": None, "address": "1.0.0.1"}),
            ("range", {"normalized_value": None, "network": "1.1.1.0/24"}),
        ],
    )
    async def test_each_kind_populates_its_own_column(
        self, owner_session: AsyncSession, tenant: dict[str, object], kind: str, columns: dict
    ) -> None:
        await _insert_target(owner_session, tenant, kind=kind, **columns)
        await owner_session.rollback()

    @pytest.mark.parametrize(
        ("kind", "columns"),
        [
            # A domain carrying an address, an address with no address, and a range
            # pretending to be a domain. Each would put one value in two columns or none.
            ("domain", {"address": "1.0.0.1"}),
            ("address", {"normalized_value": None, "address": None}),
            ("range", {"normalized_value": "fixture.com", "network": "1.1.1.0/24"}),
            ("domain", {"normalized_value": None}),
        ],
    )
    async def test_a_mismatched_kind_is_refused(
        self, owner_session: AsyncSession, tenant: dict[str, object], kind: str, columns: dict
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_kind_value_consistent"):
            await _insert_target(owner_session, tenant, kind=kind, **columns)
        await owner_session.rollback()


class TestRetirementPreservesTheBasis:
    """The rule the amended data model turns on."""

    async def test_a_retired_target_keeps_the_verification_it_had(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # The whole point: status is `retired`, and `verified_at` survives. Under the
        # original equality constraint this insert was impossible, so restore had nothing
        # to return to and the state machine's promise could not be kept.
        now = datetime.now(UTC)
        await _insert_target(
            owner_session,
            tenant,
            status="retired",
            retired_at=now,
            retired_from_status="verified",
            verified_at=now - timedelta(days=1),
            verification_expires_at=now + timedelta(days=89),
        )
        await owner_session.rollback()

    async def test_retiring_from_unverified_must_not_invent_a_verification(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_verified_at_consistent"):
            await _insert_target(
                owner_session,
                tenant,
                status="retired",
                retired_at=datetime.now(UTC),
                retired_from_status="unverified",
                verified_at=datetime.now(UTC),
            )
        await owner_session.rollback()

    async def test_an_unverified_target_may_not_carry_a_verification_timestamp(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # **The NULL case.** `retired_from_status` is NULL here, so a constraint written
        # with `<>` instead of `IS DISTINCT FROM` evaluates to UNKNOWN and lets this row
        # in. This assertion is the difference between the two spellings.
        with pytest.raises(IntegrityError, match="ck_targets_verified_at_consistent"):
            await _insert_target(
                owner_session, tenant, status="unverified", verified_at=datetime.now(UTC)
            )
        await owner_session.rollback()

    async def test_a_verified_target_must_carry_its_timestamp(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_verified_at_consistent"):
            await _insert_target(owner_session, tenant, status="verified", verified_at=None)
        await owner_session.rollback()

    async def test_retired_and_retired_from_status_travel_together(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_retired_from_status_consistent"):
            await _insert_target(
                owner_session, tenant, status="retired", retired_at=datetime.now(UTC)
            )
        await owner_session.rollback()

    async def test_a_live_target_has_nothing_to_restore_to(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_retired_from_status_consistent"):
            await _insert_target(
                owner_session, tenant, status="unverified", retired_from_status="verified"
            )
        await owner_session.rollback()

    async def test_a_target_cannot_be_retired_from_retired(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # Otherwise restore returns a target to `retired`, which is a loop rather than a
        # restore, and `retired_at` no longer answers "when was this retired".
        with pytest.raises(IntegrityError, match="ck_targets_retired_from_status_consistent"):
            await _insert_target(
                owner_session,
                tenant,
                status="retired",
                retired_at=datetime.now(UTC),
                retired_from_status="retired",
            )
        await owner_session.rollback()

    async def test_retirement_requires_its_timestamp(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_retired_at_consistent"):
            await _insert_target(
                owner_session, tenant, status="retired", retired_from_status="unverified"
            )
        await owner_session.rollback()


class TestUniquenessOverNonRetiredRows:
    async def test_the_same_value_twice_in_one_project_collides(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        value = f"collide-{uuid4().hex[:10]}.com"
        await _insert_target(owner_session, tenant, raw_value=value, normalized_value=value)
        with pytest.raises(IntegrityError, match="ux_targets_project_value"):
            await _insert_target(owner_session, tenant, raw_value=value, normalized_value=value)
        await owner_session.rollback()

    async def test_retiring_a_target_frees_its_value(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # FR-033. The same argument archival makes for project names: a row the user can
        # no longer see must not squat a value they want back.
        value = f"freed-{uuid4().hex[:10]}.com"
        await _insert_target(
            owner_session,
            tenant,
            raw_value=value,
            normalized_value=value,
            status="retired",
            retired_at=datetime.now(UTC),
            retired_from_status="unverified",
        )
        await _insert_target(owner_session, tenant, raw_value=value, normalized_value=value)
        await owner_session.rollback()

    async def test_two_projects_may_hold_the_same_value(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        other_project = uuid4()
        await owner_session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status, created_by_user_id,"
                " created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {
                "id": other_project,
                "org": tenant["organization_id"],
                "n": f"p-{other_project.hex[:8]}",
                "u": tenant["user_id"],
            },
        )
        value = f"shared-{uuid4().hex[:10]}.com"
        await _insert_target(owner_session, tenant, raw_value=value, normalized_value=value)
        await _insert_target(
            owner_session,
            {**tenant, "project_id": other_project},
            raw_value=value,
            normalized_value=value,
        )
        await owner_session.rollback()


class TestLabels:
    async def test_labels_default_to_empty_rather_than_null(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        target_id = uuid4()
        await _insert_target(owner_session, tenant, id=target_id)
        stored = await owner_session.execute(
            text("SELECT labels FROM targets WHERE id = :id"), {"id": target_id}
        )
        assert stored.scalar_one() == []
        await owner_session.rollback()

    async def test_an_empty_string_is_not_a_label(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_label_non_empty"):
            await _insert_target(owner_session, tenant, labels=["prod", ""])
        await owner_session.rollback()

    async def test_the_count_is_bounded_at_sixteen(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        await _insert_target(owner_session, tenant, labels=[f"l{i}" for i in range(16)])
        with pytest.raises(IntegrityError, match="ck_targets_label_count"):
            await _insert_target(owner_session, tenant, labels=[f"l{i}" for i in range(17)])
        await owner_session.rollback()

    async def test_the_element_length_bound_is_the_column_type(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # Carried by `varchar(32)[]` rather than a CHECK, so it raises a DataError rather
        # than naming a constraint. Asserted because a bound nobody has watched reject
        # anything is indistinguishable from a comment (T017a makes the same argument).
        await _insert_target(owner_session, tenant, labels=["a" * 32])
        with pytest.raises(DBAPIError, match=r"value too long"):
            await _insert_target(owner_session, tenant, labels=["a" * 33])
        await owner_session.rollback()


class TestAttestations:
    async def test_an_attestation_records_who_said_what_and_when(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        target_id, attestation_id = uuid4(), uuid4()
        await _insert_target(owner_session, tenant, id=target_id)
        await owner_session.execute(
            text(
                "INSERT INTO target_attestations (id, organization_id, target_id,"
                " attested_by_user_id, statement_text, statement_version, attested_at)"
                " VALUES (:id, :org, :t, :u, :text, :version, now())"
            ),
            {
                "id": attestation_id,
                "org": tenant["organization_id"],
                "t": target_id,
                "u": tenant["user_id"],
                "text": "I confirm that I am authorized...",
                "version": "2026-08-09",
            },
        )
        stored = await owner_session.execute(
            text(
                "SELECT statement_text, statement_version FROM target_attestations WHERE id = :id"
            ),
            {"id": attestation_id},
        )
        assert stored.one() == ("I confirm that I am authorized...", "2026-08-09")
        await owner_session.rollback()

    async def test_deleting_the_target_takes_its_attestation(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # ON DELETE CASCADE deliberately (FR-022): the append-only record that survives a
        # deleted target is the *audit* entry, and duplicating that guarantee in two
        # places invites the two to disagree.
        target_id = uuid4()
        await _insert_target(owner_session, tenant, id=target_id)
        await owner_session.execute(
            text(
                "INSERT INTO target_attestations (id, organization_id, target_id,"
                " attested_by_user_id, statement_text, statement_version, attested_at)"
                " VALUES (:id, :org, :t, :u, 'x', 'v1', now())"
            ),
            {
                "id": uuid4(),
                "org": tenant["organization_id"],
                "t": target_id,
                "u": tenant["user_id"],
            },
        )
        await owner_session.execute(text("DELETE FROM targets WHERE id = :id"), {"id": target_id})
        remaining = await owner_session.execute(
            text("SELECT count(*) FROM target_attestations WHERE target_id = :id"),
            {"id": target_id},
        )
        assert remaining.scalar_one() == 0
        await owner_session.rollback()
