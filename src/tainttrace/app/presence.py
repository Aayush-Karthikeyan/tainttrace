"""Observe a worker through a session lock held on the private database."""

import psycopg
import sqlalchemy as sa

# Two positive int32 keys reserve a namespace separate from the existing bigint locks.
_NAMESPACE = 0x5441494E
_WORKER = 1


def register_worker(connection: psycopg.Connection) -> None:
    """Hold a shared lock until the dedicated connection closes."""
    connection.execute("SELECT pg_advisory_lock_shared(%s, %s)", (_NAMESPACE, _WORKER))


def worker_connected(connection: sa.Connection) -> bool:
    """Read presence in this database without relying on a process ID or uptime estimate."""
    query = sa.text(
        """
        SELECT EXISTS (
            SELECT 1 FROM pg_locks
            WHERE locktype = 'advisory' AND granted AND mode = 'ShareLock'
            AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
            AND classid = :namespace AND objid = :worker AND objsubid = 2
        )
        """
    )
    return connection.execute(query, {"namespace": _NAMESPACE, "worker": _WORKER}).scalar_one()
