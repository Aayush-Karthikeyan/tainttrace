"""Commands for the local application: the API, the worker, the startup token and the API schema."""

import argparse
import json
import os
import signal
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import psycopg
import sqlalchemy as sa

from tainttrace.app import security
from tainttrace.app.cluster import APP, HOME, Database, DatabaseProblem
from tainttrace.app.config import CONFIG, AppConfig, ConfigProblem, load
from tainttrace.app.schema import check_versions, engine_for
from tainttrace.runtime import in_container

TOKEN_FILE = Path(".local/app/startup-token.txt")


def _database() -> Database:
    if not in_container():
        return Database(HOME)
    from tainttrace.app import container

    return container.database()


def _load(path: Path) -> AppConfig:
    if not in_container():
        return load(path)
    from tainttrace.app import container

    return replace(load(path, within=container.SOURCES), names=(container.API_NAME,))


def _check_database(database: Database) -> None:
    engine = engine_for(database, APP)
    try:
        with engine.connect() as connection:
            check_versions(connection)
    finally:
        engine.dispose()


def _write_token(token: str) -> None:
    from tainttrace.app.cluster import _restrict

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    _restrict(TOKEN_FILE.parent)
    TOKEN_FILE.write_text(token, encoding="ascii", newline="\n")


def serve(config_path: Path) -> int:
    import uvicorn

    from tainttrace.app.api import create_app

    config = _load(config_path)
    database = _database()
    _check_database(database)
    token = security.new_token()
    _write_token(token)
    host, scripted = "127.0.0.1", in_container()
    if scripted:
        from tainttrace.app.container import API_LISTEN as host
    app = create_app(config, database, token=token, scripted=scripted)
    print(f"API on http://{host}:8000 (projects: {', '.join(config.projects)}).")
    print(f"Startup token: {TOKEN_FILE.resolve()}")
    print("Stop with Ctrl+C. Restarting creates a new token and ends every session.")
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=host,
            port=8000,
            log_level="error",
            access_log=False,
            proxy_headers=False,
            server_header=False,
            date_header=False,
        )
    )
    if os.environ.get("TAINTTRACE_MANAGED") == "1":
        watch_parent(lambda: setattr(server, "should_exit", True))
    server.run()
    return 0


def watch_parent(stop: Callable[[], None]) -> None:
    """A launcher's dedicated stdin pipe closes when it requests shutdown."""

    def wait_for_close() -> None:
        sys.stdin.read()
        stop()

    threading.Thread(target=wait_for_close, daemon=True).start()


@contextmanager
def _finish_on_ctrl_c(stop: threading.Event) -> Iterator[None]:
    """The first Ctrl+C lets the current job end. The second one stops the program at once."""

    def handle(number, frame) -> None:
        if stop.is_set():
            raise KeyboardInterrupt
        stop.set()
        # A plain write is safe here, even if the signal arrives while the program prints.
        os.write(2, b"Stopping after the current job. Press Ctrl+C again to stop at once.\n")

    numbers = [getattr(signal, n) for n in ("SIGINT", "SIGTERM", "SIGBREAK") if hasattr(signal, n)]
    before = {number: signal.signal(number, handle) for number in numbers}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def work(config_path: Path) -> int:
    from tainttrace.app.worker import Worker
    from tainttrace.review_cli import _interruptible

    config = _load(config_path)
    database = _database()
    _check_database(database)
    model = None
    if in_container():
        from tainttrace.app.scripted_model import ScriptedModel as model
    worker = Worker(config, database, model=model)
    stop = threading.Event()
    if os.environ.get("TAINTTRACE_MANAGED") == "1":
        watch_parent(stop.set)
    print(
        f"Worker {worker.owner} is waiting for jobs. Ctrl+C finishes the current job, then stops."
    )
    try:
        with _finish_on_ctrl_c(stop):
            # Jobs run in a second thread, because Windows cannot interrupt a slow model reply.
            _interruptible(lambda: worker.run_forever(stop))
    except KeyboardInterrupt:
        print("Stopped. The unfinished job continues when a worker runs again.", file=sys.stderr)
        return 1
    worker.close()
    return 0


def openapi_text() -> str:
    """The API description. It depends on the code only, and not on a database or a configuration."""
    from tainttrace.app.api import create_app

    app = create_app(AppConfig({}), Database(HOME), token=security.new_token())
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def openapi(output: Path | None) -> int:
    text = openapi_text()
    if output is None:
        print(text, end="")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {output}.")
    return 0


def container_command(action: str, part: str | None) -> int:
    """Commands of the Compose services. They have no meaning in the Windows setup."""
    if not in_container():
        print("tainttrace: this command belongs to the container demonstration.", file=sys.stderr)
        return 1
    from tainttrace.app import container, scripted_model

    if action == "check":
        return 0 if container.CHECKS[part]() else 1
    if action == "prepare":
        container.prepare(container.database())
        print("The database is ready.")
        return 0
    server = scripted_model.server()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    print("Scripted demonstration model. No AI model runs here.")
    server.serve_forever()
    return 0


def main(words: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="tainttrace app", description="Run the local application."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    serving = actions.add_parser("serve", help="start the API on 127.0.0.1:8000")
    working = actions.add_parser("worker", help="run queued scans and investigations")
    for command in (serving, working):
        command.add_argument("--config", type=Path, default=CONFIG, help="the projects file")
    spec = actions.add_parser("openapi", help="write the API description as JSON")
    spec.add_argument("--out", type=Path, help="a file to write, instead of printing")
    actions.add_parser("prepare", help="containers only: add roles, database and tables")
    actions.add_parser("scripted-model", help="containers only: serve the demonstration answers")
    checking = actions.add_parser("check", help="containers only: test the health of a service")
    checking.add_argument("part", choices=("api", "worker", "model"))
    args = parser.parse_args(words)
    try:
        if args.action == "serve":
            return serve(args.config)
        if args.action == "worker":
            return work(args.config)
        if args.action == "openapi":
            return openapi(args.out)
        return container_command(args.action, getattr(args, "part", None))
    except ConfigProblem as error:
        print(f"tainttrace: {error}", file=sys.stderr)
        return 1
    except DatabaseProblem as error:  # Its message names the command that helps.
        print(f"tainttrace: {error}", file=sys.stderr)
        return 1
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        print(f"tainttrace: the database is not available ({type(error).__name__}). "
              "Start it with `python -m tainttrace db start`.", file=sys.stderr)  # fmt: skip
        return 1
