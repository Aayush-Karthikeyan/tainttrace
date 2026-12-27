"""The fixed addresses and the preparation of the container demonstration. Not used natively.

The names are the service names in compose.yaml. Compose mounts each password as a file, and only for
the services that need it.
"""

import http.client
import os
import re
from dataclasses import replace
from pathlib import Path

from tainttrace.app.cluster import (
    ADMIN,
    APP,
    OWNER,
    Database,
    DatabaseProblem,
    add_database,
    add_roles,
)
from tainttrace.app.presence import worker_connected
from tainttrace.app.schema import engine_for, upgrade
from tainttrace.app.scripted_model import ScriptedModel

DATABASE_HOST, DATABASE_PORT = "db", 5432
API_NAME = "api:8000"  # The website uses this name. It is accepted as a Host, never as an Origin.
API_LISTEN = "0.0.0.0"  # Every interface of the container. Compose publishes none of them.
SOURCES = Path("/projects")  # Every authorized project is mounted below this folder, read-only.
SECRETS = Path("/run/secrets")
CREDENTIALS = Path("/tmp/tainttrace-credentials")  # A memory disk that ends with the container.
_FILES = {ADMIN: "db_admin_password", OWNER: "db_owner_password", APP: "db_app_password"}
_PASSWORD = re.compile(r"[A-Za-z0-9_-]{32,100}")


def database() -> Database:
    """Write a private password file for each password that this service received.

    PostgreSQL's client refuses a password file that others can read, and a file that Windows shares
    with a container always looks like that. The copy belongs to this program's user alone.
    """
    CREDENTIALS.mkdir(mode=0o700, exist_ok=True)
    target = Database(CREDENTIALS, DATABASE_PORT, host=DATABASE_HOST)
    found = False
    for role, name in _FILES.items():
        try:
            password = (SECRETS / name).read_text(encoding="ascii").strip()
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            raise DatabaseProblem(f"The secret {name} cannot be read.") from error
        if not _PASSWORD.fullmatch(password):
            raise DatabaseProblem(f"The secret {name} is not a generated password.")
        found = True
        file = target.password_file(role)
        new = file.with_suffix(f".{os.getpid()}")
        new.touch(mode=0o600)
        new.write_text(f"{DATABASE_HOST}:{DATABASE_PORT}:*:{role}:{password}\n", encoding="ascii")
        new.replace(file)
    if not found:
        raise DatabaseProblem("This service has no database password. Start it with Compose.")
    return target


def prepare(target: Database) -> None:
    """Add what is missing: the two roles, the database and the newest tables. Safe to repeat."""
    server = replace(target, name="postgres")
    add_roles(server, missing_only=True)
    add_database(server, target.name, missing_only=True)
    upgrade(target)


def _api_answers() -> bool:
    """The API is up when it refuses a request without a session."""
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
    try:
        connection.request("GET", "/api/v1/health")
        return connection.getresponse().status == 401
    except OSError:
        return False
    finally:
        connection.close()


def _worker_registered() -> bool:
    engine = engine_for(database(), APP)
    try:
        with engine.connect() as connection:
            return worker_connected(connection)
    except DatabaseProblem:
        return False
    finally:
        engine.dispose()


CHECKS = {
    "api": _api_answers,
    "worker": _worker_registered,
    "model": lambda: ScriptedModel("127.0.0.1").problem() is None,
}
