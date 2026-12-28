"""A temporary PostgreSQL server for the database tests. No existing server is ever used."""

import getpass
import os
import shutil
import socket
import subprocess
import sys
from itertools import count
from pathlib import Path

import pytest

_NUMBERS = count(1)


def pytest_terminal_summary(terminalreporter):
    """Show the counts on the public run page. GitHub shows complete logs only after a sign-in."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        counts = ", ".join(
            f"{len(terminalreporter.getreports(kind))} {kind}"
            for kind in ("passed", "skipped", "failed", "error")
        )
        terminalreporter.ensure_newline()
        terminalreporter.write_line(f"::notice title=pytest on {sys.platform}::{counts}")


def server_report(server, error) -> str:
    """The end of the server's own logs, without its passwords or the name of this account.

    The folder is deleted after the tests, so a hosted run could otherwise not say what went wrong.
    """
    lines = [f"The temporary PostgreSQL server cannot be used. {error}"]
    for log in (server.tools, server.log):
        if log.is_file():
            text = log.read_text(encoding="utf-8", errors="replace")
            lines += [f"--- {log.name}", *text.splitlines()[-25:]]
    report = "\n".join(lines)
    hidden = {file.read_text("ascii").strip().rsplit(":", 1)[1]: "<password>"
              for file in server.home.glob("*.pgpass")}  # fmt: skip
    for folder, name in ((server.home, "<server>"), (Path.home(), "<home>")):
        hidden |= {str(folder): name, folder.as_posix(): name}
    hidden[getpass.getuser()] = "<account>"
    for value, name in hidden.items():
        report = report.replace(value, name)
    return report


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
        try:
            # The files are deleted afterwards, so waiting for the disk is not needed.
            server.create(extra_settings="fsync = off\nfull_page_writes = off\n")
            server.start()
            server.create_roles()
        except (DatabaseProblem, subprocess.TimeoutExpired) as error:
            pytest.fail(server_report(server, error), pytrace=False)
        yield server
    finally:
        server.stop()
        if server.home.exists():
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
