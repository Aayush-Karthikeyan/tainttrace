"""Create and check the database schemas. Only the owner role can change them."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import psycopg
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import DictRow, dict_row

from tainttrace.app.cluster import APP, OWNER, Database, DatabaseProblem
from tainttrace.app.tables import CHECKPOINTS, SCHEMA

TEST_PREFIX = "tainttrace_test"
_MIGRATION_LOCK = 7_310_001
_CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def engine_for(database: Database, role: str) -> sa.Engine:
    """Connect without putting a password in the address or stored values in error messages."""
    return sa.create_engine(
        "postgresql+psycopg://",
        creator=lambda: database.connect(role),
        hide_parameters=True,
        pool_pre_ping=True,  # Replaces a connection that a database restart has closed.
        pool_size=2,
        max_overflow=0,
    )


def _config(connection: sa.Connection | None = None) -> Config:
    config = Config()
    location = str(Path(__file__).parent / "migrations").replace("%", "%%")
    config.set_main_option("script_location", location)
    config.attributes["connection"] = connection
    return config


@contextmanager
def _owner(database: Database) -> Iterator[sa.Connection]:
    """One transaction for a whole migration. A failure leaves the schema as it was."""
    engine = engine_for(database, OWNER)
    try:
        with engine.begin() as connection:
            connection.execute(sa.text(f"SELECT pg_advisory_xact_lock({_MIGRATION_LOCK})"))
            yield connection
    finally:
        engine.dispose()


def upgrade(database: Database, revision: str = "head") -> None:
    """Bring the application schema and LangGraph's own tables up to date."""
    with _owner(database) as connection:
        for schema in (SCHEMA, CHECKPOINTS):
            connection.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
            connection.execute(sa.text(f"GRANT USAGE ON SCHEMA {schema} TO {APP}"))
        command.upgrade(_config(connection), revision)
    # LangGraph creates its indexes outside a transaction and keeps its own version table.
    with database.connect(OWNER, autocommit=True, row_factory=dict_row) as connection:
        connection.execute(f"SET search_path = {CHECKPOINTS}")
        PostgresSaver(cast(psycopg.Connection[DictRow], connection)).setup()
        for table in _CHECKPOINT_TABLES:
            connection.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO {APP}")
        connection.execute(f"GRANT SELECT ON checkpoint_migrations TO {APP}")


def downgrade(database: Database, revision: str) -> None:
    """Undo migrations on a test database. A downgrade deletes review data."""
    if not database.name.startswith(TEST_PREFIX):
        raise DatabaseProblem("Only a test database can be downgraded.")
    with _owner(database) as connection:
        command.downgrade(_config(connection), revision)


def revision(connection: sa.Connection) -> str | None:
    context = MigrationContext.configure(connection, opts={"version_table_schema": SCHEMA})
    return context.get_current_revision()


def check_versions(connection: sa.Connection) -> None:
    """Refuse a database whose schemas are older or newer than this code."""
    expected = ScriptDirectory.from_config(_config()).get_current_head()
    found = revision(connection)
    tables = connection.execute(sa.text(f"SELECT to_regclass('{CHECKPOINTS}.checkpoints')"))
    saver = None
    if tables.scalar():
        saver = connection.execute(
            sa.text(f"SELECT max(v) FROM {CHECKPOINTS}.checkpoint_migrations")
        ).scalar()
    if found != expected or saver != len(PostgresSaver.MIGRATIONS) - 1:
        raise DatabaseProblem(
            f"The database schema ({found}, checkpoints {saver}) does not fit this version of "
            "TaintTrace. Use `db migrate`.",
            action="db migrate",
        )
