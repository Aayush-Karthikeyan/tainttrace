"""Copying checkpoints into tables: crashes, repeats, damage, rebuilding and project isolation."""

import json
from subprocess import PIPE, Popen, run
from sys import executable
from uuid import uuid4

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import sqlalchemy as sa
from test_method_evidence import make
from test_method_review import BODY, ROOM, Ollama, decision

from tainttrace.app import store
from tainttrace.app.cluster import ADMIN, APP, OWNER, DatabaseProblem
from tainttrace.app.records import RecordConflict, RecordCopier, scan_id, status
from tainttrace.app.schema import upgrade
from tainttrace.app.store import open_database_review
from tainttrace.local_model import LocalModel
from tainttrace.review import ReviewConflict, ReviewRecord
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, _finding_hash, snapshot_digest

FACTS = {
    "scans": "id, project_key, snapshot_sha256, source, scanner_version, finding_hashes::text",
    "findings": "id, scan_id, project_key, engine_finding_id, rule_id, path, start_line, "
    "end_line, severity, message, finding::text",
    "investigations": "id, finding_id, project_key, status, disposition, revision, "
    "recommendation, support, guard_reason, gap_count, model, model_digest, prompt_sha256, "
    "engine_version, record::text, checkpoint_id, created_at, updated_at",
    "review_events": "*",
}


@pytest.fixture
def case(tmp_path, database):
    """One project with a scripted model and a way to open it again, like a new program."""

    class Case:
        def __init__(self):
            self.repository, self.alert = make(tmp_path, BODY)
            self.server, self.database = Ollama(), database

        def open(self, **options):
            options.setdefault("model", LocalModel(self.server, lambda: ROOM))
            return open_database_review(self.repository, database=self.database, **options)

        def start(self, **options):
            with self.open() as service:
                return service.start(self.alert, **options).investigation.investigation_id

    return Case()


def rows(database, key=None):
    """Every stored fact, or the facts of one case."""
    found = {}
    with database.connect(ADMIN) as admin:
        for table, columns in FACTS.items():
            where = ""
            if key and table in ("investigations", "review_events"):
                column = "id" if table == "investigations" else "investigation_id"
                where = f"WHERE {column} = '{key}'"
            query = f"SELECT {columns} FROM tainttrace.{table} {where} ORDER BY 1, 2"
            found[table] = admin.execute(query).fetchall()
    return found


def damage(database, *statements):
    """Change stored data as an administrator, which the application can never do."""
    with database.connect(ADMIN) as admin:
        admin.execute("SET session_replication_role = replica")
        for statement in statements:
            assert admin.execute(statement).rowcount != 0, statement


# What is stored


def test_every_fact_of_a_review_is_stored(case):
    key = case.start()
    with case.open() as service:
        record = service.submit(
            key, decision("retain").model_copy(update={"reviewer": "Sam", "request_id": "r1"})
        )
        project = service.project
    stored = rows(case.database, key)
    ((_, finding, owner, state, disposition, revision, *rest),) = stored["investigations"]
    recommendation, support, guard, gaps, model, digest, prompt = rest[:7]
    trace = record.investigation
    event = trace.model_history[0]
    assert (owner, state, disposition, revision) == (project, "retained", "RETAINED", 1)
    assert (recommendation, support) == ("TRUE_POSITIVE", "proposal_requires_review")
    assert (guard, gaps) == (record.guard.reason, 0)
    assert (model, digest, prompt) == (event.model, event.digest, event.prompt_sha256)
    assert ReviewRecord.model_validate(json.loads(rest[8])) == record
    assert trace.citation_checks and trace.evidence and record.snapshot_sha256
    ((_, number, request, action, rationale, reviewer, outcome, _),) = stored["review_events"]
    assert (number, request, action, outcome) == (0, "r1", "retain", "retained")
    assert (rationale, reviewer) == ("Read the source.", "Sam")
    assert str(finding) in {str(row[0]) for row in stored["findings"]}


def test_the_stored_status_is_always_the_next_step_of_the_workflow(case):
    seen = []
    with case.open() as service:

        class Watching(LocalModel):
            def recommend(self, context):
                seen.append(rows(case.database, service_key[0])["investigations"][0][3])
                return super().recommend(context)

        service._model = Watching(case.server, lambda: ROOM)
        service_key = []
        service.start(case.alert, progress=lambda key, step: service_key.append(key) or None)
        key = service_key[0]
        history = list(service._graph.get_state_history({"configurable": {"thread_id": key}}))
        for state in history:
            if "record" in state.values:
                assert (state.next[0],) == (
                    status(state.values["record"], state.values["collected"]),
                )
        assert rows(case.database, key)["investigations"][0][3] == "await_review"
    assert seen == ["recommend"]  # The table is current while the model is still working.


