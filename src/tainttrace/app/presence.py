"""Observe a worker through a session lock held on the private database."""

from typing import TYPE_CHECKING

import psycopg

if TYPE_CHECKING:
    import sqlalchemy as sa  # The health checks of the containers do not need it.

# Two positive int32 keys reserve a namespace separate from the existing bigint locks.
_NAMESPACE = 0x5441494E
_WORKER = 1
WORKER_PRESENT = f"""
    SELECT EXISTS (
        SELECT 1 FROM pg_locks
        WHERE locktype = 'advisory' AND granted AND mode = 'ShareLock'
        AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
        AND classid = {_NAMESPACE} AND objid = {_WORKER} AND objsubid = 2
    )
"""


def register_worker(connection: psycopg.Connection) -> None:
    """Hold a shared lock until the dedicated connection closes."""
    connection.execute("SELECT pg_advisory_lock_shared(%s, %s)", (_NAMESPACE, _WORKER))


def worker_connected(connection: "sa.Connection") -> bool:
    """Read presence in this database without relying on a process ID or uptime estimate."""
    return connection.exec_driver_sql(WORKER_PRESENT).scalar_one()
