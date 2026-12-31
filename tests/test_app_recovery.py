"""What the API and the worker do when something goes wrong, on a real PostgreSQL test database.

Imported reports, changed source, lost connections, failed and waiting jobs, and repeated requests.
"""

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import psycopg
import sqlalchemy as sa
from app_support import (
    API,
    HOST,
    TOKEN,
    WRITE,
    ContractClient,
    admin,
    assert_error,
    change_source,
    due_now,
    fake_scan,
    job_of,
    login,
    newest_finding,
    queued_investigation,
    request_investigation,
    review,
    scan_of,
    scanned,
    semgrep_json,
    send_import,
    serving,
    view_of,
)
from test_method_evidence import RULE
from test_method_review import BODY

from tainttrace.app import api, store, views
from tainttrace.app import worker as worker_module
from tainttrace.app.api import create_app
from tainttrace.app.cluster import ADMIN
from tainttrace.app.config import AppConfig
from tainttrace.app.event_log import service_logging
from tainttrace.app.store import open_database_review
from tainttrace.app.views import cursor_out
from tainttrace.method_review import MethodReviewWorkflow

LITERAL = '"select " + "1"'


@pytest.fixture
def served(migrated_database, tmp_path, monkeypatch):
    with serving(migrated_database, tmp_path, monkeypatch) as running:
        yield running


def imported(served, **changes):
    """Import the alert as a Semgrep report, run the job, and return the finding."""
    login(served.client)
    raw = semgrep_json(served.alert, **changes)
    accepted = send_import(served, raw)
    assert accepted.status_code == 202, accepted.text
    assert served.worker.run_once()
    done = job_of(served, accepted.json()["job"]["id"])
    assert (done["state"], done["last_error"]) == ("done", None)
    return newest_finding(served), raw


@contextmanager
def broken_step(step="_check"):
    """Make one workflow step fail with an error that must stay private."""

    def broken(self, state):
        raise RuntimeError("private detail")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MethodReviewWorkflow, step, broken)
        yield


# Imported reports


def test_an_imported_alert_is_reviewed_decided_and_recovered(served):
    finding_id, raw = imported(served)
    ((source, digests),) = admin(
        served.database, "SELECT source, finding_hashes FROM tainttrace.scans"
    )
    assert (source, digests) == ("imported", [hashlib.sha256(raw).hexdigest()])

    job = queued_investigation(served, finding_id)
    assert served.worker.run_once()
    assert (job_of(served, job["id"])["state"], len(served.server.chats)) == ("done", 1)
    view = view_of(served, job)
    assert (view["state"], view["blocked_reason"]) == ("awaiting_review", None)
    (alert_line,) = [x for e in view["evidence"] for x in e["lines"] if x["alert"]]
    assert "executeQuery" in alert_line["text"]
    assert view["recommendation"]["citations"][0]["state"] == "matches_source"
    assert review(served, job).json()["disposition"] == "RETAINED"

    # A new server reads the same case from the database alone.
    app = create_app(served.config, served.database, token=TOKEN)
    client = ContractClient(app, base_url=HOST)
    login(client)
    saved = client.get(f"{API}/investigations/{job['investigation_id']}").json()
    assert (saved["state"], saved["disposition"]) == ("closed", "RETAINED")
    assert [event["action"] for event in saved["history"]] == ["retain"]
    client.close()
    app.state.engine.dispose()
    with open_database_review(
        served.repository, database=served.database, project=served.project.database_key
    ) as flow:
        assert flow._copier.verify() == (1, {})
        assert flow.get(job["investigation_id"]).scan_binding is None


