"""Shared helpers for the application tests: a project, a scripted model, and a checking client."""

import json
import re
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from test_method_evidence import make
from test_method_review import BODY, Ollama

from tainttrace.app.api import create_app
from tainttrace.app.cluster import ADMIN
from tainttrace.app.config import AppConfig, Project
from tainttrace.app.records import project_key
from tainttrace.app.worker import Worker
from tainttrace.local_model import LocalModel
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, _finding_hash, snapshot_digest

PROJECT = "orders"
TOKEN = "local-startup-token-for-tests-0123456789"
HOST = "http://127.0.0.1:8000"
API = "/api/v1"
WRITE = {"X-TaintTrace-Request": "1"}
JSON = {**WRITE, "content-type": "application/json"}
ROOM = 64 * 1024**3


def project_with_alert(tmp_path: Path, key: str = PROJECT, body: str = BODY, **options):
    """A servlet with one SQL alert, and the matching scan that the worker would record."""
    repository, alert = make(tmp_path, body, **options)
    root = tmp_path / "repo"
    project = Project(key, key.title(), root, project_key(root))
    report, binding = scan_of(repository, alert)
    return project, repository, alert, report, binding


def scan_of(repository, alert):
    """What a scan of the source as it is now would report."""
    binding = ScanBinding(
        snapshot_sha256=snapshot_digest(repository), finding_hashes=(_finding_hash(alert),)
    )
    report = ScanReport(findings=(alert,), scanner_version="test", scanned_paths=("Case.java",))
    return report, binding


def config_for(*projects: Project) -> AppConfig:
    return AppConfig({project.key: project for project in projects})


def fake_scan(monkeypatch, report: ScanReport, binding: ScanBinding) -> None:
    """Replace the Semgrep run with its known result, so that tests do not depend on Semgrep."""
    from tainttrace.app import worker

    monkeypatch.setattr(worker, "scan_for_review", lambda directory, **_: (report, binding))


def semgrep_json(alert, **changes) -> bytes:
    """The same alert as Semgrep's own JSON report."""
    result = {
        "check_id": alert.rule_id,
        "path": alert.path,
        "start": {"line": alert.start.line, "col": alert.start.col, "offset": 0},
        "end": {"line": alert.end.line, "col": alert.end.col, "offset": 1},
        "extra": {
            "message": changes.pop("message", alert.message),
            "severity": alert.severity,
            "metadata": {"cwe": list(alert.cwe_ids)},
            "lines": "requires login",
        },
    }
    report = {"version": "1.0", "errors": [], "paths": {"scanned": [alert.path]}}
    return json.dumps({**report, "results": [{**result, **changes}]}).encode()


class Slow(Ollama):
    """A scripted model that takes a while to answer, as a real one does."""

    def __init__(self, seconds: float, **changes) -> None:
        super().__init__(**changes)
        self.seconds = seconds

    def __call__(self, endpoint, payload, *, timeout):
        if endpoint == "/api/chat":
            time.sleep(self.seconds)
        return super().__call__(endpoint, payload, timeout=timeout)


class ContractClient(TestClient):
    """A client that also checks every answer against the published OpenAPI description."""

    def send(self, request, **options):
        response = super().send(request, **options)
        spec = self.app.openapi()
        for template, operations in spec["paths"].items():
            pattern = re.sub(r"\{\w+\}", "[^/]+", template)
            operation = operations.get(request.method.lower())
            if operation and re.fullmatch(pattern, request.url.path):
                declared = operation["responses"].get(str(response.status_code))
                assert declared, f"{request.method} {template} hides {response.status_code}"
                if response.status_code >= 400:
                    schema = declared["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorOut"}
                    assert set(response.json()) == {"error"}
                    assert set(response.json()["error"]) <= {"code", "message", "details"}
        assert response.headers["cache-control"] == "no-store"
        return response


@contextmanager
def serving(database, tmp_path, monkeypatch, **options):
    """The API and one worker on a migrated test database, with a scripted scan and model."""
    project, repository, alert, report, binding = project_with_alert(tmp_path, **options)
    fake_scan(monkeypatch, report, binding)
    server, config, made = Ollama(), config_for(project), []

    def worker(server=server, memory=ROOM, **settings):
        made.append(
            Worker(config, database, model=lambda: LocalModel(server, lambda: memory), **settings)
        )
        return made[-1]

    app = create_app(config, database, token=TOKEN)
    client = ContractClient(app, base_url=HOST)
    try:
        yield SimpleNamespace(
            client=client, worker=worker(), new_worker=worker, server=server, config=config,
            project=project, database=database, repository=repository, app=app, alert=alert,
        )  # fmt: skip
    finally:
        client.close()
        app.state.engine.dispose()
        for item in made:
            item.close()


def login(client):
    response = client.post(f"{API}/session", json={"token": TOKEN}, headers=WRITE)
    assert response.status_code == 200, response.text
    return response


def scanned(served):
    """Log in, queue a scan, run it, and return the one finding of the project."""
    login(served.client)
    accepted = served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    assert accepted.status_code == 202
    assert served.worker.run_once()
    return newest_finding(served)


def newest_finding(served):
    items = served.client.get(f"{API}/findings", params={"project": "orders"}).json()["items"]
    assert len(items) == 1
    return items[0]["id"]


def request_investigation(served, finding_id):
    return served.client.post(f"{API}/findings/{finding_id}/investigations", headers=WRITE)


def queued_investigation(served, finding_id):
    response = request_investigation(served, finding_id)
    assert response.status_code == 202, response.text
    return response.json()["job"]


def send_import(served, raw: bytes, key: str = PROJECT):
    return served.client.post(f"{API}/projects/{key}/imports", content=raw, headers=JSON)


def job_of(served, job_id):
    return served.client.get(f"{API}/jobs/{job_id}").json()


def view_of(served, job):
    response = served.client.get(f"{API}/investigations/{job['investigation_id']}")
    assert response.status_code == 200, response.text
    return response.json()


def review(served, job, action="retain", *, revision=0, request_id="decision-1", client=None):
    body = {"request_id": request_id, "revision": revision, "action": action,
            "rationale": "Read the source."}  # fmt: skip
    url = f"{API}/investigations/{job['investigation_id']}/reviews"
    return (client or served.client).post(url, json=body, headers=WRITE)


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert TOKEN not in response.text
    return body


def admin(database, query, *values):
    with database.connect(ADMIN, autocommit=True) as connection:
        cursor = connection.execute(query, values)
        return cursor.fetchall() if cursor.description else None


def due_now(database):
    """Skip the short pause before a retry or after a wait."""
    admin(database, "UPDATE tainttrace.jobs SET not_before = now()")


def expire(database):
    """What the queue sees when the worker that held a job has died."""
    admin(database, "UPDATE tainttrace.jobs SET lease_expires_at = now() - interval '1 second' "
                    "WHERE state = 'running'")  # fmt: skip


def change_source(served, text="\n// changed\n"):
    path = served.project.path / "Case.java"
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8", newline="\n")
