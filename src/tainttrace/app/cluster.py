"""A private PostgreSQL server for this project, separate from any installed service.

It uses the installed PostgreSQL programs with its own data directory, port and passwords. Every
command names that directory, so no other server can be started, stopped or changed from here.
"""

import os
import secrets
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from tainttrace.app.tools import (
    CONFIG,
    HOST,
    POSTGRES,
    ToolProblem,
    chosen_folder,
    port_is_free,
    restrict,
)

PORT, NAME = 54329, "tainttrace"
HOME = Path(".local/postgres")
MAJOR = "17"
ADMIN, OWNER, APP = "tainttrace_admin", "tainttrace_owner", "tainttrace_app"
_INSTALLED = (
    (Path(r"C:\Program Files\PostgreSQL") if os.name == "nt" else Path("/usr/lib/postgresql"))
    / MAJOR
    / "bin"
)  # The second one is the usual folder on Debian.

# Errors are logged as short codes. Statements and row values could contain source text.
_SETTINGS = """
# TaintTrace private server
listen_addresses = '127.0.0.1'
port = {port}
cluster_name = 'tainttrace'
max_connections = 30
shared_buffers = 32MB
min_wal_size = 32MB
max_wal_size = 256MB
password_encryption = 'scram-sha-256'
log_error_verbosity = terse
log_min_error_statement = panic
log_statement = 'none'
"""
if os.name != "nt":  # TaintTrace connects over loopback only. A socket needs a shared folder.
    _SETTINGS += "unix_socket_directories = ''\n"


DatabaseAction = Literal["db init", "db start", "db migrate"]


class DatabaseProblem(ValueError):
    """The private database cannot be used. The message never contains stored data."""

    def __init__(self, message: str, *, action: DatabaseAction | None = None) -> None:
        super().__init__(message)
        self.action = action


def ignore_inherited_settings() -> None:
    """Forget the PostgreSQL settings of the terminal, such as PGPASSWORD, PGHOSTADDR or PGSERVICE.

    They belong to another server. PostgreSQL's client library would prefer PGPASSWORD to our password
    file, and it takes every setting that a connection does not name from these variables.
    """
    for name in [name for name in os.environ if name.upper().startswith("PG")]:
        os.environ.pop(name, None)


@dataclass(frozen=True)
class Database:
    """Where one database is and which password files belong to it."""

    home: Path
    port: int = PORT
    name: str = NAME
    host: str = HOST

    def conninfo(self, role: str, *, schema: str = "", read_only: bool = False) -> str:
        """Build connection settings that name a password file and never hold a password."""
        options = ["-c lock_timeout=15s", "-c statement_timeout=30s"]
        if schema:
            options.append(f"-c search_path={schema}")
        if read_only:
            options.append("-c default_transaction_read_only=on")
        return make_conninfo(
            host=self.host,
            port=self.port,
            dbname=self.name,
            user=role,
            passfile=str(self.password_file(role)),
            require_auth="scram-sha-256",
            sslmode="disable",
            gssencmode="disable",
            connect_timeout=5,
            application_name="tainttrace",
            options=" ".join(options),
        )

    def password_file(self, role: str) -> Path:
        return self.home.resolve() / f"{role}.pgpass"

    def connect(self, role: str, **options) -> psycopg.Connection:
        if not self.password_file(role).is_file():
            raise DatabaseProblem(
                "The private database does not exist yet. Use `db init`.", action="db init"
            )
        ignore_inherited_settings()
        try:
            return psycopg.connect(self.conninfo(role), **options)
        except psycopg.OperationalError as error:
            raise DatabaseProblem(
                f"The private database on port {self.port} did not accept the connection. "
                "Use `db status`, then `db start`.",
                action="db start",
            ) from error


def programs() -> Path:
    """Find the installed PostgreSQL programs and check their major version."""
    try:
        chosen = chosen_folder(POSTGRES)
    except ToolProblem as error:
        raise DatabaseProblem(str(error)) from error
    found = shutil.which("postgres")
    folder = chosen or _INSTALLED
    if not chosen and not folder.is_dir() and found:
        folder = Path(found).parent
    if not (folder / "initdb.exe").is_file() and not (folder / "initdb").is_file():
        raise DatabaseProblem(
            f"PostgreSQL {MAJOR} was not found in {folder}. Set {POSTGRES} or {CONFIG}."
        )
    if f" {MAJOR}." not in version(folder):
        raise DatabaseProblem(f"PostgreSQL {MAJOR} is required. Found: {version(folder)}.")
    return folder


