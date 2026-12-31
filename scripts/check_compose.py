"""Test the container demonstration as a separate project with a volume and passwords of its own.

    python scripts/check_compose.py                  # every part in order, about three minutes
    python scripts/check_compose.py start security   # chosen parts; `remove` deletes the test project

The images must exist, and port 3000 must be free. No real model runs. The project is named
tainttrace-check, so the reviews of the normal demonstration are never opened or deleted.
"""

import argparse
import http.client
import json
import shutil
import socket
import sys
import time
from datetime import datetime, timedelta

import compose
from compose import LOG_SERVICES, ROOT, SECRETS, SERVICES, ComposeProblem, Demonstration, docker

TEST = Demonstration("tainttrace-check", ROOT / ".local/compose-check")
RUNNING = tuple(name for name in SERVICES if name != "migrate")
FILE_NETWORKS = ("edge", "front", "app", "data", "model")
V1, SITE = "/api/v1", "127.0.0.1:3000"
WRITE = {"X-TaintTrace-Request": "1", "Content-Type": "application/json"}
ENDED = ("done", "failed")
failures: list[str] = []


def expect(name: str, actual, wanted) -> None:
    passed = actual == wanted
    print(
        f"{'ok  ' if passed else 'FAIL'} {name}{'' if passed else f': {actual!r}, not {wanted!r}'}"
    )
    if not passed:
        failures.append(name)


def container(service: str) -> str:
    return f"{TEST.name}-{service}-1"


def details(service: str) -> dict:
    return json.loads(docker("inspect", container(service)))[0]


def inside(service: str, code: str, *words: str) -> str:
    """Run a few lines in the service's own container, as its own user."""
    program = ["node", "-e"] if service == "web" else ["python", "-c"]
    return docker("exec", container(service), *program, code, *words).strip()


def call(method, path, body=None, *, host=SITE, session=None, raw=None, **headers):
    """One request to the website, as a browser on this computer would send it."""
    connection = http.client.HTTPConnection("127.0.0.1", 3000, timeout=30)
    data = raw if raw is not None else None if body is None else json.dumps(body)
    extra = {"Host": host, **({"Cookie": session} if session else {})}
    connection.request(
        method, path, data, extra | {k.replace("_", "-"): v for k, v in headers.items()}
    )
    response = connection.getresponse()
    text = response.read().decode()
    connection.close()
    is_json = response.getheader("content-type", "").startswith("application/json")
    return response, json.loads(text) if is_json else text


def status(*words, **options) -> int:
    return call(*words, **options)[0].status


def login() -> str:
    token = TEST.token_file.read_text(encoding="ascii")
    response, _ = call("POST", f"{V1}/session", {"token": token}, **WRITE)
    if response.status != 200:
        raise ComposeProblem(f"The login failed with {response.status}.")
    return response.getheader("set-cookie").split(";")[0]


def wait(session: str, job: str, states=ENDED, seconds: float = 150) -> dict:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        _, row = call("GET", f"{V1}/jobs/{job}", session=session)
        if row["state"] in states:
            return row
        time.sleep(0.3)
    raise ComposeProblem(f"The job is still {row['state']}.")


# ---- The parts. ----


def start() -> None:
    TEST.start()

    def moment(service, name):
        return datetime.fromisoformat(details(service)["State"][name][:26].rstrip("Z"))

    started = {service: moment(service, "StartedAt") for service in SERVICES}
    finished = moment("migrate", "FinishedAt")
    order = [started["db"], started["migrate"], finished, started["api"],
             min(started["worker"], started["web"])]  # fmt: skip
    expect("database, preparation, API, then worker and website", order, sorted(order))
    expect("the port opens after the website", started["door"] > started["web"], True)
    expect("the preparation ended well", details("migrate")["State"]["ExitCode"], 0)


def security() -> None:
    _limits()
    _networks()
    _requests()
    _model_and_sources()


