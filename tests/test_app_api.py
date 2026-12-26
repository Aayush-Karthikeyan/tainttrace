"""The local HTTP API on a real PostgreSQL test database. The worker runs in the same test, with scripted model replies."""

import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

from app_support import Slow, config_for, fake_scan, project_with_alert
from fastapi.testclient import TestClient
from test_method_review import Ollama

from tainttrace.app.api import MAX_IMPORT_BYTES, create_app
from tainttrace.app.cluster import Database
from tainttrace.app.config import AppConfig
from tainttrace.app.schema import upgrade
from tainttrace.app.worker import Worker
from tainttrace.local_model import LocalModel

TOKEN = "local-startup-token-for-tests-0123456789"
HOST = "http://127.0.0.1:8000"
API = "/api/v1"
WRITE = {"X-TaintTrace-Request": "1"}
ROOM = 64 * 1024**3


@pytest.fixture
def served(empty_database, tmp_path, monkeypatch):
    upgrade(empty_database)
    project, repository, alert, report, binding = project_with_alert(tmp_path)
    fake_scan(monkeypatch, report, binding)
    config = config_for(project)
    server = Ollama()
    worker = Worker(config, empty_database, model=lambda: LocalModel(server, lambda: ROOM))
    app = create_app(config, empty_database, token=TOKEN)
    client = TestClient(app, base_url=HOST)
    yield SimpleNamespace(
        client=client, worker=worker, server=server, config=config, project=project,
        database=empty_database, repository=repository, app=app,
    )  # fmt: skip
    client.close()
    app.state.engine.dispose()
    worker._engine.dispose()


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
    page = served.client.get(f"{API}/findings", params={"project": "orders"}).json()
    assert len(page["items"]) == 1
    return page["items"][0]["id"]


def queued_investigation(served, finding_id):
    response = served.client.post(f"{API}/findings/{finding_id}/investigations", headers=WRITE)
    assert response.status_code == 202, response.text
    return response.json()["job"]


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert TOKEN not in response.text and str(Database) not in response.text
    return body


def test_health_reports_the_database_and_model(served):
    login(served.client)
    body = served.client.get(f"{API}/health").json()
    assert body["database"] == "ok"
    assert body["model_name"] and body["model"] in ("checking", "model_server_unavailable", "ready")


def test_session_exchange_sets_a_cookie_and_rejects_a_wrong_token(served):
    assert_error(
        served.client.post(f"{API}/session", json={"token": "wrong-token-0123456789"}, headers=WRITE),
        401, "invalid_token",
    )  # fmt: skip
    response = login(served.client)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "tainttrace_session=" in cookie
    assert "expires_in" in response.json()


def test_protected_routes_refuse_a_missing_session(served):
    client = served.client
    assert_error(client.get(f"{API}/projects"), 401, "session_required")
    assert_error(
        client.get(f"{API}/findings", params={"project": "orders"}), 401, "session_required"
    )
    assert_error(
        client.get(f"{API}/jobs/00000000-0000-0000-0000-000000000000"), 401, "session_required"
    )
    assert_error(
        client.post(f"{API}/projects/orders/scans", headers=WRITE), 401, "session_required"
    )


def test_writes_need_the_custom_header_after_login(served):
    login(served.client)
    assert_error(served.client.post(f"{API}/projects/orders/scans"), 403, "request_header_missing")


def test_a_host_or_origin_that_is_not_ours_is_refused(served):
    assert_error(
        served.client.get(f"{API}/health", headers={"host": "evil.example"}),
        403, "host_not_allowed",
    )  # fmt: skip
    assert_error(
        served.client.get(f"{API}/health", headers={"origin": "https://evil.example"}),
        403, "origin_not_allowed",
    )  # fmt: skip


def test_projects_list_only_names_and_never_paths(served):
    login(served.client)
    response = served.client.get(f"{API}/projects")
    assert response.status_code == 200
    assert response.json() == [{"key": "orders", "label": "Orders"}]
    assert str(served.project.path) not in response.text


@pytest.mark.parametrize("key", ["..%2Fsecret", "other", "ORDERS"])
def test_unknown_or_traversal_project_names_are_not_found(served, key):
    """An encoded slash never reaches a project lookup. The router answers not_found instead."""
    login(served.client)
    response = served.client.post(f"{API}/projects/{key}/scans", headers=WRITE)
    assert response.status_code == 404
    assert response.json()["error"]["code"] in ("project_not_found", "not_found")
    assert str(served.project.path) not in response.text


def test_a_scan_is_queued_once_and_the_repeat_returns_the_active_job(served):
    login(served.client)
    first = served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    again = served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    assert first.status_code == 202 and first.json()["created"] is True
    assert again.status_code == 200 and again.json()["created"] is False
    assert first.json()["job"]["id"] == again.json()["job"]["id"]
    jobs = served.client.get(f"{API}/projects/orders/jobs").json()
    assert len(jobs["items"]) == 1 and "path" not in str(jobs)


