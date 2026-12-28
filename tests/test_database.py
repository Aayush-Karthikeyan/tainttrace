"""The private server, its schema versions and its permissions, on a real temporary server."""

import getpass
import json
import os
import shutil
import socket
from contextlib import contextmanager
from subprocess import run
from uuid import uuid4

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import server_report
from psycopg import errors

from tainttrace.app import database_cli, schema
from tainttrace.app.cluster import ADMIN, APP, OWNER, Cluster, Database, DatabaseProblem
from tainttrace.app.tables import SCHEMA, metadata
from tainttrace.app.tools import restrict

if os.name == "nt":
    import ntsecuritycon
    import win32api
    import win32con
    import win32security


TABLES = {"scans", "findings", "investigations", "review_events", "jobs"}


def tables(database):
    with database.connect(ADMIN) as admin:
        rows = admin.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'tainttrace'"
        ).fetchall()
    return {name for (name,) in rows}


def add_case(connection, project="one", **changes):
    """Insert one scan, finding, open investigation and decision directly."""
    scan, finding, case = (str(uuid4()) for _ in range(3))
    connection.execute(
        "INSERT INTO tainttrace.scans (id, project_key, snapshot_sha256, source, finding_hashes) "
        "VALUES (%s, %s, %s, 'local', '[]')",
        (scan, project, "a" * 64),
    )
    connection.execute(
        "INSERT INTO tainttrace.findings (id, scan_id, project_key, engine_finding_id, rule_id, "
        "path, start_line, end_line, severity, message, finding) "
        "VALUES (%s, %s, %s, 'f', 'r', 'A.java', 1, 1, 'WARNING', 'm', '{}')",
        (finding, scan, changes.get("finding_project", project)),
    )
    connection.execute(
        "INSERT INTO tainttrace.investigations (id, finding_id, project_key, status, disposition, "
        "revision, gap_count, engine_version, record, checkpoint_id, created_at, updated_at) "
        "VALUES (%s, %s, %s, 'await_review', %s, 0, 0, '0', '{}', 'c', now(), now())",
        (case, finding, project, changes.get("disposition", "PENDING")),
    )
    connection.execute(
        "INSERT INTO tainttrace.review_events VALUES (%s, 0, 'one', 'defer', 'r', NULL, "
        "'deferred', now())",
        (case,),
    )
    return scan, finding, case


# The private server


def test_the_server_is_local_private_and_needs_a_password(cluster, tmp_path):
    with Database(cluster.home, cluster.port, "postgres").connect(ADMIN) as admin:
        shown = {
            name: admin.execute(f"SHOW {name}").fetchone()[0]
            for name in ("listen_addresses", "cluster_name", "data_directory", "data_checksums")
        }
        hosts = admin.execute(
            "SELECT DISTINCT auth_method FROM pg_hba_file_rules"
        ).fetchall()  # fmt: skip
    assert shown["listen_addresses"] == "127.0.0.1" and shown["cluster_name"] == "tainttrace"
    assert shown["data_checksums"] == "on"
    assert (cluster.home / "data").samefile(shown["data_directory"])
    assert hosts == [("scram-sha-256",)]
    password = cluster.database.password_file(APP).read_text("ascii").strip().rsplit(":", 1)[1]
    assert password not in cluster.database.conninfo(APP)
    wrong = tmp_path / f"{APP}.pgpass"
    wrong.write_text(f"127.0.0.1:{cluster.port}:*:{APP}:wrong\n", encoding="ascii")
    wrong.chmod(0o600)  # Outside Windows, libpq skips a file that others can read.
    with pytest.raises(DatabaseProblem, match="did not accept"):
        Database(tmp_path, cluster.port, "postgres").connect(APP)


SERVICE = "[other]\nuser=postgres\npassword=root\nhostaddr=127.0.0.9\n"


