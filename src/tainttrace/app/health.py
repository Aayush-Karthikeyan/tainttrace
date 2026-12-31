"""The health questions of the container services. Each one runs as a short program of its own.

    python -m tainttrace.app.health live api       # Does the program answer?
    python -m tainttrace.app.health ready api      # Can it do its work now?

A database that is away makes the API and the worker not ready. It does not make them dead: both connect
again by themselves, so a restart would only interrupt them. Something that restarts programs must ask
`live`. Compose asks `ready`, for the start order and for its status list. Docker starts a program again
after the program has ended, and never because of an answer from here. The worker has no `live`
question, because its container ends together with it.

Docker asks often, so this module loads no part of the application that it does not need.
"""

import http.client
import json
import sys
from collections.abc import Callable

import psycopg

from tainttrace.app.cluster import APP, Database, DatabaseProblem
from tainttrace.app.container import CREDENTIALS, DATABASE_HOST, DATABASE_PORT
from tainttrace.app.presence import WORKER_PRESENT
from tainttrace.runtime import in_container

API_PORT, MODEL_PORT = 8000, 8090
DATABASE = Database(
    CREDENTIALS, DATABASE_PORT, host=DATABASE_HOST
)  # The program saved its password.


def _get(port: int, path: str) -> tuple[int, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read(1024)
    except (OSError, http.client.HTTPException):
        return 0, b""
    finally:
        connection.close()


def _api() -> str | None:
    """The API answers when it refuses a request without a session. It asks no database for that."""
    return None if _get(API_PORT, "/api/v1/health")[0] == 401 else "The API does not answer."


def _database(question: str = "SELECT true", refusal: str = "") -> str | None:
    try:
        with DATABASE.connect(APP) as connection:
            row = connection.execute(question).fetchone()
            return None if row and row[0] else refusal
    except (DatabaseProblem, psycopg.Error):
        return "The database is not available."


def _worker() -> str | None:
    return _database(WORKER_PRESENT, "No worker is registered in the database.")


def _model() -> str | None:
    status, answer = _get(MODEL_PORT, "/identity")
    try:
        if status == 200 and json.loads(answer).get("kind") == "scripted":
            return None
    except (ValueError, AttributeError):
        pass
    return "The scripted service does not answer."


CHECKS: dict[tuple[str, ...], list[Callable[[], str | None]]] = {
    ("live", "api"): [_api],
    ("ready", "api"): [_api, _database],
    ("ready", "worker"): [_worker],
    ("ready", "model"): [_model],
}


def main(words: list[str]) -> int:
    if not in_container():
        print("tainttrace: this command belongs to the container demonstration.", file=sys.stderr)
        return 1
    checks = CHECKS.get(tuple(words))
    if checks is None:
        known = ", ".join(" ".join(question) for question in CHECKS)
        print(f"tainttrace: ask one of these questions: {known}", file=sys.stderr)
        return 2
    for check in checks:
        if problem := check():
            print(problem)  # Docker keeps it with the status of the container.
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