def test_a_job_is_visible_before_its_investigation_exists(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    response = served.client.get(f"{API}/jobs/{job['id']}")
    assert response.status_code == 200 and response.json()["state"] == "queued"
    investigation = served.client.get(f"{API}/investigations/{job['investigation_id']}")
    assert investigation.status_code == 200
    assert investigation.json()["state"] == "queued"


def test_an_unknown_job_is_not_found(served):
    login(served.client)
    assert_error(
        served.client.get(f"{API}/jobs/00000000-0000-0000-0000-000000000000"), 404, "job_not_found"
    )  # fmt: skip


def test_a_malformed_identifier_is_a_validation_error(served):
    login(served.client)
    assert_error(served.client.get(f"{API}/jobs/not-a-uuid"), 422, "validation_error")


def test_invalid_cursor_and_limits_are_refused(served):
    login(served.client)
    assert_error(
        served.client.get(f"{API}/findings", params={"project": "orders", "cursor": "%%%"}),
        422, "invalid_cursor",
    )  # fmt: skip
    assert_error(
        served.client.get(f"{API}/findings", params={"project": "orders", "limit": 0}),
        422, "validation_error",
    )  # fmt: skip


def test_an_unconfigured_project_hides_its_findings(served):
    finding_id = scanned(served)
    hidden = create_app(AppConfig({}), served.database, token=TOKEN)
    client = TestClient(hidden, base_url=HOST)
    login(client)
    assert_error(
        client.get(f"{API}/findings", params={"project": "orders"}), 404, "project_not_found"
    )
    assert_error(
        client.post(f"{API}/findings/{finding_id}/investigations", headers=WRITE),
        404, "finding_not_found",
    )  # fmt: skip
    client.close()
    hidden.state.engine.dispose()


def test_a_full_scan_investigation_and_review_lifecycle(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    assert served.worker.run_once()
    done = served.client.get(f"{API}/jobs/{job['id']}").json()
    assert done["state"] == "done" and done["attempts"] == 1
    investigation = served.client.get(f"{API}/investigations/{job['investigation_id']}").json()
    assert investigation["state"] == "awaiting_review"
    assert "recommendation" in investigation["recommendation"]["note"].lower()
    assert investigation["history"] == []
    revision = investigation["revision"]
    note = "The query uses a parameter from the request. Checked the quoted lines."
    review = {
        "request_id": "decision-1",
        "revision": revision,
        "action": "defer",
        "rationale": note,
    }
    deferred = served.client.post(f"{API}/investigations/{job['investigation_id']}/reviews",
                                  json=review, headers=WRITE)  # fmt: skip
    assert deferred.status_code == 200, deferred.text
    assert len(deferred.json()["history"]) == 1
    again = served.client.post(f"{API}/investigations/{job['investigation_id']}/reviews",
                               json=review, headers=WRITE)  # fmt: skip
    assert (
        again.status_code == 200 and len(again.json()["history"]) == 1
    )  # Same request, no new row.
    assert_error(
        served.client.post(f"{API}/investigations/{job['investigation_id']}/reviews",
                           json={**review, "rationale": "A different reason."}, headers=WRITE),
        409, "conflict",
    )  # fmt: skip
    asked_before = len(served.server.chats)
    retained = served.client.post(f"{API}/investigations/{job['investigation_id']}/reviews",
                                  json={**review, "request_id": "decision-2", "action": "retain",
                                        "revision": deferred.json()["revision"]},
                                  headers=WRITE)  # fmt: skip
    assert retained.status_code == 200, retained.text
    assert len(retained.json()["history"]) == 2
    assert len(served.server.chats) == asked_before  # The reviews asked the model nothing.


def test_a_review_needs_a_reason_and_does_not_echo_the_input(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    served.worker.run_once()
    url = f"{API}/investigations/{job['investigation_id']}/reviews"
    body = {"request_id": "decision-3", "revision": 0, "action": "retain", "rationale": "   "}
    response = served.client.post(url, json=body, headers=WRITE)
    assert response.status_code == 422 and "   " not in response.text.replace('"', "")
    assert "retain" not in response.text or response.json()["error"]["code"] == "validation_error"


def test_a_review_with_a_stale_revision_is_refused(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    served.worker.run_once()
    url = f"{API}/investigations/{job['investigation_id']}/reviews"
    body = {"request_id": "stale-1", "revision": 31, "action": "retain", "rationale": "Checked."}
    assert_error(served.client.post(url, json=body, headers=WRITE), 409, "conflict")


def test_a_review_of_an_unknown_investigation_is_not_ready(served):
    login(served.client)
    body = {"request_id": "ghost-1", "revision": 0, "action": "retain", "rationale": "Checked."}
    url = f"{API}/investigations/00000000-0000-0000-0000-000000000000/reviews"
    assert_error(served.client.post(url, json=body, headers=WRITE), 409, "not_ready")


def test_a_repeated_investigation_request_returns_the_same_job(served):
    finding_id = scanned(served)
    first = queued_investigation(served, finding_id)
    response = served.client.post(f"{API}/findings/{finding_id}/investigations", headers=WRITE)
    assert response.status_code == 200 and response.json()["created"] is False
    assert response.json()["job"]["id"] == first["id"]


def test_an_unknown_finding_is_not_found(served):
    login(served.client)
    url = f"{API}/findings/00000000-0000-0000-0000-000000000000/investigations"
    assert_error(served.client.post(url, headers=WRITE), 404, "finding_not_found")


def test_a_changed_source_hides_evidence_and_refuses_a_decision(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    served.worker.run_once()
    path = next(served.project.path.rglob("*.java"))
    path.write_text(
        path.read_text(encoding="utf-8") + "\n// changed after review\n", encoding="utf-8"
    )
    investigation = served.client.get(f"{API}/investigations/{job['investigation_id']}").json()
    assert investigation["source_current"] is False and not investigation["evidence"]
    body = {"request_id": "changed-1", "revision": investigation["revision"],
            "action": "retain", "rationale": "Checked."}  # fmt: skip
    assert_error(
        served.client.post(f"{API}/investigations/{job['investigation_id']}/reviews",
                           json=body, headers=WRITE),
        409, "source_changed",
    )  # fmt: skip


def test_an_import_needs_json_and_stays_under_the_size_limit(served):
    login(served.client)
    url = f"{API}/projects/orders/imports"
    assert_error(
        served.client.post(url, content=b"{}", headers={**WRITE, "content-type": "text/plain"}),
        415, "json_required",
    )  # fmt: skip
    huge = b" " * (MAX_IMPORT_BYTES + 1)
    assert_error(
        served.client.post(url, content=huge, headers={**WRITE, "content-type": "application/json"}),
        413, "import_too_large",
    )  # fmt: skip


def test_a_malformed_import_is_refused_without_echoing_it(served):
    login(served.client)
    response = served.client.post(
        f"{API}/projects/orders/imports", content=b'{"secret-looking": ',
        headers={**WRITE, "content-type": "application/json"},
    )  # fmt: skip
    assert_error(response, 422, "invalid_report")
    assert "secret-looking" not in response.text


def test_a_valid_import_is_queued_as_an_imported_job(served):
    login(served.client)
    response = served.client.post(
        f"{API}/projects/orders/imports", content=b'{"results": [], "errors": []}',
        headers={**WRITE, "content-type": "application/json"},
    )  # fmt: skip
    assert response.status_code == 202, response.text
    assert response.json()["job"]["kind"] == "import"
    assert served.worker.run_once()
    assert served.client.get(f"{API}/jobs/{response.json()['job']['id']}").json()["state"] == "done"


def test_the_api_stays_responsive_during_a_slow_investigation(served, monkeypatch):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    slow = Worker(served.config, served.database, model=lambda: LocalModel(Slow(3.0), lambda: ROOM))
    runner = threading.Thread(target=slow.run_once)
    runner.start()
    try:
        time.sleep(0.5)
        for path in (f"{API}/health", f"{API}/findings?project=orders"):
            started = time.monotonic()
            assert served.client.get(path).status_code == 200
            assert time.monotonic() - started < 1.5, path
        status = served.client.get(f"{API}/jobs/{job['id']}").json()["state"]
        assert status == "running"
    finally:
        runner.join(timeout=60)
        slow._engine.dispose()
    assert served.client.get(f"{API}/jobs/{job['id']}").json()["state"] == "done"


def test_the_database_being_down_is_reported_without_paths(served, tmp_path):
    down = Database(tmp_path / "missing-cluster", 1, "tainttrace")
    down_app = create_app(served.config, down, token=TOKEN)
    client = TestClient(down_app, base_url=HOST)
    login(client)
    assert client.get(f"{API}/health").json()["database"] == "unavailable"
    response = client.get(f"{API}/findings", params={"project": "orders"})
    assert_error(response, 503, "database_unavailable")
    assert str(tmp_path) not in response.text
    client.close()
    down_app.state.engine.dispose()


def test_stored_records_are_append_only_over_http(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    served.worker.run_once()
    url = f"{API}/investigations/{job['investigation_id']}"
    login(served.client)
    assert_error(served.client.put(url), 405, "method_not_allowed")
    assert_error(served.client.delete(url), 405, "method_not_allowed")


def test_the_openapi_schema_hides_engine_fields(served):
    schema = served.app.openapi()
    paths = set(schema["paths"])
    assert (
        f"{API}/session" in paths and f"{API}/investigations/{{investigation_id}}/reviews" in paths
    )
    assert len(paths) == 11
    text = str(schema)
    assert "password" not in text and "pgpass" not in text and "database_url" not in text