@pytest.mark.parametrize(
    "inherited",
    [
        {
            "PGUSER": "postgres",
            "PGPASSWORD": "root",
        },  # The public defaults of GitHub's Windows runner.
        {"PGHOSTADDR": "127.0.0.9", "PGHOST": "127.0.0.9", "PGPORT": "1", "PGDATABASE": "other"},
        {"PGSERVICE": "other", "PGSERVICEFILE": "services.conf"},
        {"PGSERVICE": "missing"},
        {"PGCHANNELBINDING": "require", "PGSSLNEGOTIATION": "direct"},
        {"PGTARGETSESSIONATTRS": "standby", "PGOPTIONS": "-c search_path=other"},
        {"PGCLIENTENCODING": "LATIN1", "PGDATESTYLE": "German", "PGTZ": "Asia/Tokyo"},
    ],
    ids=lambda inherited: next(iter(inherited)),
)
def test_settings_of_another_postgresql_server_are_ignored(
    cluster, tmp_path, monkeypatch, inherited
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "services.conf").write_text(SERVICE, encoding="ascii")
    server = Database(cluster.home, cluster.port, "postgres")
    question = (
        "SELECT current_user, inet_server_port(), current_database(), "
        "current_setting('client_encoding'), current_setting('timezone'), now()"
    )
    with server.connect(ADMIN) as admin:
        usual = admin.execute(question).fetchone()
    assert usual[:4] == (ADMIN, cluster.port, "postgres", "UTF8")
    for name, value in inherited.items():
        monkeypatch.setenv(name, value)
    with server.connect(ADMIN) as admin:
        found = admin.execute(question).fetchone()
    assert found[:-1] == usual[:-1]
    for name, value in inherited.items():
        monkeypatch.setenv(name, value)
    assert cluster.running()  # The PostgreSQL programs do not receive them either.
    assert not inherited.keys() & os.environ.keys()


def test_the_database_shell_ignores_an_inherited_password(cluster, database, monkeypatch, capfd):
    for name, value in {"PGUSER": "postgres", "PGPASSWORD": "root"}.items():
        monkeypatch.setenv(name, value)
    server = Cluster(cluster.home, cluster.port)
    server.database = database
    assert database_cli._shell(server, False, "SELECT current_user") == 0
    assert APP in capfd.readouterr().out


def test_an_inherited_password_cannot_replace_the_password_file(cluster, tmp_path, monkeypatch):
    right = cluster.database.password_file(ADMIN).read_text("ascii").strip().rsplit(":", 1)[1]
    file = tmp_path / f"{ADMIN}.pgpass"
    file.write_text(f"127.0.0.1:{cluster.port}:*:{ADMIN}:wrong\n", encoding="ascii")
    file.chmod(0o600)
    monkeypatch.setenv("PGPASSWORD", right)
    refused = False
    try:
        Database(tmp_path, cluster.port, "postgres").connect(ADMIN).close()
    except DatabaseProblem:
        refused = True
    assert refused  # Written so that a failure never shows the password.


_SYSTEM, _ADMINISTRATORS = "S-1-5-18", "S-1-5-32-544"
_OWNER_RIGHTS, _USERS = "S-1-3-4", "S-1-5-32-545"


def windows_user():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
        return win32security.ConvertSidToStringSid(sid)
    finally:
        token.Close()


def assert_private_acl(path, *, inherited=False, allow_owner_rights=False):
    security = win32security.GetNamedSecurityInfo(
        str(path),
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
    )
    trusted = {windows_user(), _SYSTEM, _ADMINISTRATORS}
    owner = win32security.ConvertSidToStringSid(security.GetSecurityDescriptorOwner())
    assert owner in trusted, "A principal outside the private ACL owns this object"
    control, _ = security.GetSecurityDescriptorControl()
    assert bool(control & win32security.SE_DACL_PROTECTED) is not inherited
    acl = security.GetSecurityDescriptorDacl()
    assert acl is not None
    expected_flags = 0
    if path.is_dir():
        expected_flags |= win32security.OBJECT_INHERIT_ACE | win32security.CONTAINER_INHERIT_ACE
    if inherited:
        expected_flags |= win32security.INHERITED_ACE
    found = set()
    for index in range(acl.GetAceCount()):
        (kind, flags), mask, sid = acl.GetAce(index)
        trustee = win32security.ConvertSidToStringSid(sid)
        if allow_owner_rights and trustee == _OWNER_RIGHTS:
            trustee = owner  # Windows applies this ACE to the object's current owner.
        assert trustee in trusted, "An unauthorized SID has an access entry"
        assert kind == win32security.ACCESS_ALLOWED_ACE_TYPE
        assert flags == expected_flags
        assert mask == ntsecuritycon.FILE_ALL_ACCESS
        found.add(trustee)
    assert found == trusted, "One or more trusted SIDs are missing"


@contextmanager
def as_windows_group(group=_USERS):
    """Perform file opens with an additional Windows access check limited to one group SID."""
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_DUPLICATE | win32con.TOKEN_QUERY
    )
    try:
        sid = win32security.ConvertStringSidToSid(group)
        limited = win32security.CreateRestrictedToken(
            token, win32security.DISABLE_MAX_PRIVILEGE, [], [], [(sid, 0)]
        )
        try:
            win32security.ImpersonateLoggedOnUser(limited)
            try:
                yield
            finally:
                win32security.RevertToSelf()
        finally:
            limited.Close()
    finally:
        token.Close()


