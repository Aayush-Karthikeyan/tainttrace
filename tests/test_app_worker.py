"""The background worker on a real PostgreSQL test database, with scripted model replies."""

import _thread
import itertools
import json
import re
import threading
import time
from subprocess import run
from sys import executable

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import sqlalchemy as sa
from app_support import Slow, admin, config_for, fake_scan, project_with_alert
from langgraph.checkpoint.postgres import PostgresSaver
from test_method_review import Ollama, Stopped, decision

from tainttrace import review_store
from tainttrace.app import cli, jobs
from tainttrace.app import worker as worker_module
from tainttrace.app.cluster import ADMIN, DatabaseProblem
from tainttrace.app.event_log import service_logging
from tainttrace.app.presence import worker_connected
from tainttrace.app.schema import engine_for
from tainttrace.app.store import _RUN, open_checkpoints, open_database_review
from tainttrace.app.tables import jobs as job_table
from tainttrace.app.worker import Worker
from tainttrace.local_model import NAME, LocalModel
from tainttrace.review import ReviewConflict

ROOM = 64 * 1024**3


@pytest.fixture
def setup(migrated_database, tmp_path):
    project, repository, alert, report, binding = project_with_alert(tmp_path)

    made = []  # Every worker's engine is closed at the end, so connections do not pile up.

    def worker(server=None, memory=ROOM, **options):
        server = server or Ollama()
        built = Worker(
            config_for(project),
            migrated_database,
            model=lambda: LocalModel(server, lambda: memory),
            **options,
        )
        made.append(built)
        return built

    class Setup:
        pass

    result = Setup()
    result.database, result.project, result.repository = migrated_database, project, repository
    result.alert, result.report, result.binding, result.worker = alert, report, binding, worker
    result.engine = engine_for(migrated_database, "tainttrace_app")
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


@pytest.mark.parametrize("checkpoint", range(2, 7))
def test_a_worker_that_stops_before_a_checkpoint_is_recovered(setup, monkeypatch, checkpoint):
    """The result of a step is saved and its checkpoint is not. The job may end only at a person."""
    queued = queue_scan_and_alert(setup, monkeypatch)
    save, count, server = PostgresSaver.put, itertools.count(1), Ollama()

    def put(*arguments):
        if next(count) == checkpoint:
            raise Stopped
        return save(*arguments)

    with monkeypatch.context() as patch, pytest.raises(Stopped):
        patch.setattr(PostgresSaver, "put", put)
        setup.worker(server).run_once()
    assert job(setup, queued["id"])["state"] == "running"
    expire(setup.database, queued["id"])
    assert setup.worker(server).run_once()
    assert job(setup, queued["id"])["state"] == "done"
    with setup.engine.connect() as connection:
        case = connection.execute(sa.text(
            "SELECT id, status, disposition FROM tainttrace.investigations"
        )).one()  # fmt: skip
    assert case == (queued["investigation_id"], "await_review", "PENDING")
    with open_database_review(
        setup.repository, database=setup.database, project=setup.project.database_key
    ) as flow:
        assert flow.get(str(case.id)).guard is not None
        assert flow.submit(str(case.id), decision("dismiss")).disposition == "DISMISSED"
    assert len(server.chats) == 1  # The model was asked once in both runs together.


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
    busy = review_store.file_lock(review_store.HEAVY_LOCK, wait=0, busy="held")
    with busy():
        assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["wait_reason"], row["attempts"]) == (
        "waiting", "another_investigation_running", 0,
    )  # fmt: skip
    due_now(setup.database, queued["id"])
    assert setup.worker().run_once()
    assert job(setup, queued["id"])["state"] == "done"


