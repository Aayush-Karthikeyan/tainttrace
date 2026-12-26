"""The background worker on a real PostgreSQL test database, with scripted model replies."""

import json
from subprocess import run
from sys import executable

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import sqlalchemy as sa
from app_support import config_for, fake_scan, project_with_alert
from test_method_review import Ollama

from tainttrace import review_store
from tainttrace.app import jobs
from tainttrace.app import worker as worker_module
from tainttrace.app.cluster import ADMIN
from tainttrace.app.schema import engine_for, upgrade
from tainttrace.app.store import open_database_review
from tainttrace.app.tables import jobs as job_table
from tainttrace.app.worker import Worker
from tainttrace.local_model import NAME, LocalModel

ROOM = 64 * 1024**3


@pytest.fixture
def setup(empty_database, tmp_path):
    upgrade(empty_database)
    project, repository, alert, report, binding = project_with_alert(tmp_path)

    made = []  # Every worker's engine is closed at the end, so connections do not pile up.

    def worker(server=None, memory=ROOM, **options):
        server = server or Ollama()
        built = Worker(
            config_for(project),
            empty_database,
            model=lambda: LocalModel(server, lambda: memory),
            **options,
        )
        made.append(built)
        return built

    class Setup:
        pass

    result = Setup()
    result.database, result.project, result.repository = empty_database, project, repository
    result.alert, result.report, result.binding, result.worker = alert, report, binding, worker
    result.engine = engine_for(empty_database, "tainttrace_app")
    yield result
    for built in made:
        built._engine.dispose()
    result.engine.dispose()


def row_of(setup, job_id):
    return job(setup, job_id)


def queue_scan_and_alert(setup, monkeypatch):
    """Record the scan through the worker, then queue an investigation of its alert."""
    fake_scan(monkeypatch, setup.report, setup.binding)
    scan, _ = jobs.enqueue_project_job(setup.engine, setup.project.database_key, "scan", None)
    assert setup.worker().run_once() is True
    scan_row = row_of(setup, scan["id"])
    assert scan_row["state"] == "done", (
        scan_row["state"],
        scan_row["last_error"],
        scan_row["attempts"],
    )
    with setup.engine.connect() as connection:
        finding = connection.execute(sa.text(
            "SELECT id FROM tainttrace.findings WHERE project_key = :key"
        ), {"key": setup.project.database_key}).scalar_one()  # fmt: skip
    job, _ = jobs.enqueue_investigation(setup.engine, setup.project.database_key, str(finding))
    return job


def expire(database, job_id):
    with database.connect(ADMIN) as admin:
        admin.execute(
            "UPDATE tainttrace.jobs SET lease_expires_at = now() - interval '1 second' "
            "WHERE id = %s",
            (job_id,),
        )


def due_now(database, job_id):
    with database.connect(ADMIN) as admin:
        admin.execute("UPDATE tainttrace.jobs SET not_before = now() WHERE id = %s", (job_id,))


def job(setup, job_id):
    with setup.engine.connect() as connection:
        return (
            connection.execute(sa.select(job_table).where(job_table.c.id == job_id))
            .mappings()
            .one()
        )


def test_a_scan_job_records_its_alerts(setup, monkeypatch):
    fake_scan(monkeypatch, setup.report, setup.binding)
    queued, _ = jobs.enqueue_project_job(setup.engine, setup.project.database_key, "scan", None)
    assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert row["state"] == "done" and row["scan_id"] is not None
    with setup.engine.connect() as connection:
        count = connection.execute(sa.text(
            "SELECT count(*) FROM tainttrace.findings WHERE scan_id = :scan"
        ), {"scan": row["scan_id"]}).scalar_one()  # fmt: skip
    assert count == 1