def test_a_scan_is_stored_once_and_keeps_its_binding(case):
    snapshot = snapshot_digest(case.repository)
    binding = ScanBinding(snapshot_sha256=snapshot, finding_hashes=(_finding_hash(case.alert),))
    other = case.alert.model_copy(update={"rule_id": "second"})
    report = ScanReport(
        findings=(case.alert, other), scanner_version="1.190.0", scanned_paths=("Case.java",)
    )
    with case.open() as service:
        service.record_scan(report, binding)
        service.record_scan(report, binding)
        record = service.start(case.alert, scan_binding=binding)
        scan = scan_id(service.project, snapshot, "local", list(binding.finding_hashes))
    stored = rows(case.database)
    (row,) = [row for row in stored["scans"] if str(row[0]) == scan]
    assert row[2:] == (snapshot, "local", "1.190.0", json.dumps(list(binding.finding_hashes)))
    assert len([row for row in stored["findings"] if str(row[1]) == scan]) == 2
    assert record.scan_binding == binding


def test_unusual_model_text_is_stored_and_unusual_decisions_are_refused(case):
    case.server.changes["explanation"] = "null \0 and \u202e and \U0001f600"
    key = case.start()
    with case.open() as service:
        assert service.problem(key) is None
        assert "\0" in service.get(key).investigation.proposed_verdict.explanation
        with pytest.raises(ReviewConflict, match="null character"):
            service.submit(key, decision(rationale="a\0b"))
        assert service.submit(key, decision()).disposition == "RETAINED"


# Restarts and interruptions


def test_a_review_survives_a_database_restart(case, cluster):
    key = case.start(pause_after="recommend")
    before = rows(case.database)
    cluster.stop()
    assert not cluster.running()
    with pytest.raises(DatabaseProblem, match="did not accept"), case.open():
        pass
    cluster.start()
    assert rows(case.database) == before
    with case.open() as service:
        assert service.resume(key).guard is not None
        assert service.submit(key, decision()).disposition == "RETAINED"
    assert len(case.server.chats) == 1


CRASH = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[5])
from test_method_review import decision
from tainttrace.app.cluster import Database
from tainttrace.app.records import RecordCopier
from tainttrace.app.store import open_database_review
from tainttrace.evidence import RepositoryEvidence
home, port, name = sys.argv[2].split("|")
with open_database_review(RepositoryEvidence(Path(sys.argv[1])),
                          database=Database(Path(home), int(port), name)) as service:
    if sys.argv[4] == "before":
        RecordCopier.copy_before = RecordCopier.copy
        def copy(self, key):
            if self._snapshot(key).events:
                os._exit(9)
            return self.copy_before(key)
        RecordCopier.copy = copy
    else:
        add = RecordCopier._add_events
        def add_then_stop(connection, events):
            add(connection, events)
            if events:
                os._exit(9)
        RecordCopier._add_events = staticmethod(add_then_stop)
    service.submit(sys.argv[3], decision("dismiss"))