def test_repeated_failures_end_visibly_without_repeating_secrets(setup, monkeypatch, capfd):
    queued = queue_scan_and_alert(setup, monkeypatch)

    def broken(*args, **kwargs):
        raise RuntimeError(f"secret text under {setup.project.path}")

    monkeypatch.setattr(worker_module, "open_database_review", broken)
    with service_logging("worker", json_lines=True):
        assert setup.worker().run_once()
        row = job(setup, queued["id"])
        assert (row["state"], row["attempts"], row["last_error"]) == ("queued", 1, "internal_error")
        due_now(setup.database, queued["id"])
        assert setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("failed", 2, "internal_error")
    assert "secret" not in str(row["last_error"]) and str(setup.project.path) not in str(row)
    printed = capfd.readouterr().err
    records = list(map(json.loads, printed.splitlines()))
    errors = [row for row in records if row["event"] == "job_error"]
    finished = [row for row in records if row["event"] == "job_finished"]
    assert [row["outcome"] for row in finished] == ["queued", "failed"]
    assert all(record["duration_ms"] >= 0 for record in finished)
    assert len(errors) == 2 and {row["job"] for row in errors} == {str(queued["id"])[:8]}
    assert {row["kind"] for row in errors} == {"investigation"}
    place = r"RuntimeError at app\.worker\.run_once:\d+ > app\.worker\._dispatch:\d+ > "
    place += r"app\.worker\._investigate:\d+"
    assert all(re.fullmatch(place, record["error"]) for record in errors)
    assert "secret" not in printed and str(setup.project.path) not in printed
    assert "Traceback" not in printed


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


# Leases during slow work


def test_a_slow_investigation_keeps_its_lease(setup, monkeypatch):
    """The model needs three times the lease. A second worker must find nothing to take."""
    queued = queue_scan_and_alert(setup, monkeypatch)
    model = Slow(3.0)
    first, second = setup.worker(model, lease=1), setup.worker(model, lease=1)
    runner = threading.Thread(target=first.run_once)
    runner.start()
    try:
        deadline = time.monotonic() + 30
        while not model.loaded and time.monotonic() < deadline:
            time.sleep(0.02)
        taken = []
        while runner.is_alive():
            taken.append(second.run_once())
            time.sleep(0.2)
    finally:
        runner.join(timeout=60)
    assert len(taken) > 5 and not any(taken)
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"], row["fence"]) == ("done", 1, 1)
    assert len(model.chats) == 1


def test_a_worker_that_lost_its_lease_does_not_save_its_scan(setup, monkeypatch):
    scan, _ = jobs.enqueue_project_job(setup.engine, setup.project.database_key, "scan", None)

    def slow_scan(directory):
        expire(setup.database, scan["id"])
        assert jobs.claim(setup.engine, "new") is not None
        time.sleep(1.0)  # Long enough for the next renewal to be refused.
        return setup.report, setup.binding

    monkeypatch.setattr(worker_module, "scan_for_review", slow_scan)
    assert setup.worker(lease=1).run_once()
    row = job(setup, scan["id"])
    assert (row["state"], row["lease_owner"]) == ("running", "new")
    assert admin(setup.database, "SELECT count(*) FROM tainttrace.scans") == [(0,)]


@pytest.mark.parametrize("taken_over", [True, False])
def test_a_worker_that_lost_its_lease_does_not_finish_its_investigation(
    setup, monkeypatch, capfd, taken_over
):
    """The lease is lost while the model answers. Each of the two safeguards must be enough.

    After a new claim the database refuses the old worker, even if it has not noticed anything.
    Before a new claim the database would still accept its result, so it must stop itself.
    """
    queued = queue_scan_and_alert(setup, monkeypatch)
    model = Slow(1.5)
    first = setup.worker(model, lease=1)
    renew, taken = jobs.renew, []

    def refused(engine, claim, lease):
        if not model.loaded:
            return renew(engine, claim, lease)
        if taken_over and not taken:
            expire(setup.database, queued["id"])
            taken.append(jobs.claim(setup.engine, "new"))
        return taken_over

    monkeypatch.setattr(jobs, "renew", refused)
    capfd.readouterr()
    with service_logging("worker", json_lines=True):
        assert first.run_once()
    row = job(setup, queued["id"])
    assert [claim.id for claim in taken] == [str(queued["id"])] * taken_over
    owner = ("new", 2) if taken_over else (first.owner, 1)
    assert (row["state"], row["lease_owner"], row["fence"]) == ("running", *owner)
    last = json.loads(capfd.readouterr().err.splitlines()[-1])
    assert (last["event"], last["outcome"]) == ("job_finished", "stale")


