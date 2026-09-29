"""T026 — the repository's idea of a duplicate is the index's idea of a duplicate.

`ProjectRepository.normalize_name` carries a warning that its comparison must stay
identical to the expression in its migration, because a drift lets the application accept
a value the database then refuses. Targets inherit that hazard with a harder expression:
`COALESCE(normalized_value, host(address), text(network))` over three value columns, one
per kind, restricted to non-retired rows.

**So this file does not check the repository against a second Python opinion.** Every
assertion here compares the repository's answer to what the database itself does with the
same value — the insert either raises on the unique index or it does not, and
`find_duplicate` either returns a row or it does not, and the two have to agree. A test
that reimplemented the COALESCE in Python would agree with the repository forever and with
PostgreSQL only by luck.

Three cases carry the whole risk and each is a different branch of that expression:
a domain compares on `normalized_value`, an address on `host(address)` — which drops the
`/32` PostgreSQL stores internally — and a range on `text(network)`. The fourth case is
the partial predicate: a **retired** row must be invisible to both, because FR-033 frees
the value on retirement and an application that disagreed would refuse a value the
database was ready to accept.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.target import TargetKind
from src.repositories.base import OrganizationContext
from src.repositories.target import TargetRepository, canonical_value
from tests.integration.test_targets_schema import tenant  # noqa: F401  # fixture

# No `asyncio` mark: `asyncio_mode = "auto"` runs the async tests, and a module-level mark
# also lands on the sync ones, which pytest-asyncio warns about on every run.
pytestmark = [pytest.mark.integration]


async def _insert(
    session: AsyncSession,
    tenant_ids: dict[str, object],
    *,
    kind: str,
    normalized: str | None = None,
    address: str | None = None,
    network: str | None = None,
    status: str = "unverified",
    retired_from: str | None = None,
) -> UUID:
    """Insert a target through raw SQL, so the database applies its own constraints.

    `retired_at` is derived in Python rather than by a `CASE WHEN :status = 'retired'` in
    the statement. asyncpg deduces **one type per placeholder**, so reusing `:status` in a
    comparison against a text literal and as a `target_status` column value fails with
    "inconsistent types deduced for parameter" — the same trap the D7 fixtures hit with a
    value used as both `text` and `cidr`.
    """
    target_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, address, network, status, retired_at, retired_from_status,"
            " created_by_user_id) VALUES (:id, :org, :project, :kind, :raw, :normalized,"
            " :address, :network, :status, :retired_at, :retired_from, :user)"
        ),
        {
            "retired_at": datetime.now(UTC) if status == "retired" else None,
            "id": target_id,
            "org": tenant_ids["organization_id"],
            "project": tenant_ids["project_id"],
            "kind": kind,
            "raw": normalized or address or network,
            "normalized": normalized,
            "address": address,
            "network": network,
            "status": status,
            "retired_from": retired_from,
            "user": tenant_ids["user_id"],
        },
    )
    return target_id


def _repository(session: AsyncSession, tenant_ids: dict[str, object]) -> TargetRepository:
    organization_id = tenant_ids["organization_id"]
    assert isinstance(organization_id, UUID)
    return TargetRepository(session, OrganizationContext(organization_id=organization_id))


class TestTheRepositoryAgreesWithTheUniqueIndex:
    @pytest.mark.parametrize(
        ("kind", "columns", "value"),
        [
            ("domain", {"normalized": "repo-fixture.example.com"}, "repo-fixture.example.com"),
            ("address", {"address": "203.0.113.7"}, "203.0.113.7"),
            ("range", {"network": "203.0.113.0/24"}, "203.0.113.0/24"),
        ],
    )
    async def test_a_value_the_index_refuses_is_a_value_the_repository_reports(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
        kind: str,
        columns: dict[str, str],
        value: str,
    ) -> None:
        """One branch of the COALESCE per case, checked against the database's verdict."""
        await _insert(owner_session, tenant, kind=kind, **columns)
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        project_id = tenant["project_id"]
        assert isinstance(project_id, UUID)

        found = await repository.find_duplicate(
            project_id=project_id, kind=TargetKind(kind), value=value
        )
        assert found is not None, (
            f"the repository did not see an existing {kind} target for {value!r}. The "
            "insert below proves the index does, so the two disagree — which surfaces as "
            "a 500 on a create the user was told would succeed."
        )

        # And the database refuses the same second write, which is what makes the
        # assertion above a comparison rather than a second opinion.
        with pytest.raises(IntegrityError):
            await _insert(owner_session, tenant, kind=kind, **columns)
            await owner_session.flush()
        await owner_session.rollback()

    async def test_a_retired_row_frees_its_value_for_both(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """FR-033. The index's `WHERE status <> 'retired'` and the repository's filter.

        Asserted together rather than separately: a repository that kept excluding retired
        rows while the index stopped, or the reverse, is exactly the drift this file is
        about, and only the pair says which behaviour is live.
        """
        value = "retired-fixture.example.com"
        await _insert(
            owner_session,
            tenant,
            kind="domain",
            normalized=value,
            status="retired",
            retired_from="unverified",
        )
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        project_id = tenant["project_id"]
        assert isinstance(project_id, UUID)

        assert (
            await repository.find_duplicate(
                project_id=project_id, kind=TargetKind.DOMAIN, value=value
            )
            is None
        ), "a retired target was reported as a duplicate; FR-033 frees the value"

        # The database agrees: the same value inserts cleanly beside the retired row.
        await _insert(owner_session, tenant, kind="domain", normalized=value)
        await owner_session.flush()

    async def test_another_project_is_not_a_duplicate(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """The index is per project, and the spec permits the same value in two.

        An organization-wide check here would refuse writes the database accepts — the
        same defect as missing one, pointing the other way, and the harder one to notice
        because it looks like caution.
        """
        value = "shared-fixture.example.com"
        await _insert(owner_session, tenant, kind="domain", normalized=value)
        await owner_session.flush()

        other_project = uuid4()
        await owner_session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status, created_by_user_id,"
                " created_at, updated_at) VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {
                "id": other_project,
                "org": tenant["organization_id"],
                "n": f"other-{other_project.hex[:8]}",
                "u": tenant["user_id"],
            },
        )
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        assert (
            await repository.find_duplicate(
                project_id=other_project, kind=TargetKind.DOMAIN, value=value
            )
            is None
        )

    async def test_the_same_value_under_another_kind_is_not_a_duplicate(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """`kind` is in the index, and an address and a range can render alike.

        `203.0.113.7` as an address and `203.0.113.7/32` as a range are different rows
        that a value-only comparison could conflate in either direction.
        """
        await _insert(owner_session, tenant, kind="address", address="203.0.113.9")
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        project_id = tenant["project_id"]
        assert isinstance(project_id, UUID)

        assert (
            await repository.find_duplicate(
                project_id=project_id, kind=TargetKind.RANGE, value="203.0.113.9"
            )
            is None
        )


class TestExcludingTheRowBeingEdited:
    async def test_a_target_is_not_its_own_duplicate(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """`exclude_id` is what makes the edit path usable (T109, FR-034).

        Re-validating an edit re-checks duplicates, and the row being edited is in the
        table. Without this the first save of an unchanged value reports the target as a
        duplicate of itself — a 409 on an edit that changed a label.
        """
        own_value = "self-fixture.example.com"
        taken_value = "taken-fixture.example.com"
        editing_id = await _insert(owner_session, tenant, kind="domain", normalized=own_value)
        occupied_id = await _insert(owner_session, tenant, kind="domain", normalized=taken_value)
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        project_id = tenant["project_id"]
        assert isinstance(project_id, UUID)

        # Saving the row unchanged: its own value must not read as taken.
        assert (
            await repository.find_duplicate(
                project_id=project_id,
                kind=TargetKind.DOMAIN,
                value=own_value,
                exclude_id=editing_id,
            )
            is None
        )

        # Editing it onto a value another row already holds: still refused. This is the
        # half that stops `exclude_id` from being a way to switch the check off, and it
        # is why the two rows carry *different* values — the index permits exactly one
        # live row per value per project, so "two live rows sharing a value" is not a
        # state this test can construct, and an earlier draft that tried to failed on
        # the very constraint it was written to respect.
        found = await repository.find_duplicate(
            project_id=project_id,
            kind=TargetKind.DOMAIN,
            value=taken_value,
            exclude_id=editing_id,
        )
        assert found is not None and found.id == occupied_id


class TestCanonicalValueRefusesAnEmptyRow:
    """The branch that should be unreachable, asserted because "should be" is the claim.

    `ck_targets_kind_value_consistent` guarantees one value column per kind, so a caller
    assembling this from a stored row cannot hit it. A caller assembling it from a
    half-built request object can, and the failure to avoid is a silent `None` flowing
    into a comparison that then matches nothing and reports "no duplicate".
    """

    def test_a_kind_with_no_value_raises_rather_than_comparing_none(self) -> None:
        with pytest.raises(ValueError, match="carries no value"):
            canonical_value(
                TargetKind.ADDRESS, normalized="x.example.com", address=None, network=None
            )


class TestReadingAndRemoving:
    async def test_get_live_hides_a_retired_target_without_denying_it_exists(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """Retirement is reversible, so `get_live` and `get` answer differently on purpose.

        A retired target is still readable by the detail endpoint and still restorable;
        it is absent only from the operations that act on live targets. Collapsing the
        two would make restore unreachable through the repository that owns the row.
        """
        target_id = await _insert(
            owner_session,
            tenant,
            kind="domain",
            normalized="hidden-fixture.example.com",
            status="retired",
            retired_from="verification_failed",
        )
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        assert await repository.get_live(target_id) is None
        still_there = await repository.get(target_id)
        assert still_there is not None and still_there.is_retired

    async def test_delete_reports_which_call_removed_the_row(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """The boolean is the point: two tabs both issuing a delete need to tell
        "I removed it" from "it was already gone", and an ORM delete cannot say."""
        target_id = await _insert(
            owner_session, tenant, kind="domain", normalized="doomed-fixture.example.com"
        )
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        assert await repository.delete_if_present(target_id) is True
        assert await repository.delete_if_present(target_id) is False
        assert await repository.get(target_id) is None

    async def test_delete_takes_its_attestation_with_it(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
    ) -> None:
        """`ON DELETE CASCADE`, and deliberately so (data-model.md §target_attestations).

        FR-022 keeps the *audit* entry after a target is deleted, not this row — the
        append-only log is the record that survives, and duplicating that guarantee in two
        places invites the two to disagree. Asserted here because "the attestation is
        gone" is the half a reader is most likely to assume is wrong.
        """
        target_id = await _insert(
            owner_session, tenant, kind="domain", normalized="attested-fixture.example.com"
        )
        await owner_session.execute(
            text(
                "INSERT INTO target_attestations (id, organization_id, target_id,"
                " attested_by_user_id, statement_text, statement_version)"
                " VALUES (:id, :org, :target, :user, 'I am authorized.', 'v1')"
            ),
            {
                "id": uuid4(),
                "org": tenant["organization_id"],
                "target": target_id,
                "user": tenant["user_id"],
            },
        )
        await owner_session.flush()

        repository = _repository(owner_session, tenant)
        assert await repository.delete_if_present(target_id) is True
        await owner_session.flush()

        remaining = (
            await owner_session.execute(
                text("SELECT count(*) FROM target_attestations WHERE target_id = :id"),
                {"id": target_id},
            )
        ).scalar_one()
        assert remaining == 0


class TestCanonicalValueMatchesPostgres:
    """The Python rendering and the SQL rendering of the same row must agree.

    `canonical_value` claims `str(ip_address)` equals `host(inet)` and `str(ip_network)`
    equals `text(cidr)`. Both are true and neither is obvious — PostgreSQL stores an
    `inet` with a prefix length it does not print, and a `cidr` prints one it always
    keeps. Asserted against the server rather than argued.
    """

    @pytest.mark.parametrize(
        ("kind", "columns"),
        [
            ("address", {"address": "198.51.100.23"}),
            ("range", {"network": "198.51.100.0/25"}),
            ("domain", {"normalized": "canonical-fixture.example.com"}),
        ],
    )
    async def test_the_two_renderings_are_the_same_string(
        self,
        owner_session: AsyncSession,
        tenant: dict[str, object],  # noqa: F811
        kind: str,
        columns: dict[str, str],
    ) -> None:
        target_id = await _insert(owner_session, tenant, kind=kind, **columns)
        await owner_session.flush()

        from_database = (
            await owner_session.execute(
                text(
                    "SELECT COALESCE(normalized_value, host(address), text(network)) "
                    "FROM targets WHERE id = :id"
                ),
                {"id": target_id},
            )
        ).scalar_one()

        from_python = canonical_value(
            TargetKind(kind),
            normalized=columns.get("normalized"),
            address=columns.get("address"),
            network=columns.get("network"),
        )
        assert from_python == from_database, (
            f"Python renders {from_python!r} where PostgreSQL renders {from_database!r}. "
            "The repository compares the first against a column holding the second."
        )