def assert_private_windows_server(cluster, passwords):
    data_file = cluster.data / "PG_VERSION"
    assert_private_acl(cluster.home)
    assert_private_acl(cluster.data, inherited=True)
    for file in [*passwords, data_file]:
        assert_private_acl(file, inherited=True)
    with as_windows_group():
        for folder in (cluster.home, cluster.data):
            with pytest.raises(PermissionError):
                list(folder.iterdir())
        for file in [*passwords, data_file]:
            with pytest.raises(PermissionError), file.open("rb"):
                pass


def test_other_accounts_cannot_read_the_server_folder(cluster):
    passwords = [cluster.database.password_file(role) for role in (ADMIN, OWNER, APP)]
    if os.name != "nt":
        assert cluster.home.stat().st_mode & 0o777 == 0o700
        assert {file.stat().st_mode & 0o777 for file in passwords} == {0o600}
    else:
        assert_private_windows_server(cluster, passwords)


@pytest.mark.skipif(os.name != "nt", reason="Windows access rights")
@pytest.mark.parametrize("outsider", ["S-1-1-0", _USERS], ids=["Everyone", "Users"])
def test_restrict_replaces_explicit_public_grants_and_handles_owner_rights(
    tmp_path, outsider, monkeypatch
):
    monkeypatch.setenv("PSModulePath", str(tmp_path / "no-powershell-modules"))
    home = tmp_path / "private"
    home.mkdir(mode=0o700)
    # The hosted job had both a grant for the user and the explicit CPython owner-only grant.
    run(["icacls", str(home), "/grant:r", f"*{windows_user()}:(OI)(CI)F",
         f"*{_OWNER_RIGHTS}:(OI)(CI)F"], capture_output=True, check=True)  # fmt: skip
    assert_private_acl(home, allow_owner_rights=True)
    run(["icacls", str(home), "/grant:r", f"*{outsider}:(OI)(CI)R"],
        capture_output=True, check=True)  # fmt: skip
    probe = home / "probe.txt"
    probe.write_bytes(b"fixture")
    with pytest.raises(AssertionError, match="unauthorized SID"):
        assert_private_acl(home, allow_owner_rights=True)
    with as_windows_group(outsider):
        assert probe.read_bytes() == b"fixture"  # Positive control for the same file and token.
    restrict(home)
    assert_private_acl(home)
    assert_private_acl(probe, inherited=True)
    with as_windows_group(outsider), pytest.raises(PermissionError):
        probe.read_bytes()


def test_creating_a_server_never_overwrites_files_or_takes_a_used_port(cluster, tmp_path):
    kept = tmp_path / "home" / "kept.txt"
    kept.parent.mkdir()
    kept.write_text("mine")
    with pytest.raises(DatabaseProblem, match="not empty"):
        Cluster(kept.parent, 1).create()
    assert kept.read_text() == "mine" and len(list(kept.parent.iterdir())) == 1
    with pytest.raises(DatabaseProblem, match="already in use"):
        Cluster(tmp_path / "other", cluster.port).create()
    assert not (tmp_path / "other").exists()
    with pytest.raises(DatabaseProblem, match="does not exist"):
        Cluster(tmp_path / "other", cluster.port).start()


@pytest.mark.skipif(os.name != "nt", reason="Windows access rights")
def test_a_server_can_be_created_below_folders_that_only_administrators_may_open(tmp_path):
    """The hosted Windows job. An administrator runs it, and pytest makes its folders private.

    PostgreSQL gives up the administrator rights first. It then has the access that a normal account
    has here: its own folder, and none of the folders above it.
    """
    parents = [tmp_path / "a", tmp_path / "a/b", tmp_path / "a/b/c"]
    home = parents[-1] / "server"
    home.mkdir(parents=True)
    restrict(home)
    administrators = [f"*{sid}:(OI)(CI)F" for sid in ("S-1-5-18", "S-1-5-32-544")]
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        server = Cluster(home, probe.getsockname()[1])
    try:
        for folder in reversed(parents):
            words = ["icacls", str(folder), "/inheritance:r", "/grant:r", *administrators]
            run(words, capture_output=True, check=True)
        server.create(extra_settings="fsync = off\n")
        assert server.start()
        server.create_roles()
        assert server.create_database("private").connect(APP).execute("SELECT 1").fetchone() == (1,)
        passwords = [server.database.password_file(role) for role in (ADMIN, OWNER, APP)]
        assert_private_windows_server(server, passwords)
    except DatabaseProblem as error:
        pytest.fail(server_report(server, error))
    finally:
        server.stop()
        for folder in parents:
            run(["icacls", str(folder), "/reset"], capture_output=True, check=True)
        shutil.rmtree(parents[0])