def test_the_worker_continues_after_a_database_restart(cluster, setup, monkeypatch, capfd):
    """The registration connection breaks. The worker says so, connects again and takes jobs."""
    fake_scan(monkeypatch, setup.report, setup.binding)
    monkeypatch.setattr(worker_module, "RETRY", 0.5)
    worker, stop = setup.worker(poll=0.1), threading.Event()
    runner = threading.Thread(target=worker.run_forever, args=(stop,), daemon=True)

    def until(condition):
        deadline = time.monotonic() + 30
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert condition()

    def registered():
        with setup.engine.connect() as connection:
            return worker_connected(connection)

    printed = []

    def noticed():
        printed.append(capfd.readouterr().err)
        return '"event":"database_unavailable","outcome":"retrying"' in "".join(printed)

    with service_logging("worker", json_lines=True):
        runner.start()
        try:
            until(registered)
            cluster.stop()
            try:
                until(noticed)
            finally:
                cluster.start()
            setup.engine.dispose()
            until(registered)
            queued, _ = jobs.enqueue_project_job(
                setup.engine, setup.project.database_key, "scan", None
            )
            until(lambda: job(setup, queued["id"])["state"] == "done")
            assert job(setup, queued["id"])["attempts"] == 1
        finally:
            stop.set()
            runner.join(timeout=30)
    assert not runner.is_alive()
    printed.append(capfd.readouterr().err)
    output = "".join(printed)
    transitions = [row["event"] for row in map(json.loads, output.splitlines())
                   if row["event"].startswith("database_")]  # fmt: skip
    assert transitions == ["database_unavailable", "database_recovered"]
    assert str(cluster.home) not in output and "Traceback" not in output


class Refused:
    """Stands for jobs.renew while the database is away."""

    def __init__(self, failures):
        self.failures, self.calls = failures, 0

    def __call__(self, *args):
        self.calls += 1
        if self.calls <= self.failures:
            raise DatabaseProblem("down")
        return True


def test_the_heartbeat_survives_a_database_interruption(monkeypatch):
    renew = Refused(failures=1)
    monkeypatch.setattr(jobs, "renew", renew)
    claim = jobs.Claim("x", "scan", "p", None, None, 1, "o", None)
    with worker_module._Heartbeat(None, claim, 0.6) as beat:
        time.sleep(0.9)
        assert renew.calls >= 3 and not beat.lost


def test_a_lease_that_cannot_be_renewed_in_time_counts_as_lost(monkeypatch):
    monkeypatch.setattr(jobs, "renew", Refused(failures=1000))
    claim = jobs.Claim("x", "scan", "p", None, None, 1, "o", None)
    with worker_module._Heartbeat(None, claim, 0.3) as beat:
        assert not beat.lost
        time.sleep(0.5)
        assert beat.lost


@pytest.mark.parametrize("held", ["database", "file"])
def test_either_heavy_lock_alone_keeps_a_second_model_run_away(setup, monkeypatch, held):
    """The database lock covers workers. The file lock also covers the command line on SQLite."""
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama()
    if held == "database":
        with open_checkpoints(setup.database) as other:
            assert other.try_lock(_RUN)
            assert setup.worker(server).run_once()
    else:
        with review_store.file_lock(review_store.HEAVY_LOCK, wait=0, busy="held")():
            assert setup.worker(server).run_once()
    row = job(setup, queued["id"])
    assert (row["wait_reason"], row["attempts"]) == ("another_investigation_running", 0)
    assert server.chats == []


# Retries, waiting and finished cases


def test_a_broken_model_server_waits_and_uses_no_attempt(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama()

    def broken(endpoint, payload, *, timeout):
        if endpoint == "/api/ps":
            raise ConnectionResetError
        return server(endpoint, payload, timeout=timeout)

    assert setup.worker(broken).run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["wait_reason"], row["attempts"]) == (
        "waiting", "model_server_unavailable", 0,
    )  # fmt: skip


