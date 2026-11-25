"""Alembic migration environment."""
# ruff: noqa: I001 - Imports structured for Jinja2 template conditionals

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import settings
from app.db import models  # noqa: F401 - register all models
from app.db.base import Base
from app.db.sqlite import SQLITE_TIMEOUT_SECONDS

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=settings.DATABASE_URL_SYNC,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        transactional_ddl=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    connectable = create_engine(
        settings.DATABASE_URL_SYNC,
        poolclass=pool.NullPool,
        connect_args={"timeout": SQLITE_TIMEOUT_SECONDS},
    )
    with connectable.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode = WAL").scalar_one()
        # Batch migrations can replace a parent table. Keep children across the
        # temporary drop and check all references before committing the new schema.
        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.commit()

        with connection.begin():
            # sqlite3's legacy transaction mode doesn't begin a transaction for DDL.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                transactional_ddl=True,
                render_as_batch=True,
            )
            context.run_migrations()
            violation = connection.exec_driver_sql("PRAGMA foreign_key_check").first()
            if violation is not None:
                raise RuntimeError(f"SQLite foreign key check failed in table {violation[0]}")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