def _limits() -> None:
    published = {}
    for service in RUNNING:
        info = details(service)
        config, host = info["Config"], info["HostConfig"]
        published |= {service: ports} if (ports := host["PortBindings"]) else {}
        limits = (host["ReadonlyRootfs"], host["CapDrop"], host["CapAdd"], host["Privileged"],
                  host["SecurityOpt"], min(host["Memory"], host["NanoCpus"], host["PidsLimit"]) > 0)  # fmt: skip
        expect(f"{service}: limits", limits,
               (True, ["ALL"], None, False, ["no-new-privileges:true"], True))  # fmt: skip
        writable = [mount["Destination"] for mount in info["Mounts"] if mount["RW"]]
        data = ["/var/lib/postgresql/data"] if service == "db" else []
        expect(f"{service}: writable mounts", writable, data)
        probe = (
            "id -u; grep -E '^(CapEff|NoNewPrivs):' /proc/1/status | tr -d '\\t\\n'; echo;"
            "for f in / /app /opt /srv/tainttrace /projects/java /projects/crossfile; do"
            " [ -d $f ] && touch $f/probe 2>/dev/null && echo writable $f; done; true"
        )
        found = docker("exec", container(service), "sh", "-c", probe).split("\n")
        user = "999" if service == "db" else "10001"
        expect(f"{service}: user, privileges and writable folders", found[:3],
               [user, "CapEff:0000000000000000NoNewPrivs:1", ""])  # fmt: skip
        names = " ".join(config["Env"])
        secrets = [(TEST.home / "secrets" / name).read_text("ascii") for name in compose.SECRETS]
        secrets.append(TEST.token_file.read_text("ascii"))
        logs = TEST.compose("logs", "--no-color", service)
        leaks = [value for value in secrets if value in names + json.dumps(info) + logs]
        expect(f"{service}: no password or token in settings or logs", len(leaks), 0)
        source = (ROOT / "tests/fixtures/java/ConcatenatedQuery.java").read_text("utf-8")
        lines = [line.strip() for line in source.splitlines() if len(line.strip()) > 20]
        expect(f"{service}: no source code in the logs", [x for x in lines if x in logs], [])
    wanted = {"door": {"3000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "3000"}]}}
    expect("only the door publishes a port", published, wanted)


REACH = {
    "web": """const net=require('net'),dns=require('dns').promises,ok=[];(async()=>{
for(const t of process.argv.slice(1)){const [h,p]=t.split(':');try{const a=(await dns.lookup(h)).address;
await new Promise((d,x)=>{const s=net.connect({host:a,port:+p});s.setTimeout(1500);
s.on('connect',()=>{s.destroy();d()});s.on('timeout',()=>{s.destroy();x()});s.on('error',x)});ok.push(t)}catch{}}
console.log(ok.join(' '))})()""",
    "other": """import socket,sys
ok=[]
for t in sys.argv[1:]:
    h,p=t.split(":")
    try: socket.create_connection((h,int(p)),1.5).close(); ok.append(t)
    except OSError: pass
print(*ok)""",
}


# Runs in the network of the Linux system that Docker uses. That is the host itself on native Linux, and
# the virtual machine of Docker Desktop on Windows. It listens on every address and never answers.
HOST_PROGRAM = """import fcntl,socket,struct,threading
listener=socket.create_server(("0.0.0.0",0))
probe=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
print("port",listener.getsockname()[1])
for _,name in socket.if_nameindex():
    try: address=fcntl.ioctl(probe.fileno(),0x8915,struct.pack("256s",name.encode()))[20:24]
    except OSError: continue
    print(name,socket.inet_ntoa(address))
print("ready",flush=True)
while True: listener.accept()[0].close()"""


def _host() -> None:
    """No service may reach a program of the Linux host, on any address that the host has."""
    name = f"{TEST.name}-host-program"
    docker("run", "--detach", "--rm", "--pull", "never", "--name", name, "--network", "host",
           "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--entrypoint", "python", "tainttrace-api:local", "-I", "-c", HOST_PROGRAM)  # fmt: skip
    try:
        until = time.monotonic() + 20
        while "ready" not in (lines := docker("logs", name).split("\n")):
            if time.monotonic() > until:
                raise ComposeProblem("The program for the host test did not start.")
            time.sleep(0.2)
        found = dict(line.split() for line in lines if " " in line)
        port = found.pop("port")
        edge = ""
        for network in FILE_NETWORKS:
            info = json.loads(docker("network", "inspect", f"{TEST.name}_{network}"))[0]
            own = found.get(f"br-{info['Id'][:12]}", "")
            if network == "edge":  # Docker forwards the published port from this address.
                edge = own
            else:
                expect(f"the host has no address on {network}", own, "")
        targets = [f"{address}:{port}" for address in sorted(set(found.values()))]
        for service in RUNNING:
            if service in ("db", "door"):
                continue
            reached = inside(service, REACH["web" if service == "web" else "other"], *targets)
            expect(f"{service}: blocked from every address of the Linux host", reached, "")
        # The door shows that the program could be reached. It has nothing else to reach.
        expect("door: reaches the Linux host only at the published network",
               inside("door", REACH["other"], *targets), f"{edge}:{port}")  # fmt: skip
    finally:
        docker("rm", "--force", name)


def _networks() -> None:
    """Try every service, the internet and a program on this computer from every container."""
    with socket.create_server(("127.0.0.1", 0)) as windows:  # Harmless. It never answers.
        address = {
            service: next(iter(details(service)["NetworkSettings"]["Networks"].values()))[
                "IPAddress"
            ]
            for service in ("db", "scripted-model")
        }
        port = windows.getsockname()[1]
        inner = ["db:5432", "model:8090", "api:8000", "web:3000", "door:3000"]
        outer = [f"{address['db']}:5432", f"{address['scripted-model']}:8090", "1.1.1.1:443",
                 "example.com:443", f"host.docker.internal:{port}", f"192.168.65.254:{port}"]  # fmt: skip
        direct = {"api": outer[:2], "worker": outer[:2], "scripted-model": outer[1:2]}
        allowed = {
            "web": inner[2:],
            "api": inner[:4],
            "worker": inner[:3],
            "scripted-model": inner[1:3],
            "door": inner[3:],
        }
        for service, wanted in allowed.items():
            code = REACH["web" if service == "web" else "other"]
            found = inside(service, code, *inner, *outer).split()
            expect(f"{service}: reachable addresses", found, wanted + direct.get(service, []))
    _host()
    own = socket.gethostbyname(socket.gethostname())
    if not own.startswith("127."):
        with socket.socket() as probe:
            probe.settimeout(2)
            expect("not reachable at the network address of this computer",
                   probe.connect_ex((own, 3000)) != 0, True)  # fmt: skip


def _requests() -> None:
    page, html = call("GET", "/")
    expect("the page says what it is", (page.status, "Scripted demonstration" in html), (200, True))
    projects, login_path = f"{V1}/projects", f"{V1}/session"
    session = login()
    good = {**WRITE, "session": session}
    for name, answer, wanted in (
        ("page with another Host", status("GET", "/", host="evil.example"), 403),
        ("API with another Host", status("GET", projects, host="evil.example", session=session), 403),
        ("API with the inner Host", status("GET", projects, host="api:8000", session=session), 403),
        ("another Origin", status("GET", projects, session=session, Origin="http://evil.example"), 403),
        ("the inner Origin", status("GET", projects, session=session, Origin="http://api:8000"), 403),
        ("another website", status("GET", projects, session=session, Sec_Fetch_Site="cross-site"), 403),
        ("no session", status("GET", projects), 401),
        ("invented session", status("GET", projects, session="tainttrace_session=" + "x" * 43), 401),
        ("wrong token", status("POST", login_path, {"token": "x" * 43}, **WRITE), 401),
        ("write without the CSRF header", status("POST", f"{projects}/java/scans", session=session), 403),
        ("route that is not forwarded", status("GET", f"{V1}/openapi.json", session=session), 404),
        ("path that climbs up", status("GET", f"{V1}/projects/../../../openapi.json", session=session), 404),
        ("unknown project", status("POST", f"{projects}/etc/scans", **good), 404),
        ("project that names a folder", status("POST", f"{projects}/%2Fetc/scans", **good), 404),
        ("import above 2 MiB", status("POST", f"{projects}/java/imports", raw=b" " * 2097153, **good), 413),
        ("valid session", status("GET", projects, session=session), 200),
    ):  # fmt: skip
        expect(name, answer, wanted)
    code = """import http.client,sys
for host,origin in (("evil.example",None),("api:8000","http://api:8000"),("api:8000",None)):
    c=http.client.HTTPConnection("api",8000,timeout=5)
    c.request("GET","/api/v1/projects",headers={"Host":host,**({"Origin":origin} if origin else {})})
    print(c.getresponse().status)"""
    expect("the API checks Host, Origin and session itself", inside("worker", code).split(),
           ["403", "403", "401"])  # fmt: skip


def _model_and_sources() -> None:
    code = """import os
from tainttrace.local_model import LocalModel, free_memory
from tainttrace.ollama import local_request
print(LocalModel().capacity(), LocalModel(lambda *a, **k: {"models": []}, lambda: 2**40).capacity())
try: local_request("/api/tags")
except Exception as error: print(error)
os.environ["TAINTTRACE_RUNTIME"] = "native"
from tainttrace.local_model import DIGEST, NAME
ready = lambda path, *a, **k: {"models": [{"name": NAME, "digest": DIGEST}]}
print(free_memory(), LocalModel(ready).capacity())"""
    off = "real_model_disabled"
    expect("the real model is refused, and memory in a container is unknown",
           inside("worker", code).splitlines(),
           [f"{off} {off}", "The real model is switched off in containers.", "None memory_unknown"])  # fmt: skip
    code = """import json, os
from pathlib import Path
from tainttrace.app.config import load
from tainttrace.app.container import SOURCES
from tainttrace.evidence import RepositoryEvidence
os.makedirs("/tmp/projects", exist_ok=True)
Path("/tmp/link").unlink(missing_ok=True); os.symlink("/etc", "/tmp/link")
for path in ("/etc", "/projects/../etc", "/tmp/link", "/srv/tainttrace", "/projects"):
    Path("/tmp/p.json").write_text(json.dumps({"projects": {"x": {"label": "x", "path": path}}}))
    try: load(Path("/tmp/p.json"), within=SOURCES); print("accepted", path)
    except Exception as error: print(type(error).__name__)
source = RepositoryEvidence(Path("/projects/java"))
for path in ("../crossfile/store/Orders.java", "/etc/passwd", "..\\\\Orders.java"):
    try: source.read_span(path, 1, 1); print("accepted", path)
    except Exception as error: print(type(error).__name__)"""
    found = inside("worker", code).split()
    expect("folders outside the authorized projects are refused", found[:5], ["ConfigProblem"] * 5)
    expect("files outside the project are refused", found[5:], ["EvidenceError"] * 3)
    answers = "print(open('/projects/crossfile/expectations.json').read().count('POSITIVE'))"
    expect("the expected answers of the fixture are covered", inside("worker", answers), "0")


def _investigate(session: str, project: str, line: int | None = None) -> tuple[str, dict]:
    """Scan if needed, and start one investigation."""
    _, scan = call("POST", f"{V1}/projects/{project}/scans", session=session, **WRITE)
    done = wait(session, scan["job"]["id"])
    expect(f"{project}: Semgrep scan", (done["state"], done["last_error"]), ("done", None))
    _, page = call("GET", f"{V1}/findings?project={project}", session=session)
    found = [f for f in page["items"] if line is None or f["start_line"] == line]
    _, queued = call(
        "POST", f"{V1}/findings/{found[0]['id']}/investigations", session=session, **WRITE
    )
    return f"{V1}/investigations/{queued['job']['investigation_id']}", queued["job"]


def workflow() -> None:
    session = login()
    _, health = call("GET", f"{V1}/health", session=session)
    expect("system status", [health[name] for name in ("database", "worker", "scripted", "free_memory_gb")],
           ["ok", "connected", True, None])  # fmt: skip
    path, job = _investigate(session, "java")
    done = wait(session, job["id"])
    expect("investigation", (done["state"], done["attempts"]), ("done", 1))
    _, case = call("GET", path, session=session)
    expect(
        "a person must decide",
        (case["next_step"], case["disposition"]),
        ("await_review", "PENDING"),
    )
    expect("the answer is marked as scripted",
           (case["model"]["scripted"], case["model"]["name"], case["model"]["digest"]),
           (True, "scripted-demonstration", "not-a-model"))  # fmt: skip
    expect(
        "its explanation says so", "No AI model read" in case["recommendation"]["explanation"], True
    )
    expect("source evidence", [e["path"] for e in case["evidence"]], ["ConcatenatedQuery.java"])
    quotes = [quote["state"] for quote in case["recommendation"]["citations"]]
    expect("the citation was compared with the source", quotes, ["matches_source"])
    decision = {"request_id": "check-1", "revision": 0, "action": "retain", "rationale": "Checked."}
    reviews = f"{path}/reviews"
    refused = status("POST", reviews, decision, session=session)
    expect("decision without the CSRF header", refused, 403)
    expect("decision", status("POST", reviews, decision, session=session, **WRITE), 200)
    late = {**decision, "request_id": "check-2"}
    expect("second decision on an old revision",
           status("POST", reviews, late, session=session, **WRITE), 409)  # fmt: skip


def recovery() -> None:
    """End the worker without warning during a job. Compose starts it again, and the job goes on."""
    session = login()
    path, job = _investigate(session, "crossfile")
    wait(session, job["id"], ("running",), 20)
    kill = (
        "import os,signal\n"
        "for p in filter(str.isdigit, os.listdir('/proc')):\n"
        "    words = open(f'/proc/{p}/cmdline').read().split('\\0')\n"
        "    if words[1:5] == ['-m', 'tainttrace', 'app', 'worker']: os.kill(int(p), signal.SIGKILL)"
    )
    inside("worker", kill)
    began = time.monotonic()
    done = wait(session, job["id"])
    print(f"     finished {time.monotonic() - began:.0f} s after the worker was killed")
    expect("Compose restarted the worker", details("worker")["RestartCount"], 1)
    expect(
        "the same job finished on its second attempt",
        (done["state"], done["attempts"]),
        ("done", 2),
    )
    _, case = call("GET", path, session=session)
    expect(
        "the recovered case", (case["next_step"], case["disposition"]), ("await_review", "PENDING")
    )
    expect("db verify", "FAIL" in docker("exec", container("worker"), "python", "-m", "tainttrace",
                                         "db", "verify"), False)  # fmt: skip
    worker_events = _application_logs("worker")
    short_job = job["id"].replace("-", "")[:8]
    starts = [row for row in worker_events if row.get("job") == short_job
              and row["event"] == "job_started"]  # fmt: skip
    expect("logs show the worker restart", sum(row["event"] == "service_starting"
                                               for row in worker_events), 2)  # fmt: skip
    expect("logs correlate the restarted job", len(starts), 2)


def _ready(kind: str, service: str, name: str | None = None) -> bool:
    """Ask a health question, as Docker does. The last line is the exit code of the command."""
    code = "import sys; from tainttrace.app import health; print(health.main(sys.argv[1:]))"
    return inside(service, code, kind, name or service).split()[-1] == "0"


def outage() -> None:
    """Stop only the database. No other program may end, and all of them must work again afterwards."""
    session, programs = login(), ("api", "worker", "scripted-model", "web", "door")

    def runs():
        found = {name: details(name) for name in programs}
        return {
            name: (one["State"]["StartedAt"], one["RestartCount"]) for name, one in found.items()
        }

    def answers():
        return {
            "API is live": _ready("live", "api"),
            "API is ready": _ready("ready", "api"),
            "worker is ready": _ready("ready", "worker"),
            "scripted service is ready": _ready("ready", "scripted-model", "model"),
        }

    before, good = runs(), dict.fromkeys(answers(), True)
    expect("every service is ready", answers(), good)
    TEST.compose("stop", "db")
    try:
        without = {**good, "API is ready": False, "worker is ready": False}
        expect("without the database: live, but not ready", answers(), without)
        _, health = call("GET", f"{V1}/health", session=session)
        expect("the status page names the reason", health["database"], "unavailable")
        expect(
            "a request is refused", status("GET", f"{V1}/projects/java/jobs", session=session), 503
        )
    finally:
        TEST.compose("start", "db")
    began = time.monotonic()
    while answers() != good and time.monotonic() - began < 60:
        time.sleep(1)
    print(f"     ready again {time.monotonic() - began:.0f} s after the start of the database")
    expect("every service is ready again", answers(), good)
    _, health = call("GET", f"{V1}/health", session=session)
    expect("the status page sees the recovery", health["database"], "ok")
    expect("no program was started again", runs(), before)
    _, job = _investigate(session, "java")
    expect("the old session and the worker continue", wait(session, job["id"])["state"], "done")
    for service in ("api", "worker"):
        changes = [row["event"] for row in _application_logs(service)
                   if row["event"] in ("database_unavailable", "database_recovered")]  # fmt: skip
        expect(f"{service} logs the database outage and recovery", changes,
               ["database_unavailable", "database_recovered"])  # fmt: skip


def _application_logs(service: str) -> list[dict]:
    raw = TEST.compose("logs", "--no-color", "--no-log-prefix", service)
    records = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
            assert isinstance(row, dict)
            assert datetime.fromisoformat(row["time"]).utcoffset() == timedelta(0)
            assert row["level"] in ("INFO", "WARNING", "ERROR", "CRITICAL")
            assert row["service"] == service and isinstance(row["event"], str) and row["event"]
        except (AssertionError, KeyError, TypeError, ValueError):
            # A failed assertion must never print the untrusted line.
            expect(f"{service} log line has the application event contract", False, True)
        else:
            records.append(row)
    expect(f"{service} emits application events", bool(records), True)
    markers = ["SELECT id FROM accounts WHERE name =", TEST.token_file.read_text("ascii").strip()]
    markers.extend((TEST.home / "secrets" / name).read_text("ascii").strip() for name in SECRETS)
    expect(
        f"{service} logs contain no source marker or credentials",
        not any(m in raw for m in markers),
        True,
    )
    return records


def logs() -> None:
    for service in LOG_SERVICES:
        _application_logs(service)


def _records(session: str) -> dict:
    """Every stored finding, case, decision and job, without values that may change."""
    found = {}
    for project in ("java", "crossfile"):
        _, page = call("GET", f"{V1}/findings?project={project}&limit=100", session=session)
        _, jobs = call("GET", f"{V1}/projects/{project}/jobs", session=session)
        cases = [
            f["latest_investigation_id"] for f in page["items"] if f["latest_investigation_id"]
        ]
        found[project] = page["items"], jobs["items"]
        found |= {
            key: call("GET", f"{V1}/investigations/{key}", session=session)[1] for key in cases
        }
    return found


def restart() -> None:
    session = login()
    before, token = _records(session), TEST.token_file.read_text("ascii")
    for service in RUNNING:
        text = docker(
            "exec",
            container(service),
            "sh",
            "-c",
            "cd /sys/fs/cgroup; cat memory.peak memory.events",
        )
        peak, *events = text.split("\n")
        print(f"     {service}: at most {int(peak) // 2**20} MB")
        expect(f"{service}: never reached its memory limit", "max 0" in events, True)
    TEST.compose("stop", timeout=240)
    codes = {name: details(name)["State"]["ExitCode"] for name in RUNNING}
    # 143 is 128 + SIGTERM. Uvicorn shuts down cleanly and then ends with the signal that it got.
    # The website and the door have nothing to save and end at once.
    clean = {"db": 0, "worker": 0, "scripted-model": 0, "api": 143, "web": 143, "door": 143}
    expect("graceful shutdown", codes, clean)
    TEST.stop()
    expect("the volume remains", (TEST.volume_exists(), TEST.states()), (True, {}))
    expect("the copy of the token is gone", TEST.token_file.exists(), False)
    TEST.start()
    expect("a restart makes a new token", TEST.token_file.read_text("ascii") != token, True)
    expect("the old session ended", status("GET", f"{V1}/projects", session=session), 401)
    expect("every record is the same", _records(login()) == before, True)
    ids = {name: details(name)["Id"] for name in RUNNING}
    TEST.start()
    expect("starting twice changes nothing", {name: details(name)["Id"] for name in RUNNING}, ids)


def remove() -> None:
    """Delete the test project only: its containers, networks, volume and private folder."""
    TEST.compose("down", "--volumes", timeout=240)
    if TEST.home.exists():
        shutil.rmtree(TEST.home)
    left = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={TEST.name}")
    expect("nothing remains", (left, TEST.volume_exists()), ("", False))


PARTS = {
    part.__name__: part
    for part in (start, security, workflow, recovery, outage, logs, restart, remove)
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("parts", nargs="*", metavar="part", help=", ".join(PARTS))
    chosen = parser.parse_args().parts or list(PARTS)
    if unknown := set(chosen) - PARTS.keys():
        parser.error(f"unknown part: {', '.join(unknown)}")
    began = time.monotonic()
    try:
        for name in chosen:
            print(f"--- {name}", flush=True)
            PARTS[name]()
    except (ComposeProblem, OSError) as error:
        failures.append(str(error))
        print(f"STOPPED: {error}")
        print("The test project still exists. `check_compose.py remove` deletes it.")
    print(f"{len(failures)} problems, {time.monotonic() - began:.0f} s.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
