"""A temporary PostgreSQL server for the database tests. No existing server is ever used."""

import shutil
import socket
from itertools import count

import pytest

_NUMBERS = count(1)


@pytest.fixture(scope="session")
def cluster(tmp_path_factory):
    pytest.importorskip("alembic", reason="The database packages are not installed.")
    from tainttrace.app.cluster import Cluster, DatabaseProblem, programs

    try:
        programs()
    except DatabaseProblem as error:
        pytest.skip(str(error))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = Cluster(tmp_path_factory.mktemp("postgres") / "server", port)
    try:
        # The files are deleted afterwards, so waiting for the disk is not needed.
        server.create(extra_settings="fsync = off\nfull_page_writes = off\n")
        server.start()
        server.create_roles()
        yield server
    finally:
        server.stop()
        shutil.rmtree(server.home)


@pytest.fixture
def empty_database(cluster):
    """A new database without tables."""
    return cluster.create_database(f"tainttrace_test_{next(_NUMBERS)}")


@pytest.fixture(scope="session")
def migrated_template(cluster):
    from tainttrace.app.schema import upgrade

    template = cluster.create_database("tainttrace_test_template")
    upgrade(template)
    return template


@pytest.fixture
def migrated_database(cluster, migrated_template):
    """A new database with the current tables. Copying a migrated one is faster than migrating."""
    from tainttrace.app.cluster import ADMIN, APP, OWNER, Database

    name = f"tainttrace_test_{next(_NUMBERS)}"
    with Database(cluster.home, cluster.port, "postgres").connect(ADMIN, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name} OWNER {OWNER} TEMPLATE {migrated_template.name}")
        admin.execute(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC")
        admin.execute(f"GRANT CONNECT ON DATABASE {name} TO {APP}")
    return Database(cluster.home, cluster.port, name)


@pytest.fixture(scope="session")
def database(cluster):
    """One migrated database for tests that use a project of their own."""
    from tainttrace.app.schema import upgrade

    shared = cluster.create_database("tainttrace_test")
    upgrade(shared)
    return shared


@pytest.fixture(autouse=True)
def private_heavy_lock(tmp_path, monkeypatch):
    """Every test gets its own lock file, so parallel test runs never wait for each other."""
    from tainttrace import review_store

    lock = tmp_path / "heavy-lock.sqlite"
    monkeypatch.setenv("TAINTTRACE_HEAVY_LOCK", str(lock))
    monkeypatch.setattr(review_store, "HEAVY_LOCK", lock)
