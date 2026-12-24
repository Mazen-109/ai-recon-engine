"""T020 to T024 — the ORM models describe the schema the migrations actually built.

Every table here exists twice: once as hand-written SQL in `migrations/versions/`, and
once as a mapped class in `src/models/`. The migration is the source of truth — nothing
in this project calls `create_all()` — which makes the model a *second description*, and
this repository has already learned twice what an unverified second copy is worth. T018
found `TENANT_TABLES` and two hardcoded copies of it that had silently diverged; T019
found a fixture that had stopped covering ten of the fourteen tables it claimed to seed.
Both failed in the reassuring direction. A model that disagrees with its table fails the
same way: the application maps a column that is not there, or misses one that is, and the
first symptom is a query.

**Why not `alembic check`.** It compares the same two things and would have been one line.
It cannot pass here, for two reasons that are both permanent rather than fixable:

* four unique indexes are over expressions — `COALESCE(normalized_value, host(address),
  text(network))` — and alembic compares a textual index expression as unconditionally
  different, so those four would report a difference on every run forever;
* five `server_default` values on Spec 001 columns render differently from the database's
  own normalisation of them, which is a formatting difference and not a schema one.

A gate that cannot go green is a gate that gets ignored, so this file asserts the parts
that *can* be compared exactly and says plainly which parts it does not cover.

**What it does not cover**, stated so nobody reads more into a pass than is there:
expression indexes, `server_default` values, and the direction "the database has an index
the models do not name" — the models deliberately omit the four expression indexes, so
that direction cannot be asserted without re-encoding them here as a third copy.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import src.models  # noqa: F401  # registers every mapping on Base.metadata
from src.core.db import Base

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: The registry is what this whole file rests on: `Base.metadata` holds what has been
#: imported and nothing else, so a model module missing from `src/models/__init__.py` is
#: invisible here rather than failing. Asserted directly below.
EXPECTED_TABLES = frozenset(
    {
        "audit_entries",
        "authorization_grants",
        "bridge_configs",
        "derived_targets",
        "evidence_blobs",
        "generated_artifacts",
        "grant_scope_entries",
        "mcp_access_tokens",
        "observations",
        "one_time_tokens",
        "organizations",
        "outbound_messages",
        "outbox_instructions",
        "pending_sign_ins",
        "projects",
        "recovery_codes",
        "recovery_requests",
        "scan_attempts",
        "scan_transitions",
        "scans",
        "second_factors",
        "sessions",
        "target_attestations",
        "target_exclusions",
        "targets",
        "users",
        "verification_attempts",
        "verification_challenges",
    }
)


@pytest.fixture(autouse=True)
def _migrated(configured_environment: None) -> None:
    """Every assertion here is about the schema, so the schema has to exist.

    `owner_session` guarantees a container and nothing more. Without this the first test
    reads an unmigrated database and reports that every table is missing — a failure that
    looks exactly like the drift this file exists to catch.
    """


async def _database_columns(session: AsyncSession, table: str) -> dict[str, tuple[str, bool]]:
    """`{column: (data_type, is_nullable)}` as PostgreSQL reports it."""
    rows = (
        await session.execute(
            text(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = :table"
            ),
            {"table": table},
        )
    ).all()
    return {str(r[0]): (str(r[1]), r[2] == "YES") for r in rows}


class TestTheRegistryIsComplete:
    """Without this, every assertion below passes by describing fewer tables."""

    async def test_every_model_module_is_imported(self) -> None:
        mapped = set(Base.metadata.tables)
        missing = EXPECTED_TABLES - mapped
        assert not missing, (
            f"tables absent from Base.metadata: {sorted(missing)}. A model module that is "
            "not imported by src/models/__init__.py is invisible to alembic, to anything "
            "that reflects the schema, and to the rest of this file — which would then "
            "pass by checking less."
        )
        unexpected = mapped - EXPECTED_TABLES
        assert not unexpected, (
            f"tables in Base.metadata that this file does not know about: "
            f"{sorted(unexpected)}. Add them here so they are covered rather than merely "
            "present."
        )


class TestModelsMatchTheMigratedSchema:
    async def test_every_mapped_table_exists(self, owner_session: AsyncSession) -> None:
        present = {
            str(r)
            for r in (
                await owner_session.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            ).scalars()
        }
        missing = set(Base.metadata.tables) - present
        assert not missing, f"mapped but not migrated: {sorted(missing)}"

    async def test_column_names_agree_in_both_directions(self, owner_session: AsyncSession) -> None:
        """The drift that matters, and it is not symmetrical in consequence.

        A column in the migration and not the model is invisible to the application. A
        column in the model and not the migration is a query that fails at runtime. Both
        are asserted, because the first one is the one that gets shipped.
        """
        differences: dict[str, dict[str, list[str]]] = {}
        for name, table in sorted(Base.metadata.tables.items()):
            database = await _database_columns(owner_session, name)
            mapped = {column.name for column in table.columns}
            only_in_model = sorted(mapped - set(database))
            only_in_database = sorted(set(database) - mapped)
            if only_in_model or only_in_database:
                differences[name] = {
                    "only_in_model": only_in_model,
                    "only_in_database": only_in_database,
                }
        assert not differences, f"model and migration disagree about columns: {differences}"

    async def test_nullability_agrees(self, owner_session: AsyncSession) -> None:
        """Cheap to get wrong and expensive to discover.

        A model that calls a NOT NULL column nullable admits `None` all the way to the
        database, where the insert fails — after the request has done its other work.
        """
        differences: dict[str, dict[str, str]] = {}
        for name, table in sorted(Base.metadata.tables.items()):
            database = await _database_columns(owner_session, name)
            for column in table.columns:
                database_nullable = database[column.name][1]
                if column.nullable != database_nullable:
                    differences[f"{name}.{column.name}"] = (
                        f"model={'NULL' if column.nullable else 'NOT NULL'} "
                        f"database={'NULL' if database_nullable else 'NOT NULL'}"
                    )
        assert not differences, f"nullability disagrees: {differences}"


class TestMappedEnumsMatchTheirPostgresTypes:
    """T025 added this, after adding fourteen members to a mapped enum.

    A Python enum member with no matching PostgreSQL label is invisible to every check
    that does not touch the database: it imports, it type-checks, it passes unit tests,
    and it fails on the first `INSERT` that uses it — which for `audit_action` is the
    first time a user creates a target. **Adding a member to a mapped enum is a schema
    change dressed as a constant**, and nothing above would have said so.

    Both directions are asserted, and only one of them is urgent. A label in the code and
    not the database is the runtime failure. A label in the database and not the code is
    a value the application can read and cannot name — harmless until something switches
    on it exhaustively.
    """

    async def test_every_mapped_enum_label_exists_in_postgres(
        self, owner_session: AsyncSession
    ) -> None:
        rows = (
            await owner_session.execute(
                text(
                    "SELECT t.typname, e.enumlabel FROM pg_type t "
                    "JOIN pg_enum e ON e.enumtypid = t.oid"
                )
            )
        ).all()
        database: dict[str, set[str]] = {}
        for type_name, label in rows:
            database.setdefault(str(type_name), set()).add(str(label))

        differences: dict[str, dict[str, list[str]]] = {}
        for table in Base.metadata.tables.values():
            for column in table.columns:
                enum_type = getattr(column.type, "enums", None)
                name = getattr(column.type, "name", None)
                if enum_type is None or name is None:
                    continue
                mapped = set(enum_type)
                present = database.get(str(name), set())
                only_in_code = sorted(mapped - present)
                only_in_database = sorted(present - mapped)
                if only_in_code or only_in_database:
                    differences[str(name)] = {
                        "only_in_code": only_in_code,
                        "only_in_database": only_in_database,
                    }

        assert not differences, (
            f"enum labels disagree between the models and PostgreSQL: {differences}. A "
            "label only in the code fails on the first INSERT that uses it and nowhere "
            "earlier — adding an enum member needs a migration, not just a constant."
        )


class TestDeclaredConstraintsExist:
    """Every CHECK and every index the models name is really in the database.

    This is the half that makes declaring them in `__table_args__` worth doing. A
    constraint written into a model and never into a migration reads, to anyone opening
    the model, exactly like a rule the database enforces.
    """

    async def test_named_check_constraints_exist(self, owner_session: AsyncSession) -> None:
        declared = {
            constraint.name
            for table in Base.metadata.tables.values()
            for constraint in table.constraints
            if constraint.name and type(constraint).__name__ == "CheckConstraint"
        }
        present = {
            str(r)
            for r in (
                await owner_session.execute(
                    text("SELECT conname FROM pg_constraint WHERE contype = 'c'")
                )
            ).scalars()
        }
        missing = declared - present
        assert not missing, (
            f"CHECK constraints declared in a model and absent from the database: "
            f"{sorted(missing)}. The model states a rule nothing enforces."
        )

    async def test_text_state_columns_admit_exactly_their_enums(
        self, owner_session: AsyncSession
    ) -> None:
        """Spec 004 (T018) — the enum-parity gate above cannot see a text column.

        `scans.state`, `scans.reason` and the outbox's `kind` and `status` are `text` under
        a CHECK (migration 0013 says why). A Python member added without a migration then
        fails on its first write, exactly as an enum label would — so the same parity is
        asserted here, against the CHECK's own definition.
        """
        from src.models.outbound_message import Channel, MessageKind, MessageState
        from src.models.outbox import InstructionKind, InstructionStatus
        from src.models.scan import AttemptOutcome, ScanReason, ScanState
        from src.models.second_factor import FactorKind, FactorStatus

        expected = {
            "ck_scans_state": {s.value for s in ScanState},
            "ck_scan_transitions_to_state": {s.value for s in ScanState},
            "ck_scan_transitions_reason": {r.value for r in ScanReason},
            "ck_scan_attempts_outcome": {o.value for o in AttemptOutcome},
            "ck_outbox_kind": {k.value for k in InstructionKind},
            "ck_outbox_status": {s.value for s in InstructionStatus},
            "ck_outbound_messages_kind": {k.value for k in MessageKind},
            "ck_outbound_messages_state": {s.value for s in MessageState},
            "ck_outbound_messages_channel": {c.value for c in Channel},
            "ck_second_factors_kind": {k.value for k in FactorKind},
            "ck_second_factors_status": {s.value for s in FactorStatus},
        }
        rows = await owner_session.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = ANY(:names)"
            ),
            {"names": list(expected)},
        )
        definitions = {str(name): str(definition) for name, definition in rows}
        assert set(definitions) == set(expected)
        for name, labels in expected.items():
            admitted = set(re.findall(r"'([^']+)'::text", definitions[name]))
            assert admitted == labels, (
                f"{name} admits {sorted(admitted)} but the enum holds {sorted(labels)}"
            )

    async def test_named_indexes_exist(self, owner_session: AsyncSession) -> None:
        declared = {
            index.name
            for table in Base.metadata.tables.values()
            for index in table.indexes
            if index.name
        }
        present = {
            str(r)
            for r in (
                await owner_session.execute(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
                )
            ).scalars()
        }
        missing = declared - present
        assert not missing, (
            f"indexes declared in a model and absent from the database: {sorted(missing)}"
        )