def test_a_failed_server_is_explained_without_passwords_or_the_account(tmp_path):
    server = Cluster(tmp_path / "server", 1)
    server.home.mkdir()
    server.database.password_file(APP).write_text("127.0.0.1:1:*:x:the-password\n", "ascii")
    server.tools.write_text(
        "old line\n" * 40 + f'owned by user "{getpass.getuser()}"\n'
        f"initdb: error: {server.data.as_posix()} the-password\n",
        encoding="utf-8",
    )
    report = server_report(server, DatabaseProblem(f"Read {server.tools}."))
    assert "initdb: error: <server>/data <password>" in report and "<account>" in report
    assert "the-password" not in report and str(tmp_path) not in report
    assert getpass.getuser() not in report and report.count("old line") == 23


def test_server_log_never_contains_statements_or_values(cluster, database):
    with database.connect(APP) as connection, pytest.raises(errors.CheckViolation):
        connection.execute(
            "INSERT INTO tainttrace.scans (id, project_key, snapshot_sha256, source, "
            "finding_hashes) VALUES (%s, 'secret-project', 'secret-value', 'local', '[]')",
            (str(uuid4()),),
        )
    log = cluster.log.read_text(encoding="utf-8", errors="replace")
    assert "scans_snapshot" in log and "secret-" not in log and "INSERT" not in log


# Migrations


def test_migrations_go_up_down_and_up_again_and_can_be_repeated(empty_database):
    schema.upgrade(empty_database, "0001")
    assert TABLES < tables(empty_database)
    with empty_database.connect(APP) as app, pytest.raises(errors.InsufficientPrivilege):
        app.execute("SELECT 1 FROM tainttrace.scans")
    schema.upgrade(empty_database)
    schema.upgrade(empty_database)
    with empty_database.connect(APP) as app:
        add_case(app)
    schema.upgrade(empty_database)  # A repeated upgrade keeps the rows.
    with empty_database.connect(APP) as app:
        assert app.execute("SELECT count(*) FROM tainttrace.review_events").fetchone() == (1,)
    schema.downgrade(empty_database, "0001")
    schema.downgrade(empty_database, "base")
    assert tables(empty_database) == {"alembic_version"}
    schema.upgrade(empty_database)
    assert TABLES < tables(empty_database)


def test_only_test_databases_can_be_downgraded(cluster):
    with pytest.raises(DatabaseProblem, match="Only a test database"):
        schema.downgrade(Database(cluster.home, cluster.port), "base")


def test_a_failed_migration_changes_nothing(empty_database):
    with empty_database.connect(OWNER, autocommit=True) as owner:
        owner.execute("CREATE SCHEMA tainttrace")
        owner.execute("CREATE TABLE tainttrace.jobs (id integer)")  # The last table fails.
    with pytest.raises(sa.exc.ProgrammingError):
        schema.upgrade(empty_database)
    assert tables(empty_database) == {"jobs"}


def test_the_migrated_tables_match_the_code(empty_database, cluster):
    schema.upgrade(empty_database)
    plain = cluster.create_database("tainttrace_test_plain")
    described = []
    for database in (empty_database, plain):
        engine = schema.engine_for(database, OWNER)
        with engine.begin() as connection:
            if database is plain:
                connection.execute(sa.text(f"CREATE SCHEMA {SCHEMA}"))
                metadata.create_all(connection)
            else:
                context = MigrationContext.configure(
                    connection,
                    opts={
                        "include_schemas": True,
                        "version_table_schema": SCHEMA,
                        "include_name": lambda name, kind, _: kind != "schema" or name == SCHEMA,
                    },
                )
                assert compare_metadata(context, metadata) == []
            described.append(
                connection.execute(
                    sa.text(
                        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
                        "FROM pg_constraint WHERE connamespace = 'tainttrace'::regnamespace "
                        "AND conrelid::regclass::text <> 'tainttrace.alembic_version' "
                        "UNION ALL SELECT tablename, indexname, indexdef FROM pg_indexes "
                        "WHERE schemaname = 'tainttrace' AND tablename <> 'alembic_version' "
                        "ORDER BY 1, 2, 3"
                    )
                ).all()
            )
        engine.dispose()
    assert described[0] == described[1] and len(described[0]) > 25


def test_an_old_schema_is_refused(empty_database):
    schema.upgrade(empty_database)
    engine = schema.engine_for(empty_database, OWNER)
    with engine.connect() as connection:
        schema.check_versions(connection)
        schema.downgrade(empty_database, "0001")
        with pytest.raises(DatabaseProblem, match="db migrate"):
            schema.check_versions(connection)
    engine.dispose()