"""


@pytest.mark.parametrize("moment", ["before", "inside"])
def test_a_process_killed_during_the_copy_is_caught_up(case, tmp_path, request, moment):
    """The decision is in the checkpoint. The program dies before or inside the row transaction."""
    key = case.start()
    place = f"{case.database.home}|{case.database.port}|{case.database.name}"
    result = run(
        [executable, "-c", CRASH, str(tmp_path / "repo"), place, key, moment,
         str(request.path.parent)],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert result.returncode == 9, result.stderr
    behind = rows(case.database, key)
    assert behind["investigations"][0][4] == "PENDING" and behind["review_events"] == []
    with case.open() as service:  # Opening the project copies the finished decision.
        after = rows(case.database, key)
        assert after["investigations"][0][4] == "DISMISSED" and len(after["review_events"]) == 1
        repeated = service.submit(key, decision("dismiss"))
        assert len(repeated.human_history) == 1
    assert rows(case.database, key) == after and len(case.server.chats) == 1


def test_a_failed_row_transaction_keeps_the_decision_and_can_be_repeated(case, monkeypatch):
    key = case.start()
    before = rows(case.database, key)

    def fail(connection, events):
        raise sa.exc.OperationalError("INSERT", {}, Exception("disk full"))

    with case.open() as service:
        with monkeypatch.context() as patch:
            patch.setattr(RecordCopier, "_add_events", staticmethod(fail))
            with pytest.raises(DatabaseProblem, match="rows are behind"):
                service.submit(key, decision())
        assert rows(case.database, key) == before  # Nothing was written in part.
        assert service.submit(key, decision()).disposition == "RETAINED"
    assert len(rows(case.database, key)["review_events"]) == 1


def test_a_failed_copy_does_not_stop_the_model_step(case, monkeypatch):
    copy = RecordCopier.copy
    failures = iter([True, True, True])

    def unreliable(self, key):
        if next(failures, False):
            raise sa.exc.OperationalError("INSERT", {}, Exception("busy"))
        return copy(self, key)

    monkeypatch.setattr(RecordCopier, "copy", unreliable)
    key = case.start()
    assert rows(case.database, key)["investigations"][0][3] == "await_review"
    assert len(case.server.chats) == 1


def test_a_process_that_loses_its_connection_cannot_continue(case):
    """Its lock is gone, so another process may take over. It must not write anything more."""

    class Cut(LocalModel):
        def recommend(self, context):
            with case.database.connect(ADMIN, autocommit=True) as admin:
                admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE usename = %s AND datname = current_database()",
                    (APP,),
                )
            return super().recommend(context)

    keys = []
    with pytest.raises(DatabaseProblem, match="stopped the operation"):
        with case.open(model=Cut(case.server, lambda: ROOM)) as service:
            service.start(case.alert, progress=lambda key, step: keys.append(key))
    with case.open() as service:
        assert service.next_step(keys[0]) == "recommend"
        assert service.resume(keys[0]).guard.reason == "proposal_requires_review"


# Decisions from separate processes


DECIDE = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[5])
from test_method_review import decision
from tainttrace.app.cluster import Database
from tainttrace.app.store import open_database_review
from tainttrace.evidence import RepositoryEvidence
from tainttrace import review
from tainttrace.review import ReviewConflict
verify = review.verify_source
def slow(*arguments):  # Without a lock, both processes would now act on the same revision.
    time.sleep(1)
    verify(*arguments)
review.verify_source = slow
home, port, name = sys.argv[2].split("|")
with open_database_review(RepositoryEvidence(Path(sys.argv[1])),
                          database=Database(Path(home), int(port), name)) as service:
    print("ready", flush=True)
    sys.stdin.readline()
    try:
        print(service.submit(sys.argv[3], decision(sys.argv[4], request_id=sys.argv[4])).disposition)
    except ReviewConflict as error:
        print("conflict", error)
"""


def test_two_processes_deciding_at_once_give_one_success(case, tmp_path, request):
    key = case.start()
    place = f"{case.database.home}|{case.database.port}|{case.database.name}"
    processes = [
        Popen(
            [executable, "-c", DECIDE, str(tmp_path / "repo"), place, key, action,
             str(request.path.parent)],
            stdin=PIPE, stdout=PIPE, stderr=PIPE, text=True,
        )
        for action in ("retain", "dismiss")
    ]  # fmt: skip
    for process in processes:
        assert process.stdout.readline() == "ready\n", process.stderr.read()
    for process in processes:
        process.stdin.write("\n")
        process.stdin.flush()
    answers = [process.communicate(timeout=60)[0].strip() for process in processes]
    assert sum("closed or its revision" in answer for answer in answers) == 1, answers
    assert sum(answer in ("RETAINED", "DISMISSED") for answer in answers) == 1, answers
    assert len(rows(case.database, key)["review_events"]) == 1
    with case.open() as service:
        assert service.problem(key) is None and len(service.get(key).human_history) == 1


def test_a_case_being_changed_elsewhere_is_not_decided(case, monkeypatch):
    key = case.start()
    monkeypatch.setattr(store, "_WAIT_SECONDS", 0.2)
    with case.open() as first, case.open() as second:
        with first._case(key), pytest.raises(ReviewConflict, match="Another process"):
            second.submit(key, decision())
        assert second.submit(key, decision()).disposition == "RETAINED"


# Damage