def version(folder: Path) -> str:
    result = subprocess.run(
        [folder / "postgres", "--version"], capture_output=True, text=True, timeout=20
    )
    return result.stdout.strip()


class Cluster:
    """Create, start and stop the server that lives in one directory."""

    def __init__(self, home: Path = HOME, port: int = PORT) -> None:
        self.home, self.port = home, port
        self.data, self.log = home / "data", home / "server.log"
        self.tools = home / "last-command.log"
        self.database = Database(home, port)

    def _run(self, program: str, *arguments: str | Path, timeout: float = 90) -> int:
        # The server would keep an output pipe open, so output goes to a file. A hidden console
        # of its own keeps Ctrl+C and a closed terminal from stopping the server.
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        ignore_inherited_settings()
        with self.tools.open("wb") as output:
            return subprocess.run(
                [programs() / program, *arguments],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=flags,
                timeout=timeout,
            ).returncode

    def exists(self) -> bool:
        return (self.data / "PG_VERSION").is_file()

    def running(self) -> bool:
        return self.exists() and self._run("pg_ctl", "status", "-D", self.data) == 0

    def create(self, *, extra_settings: str = "") -> None:
        """Create an empty server directory with random passwords. Nothing is overwritten."""
        if self.home.exists() and any(self.home.iterdir()):
            raise DatabaseProblem(f"{self.home} is not empty. Nothing was changed.")
        if not port_is_free(self.port):
            raise DatabaseProblem(f"Port {self.port} is already in use. Nothing was changed.")
        programs()
        self.home.mkdir(parents=True, exist_ok=True)
        restrict(self.home)
        passwords = {role: secrets.token_urlsafe(32) for role in (ADMIN, OWNER, APP)}
        for role, password in passwords.items():
            line = f"{HOST}:{self.port}:*:{role}:{password}\n"
            file = self.database.password_file(role)
            file.write_text(line, encoding="ascii", newline="\n")
            file.chmod(0o600)  # Outside Windows, libpq ignores a file that others can read.
        # As an administrator, Windows initdb gives up those rights and then cannot look through a
        # parent folder that only administrators may open. A folder that exists needs no such search.
        self.data.mkdir()
        first = self.home / "first-password"
        first.write_text(passwords[ADMIN], encoding="ascii")
        try:
            code = self._run(
                "initdb", "-D", self.data, "-U", ADMIN, f"--pwfile={first}",
                "--auth=scram-sha-256", "--encoding=UTF8", "--locale-provider=builtin",
                "--locale=C", "--builtin-locale=C.UTF-8", "--data-checksums",
                "--no-instructions", timeout=180,
            )  # fmt: skip
        finally:
            first.unlink()
        if code:
            raise DatabaseProblem(f"PostgreSQL could not create its files. Read {self.tools}.")
        with (self.data / "postgresql.conf").open("a", encoding="utf-8", newline="\n") as settings:
            settings.write(_SETTINGS.format(port=self.port) + extra_settings)

    def start(self) -> bool:
        if not self.exists():
            raise DatabaseProblem("The private database does not exist yet. Use `db init`.")
        if self.running():
            return False
        if not port_is_free(self.port):
            raise DatabaseProblem(f"Port {self.port} is used by another program.")
        if self._run("pg_ctl", "start", "-D", self.data, "-l", self.log, "-w", "-t", "60"):
            raise DatabaseProblem(f"The server did not start. Read {self.log}.")
        return True

    def stop(self) -> None:
        if self.running() and self._run("pg_ctl", "stop", "-D", self.data, "-m", "fast", "-w"):
            raise DatabaseProblem("The server did not stop.")

    def create_roles(self) -> None:
        add_roles(Database(self.home, self.port, "postgres"))

    def create_database(self, name: str = NAME) -> Database:
        add_database(Database(self.home, self.port, "postgres"), name)
        return Database(self.home, self.port, name)


def add_roles(server: Database, *, missing_only: bool = False) -> None:
    """Add the migration owner and the restricted application role."""
    with server.connect(ADMIN, autocommit=True) as admin:
        for role in (OWNER, APP):
            found = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if missing_only and found:
                continue
            password = server.password_file(role).read_text("ascii").strip()
            admin.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                    "NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(password.rsplit(":", 1)[1]))
            )


def add_database(server: Database, name: str, *, missing_only: bool = False) -> None:
    """Add an empty database that only the two project roles can open."""
    database = sql.Identifier(name)
    with server.connect(ADMIN, autocommit=True) as admin:
        found = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not (missing_only and found):
            admin.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(database, sql.Identifier(OWNER))
            )
        admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database))
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, sql.Identifier(APP))
        )