# Permissions


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE tainttrace.review_events SET rationale = 'changed'",
        "DELETE FROM tainttrace.review_events",
        "TRUNCATE tainttrace.review_events",
        "UPDATE tainttrace.findings SET message = 'changed'",
        "DELETE FROM tainttrace.findings",
        "UPDATE tainttrace.scans SET project_key = 'other'",
        "UPDATE tainttrace.investigations SET project_key = 'other'",
        "UPDATE tainttrace.investigations SET finding_id = id",
        "DELETE FROM tainttrace.investigations",
        "DELETE FROM langgraph.checkpoints",
        "UPDATE tainttrace.alembic_version SET version_num = '0001'",
        "ALTER TABLE tainttrace.review_events DISABLE TRIGGER ALL",
        "DROP TABLE tainttrace.jobs",
        "CREATE TABLE tainttrace.extra (id integer)",
        "CREATE TABLE public.extra (id integer)",
        "CREATE TEMPORARY TABLE extra (id integer)",
        "SET ROLE tainttrace_owner",
        "SET session_replication_role = 'replica'",
    ],
)
def test_the_application_role_cannot_change_history_or_the_schema(database, statement):
    with database.connect(APP) as app:
        add_case(app)
        with pytest.raises(errors.InsufficientPrivilege):
            app.execute(statement)
        app.rollback()


@pytest.mark.parametrize("table", ["scans", "findings", "review_events"])
def test_even_the_owner_role_cannot_rewrite_history_by_accident(database, table):
    column = {"scans": "source", "findings": "message", "review_events": "rationale"}[table]
    with database.connect(OWNER) as owner:
        add_case(owner)
        owner.execute("SAVEPOINT before")
        for statement in (
            f"UPDATE tainttrace.{table} SET {column} = 'local'",
            f"DELETE FROM tainttrace.{table}",
            f"TRUNCATE tainttrace.{table} CASCADE",
        ):
            with pytest.raises(errors.RaiseException, match="never changed or deleted"):
                owner.execute(statement)
            owner.execute("ROLLBACK TO before")
        owner.rollback()


def test_roles_have_no_extra_rights_and_other_roles_cannot_connect(cluster, database):
    with database.connect(ADMIN) as admin:
        rights = admin.execute(
            "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls "
            "FROM pg_roles WHERE rolname IN (%s, %s)",
            (OWNER, APP),
        ).fetchall()
        admin.execute("CREATE ROLE stranger")
        allowed = admin.execute(
            "SELECT has_database_privilege('stranger', current_database(), 'CONNECT')"
        ).fetchone()
        admin.rollback()
    assert rights == [(False,), (False,)] and allowed == (False,)


# Rules in the tables


def test_rows_cannot_point_into_another_project(database):
    with database.connect(APP) as app:
        with pytest.raises(errors.ForeignKeyViolation, match="findings_scan"):
            add_case(app, finding_project="two")


def test_a_case_cannot_close_without_a_persons_decision(database):
    with database.connect(APP) as app:
        with pytest.raises(errors.CheckViolation, match="closed_by_person"):
            add_case(app, disposition="DISMISSED")


def test_job_rules(database):
    insert = (
        "INSERT INTO tainttrace.jobs (id, project_key, finding_id, state, attempts) "
        "VALUES (%s, 'one', %s, %s, %s)"
    )
    with database.connect(APP) as app:
        _, finding, _ = add_case(app)
        app.execute(insert, (uuid4(), finding, "done", 1))
        app.execute(insert, (uuid4(), finding, "queued", 0))
        app.execute("SAVEPOINT before")
        for state, attempts, error in (
            ("waiting", 0, errors.UniqueViolation),  # One active job for each alert.
            ("running", 0, errors.CheckViolation),  # Running needs a lease.
            ("failed", 3, errors.CheckViolation),
            ("lost", 0, errors.CheckViolation),
        ):
            with pytest.raises(error):
                app.execute(insert, (uuid4(), finding, state, attempts))
            app.execute("ROLLBACK TO before")
        app.rollback()


def test_unusual_text_is_kept_exactly(database):
    text = 'quote " slash \\ null \0 hidden \u202e emoji \U0001f600'
    with database.connect(APP) as app:
        _, _, case = add_case(app)
        app.execute(
            "UPDATE tainttrace.investigations SET record = %s WHERE id = %s",
            (json.dumps({"text": text}), case),
        )
        row = app.execute("SELECT record FROM tainttrace.investigations WHERE id = %s", (case,))
        assert row.fetchone()[0] == {"text": text}
        app.rollback()