def test_an_unexpected_error_before_the_attempt_ends_after_two_runs(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    worker = setup.worker()

    def broken():
        raise RuntimeError("private")

    worker._model = broken
    runs = 0
    while runs < 6 and worker.run_once():
        runs += 1
        due_now(setup.database, queued["id"])
    row = job(setup, queued["id"])
    assert (runs, row["state"], row["attempts"], row["last_error"]) == (
        2, "failed", 2, "internal_error",
    )  # fmt: skip


def test_a_crash_after_the_case_is_complete_still_finishes_the_job(setup, monkeypatch):
    """The process dies on its last attempt, after the case is saved and before the job is."""
    queued = queue_scan_and_alert(setup, monkeypatch)
    admin(setup.database, "UPDATE tainttrace.jobs SET attempts = 1, last_error = 'lease_expired' "
                          "WHERE id = %s", queued["id"])  # fmt: skip

    def dies(*args, **kwargs):
        raise KeyboardInterrupt

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(jobs, "finish", dies)
        with pytest.raises(KeyboardInterrupt):
            setup.worker().run_once()
    expire(setup.database, queued["id"])
    setup.worker().run_once()
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("done", 2, None)


def test_a_saved_reply_is_used_while_the_model_server_is_away(setup, monkeypatch):
    queued = queue_scan_and_alert(setup, monkeypatch)
    server = Ollama()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(review_steps(), "_check", broken_check)
        assert setup.worker(server).run_once()
    assert (len(server.chats), job(setup, queued["id"])["state"]) == (1, "queued")
    due_now(setup.database, queued["id"])
    server.changes["down"] = True
    assert setup.worker(server).run_once()
    assert (len(server.chats), job(setup, queued["id"])["state"]) == (1, "done")


def review_steps():
    from tainttrace.method_review import MethodReviewWorkflow

    return MethodReviewWorkflow


def broken_check(self, state):
    raise RuntimeError("private")


@pytest.mark.parametrize("closed", [False, True])
def test_an_existing_investigation_cannot_be_started_again(setup, monkeypatch, closed):
    from test_method_review import decision

    queued = queue_scan_and_alert(setup, monkeypatch)
    key = str(queued["investigation_id"])
    assert setup.worker().run_once()
    server = Ollama()
    with open_database_review(
        setup.repository, database=setup.database, project=setup.project.database_key,
        model=LocalModel(server, lambda: ROOM),
    ) as flow:  # fmt: skip
        if closed:
            flow.submit(key, decision())
        before = flow.get(key)
        with pytest.raises(ReviewConflict, match="already exists"):
            flow.start(setup.alert, scan_binding=setup.binding, investigation_id=key)
        assert flow.get(key) == before and flow.problem(key) is None
    assert server.chats == []


def test_the_model_is_not_freed_while_another_review_uses_it(setup, monkeypatch):
    """Low memory frees other models, but never during another investigation."""
    queue_scan_and_alert(setup, monkeypatch)
    server = Ollama(loaded=["another-model"])
    with review_store.file_lock(review_store.HEAVY_LOCK, wait=0, busy="held")():
        assert setup.worker(server, memory=4 * 1024**3).run_once()
    assert server.freed == []


# Stopping


def test_ctrl_c_finishes_the_current_job_and_then_stops(setup, monkeypatch, capfd):
    queued = queue_scan_and_alert(setup, monkeypatch)
    second, _ = jobs.enqueue_project_job(setup.engine, setup.project.database_key, "scan", None)
    model = Slow(1.5)
    monkeypatch.setattr(cli, "load", lambda path: config_for(setup.project))
    monkeypatch.setattr(cli, "current_database", lambda: setup.database)
    monkeypatch.setattr(worker_module, "LocalModel", lambda: LocalModel(model, lambda: ROOM))

    def press_ctrl_c():
        deadline = time.monotonic() + 30
        while not model.loaded and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.3)  # The model is answering now.
        _thread.interrupt_main()

    threading.Thread(target=press_ctrl_c, daemon=True).start()
    with service_logging("worker", json_lines=False):
        assert cli.work(None) == 0
    row = job(setup, queued["id"])
    assert (row["state"], row["attempts"]) == ("done", 1)
    assert job(setup, second["id"])["state"] == "queued"  # It did not start another job.
    assert "worker service_stopping outcome=draining" in capfd.readouterr().err


@pytest.mark.parametrize(
    "problem, advice",
    [
        ("The database schema (0002) does not fit this version of TaintTrace. Use `db migrate`.",
         "db migrate"),
        ("The private database on port 54329 did not accept the connection. Use `db start`.",
         "db start"),
    ],
)  # fmt: skip
def test_the_command_line_names_the_right_database_command(monkeypatch, capsys, problem, advice):
    def refused(path):
        raise DatabaseProblem(problem, action=advice)

    monkeypatch.setattr(cli, "work", refused)
    assert cli.main(["worker"]) == 1
    text = capsys.readouterr().err
    assert f"action={advice}" in text
    assert problem not in text
    assert ("db start" in text) == (advice == "db start")
