"""Run the built images together once, without a published port, a real model or stored data.

    python scripts/smoke_images.py

PostgreSQL gets a network of its own without a gateway, and the other containers join it, so all of
them share one private 127.0.0.1. The model server is scripted (`model` below). The only project is
tests/fixtures/java. Everything is temporary and is removed by its own random name.
This is not the Compose setup. That belongs to checkpoint 5C.
"""

import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = "/smoke/smoke_images.py"
HOME = "/srv/tainttrace/.local"
API, WORKER, WEB = (f"tainttrace-{name}:local" for name in ("api", "worker", "web"))
LIMITS = (
    "--read-only --cap-drop ALL --security-opt no-new-privileges --init --pids-limit 256 "
    "--memory 1g --cpus 2"
).split()
TMP = ["--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777"]


# ---- These parts run inside containers. ----


def prepare() -> None:
    """Write throwaway password files and the project list into the temporary volume."""
    import os

    from tainttrace.app.cluster import ADMIN, APP, OWNER, PORT, Database

    home = Path(HOME)
    (home / "postgres").mkdir(mode=0o700)
    (home / "app").mkdir(mode=0o700)
    for role in (ADMIN, OWNER, APP):
        password = os.environ["PGPASSWORD"] if role == ADMIN else secrets.token_urlsafe(32)
        file = Database(home / "postgres").password_file(role)
        file.touch(mode=0o600)
        file.write_text(f"127.0.0.1:{PORT}:*:{role}:{password}\n", encoding="ascii")
    projects = {"projects": {"java": {"label": "Java fixtures", "path": "/projects/java"}}}
    (home / "app/projects.json").write_text(json.dumps(projects), encoding="utf-8")


def migrate() -> None:
    from tainttrace.app.cluster import HOME as database_home
    from tainttrace.app.cluster import Cluster, DatabaseProblem
    from tainttrace.app.schema import upgrade

    cluster = Cluster(database_home)
    for attempt in range(60):
        try:
            cluster.create_roles()
            break
        except DatabaseProblem:
            if attempt == 59:
                raise
            time.sleep(0.5)
    upgrade(cluster.create_database())


