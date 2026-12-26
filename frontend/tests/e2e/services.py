"""Local browser-test launcher, available only in an explicitly isolated test invocation."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import uvicorn

from tainttrace.app.api import ModelStatus, create_app
from tainttrace.app.cluster import Cluster, Database
from tainttrace.app.config import load
from tainttrace.app.schema import upgrade
from tainttrace.app.security import new_token
from tainttrace.app.worker import Worker
from tainttrace.local_model import LocalModel

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))

from test_method_review import Ollama  # noqa: E402

ADDRESS = "127.0.0.1"
FIXTURE = ROOT / "tests/fixtures/java/ConcatenatedQuery.java"
REDACTED_LINE = 'String SourceCase = "<source-fixture>";'
EXACT_LINE = 'statement.executeQuery("SELECT id FROM accounts WHERE name = " + account)'


def emit(**fields):
    print(json.dumps(fields), flush=True)


def make_project(root):
    source = FIXTURE.read_text(encoding="utf-8")
    demo = source.replace(
        "        statement.executeQuery",
        '        String BenchmarkTest31415 = "<source-fixture>"; // Mark\u202e\n'
        "        statement.executeQuery",
    )
    project = root / "project"
    project.mkdir()
    (project / "ConcatenatedQuery.java").write_text(demo, encoding="utf-8")
    for index in range(1, 18):
        name = f"Sample{index:02}"
        (project / f"{name}.java").write_text(
            source.replace("ConcatenatedQuery", name), encoding="utf-8"
        )
    config = {"projects": {"demo": {"label": "Example Java project", "path": str(project)}}}
    (root / "projects.json").write_text(json.dumps(config), encoding="utf-8")
    (root / "mode").write_text("waiting", encoding="utf-8")


def model_for(root):
    server = Ollama(
        citations=(
            ("E1", 6, REDACTED_LINE),
            ("E1", 7, EXACT_LINE),
            ("E1", 7, "A quotation absent from the fixture."),
        ),
        explanation="<model-fixture>Review the source context for this scanner alert.</model-fixture>",
    )

    def scripted(endpoint, payload, *, timeout):
        if endpoint == "/api/chat":
            time.sleep(4)
        return server(endpoint, payload, timeout=timeout)

    return LocalModel(
        scripted, lambda: 0 if (root / "mode").read_text() == "waiting" else 64 * 1024**3
    )


def child(role, root, port):
    if not root.name.startswith("tainttrace-4d-browser-") or not (root / "projects.json").is_file():
        raise SystemExit("The browser test requires its temporary fixture directory.")
    database = Database(root / "postgres", port)
    config = load(root / "projects.json")
    if role == "api":
        token = new_token()
        (root / "startup-token").write_text(token, encoding="ascii")
        app = create_app(config, database, token=token)
        app.state.model_status = ModelStatus(model_for(root).problem)
        uvicorn.run(
            app, host=ADDRESS, port=8000, access_log=False, log_level="error", proxy_headers=False
        )
    else:
        worker = Worker(config, database, model=lambda: model_for(root), poll=0.3)
        try:
            worker.run_forever(threading.Event())
        finally:
            worker.close()


def wait_api(process):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and process.poll() is None:
        try:
            with urlopen(f"http://{ADDRESS}:8000/api/v1/projects", timeout=1):
                pass
        except HTTPError as error:
            if error.code == 401:
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.15)
    raise RuntimeError("The isolated FastAPI server did not become ready.")


def run(root):
    with socket.socket() as socket_to_check:
        socket_to_check.bind((ADDRESS, 8000))
    with socket.socket() as socket_to_allocate:
        socket_to_allocate.bind((ADDRESS, 0))
        port = socket_to_allocate.getsockname()[1]
    cluster = Cluster(root / "postgres", port)
    children = {}

    def stop(role):
        if role in children:
            process = children.pop(role)
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)

    def start(role):
        children[role] = subprocess.Popen(
            [sys.executable, "-B", __file__, role, str(root), str(port)],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=sys.stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if role == "api":
            wait_api(children[role])

    try:
        make_project(root)
        cluster.create(extra_settings="fsync = off\nfull_page_writes = off\n")
        cluster.start()
        cluster.create_roles()
        upgrade(cluster.create_database(cluster.database.name))
        start("api")
        emit(event="ready", token_file=str(root / "startup-token"))
        for raw in sys.stdin:
            command = raw.strip()
            if command == "start-worker":
                start("worker")
            elif command == "stop-worker":
                stop("worker")
            elif command == "stop-api":
                stop("api")
            elif command == "start-api":
                start("api")
            elif command == "model-ready":
                (root / "mode").write_text("ready", encoding="utf-8")
                from tainttrace.app.cluster import ADMIN

                with cluster.database.connect(ADMIN, autocommit=True) as connection:
                    connection.execute(
                        "UPDATE tainttrace.jobs SET not_before = now() WHERE state = 'waiting'"
                    )
            elif command == "change-source":
                path = root / "project/ConcatenatedQuery.java"
                (root / "fixture-before-edit").write_bytes(path.read_bytes())
                with path.open("a", encoding="utf-8") as source:
                    source.write("\n// Edited after review.\n")
            elif command == "restore-source":
                path = root / "project/ConcatenatedQuery.java"
                path.write_bytes((root / "fixture-before-edit").read_bytes())
            elif command == "shutdown":
                break
            else:
                raise ValueError("Unknown browser test command.")
            emit(event=command)
    finally:
        stop("worker")
        stop("api")
        cluster.stop()


if __name__ == "__main__":
    if os.environ.get("TAINTTRACE_BROWSER_TEST") != "isolated":
        raise SystemExit("Use the Playwright harness to start these test services.")
    os.environ["SEMGREP_SEND_METRICS"] = "off"
    if len(sys.argv) > 1:
        child(sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]))
    else:
        with tempfile.TemporaryDirectory(prefix="tainttrace-4d-browser-") as scratch:
            os.environ["TAINTTRACE_HEAVY_LOCK"] = str(Path(scratch) / "model.sqlite")
            run(Path(scratch))
