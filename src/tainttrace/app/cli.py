"""Commands for the local application: the API, the worker, the startup token and the API schema."""

import argparse
import json
import logging
import os
import signal
import socket
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from ipaddress import IPv4Address
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
import sqlalchemy as sa

from tainttrace.app import security
from tainttrace.app.cluster import APP, HOME, Database, DatabaseProblem
from tainttrace.app.config import CONFIG, AppConfig, ConfigProblem, load
from tainttrace.app.event_log import Service, event, service_logging
from tainttrace.app.schema import check_versions, engine_for
from tainttrace.app.tools import ToolProblem
from tainttrace.runtime import SETTING, in_container

if TYPE_CHECKING:
    from tainttrace.app.metrics import Metrics

TOKEN_FILE = Path(".local/app/startup-token.txt")
SERVICES_BY_ACTION: dict[str, Service] = {
    "serve": "api", "worker": "worker", "prepare": "migrate", "scripted-model": "scripted-model",
}  # fmt: skip


def current_database() -> Database:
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
    from tainttrace.app.tools import restrict

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    restrict(TOKEN_FILE.parent)
    TOKEN_FILE.write_text(token, encoding="ascii", newline="\n")


@contextmanager
def _service_metrics(database: Database | None = None) -> Iterator["Metrics | None"]:
    if in_container() and os.environ.get("TAINTTRACE_METRICS_BIND"):
        try:
            from tainttrace.app.metrics import start_metrics
        except ImportError as error:
            event("metrics_unavailable", level=logging.WARNING, error=error)
        else:
            with start_metrics(database) as metrics:
                yield metrics
            return
    yield None


def serve(config_path: Path) -> int:
    import uvicorn

    from tainttrace.app.api import create_app

    config = _load(config_path)
    database = current_database()
    _check_database(database)
    token = security.new_token()
    _write_token(token)
    host, scripted = "127.0.0.1", in_container()
    if scripted:
        from tainttrace.app.container import API_LISTEN as host
    app = create_app(config, database, token=token, scripted=scripted)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=host,
            port=8000,
            log_config=None,
            log_level="warning",
            access_log=False,
            proxy_headers=False,
            server_header=False,
            date_header=False,
        )
    )
    if os.environ.get("TAINTTRACE_MANAGED") == "1":
        watch_parent(lambda: setattr(server, "should_exit", True))
    event("api_configured", outcome="scripted" if scripted else "native")
    with ExitStack() as stack:
        binds = os.environ.get("TAINTTRACE_HTTP_BINDS") if scripted else None
        listeners = None
        if binds:
            listeners = []
            for address in binds.split(","):
                ip = IPv4Address(address)
                if ip.is_unspecified:
                    raise ConfigProblem("An explicit API bind cannot be a wildcard.")
                listener = stack.enter_context(socket.socket())
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((str(ip), 8000))
                listeners.append(listener)
        metrics = stack.enter_context(_service_metrics(database))
        if metrics is not None:
            from tainttrace.app.metrics import RequestMetrics

            app.add_middleware(RequestMetrics, metrics=metrics)
        if listeners is None:
            server.run()
        else:
            server.run(sockets=listeners)
    if not server.started:
        event("service_failed", level=logging.ERROR, outcome="server_not_started")
        return 1
    event("service_stopped")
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
        event("service_stopping", outcome="draining")

    numbers = [getattr(signal, n) for n in ("SIGINT", "SIGTERM", "SIGBREAK") if hasattr(signal, n)]
    before = {number: signal.signal(number, handle) for number in numbers}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def work(config_path: Path) -> int:
    from tainttrace.app.jobs import observer
    from tainttrace.app.worker import Worker
    from tainttrace.review_cli import interruptible

    config = _load(config_path)
    database = current_database()
    _check_database(database)
    model = None
    if in_container():
        from tainttrace.app.scripted_model import ScriptedModel

        model = ScriptedModel
    worker = Worker(config, database, model=model)
    stop = threading.Event()
    if os.environ.get("TAINTTRACE_MANAGED") == "1":
        watch_parent(stop.set)
    try:
        with _service_metrics() as metrics, _finish_on_ctrl_c(stop):

            def run() -> None:
                if metrics is None:
                    worker.run_forever(stop)
                else:
                    token = observer.set(metrics.observe_job)
                    try:
                        worker.run_forever(stop)
                    finally:
                        observer.reset(token)

            # Jobs run in a second thread, because Windows cannot interrupt a slow model reply.
            interruptible(run)
    except KeyboardInterrupt:
        event("service_interrupted", level=logging.WARNING)
        return 1
    finally:
        worker.close()
    event("service_stopped")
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


def container_command(action: str) -> int:
    """Commands of the Compose services. They have no meaning in the Windows setup."""
    if not in_container():
        event("service_failed", level=logging.ERROR, outcome="container_required")
        return 1
    from tainttrace.app import container, scripted_model

    if action == "prepare":
        container.prepare(container.database())
        event("database_prepared")
        return 0
    server = scripted_model.server()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    with server:
        event("scripted_model_listening")
        server.serve_forever()
    event("service_stopped")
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
    args = parser.parse_args(words)
    if args.action == "openapi":
        return openapi(args.out)
    with service_logging(
        SERVICES_BY_ACTION[args.action], json_lines=os.environ.get(SETTING) == "container"
    ):
        return _run_service(args)


def _run_service(args: argparse.Namespace) -> int:
    event("service_starting")
    container = os.environ.get(SETTING) == "container"
    try:
        if args.action == "serve":
            return serve(args.config)
        if args.action == "worker":
            return work(args.config)
        return container_command(args.action)
    except (ConfigProblem, ToolProblem) as error:
        event("service_failed", level=logging.ERROR, outcome="invalid_configuration", error=error)
    except DatabaseProblem as error:
        event(
            "database_unavailable",
            level=logging.ERROR,
            action=None if container else error.action,
            error=error,
        )
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        event(
            "database_unavailable",
            level=logging.ERROR,
            action=None if container else "db start",
            error=error,
        )
    except KeyboardInterrupt:
        event("service_interrupted", level=logging.WARNING)
    except Exception as error:
        event("service_failed", level=logging.ERROR, error=error)
    return 1