def model() -> None:
    """A scripted server in place of Ollama. It quotes the first reported line, and never thinks."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from tainttrace.local_model import DIGEST, NAME

    def answer(payload: dict) -> dict:
        context = json.loads(payload["messages"][-1]["content"])
        line = min(context["scanner_location"]["lines"], key=int)
        quote = context["scanner_location"]["lines"][line].strip()
        proposal = {
            "kind": "propose_verdict",
            "verdict": "TRUE_POSITIVE",
            "explanation": "Scripted answer: the account is joined to the query text.",
            "citations": [{"evidence_id": "E1", "line": int(line), "quote": quote}],
        }
        reply = {"role": "assistant", "content": json.dumps(proposal)}
        return {"message": reply, "done": True, "done_reason": "stop"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            known = [{"name": NAME, "digest": DIGEST}]
            self.reply({"models": known if self.path == "/api/tags" else []})

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply(answer(payload) if self.path == "/api/chat" else {})

        def reply(self, value: dict) -> None:
            data = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    HTTPServer(("127.0.0.1", 11434), Handler).serve_forever()


def drive() -> None:
    """Use the website's address, as a browser would, from the login to a stored decision."""
    import http.client

    cookie = {}

    def call(method, path, body=None, *, port=3000, host="127.0.0.1:3000", **headers):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        data = None if body is None else json.dumps(body)
        extra = {"Host": host, "X-TaintTrace-Request": "1", "Content-Type": "application/json"}
        connection.request(method, path, body=data, headers={**extra, **cookie, **headers})
        response = connection.getresponse()
        text = response.read().decode()
        connection.close()
        kind = response.getheader("content-type", "")
        value = json.loads(text) if kind.startswith("application/json") else text
        return response, value

    def expect(name, actual, wanted):
        print(f"{'ok  ' if actual == wanted else 'FAIL'} {name}: {actual}")
        if actual != wanted:
            raise SystemExit(1)

    def wait(path, ready):
        for _ in range(120):
            _, value = call("GET", path)
            if ready(value):
                return value
            time.sleep(0.5)
        raise SystemExit(f"FAIL {path} did not finish: {value}")

    for _ in range(60):
        try:
            if call("GET", "/api/v1/health")[0].status == 401:
                break
        except OSError:
            pass
        time.sleep(0.5)
    page, html = call("GET", "/")
    expect("website page", (page.status, "<html" in html), (200, True))
    script = re.search(r'src="(/_next/static/[^"]+\.js)"', html)[1]
    expect("website script", call("GET", script)[0].status, 200)
    v1 = "/api/v1"
    expect("no session", call("GET", f"{v1}/projects")[0].status, 401)
    wrong = {"token": "x" * 43}
    expect("wrong token", call("POST", f"{v1}/session", wrong)[0].status, 401)
    for name, port in (("website", 3000), ("API", 8000)):
        evil = {"port": port, "host": f"127.0.0.1:{port}", "Origin": "http://evil.example"}
        refused = call("GET", f"{v1}/projects", port=port, host="evil.example")[0].status
        expect(f"{name}: other Host", refused, 403)
        expect(f"{name}: other Origin", call("GET", f"{v1}/projects", **evil)[0].status, 403)

    token = Path(HOME, "app/startup-token.txt").read_text(encoding="ascii")
    session, _ = call("POST", f"{v1}/session", {"token": token}, Origin="http://127.0.0.1:3000")
    expect("login through the website", session.status, 200)
    cookie["Cookie"] = session.getheader("set-cookie").split(";")[0]
    _, queued = call("POST", f"{v1}/projects/java/scans", {})
    done = wait(f"{v1}/jobs/{queued['job']['id']}", lambda job: job["state"] in ("done", "failed"))
    expect("scan by the worker", (done["state"], done["last_error"]), ("done", None))
    _, page = call("GET", f"{v1}/findings?project=java")
    expect("findings", [f["path"] for f in page["items"]], ["ConcatenatedQuery.java"])
    _, queued = call("POST", f"{v1}/findings/{page['items'][0]['id']}/investigations", {})
    path = f"{v1}/investigations/{queued['job']['investigation_id']}"
    case = wait(path, lambda case: case["state"] not in ("queued", "running", "waiting"))
    expect(
        "waits for a person", (case["next_step"], case["disposition"]), ("await_review", "PENDING")
    )
    checks = [item["state"] for item in case["recommendation"]["citations"]]
    expect("scripted citation", checks, ["matches_source"])
    decision = {"request_id": "smoke-1", "revision": 0, "action": "retain", "rationale": "Checked."}
    expect("decision", call("POST", f"{path}/reviews", decision)[0].status, 200)
    _, case = call("GET", path)
    expect("stored decision", (case["disposition"], len(case["history"])), ("RETAINED", 1))
    source = Path("/projects/java/ConcatenatedQuery.java").read_text(encoding="utf-8")
    expect("source unchanged", "executeQuery" in source, True)


# ---- This part runs on the computer. ----


def docker(*words: str, check=True, **options) -> str:
    result = subprocess.run(
        ["docker", *words], text=True, encoding="utf-8", timeout=120, check=False,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options,
    )  # fmt: skip
    if check and result.returncode:
        raise RuntimeError(f"docker {words[0]} ended with {result.returncode}:\n{result.stdout}")
    return result.stdout