CHANGES = {
    "a changed reason": "UPDATE tainttrace.review_events SET rationale = 'other' "
    "WHERE investigation_id = '{key}'",
    "a missing decision": "DELETE FROM tainttrace.review_events WHERE investigation_id = '{key}'",
    "an invented decision": "INSERT INTO tainttrace.review_events VALUES "
    "('{key}', 7, 'x', 'dismiss', 'r', NULL, 'dismissed', now())",
    "a changed result": "UPDATE tainttrace.investigations SET disposition = 'DISMISSED' "
    "WHERE id = '{key}'",
    "a changed record": "UPDATE tainttrace.investigations SET record = '{{}}' WHERE id = '{key}'",
    "a changed model": "UPDATE tainttrace.investigations SET model_digest = 'x' WHERE id = '{key}'",
    "an unknown checkpoint": "UPDATE tainttrace.investigations SET checkpoint_id = 'x' "
    "WHERE id = '{key}'",
    "a changed alert": "UPDATE tainttrace.findings SET message = 'other' WHERE id = "
    "(SELECT finding_id FROM tainttrace.investigations WHERE id = '{key}')",
    "a changed scan": "UPDATE tainttrace.scans SET snapshot_sha256 = repeat('0', 64) WHERE id = "
    "(SELECT scan_id FROM tainttrace.findings JOIN tainttrace.investigations i "
    "ON i.finding_id = findings.id WHERE i.id = '{key}')",
    "a removed newest checkpoint": "DELETE FROM langgraph.checkpoints WHERE thread_id = '{key}' "
    "AND checkpoint_id = (SELECT max(checkpoint_id) FROM langgraph.checkpoints "
    "WHERE thread_id = '{key}')",
    "missing checkpoints": "DELETE FROM langgraph.checkpoints WHERE thread_id = '{key}'",
    "an unreadable checkpoint": "UPDATE langgraph.checkpoint_blobs SET blob = '\\x00c1ff' "
    "WHERE thread_id = '{key}' AND channel = 'record'",
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_damaged_case_is_blocked_and_never_repaired_silently(case, change):
    with case.open() as service:
        key = service.start(case.alert).investigation.investigation_id
        service.submit(key, decision("defer"))
    healthy = case.start()  # A second case for the same alert.
    if change in ("a changed alert", "a changed scan"):
        healthy = None  # Both cases belong to this alert.
    damage(case.database, CHANGES[change].format(key=key))
    before = rows(case.database)
    with case.open() as service:
        assert "blocked" in service.problem(key)
        for attempt in (
            lambda: service.submit(key, decision("dismiss", revision=1, request_id="two")),
            lambda: service.resume(key),
        ):
            with pytest.raises(RecordConflict, match="blocked"):
                attempt()
        assert rows(case.database) == before
        _, blocked = service._copier.verify()
        assert key in blocked
        if healthy:
            assert healthy not in blocked and service.problem(healthy) is None
            assert service.submit(healthy, decision()).disposition == "RETAINED"


# Rebuilding


def test_all_rows_can_be_rebuilt_from_checkpoints_alone(empty_database, case):
    upgrade(empty_database)
    case.database = empty_database
    keys = [case.start(pause_after="collect_evidence"), case.start(), case.start()]
    with case.open() as service:
        service.submit(keys[1], decision("defer"))
        service.submit(keys[1], decision("dismiss", revision=1, request_id="two"))
    before = rows(empty_database)
    assert len(before["investigations"]) == 3 and len(before["review_events"]) == 2
    with empty_database.connect(ADMIN) as admin:
        admin.execute("ALTER TABLE tainttrace.scans DISABLE TRIGGER USER")
        admin.execute("ALTER TABLE tainttrace.findings DISABLE TRIGGER USER")
        admin.execute("ALTER TABLE tainttrace.review_events DISABLE TRIGGER USER")
        admin.execute("TRUNCATE tainttrace.scans CASCADE")
        for table in ("scans", "findings", "review_events"):
            admin.execute(f"ALTER TABLE tainttrace.{table} ENABLE TRIGGER USER")
    assert not any(rows(empty_database).values())
    with case.open() as service:
        assert rows(empty_database) == before
        assert service._copier.catch_up() == {} and service._copier.verify() == (3, {})
    assert rows(empty_database) == before and len(case.server.chats) == 2


# Projects


def test_a_case_of_another_project_does_not_exist_here(case, tmp_path):
    key = case.start()
    (tmp_path / "second").mkdir()
    other, alert = make(tmp_path / "second", BODY)  # The same source in another folder.
    with open_database_review(other, database=case.database) as service, case.open() as mine:
        assert service.project != mine.project
        assert service.records() == [] and service.case_ids() == []
        for attempt in (
            lambda: service.get(key),
            lambda: service.next_step(key),
            lambda: service.problem(key),
            lambda: service.resume(key),
            lambda: service.submit(key, decision("dismiss")),
        ):
            with pytest.raises(KeyError):
                attempt()
        with pytest.raises(KeyError):
            service.get(str(uuid4()))
        assert [r.investigation.investigation_id for r in mine.records()] == [key]
        assert mine.get(key).human_history == ()


def test_an_interrupted_first_step_leaves_nothing_behind(case, monkeypatch):
    def stop(*arguments):
        raise KeyboardInterrupt

    with case.open() as service:
        monkeypatch.setattr(service._copier, "copy", stop)
        with pytest.raises(KeyboardInterrupt):
            service.start(case.alert)
    with case.open() as service:
        assert all(service.problem(key) is None for key in service.case_ids())
        assert not case.server.chats


def test_the_owner_role_is_not_used_by_the_review(case):
    with case.open() as service, case.database.connect(ADMIN) as admin:
        users = admin.execute(
            "SELECT DISTINCT usename FROM pg_stat_activity WHERE datname = current_database() "
            "AND application_name = 'tainttrace' AND pid <> pg_backend_pid()"
        ).fetchall()
        assert service.records() == [] and users == [(APP,)] and OWNER != APP