def test_an_investigation_job_stops_at_a_person_with_its_identity_fixed(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama()
    assert setup.worker(server).run_once()
    row = job(setup, queued["id"])
    assert row["state"] == "done" and row["attempts"] == 1
    with open_database_review(
        setup.repository,
        database=setup.database,
        project=setup.project.database_key,
        catch_up=False,
    ) as flow:
        record = flow.get(str(row["investigation_id"]))
        assert (
            record.disposition == "PENDING"
            and flow.next_step(str(row["investigation_id"])) == "await_review"
        )
    assert len(server.chats) == 1
    assert record.investigation.model_history[0].digest is not None


def test_a_crash_before_the_start_does_not_create_a_second_investigation(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    claim = jobs.claim(setup.engine, "crashed", projects=[setup.project.database_key])
    assert jobs.begin_attempt(setup.engine, claim) == "ok"  # Then the process dies.
    expire(setup.database, queued["id"])
    assert setup.worker().run_once()
    assert job(setup, queued["id"])["state"] == "done"
    with setup.engine.connect() as connection:
        count = connection.execute(sa.text(
            "SELECT count(*) FROM tainttrace.investigations WHERE id = :id"
        ), {"id": str(queued["investigation_id"])}).scalar_one()  # fmt: skip
    assert count == 1


CRASH = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from test_method_review import Ollama
from tainttrace import method_review
from tainttrace.app.cluster import Database
from tainttrace.app.config import AppConfig, Project
from tainttrace.app.worker import Worker
from tainttrace.local_model import LocalModel

spec = json.loads(sys.argv[2])
# The process dies right after the model's reply is saved, before the citations are checked.
method_review.check_citations = lambda *args, **kwargs: os._exit(9)
project = Project(spec["key"], spec["key"], Path(spec["root"]), spec["database_key"])
database = Database(Path(spec["home"]), spec["port"], spec["name"])
Worker(AppConfig({spec["key"]: project}), database,
       model=lambda: LocalModel(Ollama(), lambda: 64 * 1024**3)).run_once()
"""


def test_a_killed_worker_resumes_without_asking_the_model_again(setup, monkeypatch, request):
    queued = queue_scan_and_alert(setup, monkeypatch)
    spec = {
        "root": str(setup.project.path), "key": setup.project.key,
        "database_key": setup.project.database_key, "home": str(setup.database.home),
        "port": setup.database.port, "name": setup.database.name,
    }  # fmt: skip
    result = run(
        [executable, "-c", CRASH, str(request.path.parent), json.dumps(spec)],
        capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert result.returncode == 9, result.stderr[-800:]
    assert job(setup, queued["id"])["state"] == "running"
    expire(setup.database, queued["id"])
    server = Ollama()
    assert setup.worker(server).run_once()
    row = job(setup, queued["id"])
    assert row["state"] == "done" and row["attempts"] == 2
    assert server.chats == []  # The saved model reply was reused.


def test_a_missing_model_waits_without_an_attempt_and_then_continues(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama(installed="qwen2.5:7b")
    assert setup.worker(server).run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["wait_reason"], row["attempts"]) == ("waiting", "model_missing", 0)
    server.changes["installed"] = NAME
    due_now(setup.database, queued["id"])
    assert setup.worker(server).run_once()
    assert job(setup, queued["id"])["state"] == "done"


def test_low_memory_waits_without_an_attempt(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    assert setup.worker(memory=4 * 1024**3).run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["wait_reason"], row["attempts"]) == (
        "waiting",
        "insufficient_memory",
        0,
    )


def test_a_loaded_model_needs_no_free_memory(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama(loaded=[NAME])
    assert setup.worker(server, memory=4 * 1024**3).run_once()
    assert job(setup, queued["id"])["state"] == "done"
    assert server.freed == []  # It was not unloaded and loaded again.


def test_another_running_investigation_waits_and_refunds_the_attempt(setup, monkeypatch, tmp_path):
    queued = queue_scan_and_alert(setup, monkeypatch)
    busy = review_store._file_lock(review_store.HEAVY_LOCK, wait=0, busy="held")
    with busy():
        assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["wait_reason"], row["attempts"]) == (
        "waiting", "another_investigation_running", 0,
    )  # fmt: skip
    due_now(setup.database, queued["id"])
    assert setup.worker().run_once()
    assert job(setup, queued["id"])["state"] == "done"


def test_repeated_failures_end_visibly_without_repeating_secrets(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)

    def broken(*args, **kwargs):
        raise RuntimeError(f"secret text under {setup.project.path}")

    monkeypatch.setattr(worker_module, "open_database_review", broken)
    assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("queued", 1, "internal_error")
    due_now(setup.database, queued["id"])
    assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("failed", 2, "internal_error")
    assert "secret" not in str(row["last_error"]) and str(setup.project.path) not in str(row)


def test_a_worker_without_its_lease_stops_before_writing(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    claim = jobs.claim(setup.engine, "old", projects=[setup.project.database_key])
    expire(setup.database, queued["id"])
    newer = jobs.claim(setup.engine, "new", projects=[setup.project.database_key])
    assert newer.fence == claim.fence + 1
    stale = Worker(config_for(setup.project), setup.database, owner="old",
                   model=lambda: LocalModel(Ollama(), lambda: ROOM))  # fmt: skip
    assert stale._finish_failed(claim, "late") == "stale"
    stale._engine.dispose()
    assert job(setup, queued["id"])["state"] == "running"