def test_only_a_local_scan_can_satisfy_the_fixed_text_rule(
    migrated_database, tmp_path, monkeypatch
):
    """The same harmless query, the same model answer, and only the source of the alert differs."""
    sink = f"statement.executeQuery({LITERAL});"
    guards = {}
    with serving(
        migrated_database, tmp_path, monkeypatch, body="", sink=sink, rule=RULE
    ) as served:  # fmt: skip
        served.server.answer = "FALSE_POSITIVE"
        served.server.citations = [("E1", served.alert.start.line, LITERAL)]
        for source in ("local", "imported"):
            if source == "local":
                scanned(served)
            else:
                assert send_import(served, semgrep_json(served.alert)).status_code == 202
                assert served.worker.run_once()
            ((finding_id,),) = admin(
                served.database,
                "SELECT f.id::text FROM tainttrace.findings f JOIN tainttrace.scans s "
                "ON s.id = f.scan_id WHERE s.source = %s",
                source,
            )
            job = queued_investigation(served, finding_id)
            assert served.worker.run_once()
            view = view_of(served, job)
            assert view["disposition"] == "PENDING"  # Neither one closes without a person.
            guards[source] = (view["guard"]["verdict"], view["guard"]["reason"])
    assert guards == {
        "local": ("FALSE_POSITIVE", "scanner_matched_literal_only_query"),
        "imported": ("NEEDS_REVIEW", "finding_not_bound_to_scan"),
    }


def test_an_imported_scan_refuses_a_local_binding(served):
    """Even a caller inside the program cannot attach a trusted binding to an imported alert."""
    imported(served)
    _, binding = scan_of(served.repository, served.alert)
    ((scan,),) = admin(served.database, "SELECT id::text FROM tainttrace.scans")
    with open_database_review(
        served.repository, database=served.database, project=served.project.database_key
    ) as flow:
        key = str(uuid4())
        with pytest.raises(store.RecordConflict):
            flow.start(served.alert, scan_id=scan, scan_binding=binding, investigation_id=key)
        assert not flow.has_case(key)  # Not even a damaged case stays behind.


@pytest.mark.parametrize("text", ["a\0b", "a\ud800b"])
def test_an_import_with_text_that_cannot_be_stored_is_refused(served, text):
    login(served.client)
    response = send_import(served, semgrep_json(served.alert, message=text))
    assert_error(response, 422, "invalid_report")
    assert admin(served.database, "SELECT count(*) FROM tainttrace.jobs") == [(0,)]


def test_a_path_outside_the_project_is_refused(served):
    login(served.client)
    raw = semgrep_json(served.alert, path="../../secret.java")
    assert_error(send_import(served, raw), 422, "invalid_report")


# Lines


@pytest.mark.parametrize(
    "body, newline",
    [
        ("/* \u2028 \u2029 \x85 \x1c */ " + BODY, "\n"),
        ("/* \x0b \x0c \x1d \x1e */ " + BODY, "\n"),
        (BODY + "\n\n\n", "\n"),
        ("\n\n" + BODY, "\r\n"),
    ],
)
def test_lines_keep_their_numbers_in_the_view(
    migrated_database, tmp_path, monkeypatch, body, newline
):  # fmt: skip
    """Only CR, LF and CRLF end a Java line. The alert and the quote must be on their own lines."""
    with serving(migrated_database, tmp_path, monkeypatch, body=body) as served:
        path = served.project.path / "Case.java"
        source = path.read_bytes().decode()
        path.write_bytes(source.replace("\n", newline).encode())
        fake_scan(monkeypatch, *scan_of(served.repository, served.alert))
        quoted = source.split("\n").index(next(x for x in source.split("\n") if BODY in x)) + 1
        served.server.citations = [("E1", quoted, BODY)]
        job = queued_investigation(served, scanned(served))
        assert served.worker.run_once()
        view = view_of(served, job)
        shown = {x["number"]: x for e in view["evidence"] for x in e["lines"]}
        expected = dict(enumerate(source.split("\n"), 1))
        assert all(line["text"] == expected[number] for number, line in shown.items())
        assert [n for n, x in shown.items() if x["alert"]] == [served.alert.start.line]
        assert [n for n, x in shown.items() if x["quoted"]] == [quoted]
        assert "executeQuery" in shown[served.alert.start.line]["text"]


# Source that changed