def host() -> int:
    import os

    name = f"tainttrace-smoke-{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(32)
    environment = {**os.environ, "PGPASSWORD": password, "POSTGRES_PASSWORD": password}
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    (postgres,) = re.findall(r"^FROM (postgres:\S+) AS postgres$", text, re.M)
    joined = ["--network", f"container:{name}-db"]
    volume = ["--mount", f"type=volume,source={name},target={HOME}"]
    script = ["--mount", f"type=bind,source={Path(__file__).resolve()},target={HERE},readonly"]
    java = ROOT / "tests/fixtures/java"
    source = ["--mount", f"type=bind,source={java},target=/projects/java,readonly"]
    inside = [*LIMITS, *TMP, *volume, *script, *source, "--entrypoint", "python"]
    parts, passed = [], True

    def start(part: str, *words: str) -> None:
        parts.append(f"{name}-{part}")
        docker("run", "--detach", "--name", parts[-1], *LIMITS, *words, env=environment)

    try:
        docker("volume", "create", name)
        docker("run", "--rm", "--network", "none", "--env", "PGPASSWORD", *inside, API, HERE,
               "prepare", env=environment)  # fmt: skip
        owned = "uid=999,gid=999,mode=0700"
        start(
            "db", "--network", "none", "--user", "999:999", "--env", "POSTGRES_PASSWORD",
            "--env", "POSTGRES_USER=tainttrace_admin", "--env", "POSTGRES_DB=postgres",
            "--env", "POSTGRES_INITDB_ARGS=--auth=scram-sha-256 --data-checksums",
            "--tmpfs", f"/var/lib/postgresql/data:{owned}", "--tmpfs", f"/run/postgresql:{owned}",
            "--tmpfs", "/tmp", postgres, "-c", "port=54329", "-c", "listen_addresses=127.0.0.1",
            "-c", "log_error_verbosity=terse", "-c", "log_min_error_statement=panic",
        )  # fmt: skip
        print(docker("exec", f"{name}-db", "postgres", "--version").strip())
        docker("run", "--rm", *joined, *inside, API, HERE, "migrate")
        start("model", *joined, *TMP, *script, "--entrypoint", "python", API, HERE, "model")
        start("api", *joined, *TMP, *volume, *source, API)
        start("worker", *joined, *TMP, *volume, *source, WORKER)
        start("web", *joined, *TMP, WEB)
        print(docker("run", "--rm", *joined, *inside, API, HERE, "drive").strip())
        print(
            docker("run", "--rm", *joined, *TMP, *volume, *LIMITS, WORKER, "db", "verify").strip()
        )
        ports = [docker("port", part).strip() for part in parts]
        read_token = "import pathlib,sys;sys.stdout.write(pathlib.Path(sys.argv[1]).read_text())"
        token = docker("run", "--rm", "--network", "none", *inside, API, "-c", read_token,
                       f"{HOME}/app/startup-token.txt").strip()  # fmt: skip
        for part in ("web", "worker", "api", "db"):
            began = time.monotonic()
            docker("stop", "--time", "20", f"{name}-{part}")
            state = docker("inspect", "--format", "{{.State.ExitCode}} {{.State.OOMKilled}}",
                           f"{name}-{part}").split()  # fmt: skip
            print(f"stop {part}: exit {state[0]} after {time.monotonic() - began:.1f} s")
            # 143 is 128 + SIGTERM. Uvicorn shuts down cleanly and then ends with the signal it got.
            # Node.js has nothing to save and ends at once.
            clean = ("0", "143") if part in ("web", "api") else ("0",)
            passed &= state[0] in clean and state[1] == "false"
        logs = "".join(docker("logs", part) for part in parts)
        leaks = [word for word in (password, token) if word in logs]
        print(f"published ports: {sum(map(bool, ports))}; secrets in the logs: {len(leaks)}")
        passed &= bool(token) and not leaks and not any(ports)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        print(error)
        for part in parts:
            print(f"--- {part}\n{docker('logs', '--tail', '15', part, check=False)}")
        passed = False
    finally:
        for part in reversed(parts):
            docker("rm", "--force", "--volumes", part, check=False)
        docker("volume", "rm", name, check=False)
    print("The images work together." if passed else "FAILED.")
    return 0 if passed else 1


if __name__ == "__main__":
    part = sys.argv[1] if len(sys.argv) > 1 else "host"
    sys.exit({"host": host, "prepare": prepare, "migrate": migrate, "model": model,
              "drive": drive}[part]())  # fmt: skip
