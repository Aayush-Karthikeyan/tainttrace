"""Check, run and stop TaintTrace's own local services in one foreground terminal."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

import psycopg
import sqlalchemy as sa

from tainttrace.app.cluster import HOST, PORT, Cluster, DatabaseProblem, port_is_free, programs
from tainttrace.app.cluster import version as postgres_version
from tainttrace.app.config import CONFIG, ConfigProblem, load
from tainttrace.app.schema import upgrade
from tainttrace.app.tools import NODE, ToolProblem, chosen_folder

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
API_PORT, WEB_PORT = 8000, 3000
NODE_MINIMUM = (24, 24, 0)
OPENER = build_opener(ProxyHandler({}))


def prepare_database(cluster: Cluster, *, initialize: bool) -> bool:
    """Prepare one private cluster and report whether this call started it."""
    new = not cluster.exists()
    if new:
        if not initialize:
            raise DatabaseProblem("Run start -Initialize once to create the private database.")
        cluster.create()
    started = cluster.start()
    try:
        if new:
            cluster.create_roles()
            cluster.create_database(cluster.database.name)
        upgrade(cluster.database)
    except BaseException:
        if started:
            cluster.stop()
        raise
    return started


def launch_child(command, cwd, **streams):
    """Use a distinct console group and a dedicated shutdown pipe."""
    return subprocess.Popen(
        command,
        cwd=cwd,
        stdin=subprocess.PIPE,
        **streams,
        env={**os.environ, "TAINTTRACE_MANAGED": "1", "PYTHONUNBUFFERED": "1"},
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def stop_child(process, name: str, seconds: int, *, exit_codes=(0,)) -> bool:
    process.stdin.close()
    try:
        process.wait(timeout=seconds)
        return process.returncode in exit_codes
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        print(f"{name} did not stop in time. Ending this launcher's process.", file=sys.stderr)
        process.terminate()
        process.wait(timeout=15)
        return False


def find_node() -> tuple[str, str]:
    """Return the project's Node.js, or the one on PATH when no folder is configured."""
    folder = chosen_folder(NODE)
    node = shutil.which("node", path=folder) if folder else shutil.which("node")
    if not node:
        raise RuntimeError(f"Node.js 24 was not found{f' in {folder}' if folder else ''}.")
    version = subprocess.check_output([node, "--version"], text=True, timeout=10).strip()
    parts = tuple(map(int, version.removeprefix("v").split(".")))
    if not NODE_MINIMUM <= parts < (25,):
        needed = ".".join(map(str, NODE_MINIMUM))
        raise RuntimeError(f"Use Node.js {needed} or later in the Node 24 series. Found {version}.")
    return node, version


def check():
    if sys.version_info[:2] != (3, 13):
        raise RuntimeError("Use the repository's Python 3.13 environment.")
    node, version = find_node()
    postgres = postgres_version(programs())
    if not (Path(sys.executable).parent / "semgrep.exe").is_file():
        raise RuntimeError("Install the repository's pinned Python requirements first.")
    if not (FRONTEND / "node_modules/next/dist/bin/next").is_file():
        raise RuntimeError("Run npm.cmd ci --ignore-scripts --strict-peer-deps in frontend first.")
    load(CONFIG)
    print(f"Prerequisites ready. Node.js {version}, {postgres} and project configuration found.")
    return node


def build_if_needed(node, rebuild):
    marker = FRONTEND / ".next/BUILD_ID"
    sources = [*FRONTEND.joinpath("src").rglob("*"), *FRONTEND.joinpath("scripts").glob("*.mjs")]
    sources += [
        FRONTEND / name
        for name in (
            "package-lock.json",
            "package.json",
            "tsconfig.json",
            "next.config.ts",
            "postcss.config.mjs",
        )
    ]
    if (
        rebuild
        or not marker.is_file()
        or any(
            path.stat().st_mtime_ns > marker.stat().st_mtime_ns
            for path in sources
            if path.is_file()
        )
    ):
        subprocess.run([node, "scripts/next.mjs", "build"], cwd=FRONTEND, check=True)
    else:
        print("Using the existing production build.")


def wait_ready(process, port: int, path: str, expected: int) -> None:
    deadline = time.monotonic() + 30
    while process.poll() is None and time.monotonic() < deadline:
        try:
            with OPENER.open(f"http://{HOST}:{port}{path}", timeout=1) as response:
                status = response.status
        except HTTPError as error:
            status = error.code
        except (URLError, TimeoutError):
            status = None
        if status == expected:
            return
        time.sleep(0.2)
    raise RuntimeError(f"The service on {HOST}:{port} did not become ready.")


def start(*, initialize=False, rebuild=False):
    node = check()
    for name, port in (("FastAPI", API_PORT), ("Next.js", WEB_PORT)):
        if not port_is_free(port):
            raise RuntimeError(
                f"{HOST}:{port} is occupied. Stop the existing {name} manually or check which process owns it."
            )
    cluster = Cluster()
    if not cluster.running() and not port_is_free(PORT):
        raise RuntimeError(f"{HOST}:{PORT} is occupied by a process outside this private cluster.")
    if not cluster.exists() and not initialize:
        raise DatabaseProblem("Run start -Initialize once to create the private database.")
    build_if_needed(node, rebuild)
    started = prepare_database(cluster, initialize=initialize)
    processes = []
    try:

        def launch(name, command, directory, timeout):
            process = launch_child(command, directory)
            processes.append((process, name, timeout))
            return process

        cli = [sys.executable, "-B", "-m", "tainttrace", "app"]
        api = launch("FastAPI", [*cli, "serve"], ROOT, 30)
        wait_ready(api, API_PORT, "/api/v1/projects", 401)
        launch("Worker", [*cli, "worker"], ROOT, 240)
        web = launch(
            "Next.js",
            [node, "scripts/next.mjs", "start", "--hostname", HOST, "--port", str(WEB_PORT)],
            FRONTEND,
            30,
        )
        wait_ready(web, WEB_PORT, "/", 200)
        print(f"Open http://{HOST}:{WEB_PORT}. Press Ctrl+C here to stop these services.")
        while True:
            for process, name, _ in processes:
                if process.poll() is not None:
                    raise RuntimeError(f"{name} stopped (exit {process.returncode}).")
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("Stopping the services started in this terminal.")
    finally:
        stopped = True
        for process, name, timeout in reversed(processes):
            expected = (0, 143) if name == "Next.js" else (0,)
            stopped = stop_child(process, name, timeout, exit_codes=expected) and stopped
        if started:
            cluster.stop()
    return 0 if stopped else 1


def status():
    print(f"Private PostgreSQL cluster: {'running' if Cluster().running() else 'stopped'}")
    for name, port in (("FastAPI", API_PORT), ("Next.js", WEB_PORT)):
        with socket.socket() as probe:
            probe.settimeout(0.3)
            listening = probe.connect_ex((HOST, port)) == 0
        print(f"{name} loopback port {port}: {'listener present' if listening else 'no listener'}")
    print("Sign in and open System status to check the worker's database connection.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "start", "status"))
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "start":
            return start(initialize=args.initialize, rebuild=args.rebuild)
        if args.command == "status":
            status()
        else:
            check()
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        print(f"TaintTrace: the private database reported {type(error).__name__}.", file=sys.stderr)
        return 1
    except (
        ConfigProblem,
        DatabaseProblem,
        ToolProblem,
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
    ) as error:
        print(f"TaintTrace: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    raise SystemExit(main())