@pytest.mark.parametrize("opener", [scanned, lambda served: imported(served)[0]])
def test_source_edited_after_the_scan_asks_for_a_new_scan(served, monkeypatch, opener):
    finding_id = opener(served)
    change_source(served)
    job = queued_investigation(served, finding_id)
    assert served.worker.run_once()
    row = job_of(served, job["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("failed", 0, "source_changed")
    view = view_of(served, job)
    assert (view["state"], view["failure_reason"]) == ("failed", "source_changed")
    assert served.server.chats == []

    # A new scan of the edited source gives an alert that can be reviewed.
    fake_scan(monkeypatch, *scan_of(served.repository, served.alert))
    served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    assert served.worker.run_once()
    items = served.client.get(f"{API}/findings", params={"project": "orders"}).json()["items"]
    (new,) = [item["id"] for item in items if item["id"] != finding_id]
    again = queued_investigation(served, new)
    assert served.worker.run_once()
    assert view_of(served, again)["state"] == "awaiting_review"


def test_source_edited_at_the_last_moment_saves_nothing(served, monkeypatch):
    """The worker's early check passes, and the source changes before the case is opened."""
    finding_id = scanned(served)
    early = worker_module.snapshot_digest

    def check_then_edit(repository):
        found = early(repository)
        change_source(served)
        return found

    monkeypatch.setattr(worker_module, "snapshot_digest", check_then_edit)
    job = queued_investigation(served, finding_id)
    assert served.worker.run_once()
    assert job_of(served, job["id"])["last_error"] == "source_changed"
    assert admin(served.database, "SELECT count(*) FROM langgraph.checkpoints") == [(0,)]


def test_a_changed_source_hides_every_ai_result_and_keeps_the_decisions(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    before = view_of(served, job)
    assert before["source_current"] is True and before["recommendation"] and before["guard"]
    assert review(served, job, "defer").status_code == 200
    change_source(served)
    stale = view_of(served, job)
    assert stale["source_current"] is False
    for name in ("evidence", "recommendation", "guard", "missing_code"):
        assert stale[name] is None, name
    assert BODY not in str(stale)
    assert [(e["action"], e["rationale"]) for e in stale["history"]] == [
        ("defer", "Read the source.")
    ]


def test_a_missing_project_folder_still_shows_the_history(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    assert review(served, job, "defer").status_code == 200
    away = served.project.path.with_name("away")
    served.project.path.rename(away)
    try:
        view = view_of(served, job)
        assert view["source_current"] is False and view["recommendation"] is None
        assert [event["action"] for event in view["history"]] == ["defer"]
        refused = review(served, job, revision=1, request_id="decision-2")
        assert_error(refused, 503, "project_unavailable")
        assert str(served.project.path) not in refused.text
    finally:
        away.rename(served.project.path)
    assert len(view_of(served, job)["history"]) == 1


# Errors


def test_a_dropped_database_connection_is_replaced(served):
    login(served.client)
    url = f"{API}/projects/orders/jobs"
    assert served.client.get(url).status_code == 200
    admin(
        served.database,
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE pid <> pg_backend_pid() AND datname = current_database()",
    )
    assert served.client.get(url).status_code == 200


def test_a_database_that_stops_answering_is_reported_as_unavailable(served, capfd):
    login(served.client)
    name = served.database.name
    with (
        service_logging("api", json_lines=True),
        served.database.connect(ADMIN, autocommit=True) as connection,
    ):
        connection.execute(f'ALTER DATABASE "{name}" CONNECTION LIMIT 0')
        connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE pid <> pg_backend_pid() AND datname = current_database()"
        )
        try:
            response = served.client.get(f"{API}/projects/orders/jobs")
            assert_error(response, 503, "database_unavailable")
            assert served.client.get(f"{API}/health").json()["database"] == "unavailable"
        finally:
            connection.execute(f'ALTER DATABASE "{name}" CONNECTION LIMIT -1')
        assert served.client.get(f"{API}/projects/orders/jobs").status_code == 200
        assert served.client.get(f"{API}/health").json()["database"] == "ok"
    output = capfd.readouterr().err
    assert [row["event"] for row in map(json.loads, output.splitlines())
            if row["event"].startswith("database_")] == [  # fmt: skip
        "database_unavailable", "database_recovered",
    ]  # fmt: skip
    assert name not in output and str(served.database.home) not in output


@pytest.mark.parametrize(
    "error", [sa.exc.OperationalError("SELECT private", {}, Exception("private")),
              psycopg.OperationalError("private")]
)  # fmt: skip
def test_a_database_error_during_the_status_query_is_shown_and_not_raised(
    served, monkeypatch, error
):
    """The connection works, and then the question about the worker fails."""

    def broken(connection):
        raise error

    login(served.client)
    monkeypatch.setattr(api, "worker_connected", broken)
    response = served.client.get(f"{API}/health")
    assert response.status_code == 200 and "private" not in response.text
    status = response.json()
    assert (status["database"], status["worker"], status["jobs"]) == ("unavailable", "unknown", [])


@pytest.mark.parametrize(
    "error, status, code",
    [
        (sa.exc.OperationalError("SELECT private", {}, Exception("private")), 503,
         "database_unavailable"),
        (RuntimeError("private"), 500, "internal_error"),
    ],
)  # fmt: skip
def test_an_unexpected_failure_keeps_the_error_shape_and_its_details_private(
    served, monkeypatch, capfd, error, status, code
):
    def broken(*args, **kwargs):
        raise error

    login(served.client)
    monkeypatch.setattr(views, "job_page", broken)
    with service_logging("api", json_lines=False):
        response = served.client.get(f"{API}/projects/orders/jobs")
    assert_error(response, status, code)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "private" not in response.text
    logged = "".join(capfd.readouterr())
    assert re.search(rf"api \w+ .*error={type(error).__name__} .*at .*app\.api\.\w+:\d+", logged)
    assert "private" not in logged and "Traceback" not in logged


@pytest.mark.parametrize(
    "values",
    [({}, [], 1), ("a", "x", "y"), (None, None, None), ("a\0", 1, "x"), ("a", 1, "x"),
     ("a", True, "00000000-0000-0000-0000-000000000000"),
     ("a", 10**30, "00000000-0000-0000-0000-000000000000"),
     ("a\ud800", 1, "00000000-0000-0000-0000-000000000000")],
)  # fmt: skip
def test_a_crafted_findings_cursor_is_refused(served, values):
    login(served.client)
    response = served.client.get(
        f"{API}/findings", params={"project": "orders", "cursor": cursor_out(*values)}
    )
    assert_error(response, 422, "invalid_cursor")


@pytest.mark.parametrize(
    "values",
    [("x", "y"), (1, 2), ("2026-01-01T00:00:00+00:00", "y"),
     ("2026-01-01T00:00:00", "00000000-0000-0000-0000-000000000000")],
)  # fmt: skip
def test_a_crafted_job_cursor_is_refused(served, values):
    login(served.client)
    response = served.client.get(
        f"{API}/projects/orders/jobs", params={"cursor": cursor_out(*values)}
    )
    assert_error(response, 422, "invalid_cursor")


def test_pages_of_findings_continue_from_their_own_cursors(served):
    login(served.client)
    report = json.loads(semgrep_json(served.alert))
    (result,) = report["results"]
    places = [("a.java", 3), ("Case.java", 7), ("Case.java", 8), ("Case.java", 70), ("é.java", 1)]
    report["results"] = [
        {**result, "path": path, "start": {"line": line, "col": 1}, "end": {"line": line, "col": 9}}
        for path, line in places
    ]
    assert send_import(served, json.dumps(report).encode()).status_code == 202
    assert served.worker.run_once()
    url, params, seen = f"{API}/findings", {"project": "orders", "limit": 2}, []
    while True:
        page = served.client.get(url, params=params).json()
        seen += [(item["path"], item["start_line"]) for item in page["items"]]
        if not page["next_cursor"]:
            break
        params["cursor"] = page["next_cursor"]
    everything = served.client.get(url, params={"project": "orders"}).json()["items"]
    assert seen == [(item["path"], item["start_line"]) for item in everything]
    assert sorted(seen) == sorted(places)


def test_pages_of_jobs_continue_from_their_own_cursors(served):
    login(served.client)
    for _ in range(3):
        served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
        served.worker.run_once()
    seen, cursor = [], None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = served.client.get(f"{API}/projects/orders/jobs", params=params).json()
        seen += [item["id"] for item in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert len(seen) == len(set(seen)) == 3


def test_the_job_list_leaves_imported_reports_in_the_database(served):
    """Same items, order and pages as the complete rows give, but without reading a report."""
    login(served.client)
    for number in range(4):
        raw = semgrep_json(served.alert, message=f"Report {number}")
        assert send_import(served, raw).status_code == 202
        assert served.worker.run_once()
    served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    # Equal times: the identifier decides the order then, also at the border between two pages.
    admin(served.database, "UPDATE tainttrace.jobs SET created_at = '2026-01-01T00:00:00Z' "
                           "WHERE kind = 'import'")  # fmt: skip
    with served.app.state.engine.connect() as connection:
        order = (views.jobs.c.created_at.desc(), views.jobs.c.id.desc())
        rows = connection.execute(sa.select(views.jobs).order_by(*order)).mappings().all()
    complete = [views.job_out(row, served.config).model_dump(mode="json") for row in rows]
    assert [item["kind"] for item in complete] == ["scan"] + ["import"] * 4
    statements = []

    @sa.event.listens_for(served.app.state.engine, "before_cursor_execute")
    def note(connection, cursor, statement, *rest):
        statements.append(statement)

    pages, cursor = [], None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = served.client.get(f"{API}/projects/orders/jobs", params=params).json()
        pages.append(page["items"])
        if not (cursor := page["next_cursor"]):
            break
    assert pages == [complete[:2], complete[2:4], complete[4:]]
    assert job_of(served, complete[1]["id"]) == complete[1]
    selects = [text for text in statements if "FROM tainttrace.jobs" in text]
    assert len(selects) == 4 and not any("payload" in text for text in selects)


# Failed and waiting investigations


def test_a_job_that_fails_after_a_saved_step_is_shown_as_failed(served):
    job = queued_investigation(served, scanned(served))
    with broken_step():
        assert served.worker.run_once()
        view = view_of(served, job)
        assert (view["state"], view["failure_reason"]) == ("queued", None)  # One attempt is left.
        due_now(served.database)
        assert served.worker.run_once()
    view = view_of(served, job)
    assert (view["state"], view["failure_reason"]) == ("failed", "internal_error")
    assert view["evidence"], "The saved evidence stays readable."
    item = served.client.get(f"{API}/findings", params={"project": "orders"}).json()["items"][0]
    assert (item["latest_state"], item["active_job"]) == ("failed", None)
    assert item["latest_investigation_id"] == job["investigation_id"]


def test_a_failure_before_the_first_step_is_visible_in_the_list(served):
    finding_id = scanned(served)
    change_source(served)
    job = queued_investigation(served, finding_id)
    assert served.worker.run_once()
    item = served.client.get(f"{API}/findings", params={"project": "orders"}).json()["items"][0]
    assert (item["latest_state"], item["latest_investigation_id"]) == (
        "failed", job["investigation_id"],
    )  # fmt: skip


def test_a_case_that_waits_for_the_model_after_a_saved_step_says_so(served):
    job = queued_investigation(served, scanned(served))
    with broken_step("_recommend"):  # The evidence is saved, and the model was not asked.
        assert served.worker.run_once()
    due_now(served.database)
    served.server.changes["down"] = True
    assert served.worker.run_once()
    view = view_of(served, job)
    assert (view["state"], view["wait_reason"]) == ("waiting", "model_server_unavailable")
    served.server.changes.clear()
    due_now(served.database)
    assert served.worker.run_once()
    view = view_of(served, job)
    assert (view["state"], view["wait_reason"]) == ("awaiting_review", None)


def test_a_case_whose_checkpoint_is_gone_is_shown_as_blocked(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    admin(served.database, "TRUNCATE langgraph.checkpoints")
    view = view_of(served, job)
    assert view["state"] == "blocked" and "checkpoint is missing" in view["blocked_reason"]


# Repeated and conflicting requests


def test_a_repeated_request_continues_the_failed_case_and_its_saved_reply(served):
    finding_id = scanned(served)
    first = queued_investigation(served, finding_id)
    with broken_step():
        for _ in range(2):
            assert served.worker.run_once()
            due_now(served.database)
    assert job_of(served, first["id"])["state"] == "failed"
    assert len(served.server.chats) == 1

    second = queued_investigation(served, finding_id)
    assert second["id"] != first["id"]  # The failed job stays as it was.
    assert second["investigation_id"] == first["investigation_id"]
    served.server.changes["down"] = True  # The saved reply needs no model.
    assert served.worker.run_once()
    assert view_of(served, second)["state"] == "awaiting_review"
    assert len(served.server.chats) == 1
    assert job_of(served, first["id"])["attempts"] == 2
    assert admin(served.database, "SELECT count(*) FROM tainttrace.investigations") == [(1,)]


def test_a_request_for_a_case_that_waits_for_a_person_returns_it(served):
    finding_id = scanned(served)
    job = queued_investigation(served, finding_id)
    served.worker.run_once()
    again = request_investigation(served, finding_id)
    assert (again.status_code, again.json()["created"]) == (200, False)
    assert again.json()["job"]["investigation_id"] == job["investigation_id"]
    assert served.worker.run_once() is False
    assert review(served, job).status_code == 200
    # Once a person has closed the case, a new investigation is a new case.
    new = queued_investigation(served, finding_id)
    assert new["investigation_id"] != job["investigation_id"]


def test_requests_at_the_same_time_make_one_investigation(served):
    finding_id = scanned(served)
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda _: request_investigation(served, finding_id), range(6)))
    assert sorted(a.status_code for a in answers) == [200] * 5 + [202]
    assert len({a.json()["job"]["id"] for a in answers}) == 1


def test_a_different_project_job_is_refused_and_not_dropped(served):
    login(served.client)
    first, other = semgrep_json(served.alert), semgrep_json(served.alert, message="other")
    scan = served.client.post(f"{API}/projects/orders/scans", headers=WRITE)
    assert scan.status_code == 202
    assert_error(send_import(served, first), 409, "project_busy")
    assert served.worker.run_once()
    accepted = send_import(served, first)
    assert accepted.status_code == 202
    again = send_import(served, first)
    assert (again.status_code, again.json()["job"]["id"]) == (200, accepted.json()["job"]["id"])
    assert_error(send_import(served, other), 409, "project_busy")
    assert_error(
        served.client.post(f"{API}/projects/orders/scans", headers=WRITE), 409, "project_busy"
    )
    assert served.worker.run_once()
    assert send_import(served, other).status_code == 202


# Decisions


def test_two_people_deciding_at_once_give_one_decision(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    barrier = threading.Barrier(2)

    def decide(action):
        barrier.wait()
        return review(served, job, action, request_id=action).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, ("retain", "dismiss"))) == [200, 409]
    assert len(view_of(served, job)["history"]) == 1


def test_a_repeated_submission_is_recorded_once_and_a_stale_one_is_refused(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(lambda _: review(served, job, "defer").status_code, range(3)))
    assert answers == [200, 200, 200]
    assert len(view_of(served, job)["history"]) == 1
    assert_error(review(served, job, "retain", request_id="late"), 409, "conflict")
    assert view_of(served, job)["disposition"] == "PENDING"


def test_records_of_an_unconfigured_project_do_not_exist(served):
    job = queued_investigation(served, scanned(served))
    served.worker.run_once()
    app = create_app(AppConfig({}), served.database, token=TOKEN)
    client = ContractClient(app, base_url=HOST)
    login(client)
    url = f"{API}/investigations/{job['investigation_id']}"
    assert_error(client.get(f"{API}/jobs/{job['id']}"), 404, "job_not_found")
    assert_error(client.get(url), 404, "investigation_not_found")
    assert_error(review(served, job, client=client), 404, "investigation_not_found")
    client.close()
    app.state.engine.dispose()
    assert view_of(served, job)["history"] == []


def test_a_case_saved_before_scan_facts_were_kept_still_opens(served):
    """Checkpoint 4C cases of local scans have no scan facts in their origin."""
    original = store.DatabaseReviewWorkflow._origin

    def older(self, record):
        origin = original(self, record)
        origin.pop("scan", None)
        return origin

    job = queued_investigation(served, scanned(served))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store.DatabaseReviewWorkflow, "_origin", older)
        assert served.worker.run_once()
    assert view_of(served, job)["state"] == "awaiting_review"
    assert review(served, job).json()["disposition"] == "RETAINED"
