"""T014 / T015 — the lifecycle rules of migration 0008, asserted against a real PostgreSQL.

Written before migration 0008 exists. Every assertion here is about what the *database*
refuses, not what the service refuses, which is the argument `0005_projects.py` already
makes: a CHECK holds for any caller, and a service-layer rule holds only for the callers
that went through the service.

**T015's tables are tested here rather than in a file of their own** because they are one
migration and one set of interlocking constraints: `ck_targets_authorized_has_grant` lives
on `targets` and references a column that only exists once `authorization_grants` does.
Splitting them across two files would put the two halves of a single rule in two places.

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
async def tenant(configured_environment: None, owner_session: AsyncSession) -> dict[str, object]:
    """An organization, a user and a project to hang targets off.

    Arranged on the owner connection because these rows predate any tenant context, which
    is the same reason `owner_session` exists for the rest of the suite.

    Depends on `configured_environment` so the schema exists no matter which test in this
    file runs first. `owner_session` only guarantees a *container*; the migrations are run
    by `configured_environment`, and without this the file passes as a whole and fails
    under `-k`.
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
        "authorization_grant_id": None,
        "created_by_user_id": tenant["user_id"],
    }
    row.update(overrides)
    await session.execute(
        text(
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, address, network, status, verified_at,"
            " verification_expires_at, retired_at, retired_from_status, note, labels,"
            " authorization_grant_id, created_by_user_id, created_at, updated_at)"
            " VALUES (:id, :organization_id, :project_id, :kind, :raw_value,"
            " :normalized_value, :address, :network, :status, :verified_at,"
            " :verification_expires_at, :retired_at, :retired_from_status, :note, :labels,"
            " :authorization_grant_id, :created_by_user_id, now(), now())"
        ),
        row,
    )


async def _insert_user(session: AsyncSession, tenant: dict[str, object]) -> object:
    """A second user in the same organization, referenced by nothing else.

    The fixture's own user is pointed at by `organizations.owner_user_id`, `projects` and
    every target, so deleting it proves whichever foreign key happens to be checked first
    — never the one the test is about.
    """
    user_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO users (id, organization_id, email, email_normalized, password_hash,"
            " status, timezone) VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
        ),
        {"id": user_id, "org": tenant["organization_id"], "e": f"u-{user_id.hex[:8]}@example.com"},
    )
    return user_id


async def _insert_grant(
    session: AsyncSession, tenant: dict[str, object], **overrides: object
) -> object:
    now = datetime.now(UTC)
    row: dict[str, object] = {
        "id": uuid4(),
        "organization_id": tenant["organization_id"],
        "kind": "bounty_program",
        "name": f"grant-{uuid4().hex[:8]}",
        "evidence_kind": "url",
        "evidence_ref": "https://example.com/.well-known/security.txt",
        "scope_statement": None,
        "effective_from": now - timedelta(days=1),
        "expires_at": now + timedelta(days=90),
        "revoked_at": None,
        "recorded_by_user_id": tenant["user_id"],
    }
    row.update(overrides)
    await session.execute(
        text(
            "INSERT INTO authorization_grants (id, organization_id, kind, name, evidence_kind,"
            " evidence_ref, scope_statement, effective_from, expires_at, revoked_at,"
            " recorded_by_user_id, created_at, updated_at)"
            " VALUES (:id, :organization_id, :kind, :name, :evidence_kind, :evidence_ref,"
            " :scope_statement, :effective_from, :expires_at, :revoked_at,"
            " :recorded_by_user_id, now(), now())"
        ),
        row,
    )
    return row["id"]


