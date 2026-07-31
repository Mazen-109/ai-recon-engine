"""T015 — Alembic environment, async.

Migrations connect as the **owner** role (``MIGRATION_DATABASE_URL``), never as
``recon_app``. The application role must not be able to alter the schema it is
isolated by.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from src.core.db import Base

# Import every model module so `Base.metadata` is complete for autogenerate.
import src.models  # noqa: F401  # isort: skip

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _migration_url() -> str:
    """Owner connection string, from the environment or the resolved `.env`.

    The explicit environment variable wins so CI and the test fixtures can point at
    a container without writing a file.
    """
    from_env = os.getenv("MIGRATION_DATABASE_URL")
    if from_env:
        return from_env
    from src.core.config import get_settings

    return get_settings().migration_database_url


_url = _migration_url()
if not _url:
    msg = "MIGRATION_DATABASE_URL is required to run migrations (owner connection)"
    raise RuntimeError(msg)
config.set_main_option("sqlalchemy.url", _url)

target_metadata = Base.metadata


def _run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
