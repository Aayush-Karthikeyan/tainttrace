"""Commands for the local application: the API, the worker, the startup token and the API schema."""

import argparse
import json
import sys
import threading
from pathlib import Path

import psycopg
import sqlalchemy as sa

from tainttrace.app import security
from tainttrace.app.cluster import APP, HOME, Database, DatabaseProblem
from tainttrace.app.config import CONFIG, ConfigProblem, load
from tainttrace.app.schema import check_versions, engine_for

TOKEN_FILE = Path(".local/app/startup-token.txt")


def _database() -> Database:
    return Database(HOME)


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

    config = load(config_path)
    database = _database()
    _check_database(database)
    token = security.new_token()
    _write_token(token)
    app = create_app(config, database, token=token)
    print(f"API on http://127.0.0.1:8000 (projects: {', '.join(config.projects)}).")
    print(f"Startup token: {TOKEN_FILE.resolve()}")
    print("Stop with Ctrl+C. Restarting creates a new token and ends every session.")
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8000,
        log_level="error",
        access_log=False,
        proxy_headers=False,
        server_header=False,
        date_header=False,
    )
    return 0


def work(config_path: Path) -> int:
    from tainttrace.app.worker import Worker

    config = load(config_path)
    database = _database()
    _check_database(database)
    worker = Worker(config, database)
    stop = threading.Event()
    print(
        f"Worker {worker.owner} is waiting for jobs. Ctrl+C finishes the current job, then stops."
    )
    try:
        worker.run_forever(stop)
    except KeyboardInterrupt:
        print("Stopping after the current step.", file=sys.stderr)
        stop.set()
    finally:
        worker.close()
    return 0


def openapi(output: Path | None) -> int:
    from tainttrace.app.api import create_app

    config = load(CONFIG) if CONFIG.exists() else None
    if config is None:
        from tainttrace.app.config import AppConfig

        config = AppConfig({})
    spec = create_app(config, _database(), token=security.new_token()).openapi()
    text = json.dumps(spec, indent=2, sort_keys=True) + "\n"
    if output is None:
        print(text, end="")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {output}.")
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
    args = parser.parse_args(words)
    try:
        if args.action == "serve":
            return serve(args.config)
        if args.action == "worker":
            return work(args.config)
        return openapi(args.out)
    except ConfigProblem as error:
        print(f"tainttrace: {error}", file=sys.stderr)
        return 1
    except (DatabaseProblem, psycopg.Error, sa.exc.SQLAlchemyError) as error:
        print(f"tainttrace: the database is not available ({type(error).__name__}). "
              "Start it with `python -m tainttrace db start`.", file=sys.stderr)  # fmt: skip
        return 1