async def _insert_scope_entry(
    session: AsyncSession, tenant: dict[str, object], grant_id: object, **overrides: object
) -> None:
    row: dict[str, object] = {
        "id": uuid4(),
        "organization_id": tenant["organization_id"],
        "grant_id": grant_id,
        "kind": "domain",
        "normalized_value": f"scope-{uuid4().hex[:10]}.com",
        "network": None,
    }
    row.update(overrides)
    await session.execute(
        text(
            "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
            " normalized_value, network)"
            " VALUES (:id, :organization_id, :grant_id, :kind, :normalized_value, :network)"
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


# ── T015: the second authorization basis ──────────────────────────────────────────────


class TestGrantWindow:
    """The expiry rules. FR-041 is a schema rule here, not a service rule."""

    async def test_a_grant_records_a_bounded_window(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        await _insert_grant(owner_session, tenant)
        await owner_session.rollback()

    async def test_an_expiry_is_not_optional(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # **The whole design of this table.** A nullable expiry means "forever", and an
        # engagement that authorizes traffic forever is what this basis degrades into
        # first. NOT NULL is asserted rather than assumed because nothing else in the
        # schema would notice its absence — every other constraint passes on a NULL.
        with pytest.raises(IntegrityError, match=r'null value in column "expires_at"'):
            await _insert_grant(owner_session, tenant, expires_at=None)
        await owner_session.rollback()

    async def test_the_window_must_end_after_it_starts(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        now = datetime.now(UTC)
        with pytest.raises(IntegrityError, match="ck_grants_window_ordered"):
            await _insert_grant(
                owner_session, tenant, effective_from=now, expires_at=now - timedelta(days=1)
            )
        await owner_session.rollback()

    async def test_an_instantaneous_window_is_not_a_window(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # `>` rather than `>=`: a grant that expires the instant it begins authorizes
        # nothing, and a row nobody can act under is a row that will be read as authority
        # by whoever compares timestamps with the wrong operator later.
        now = datetime.now(UTC)
        with pytest.raises(IntegrityError, match="ck_grants_window_ordered"):
            await _insert_grant(owner_session, tenant, effective_from=now, expires_at=now)
        await owner_session.rollback()

    async def test_a_revoked_grant_is_a_legal_row(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # Revocation is the supported way to end a grant early (FR-041), so `revoked_at`
        # is nullable and carries no constraint against the window.
        await _insert_grant(owner_session, tenant, revoked_at=datetime.now(UTC))
        await owner_session.rollback()

    async def test_live_grants_are_indexed_by_organization_and_expiry(
        self, app_session: AsyncSession
    ) -> None:
        # The resolver's hot path is "grants for this organization that have not been
        # revoked". A partial index is what keeps revoked history out of that scan, and
        # the predicate is the part that silently goes missing when an index is recreated.
        definition = await app_session.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_grants_org_live'")
        )
        indexdef = definition.scalar_one_or_none()
        assert indexdef is not None, "ix_grants_org_live is missing"
        assert "revoked_at IS NULL" in indexdef


class TestGrantEvidence:
    """FR-040 — a grant without a retained artifact is not a grant."""

    async def test_an_empty_evidence_reference_is_refused(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_grants_evidence_present"):
            await _insert_grant(owner_session, tenant, evidence_ref="")
        await owner_session.rollback()

    async def test_whitespace_is_not_evidence(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # `btrim` is why this is a CHECK and not `NOT NULL`. A required field satisfied by
        # a space is the exact shape of a validator being worked around, and FR-040 says
        # the constraint must hold for callers that never met the validator.
        with pytest.raises(IntegrityError, match="ck_grants_evidence_present"):
            await _insert_grant(owner_session, tenant, evidence_ref="   \t\n ")
        await owner_session.rollback()

    async def test_the_recorder_cannot_be_deleted_out_from_under_the_grant(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        recorder = await _insert_user(owner_session, tenant)
        await _insert_grant(owner_session, tenant, recorded_by_user_id=recorder)
        with pytest.raises(IntegrityError, match="authorization_grants_recorded_by_user_id_fkey"):
            await owner_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": recorder})
        await owner_session.rollback()


class TestGrantScopeEntries:
    """What the grant covers — the same column shape as `targets`, deliberately."""

    @pytest.mark.parametrize(
        ("kind", "columns"),
        [
            ("domain", {"normalized_value": "scope-fixture.com"}),
            # Addresses fold into `network` as a /32 so one column and one operator serve
            # both kinds, exactly as `target_exclusions` does.
            ("address", {"normalized_value": None, "network": "1.0.0.1/32"}),
            ("range", {"normalized_value": None, "network": "1.1.1.0/24"}),
        ],
    )
    async def test_each_kind_populates_its_own_column(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],
        kind: str,
        columns: dict,
    ) -> None:
        grant_id = await _insert_grant(owner_session, tenant)
        await _insert_scope_entry(owner_session, tenant, grant_id, kind=kind, **columns)
        await owner_session.rollback()

    @pytest.mark.parametrize(
        ("kind", "columns"),
        [
            # A scope entry with no value at all is the case the unique index cannot
            # catch: `COALESCE(normalized_value, text(network))` is NULL, and NULLs are
            # distinct, so any number of empty rows fit. They would sit in the table
            # looking like scope and authorize nothing.
            ("domain", {"normalized_value": None}),
            ("address", {"normalized_value": None, "network": None}),
            ("domain", {"network": "1.1.1.0/24"}),
            ("range", {"normalized_value": "scope-fixture.com", "network": "1.1.1.0/24"}),
        ],
    )
    async def test_a_scope_entry_without_exactly_one_value_is_refused(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],
        kind: str,
        columns: dict,
    ) -> None:
        grant_id = await _insert_grant(owner_session, tenant)
        with pytest.raises(IntegrityError, match="ck_grant_scope_kind_value_consistent"):
            await _insert_scope_entry(owner_session, tenant, grant_id, kind=kind, **columns)
        await owner_session.rollback()

    async def test_the_same_value_twice_in_one_grant_collides(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        grant_id = await _insert_grant(owner_session, tenant)
        value = f"dup-{uuid4().hex[:10]}.com"
        await _insert_scope_entry(owner_session, tenant, grant_id, normalized_value=value)
        with pytest.raises(IntegrityError, match="ux_grant_scope_value"):
            await _insert_scope_entry(owner_session, tenant, grant_id, normalized_value=value)
        await owner_session.rollback()

    async def test_two_grants_may_declare_the_same_value(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # Overlapping programs are ordinary: two bounty scopes can name the same domain,
        # and uniqueness is per grant for that reason. The resolver decides which one is
        # the basis of record, not the index.
        first = await _insert_grant(owner_session, tenant)
        second = await _insert_grant(owner_session, tenant)
        value = f"shared-{uuid4().hex[:10]}.com"
        await _insert_scope_entry(owner_session, tenant, first, normalized_value=value)
        await _insert_scope_entry(owner_session, tenant, second, normalized_value=value)
        await owner_session.rollback()

    async def test_deleting_the_grant_takes_its_scope(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        grant_id = await _insert_grant(owner_session, tenant)
        await _insert_scope_entry(owner_session, tenant, grant_id)
        await owner_session.execute(
            text("DELETE FROM authorization_grants WHERE id = :id"), {"id": grant_id}
        )
        remaining = await owner_session.execute(
            text("SELECT count(*) FROM grant_scope_entries WHERE grant_id = :id"),
            {"id": grant_id},
        )
        assert remaining.scalar_one() == 0
        await owner_session.rollback()


class TestAuthorizedStatusRequiresAGrant:
    """`ck_targets_authorized_has_grant` — FR-046 at the schema level.

    The status that means "scan-eligible without an ownership proof" must be unreachable
    without a grant to point at. This is the constraint that stops the second basis from
    degrading back into the attestation checkbox it replaced.
    """

    async def test_authorized_without_a_grant_is_refused(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_authorized_has_grant"):
            await _insert_target(owner_session, tenant, status="authorized")
        await owner_session.rollback()

    async def test_authorized_with_a_grant_attached_is_accepted(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        grant_id = await _insert_grant(owner_session, tenant)
        await _insert_target(
            owner_session, tenant, status="authorized", authorization_grant_id=grant_id
        )
        await owner_session.rollback()

    async def test_retiring_an_authorized_target_cannot_launder_away_the_grant(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # Retirement moves the status to `retired` and the old status into
        # `retired_from_status`, which would put an authorized target outside a
        # constraint written only against `status`. The audit trail for traffic already
        # sent depends on the grant still being named here.
        with pytest.raises(IntegrityError, match="ck_targets_authorized_has_grant"):
            await _insert_target(
                owner_session,
                tenant,
                status="retired",
                retired_at=datetime.now(UTC),
                retired_from_status="authorized",
            )
        await owner_session.rollback()

    async def test_a_lapsed_basis_keeps_its_grant_attached(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # **The test that distinguishes an implication from an equality.** When a grant
        # expires or is revoked the target returns to `unverified` and the grant stays —
        # it is the record of what authorized the traffic already sent. An equality would
        # force the service to null the column at exactly the moment the history becomes
        # interesting, and this insert would fail.
        grant_id = await _insert_grant(owner_session, tenant)
        await _insert_target(
            owner_session, tenant, status="unverified", authorization_grant_id=grant_id
        )
        await owner_session.rollback()

    async def test_a_grant_with_attached_targets_cannot_be_deleted(
        self, owner_session: AsyncSession, tenant: dict[str, object]
    ) -> None:
        # `RESTRICT`, not `SET NULL`: nulling the column would leave a target that looks
        # attested and is authorized by nothing — precisely the state FR-046 exists to
        # make impossible. Revocation is the supported action, and it keeps the record.
        grant_id = await _insert_grant(owner_session, tenant)
        await _insert_target(
            owner_session, tenant, status="authorized", authorization_grant_id=grant_id
        )
        with pytest.raises(IntegrityError, match="fk_targets_authorization_grant"):
            await owner_session.execute(
                text("DELETE FROM authorization_grants WHERE id = :id"), {"id": grant_id}
            )
        await owner_session.rollback()
