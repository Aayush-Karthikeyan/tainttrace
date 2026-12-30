import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from subprocess import run
from sys import executable

import pytest
from test_method_evidence import LINE, RULE, make

from tainttrace import baseline, local_model, phase3, review_cli, verdict
from tainttrace.local_model import LocalModel
from tainttrace.method_evidence import collect_methods, model_context, review_methods
from tainttrace.method_review import MethodReviewWorkflow
from tainttrace.project_check import check_project
from tainttrace.review import ReviewConflict, ReviewRecord, ReviewSubmission, ReviewWorkflow
from tainttrace.review_store import open_method_review
from tainttrace.semgrep import ScanReport

BODY = 'String sql = "a" + value;'
GOOD = (("E1", LINE, BODY),)
ROOM = 64 * 1024**3  # Free memory for the scripted server. Unknown memory refuses the model.


class Ollama:
    """A scripted local server. It counts real questions to the model."""

    def __init__(self, answer="TRUE_POSITIVE", citations=GOOD, **changes):
        self.answer, self.citations, self.changes = answer, citations, changes
        self.chats, self.loaded, self.freed = [], set(changes.get("loaded", ())), []

    def __call__(self, endpoint, payload, *, timeout):
        if self.changes.get("down"):
            raise ConnectionRefusedError
        if endpoint == "/api/tags":
            digest = self.changes.get("digest", local_model.DIGEST)
            name = self.changes.get("installed", local_model.NAME)
            return {"models": [{"name": name, "digest": digest}]}
        if endpoint == "/api/ps":
            return {"models": [{"name": name} for name in self.loaded]}
        if endpoint == "/api/generate":
            if payload.get("keep_alive") == 0:
                self.loaded.discard(payload["model"])
                self.freed.append(payload["model"])
            else:
                self.loaded.add(payload["model"])
            return {}
        self.chats.append(payload)
        if "error" in self.changes:
            raise self.changes["error"]
        content = self.changes.get("content") or json.dumps(
            {
                "kind": "propose_verdict",
                "verdict": self.answer,
                "explanation": self.changes.get("explanation", "The value is joined."),
                "citations": [
                    dict(zip(("evidence_id", "line", "quote"), item)) for item in self.citations
                ],
            }
        )
        reason = self.changes.get("done_reason", "stop")
        return {"message": {"content": content}, "done": True, "done_reason": reason}


def workflow(repository, server, memory=lambda: ROOM, **options):
    return MethodReviewWorkflow(repository, model=LocalModel(server, memory), **options)


def decision(action="retain", *, revision=0, request_id="one", rationale="Read the source."):
    return ReviewSubmission(
        request_id=request_id, revision=revision, action=action, rationale=rationale
    )


def edit(tmp_path, name="Case.java", text="class Case {}"):
    (tmp_path / "repo" / name).write_text(text, encoding="utf-8")


# One complete review


def test_supported_recommendation_waits_for_a_person_and_keeps_its_audit_trail(tmp_path):
    repository, alert = make(tmp_path, BODY)
    server, steps = Ollama(), []
    service = workflow(repository, server)
    record = service.start(alert, progress=lambda key, step: steps.append(step))
    trace = record.investigation
    key = trace.investigation_id
    assert steps == ["started", "collect_evidence", "recommend", "check_citations",
                     "validate_verdict"]  # fmt: skip
    assert (record.disposition, service.next_step(key)) == ("PENDING", "await_review")
    assert trace.termination_reason == "proposal_requires_review"
    assert trace.citation_checks[0].source.start_line == LINE
    (event,) = trace.model_history
    assert (event.model, event.digest) == (local_model.NAME, local_model.DIGEST)
    assert event.prompt_sha256 == local_model.PROMPT_SHA256 and event.outcome == "ok"
    done = service.submit(key, decision())
    assert done.disposition == "RETAINED" and service.next_step(key) is None
    assert done.investigation == trace and len(server.chats) == 1


def test_the_evaluated_request_is_sent_unchanged(tmp_path):
    repository, alert = make(tmp_path, BODY)
    evaluated, server = Ollama(), Ollama()
    setting = phase3.apply_setting(evaluated, phase3.SETTINGS["G-methods"])
    review_methods(alert, repository, snapshot_id="s", request=setting)
    context = model_context(alert, collect_methods(repository, alert))
    LocalModel(server, lambda: ROOM).recommend(context)
    assert server.chats == evaluated.chats


# Recovery


CRASH = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[5])
from test_method_review import ROOM, Ollama
from tainttrace import method_review
from tainttrace.evidence import RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.local_model import LocalModel
from tainttrace.review_store import open_method_review

def stop(*args, **kwargs):
    os._exit(9)

server = Ollama()
model = LocalModel(server, lambda: ROOM)
if sys.argv[4] == "during":
    model.recommend = stop
else:
    method_review.check_citations = stop
finding = Finding.model_validate_json(sys.argv[3])
with open_method_review(RepositoryEvidence(Path(sys.argv[1])), directory=Path(sys.argv[2]), model=model) as flow:
    flow.start(finding, progress=lambda key, step: print(key, step, flush=True))
"""


@pytest.mark.parametrize("moment, calls", [("during", 1), ("after", 0)])
def test_a_killed_process_continues_from_its_last_saved_step(tmp_path, request, moment, calls):
    repository, alert = make(tmp_path, BODY)
    store = tmp_path / "store"
    finding = alert.model_dump_json(exclude={"id"})
    tests = str(request.path.parent)
    command = [executable, "-c", CRASH, str(tmp_path / "repo"), str(store), finding, moment, tests]
    result = run(command, capture_output=True, text=True, timeout=60)
    assert result.returncode == 9, result.stderr
    key = result.stdout.split()[0]
    server = Ollama()
    with open_method_review(
        repository, directory=store, model=LocalModel(server, lambda: ROOM)
    ) as service:
        before = service.get(key).investigation
        assert service.next_step(key) == ("recommend" if calls else "check_citations")
        assert before.evidence and bool(before.proposed_verdict) == (moment == "after")
        record = service.resume(key)
        assert len(server.chats) == calls  # A saved reply is not asked for again.
        assert record.investigation.evidence == before.evidence
        assert record.investigation.termination_reason == "proposal_requires_review"
        assert service.resume(key) == record and len(server.chats) == calls
        assert service.submit(key, decision("dismiss")).disposition == "DISMISSED"
        assert [item.disposition for item in service.records()] == ["DISMISSED"]


class Stopped(BaseException):
    """The process is gone. No handler of the application may catch it."""


@contextmanager
def stop_after(service, monkeypatch, writes):
    """The store saves this many more times. At the next write the process ends."""
    saver, left = service._graph.checkpointer, [writes]

    def limited(write):
        def save(*args, **options):
            if not left[0]:
                raise Stopped
            left[0] -= 1
            return write(*args, **options)

        return save

    with monkeypatch.context() as patch:
        patch.setattr(saver, "put", limited(saver.put))
        patch.setattr(saver, "put_writes", limited(saver.put_writes))
        yield


@pytest.mark.parametrize("writes", range(2, 12))
def test_a_run_that_stops_after_any_write_can_be_finished(tmp_path, monkeypatch, writes):
    """The result of a step and its checkpoint are two writes. A crash can fall between them."""
    repository, alert = make(tmp_path, BODY)
    server, started = Ollama(), []
    service = workflow(repository, server)
    with stop_after(service, monkeypatch, writes), pytest.raises(Stopped):
        service.start(alert, progress=lambda key, step: started.append(key))
    key, asked = started[0], len(server.chats)
    before, step = service.get(key), service.next_step(key)
    assert before.disposition == "PENDING" and step is not None  # An open case always has a step.
    if step != "await_review":
        with pytest.raises(ReviewConflict, match="not finished"):
            service.submit(key, decision("dismiss"))
        assert len(server.chats) == asked and service.get(key) == before  # Nothing ran.
    record = service.resume(key)
    assert service.next_step(key) == "await_review" and record.guard is not None
    assert len(server.chats) == asked + (not before.investigation.model_history)
    done = service.submit(key, decision("dismiss"))
    assert (done.disposition, len(done.human_history)) == ("DISMISSED", 1)
    assert service.next_step(key) is None


@pytest.mark.parametrize("action", ["retain", "dismiss", "defer"])
def test_a_decision_is_saved_completely_or_not_at_all(tmp_path, monkeypatch, action):
    """The tables show the checkpoint alone, so a decision without its checkpoint would be hidden."""
    repository, alert = make(tmp_path, BODY)
    service, finished = workflow(repository, Ollama()), False
    for writes in range(9):
        key = service.start(alert).investigation.investigation_id
        with suppress(Stopped), stop_after(service, monkeypatch, writes):
            service.submit(key, decision(action))
            finished = True
        place = {"configurable": {"thread_id": key, "checkpoint_ns": ""}}
        checkpoint = service._graph.checkpointer.get_tuple(place).checkpoint
        assert checkpoint["channel_values"]["record"] == service.get(key).model_dump(mode="json")
        assert finished <= len(service.get(key).human_history) <= 1
        for _ in range(2):  # The same request is safe to repeat and is recorded once.
            again = service.submit(key, decision(action))
            assert [event.submission for event in again.human_history] == [decision(action)]
        assert (service.next_step(key) is None) == (action != "defer")
        if finished:
            return
    pytest.fail("The decision never finished.")


def test_a_decision_that_the_store_lost_is_not_confirmed(tmp_path, monkeypatch):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    key = service.start(alert).investigation.investigation_id
    with monkeypatch.context() as patch:
        patch.setattr(service._graph.checkpointer, "put", lambda config, *saved: config)
        with pytest.raises(ReviewConflict, match="was not saved"):
            service.submit(key, decision("dismiss"))
    assert service.get(key).disposition == "PENDING"
    assert service.submit(key, decision("dismiss")).disposition == "DISMISSED"


def test_a_decision_never_starts_an_unfinished_model_call(tmp_path):
    repository, alert = make(tmp_path, BODY)
    server = Ollama()
    service = workflow(repository, server)
    record = service.start(alert, pause_after="collect_evidence")
    key = record.investigation.investigation_id
    with pytest.raises(ReviewConflict, match="not finished"):
        service.submit(key, decision("dismiss"))
    assert not server.chats and service.next_step(key) == "recommend"
    assert service.resume(key, pause_after="recommend").guard is None
    server.changes["down"] = True  # The remaining steps do not need the server.
    assert service.resume(key).guard.reason == "proposal_requires_review"


def test_only_one_investigation_runs_at_a_time(tmp_path):
    repository, alert = make(tmp_path, BODY)
    store = tmp_path / "store"
    with open_method_review(repository, directory=store) as other:

        class Busy(Ollama):
            def __call__(self, endpoint, payload, *, timeout):
                if endpoint == "/api/chat":
                    with pytest.raises(ReviewConflict, match="running"):
                        other.start(alert)
                return super().__call__(endpoint, payload, timeout=timeout)

        with open_method_review(
            repository, directory=store, model=LocalModel(Busy(), lambda: ROOM)
        ) as service:
            service.start(alert)
            assert len(service.records()) == 1


# Missing models and unusable replies


@pytest.mark.parametrize(
    "changes, memory, reason",
    [
        ({"down": True}, 64, "model_server_unavailable"),
        ({"installed": "qwen2.5:7b"}, 64, "model_missing"),
        ({"digest": "0" * 64}, 64, "model_changed"),
        ({"loaded": ["other"]}, 4, "insufficient_memory"),
        ({}, 15.9, "insufficient_memory"),
        ({}, None, "memory_unknown"),
        ({"loaded": [local_model.NAME]}, None, "memory_unknown"),
    ],
)
def test_an_unusable_model_is_not_asked_and_the_alert_stays_open(tmp_path, changes, memory, reason):
    repository, alert = make(tmp_path, BODY)
    server = Ollama(**changes)
    service = workflow(repository, server, lambda: memory and int(memory * 1024**3))
    record = service.start(alert)
    trace = record.investigation
    assert not server.chats and trace.proposed_verdict is None
    assert trace.errors == (reason,) and record.guard.reason == reason
    assert trace.evidence and record.disposition == "PENDING"
    assert service.submit(trace.investigation_id, decision()).disposition == "RETAINED"


def test_unknown_memory_frees_no_other_model_and_loads_nothing():
    server = Ollama(loaded=["other"])
    assert LocalModel(server, lambda: None).capacity() == "memory_unknown"
    assert (server.loaded, server.freed, server.chats) == ({"other"}, [], [])


def test_memory_that_becomes_unknown_while_models_are_freed_refuses_the_model():
    server, readings = Ollama(loaded=["other"]), iter((4 * 1024**3, None))
    assert LocalModel(server, lambda: next(readings)).capacity() == "memory_unknown"


def test_exactly_the_evaluated_amount_of_memory_is_enough():
    assert local_model.FREE_MEMORY_NEEDED == 16 * 1024**3
    assert LocalModel(Ollama(), lambda: 16 * 1024**3).capacity() is None
    assert LocalModel(Ollama(), lambda: 16 * 1024**3 - 1).capacity() == "insufficient_memory"


def test_only_windows_can_report_the_memory_of_the_computer(monkeypatch):
    monkeypatch.setattr(local_model.sys, "platform", "linux")
    assert local_model.free_memory() is None  # The number of a virtual machine is never used.


def test_other_models_are_freed_only_when_memory_is_short(tmp_path):
    repository, alert = make(tmp_path, BODY)
    roomy, tight = Ollama(loaded=["other"]), Ollama(loaded=["other"])
    workflow(repository, roomy).start(alert)
    free = iter((4, 20))
    record = workflow(repository, tight, lambda: next(free) * 1024**3).start(alert)
    assert roomy.freed == [] and tight.freed == ["other"]
    assert record.investigation.model_history[0].outcome == "ok"


@pytest.mark.parametrize(
    "changes, reason",
    [
        ({"content": "not json"}, "invalid_model_response"),
        ({"content": '{"kind": "propose_verdict", "verdict": "SAFE"}'}, "invalid_model_response"),
        ({"done_reason": "length"}, "output_limit"),
        ({"error": TimeoutError()}, "model_timeout"),
        ({"error": baseline.LocalResponseError("HTTP 500")}, "model_failure"),
    ],
)
def test_an_unusable_reply_reaches_review_without_a_recommendation(tmp_path, changes, reason):
    repository, alert = make(tmp_path, BODY)
    server = Ollama(**changes)
    record = workflow(repository, server).start(alert)
    assert len(server.chats) == 1  # It is recorded and not retried.
    assert record.investigation.proposed_verdict is None
    assert record.investigation.termination_reason == record.guard.reason == reason
    assert record.disposition == "PENDING"


# Changed source


def test_source_changed_before_the_model_stops_without_asking_it(tmp_path):
    repository, alert = make(tmp_path, BODY)
    server = Ollama()
    service = workflow(repository, server)
    key = service.start(alert, pause_after="collect_evidence").investigation.investigation_id
    edit(tmp_path, "Added.java", "class Added {}")
    record = service.resume(key)
    assert not server.chats
    assert record.investigation.termination_reason == "source_integrity"
    assert not service.source_is_current(record)


def test_source_changed_after_the_reply_is_never_supported(tmp_path):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    key = service.start(alert, pause_after="recommend").investigation.investigation_id
    edit(tmp_path)
    record = service.resume(key)
    assert record.investigation.termination_reason == "source_integrity"
    assert record.investigation.citation_checks == ()
    assert record.guard.verdict == "NEEDS_REVIEW" and record.disposition == "PENDING"


def test_source_changed_before_a_decision_rejects_it_and_records_the_attempt(tmp_path):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    key = service.start(alert).investigation.investigation_id
    original = (tmp_path / "repo" / "Case.java").read_bytes()
    edit(tmp_path)
    after = service.submit(key, decision("dismiss"))
    assert after.disposition == "PENDING"
    assert after.human_history[0].outcome == "source_unverified"
    (tmp_path / "repo" / "Case.java").write_bytes(original)
    final = service.submit(key, decision(revision=1, request_id="two"))
    assert [event.outcome for event in final.human_history] == ["source_unverified", "retained"]


# Decisions


def test_repeated_outdated_and_late_decisions(tmp_path):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    key = service.start(alert).investigation.investigation_id
    first = service.submit(key, decision("defer"))
    assert service.submit(key, decision("defer")) == first and len(first.human_history) == 1
    with pytest.raises(ReviewConflict, match="already used"):
        service.submit(key, decision("dismiss"))
    with pytest.raises(ReviewConflict, match="revision"):
        service.submit(key, decision("dismiss", request_id="two"))
    closed = service.submit(key, decision("retain", revision=1, request_id="three"))
    with pytest.raises(ReviewConflict, match="closed"):
        service.submit(key, decision("dismiss", revision=2, request_id="four"))
    assert service.get(key) == closed and closed.disposition == "RETAINED"


def test_two_decisions_at_the_same_time_give_one_success(tmp_path):
    repository, alert = make(tmp_path, BODY)
    store = tmp_path / "store"
    with open_method_review(
        repository, directory=store, model=LocalModel(Ollama(), lambda: ROOM)
    ) as service:
        key = service.start(alert).investigation.investigation_id

    def submit(action):
        with open_method_review(repository, directory=store) as service:
            try:
                return service.submit(key, decision(action, request_id=action)).disposition
            except ReviewConflict:
                return "conflict"

    with ThreadPoolExecutor(2) as pool:
        results = sorted(pool.map(submit, ("retain", "dismiss")))
    assert results in (["DISMISSED", "conflict"], ["RETAINED", "conflict"])
    with open_method_review(repository, directory=store) as service:
        assert len(service.get(key).human_history) == 1


def test_a_guard_match_still_needs_a_person(tmp_path, monkeypatch):
    query = '"select " + "1"'
    repository, alert = make(tmp_path, "", sink=f"statement.executeQuery({query});", rule=RULE)
    report = ScanReport(findings=(alert,), scanned_paths=("Case.java",), scanner_version="1.190.0")
    monkeypatch.setattr(verdict, "scan_directory", lambda root, *, timeout_seconds: report)
    _, binding = verdict.scan_for_review(tmp_path / "repo")
    server = Ollama("FALSE_POSITIVE", [("E1", alert.start.line, query)])
    service = workflow(repository, server)
    record = service.start(alert, scan_binding=binding)
    assert record.guard.verdict == record.automated_verdict == "FALSE_POSITIVE"
    assert record.disposition == "PENDING" and not record.human_history
    key = record.investigation.investigation_id
    assert "A person must still confirm." in review_cli.render(record, "await_review", current=True)
    assert service.submit(key, decision("dismiss")).disposition == "DISMISSED"
    assert ReviewWorkflow._guard_closes  # The earlier workflow is unchanged.


# Unsupported evidence


@pytest.mark.parametrize("answer", ["FALSE_POSITIVE", "TRUE_POSITIVE"])
def test_missing_code_is_kept_and_the_recommendation_is_unsupported(tmp_path, answer):
    body = "String sql = Missing.build(value);"
    repository, alert = make(tmp_path, body)
    record = workflow(repository, Ollama(answer, [("E1", LINE, body)])).start(alert)
    assert record.investigation.termination_reason == "incomplete_evidence"
    assert any("body of build" in gap for gap in record.investigation.uncertainty)
    assert record.guard.verdict == "NEEDS_REVIEW" and record.disposition == "PENDING"


def test_an_invented_quote_is_unsupported(tmp_path):
    repository, alert = make(tmp_path, BODY)
    record = workflow(repository, Ollama(citations=[("E1", LINE, "invented")])).start(alert)
    assert record.investigation.termination_reason == "quote_not_on_line"


def test_other_weaknesses_are_not_investigated(tmp_path):
    repository, alert = make(tmp_path, BODY)
    server = Ollama()
    record = workflow(repository, server).start(alert.model_copy(update={"cwe_ids": ("CWE-79",)}))
    assert record.investigation.termination_reason == "unsupported_finding" and not server.chats


# One unreadable file affects the whole project


@pytest.mark.parametrize(
    "raw, reason",
    [
        (b"class Broken { void run( }", "cannot be parsed safely"),
        (b"class Escaped { char c = '\\u0041'; }", "cannot be parsed safely"),
        ('class Latin { String s = "é"; }'.encode("latin-1"), "source index is not available"),
    ],
)
def test_one_unreadable_file_makes_an_unrelated_alert_incomplete(tmp_path, raw, reason):
    repository, alert = make(tmp_path, BODY)
    assert check_project(repository).ready and collect_methods(repository, alert).gaps == ()
    (tmp_path / "repo" / "Unrelated.java").write_bytes(raw)
    found = check_project(repository)
    assert found.unreadable == ("Unrelated.java",) and not found.ready
    server = Ollama()
    record = workflow(repository, server).start(alert)
    assert not server.chats  # Two minutes of work could not have been supported.
    assert record.investigation.termination_reason == "method_unavailable"
    assert reason in record.investigation.uncertainty[0]
    assert record.disposition == "PENDING"


# Command line


def cli(monkeypatch, capsys, server, *words):
    parser = argparse.ArgumentParser()
    review_cli.add_arguments(parser)
    code = review_cli.run(parser.parse_args(words), model=LocalModel(server, lambda: ROOM))
    output = capsys.readouterr()
    return code, output.out + output.err


def test_command_line_covers_a_whole_review(tmp_path, monkeypatch, capsys):
    _, alert = make(tmp_path, BODY, rule=RULE)
    report = ScanReport(findings=(alert,), scanned_paths=("Case.java",), scanner_version="1.190.0")
    monkeypatch.setattr(verdict, "scan_directory", lambda root, *, timeout_seconds: report)
    server = Ollama("FALSE_POSITIVE")
    place = (str(tmp_path / "repo"), "--store", str(tmp_path / "store"))

    def call(action, *words):
        return cli(monkeypatch, capsys, server, action, *place, *words)

    assert "complete method" in call("alerts")[1]
    code, text = call("start", "--alert", "1", "--pause-after", "recommend")
    assert code == 0 and "Its quotes have not been checked yet." in text
    key = text.split("Case ")[1][:8]
    code, text = call("resume", key)
    assert "AI recommendation: likely false alarm" in text and len(server.chats) == 1
    assert "This does not confirm the recommendation." in text
    assert text.index("Missing code") < text.index("Evidence") < text.index("AI recommendation")
    for word in ("confirmed", "verified vulnerability", " safe"):
        assert word not in text
    assert "Waiting for your decision" in call("list")[1]
    code, text = call("decide", key, "retain", "--reason", "User input.", "--reviewer", "Sam")
    assert code == 0 and "Kept open by Sam" in text
    code, text = call("decide", key, "dismiss", "--reason", "Changed my mind.")
    assert code == 1 and "closed" in text
    assert call("start", "--alert", "2")[0] == 1 and call("show", "nothing")[0] == 1


def test_a_missing_server_is_explained_without_naming_a_model_run(tmp_path):
    repository, alert = make(tmp_path, BODY)
    record = workflow(repository, Ollama(down=True)).start(alert)
    text = review_cli.render(record, "await_review", current=True)
    assert "Ollama is not running." in text and "open a new case" in text
    assert f"Model: {local_model.NAME}" not in text


def test_changed_source_hides_the_evidence_and_the_ai_result(tmp_path):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    record = service.start(alert)
    record = service.submit(record.investigation.investigation_id, decision("defer"))
    edit(tmp_path)
    text = review_cli.render(record, "await_review", current=service.source_is_current(record))
    assert "WARNING: the project has changed" in text and "3. Evidence" not in text
    for hidden in ("likely vulnerable", "matches source", BODY, "The value is joined."):
        assert hidden not in text
    assert "defer" in text and "Read the source." in text  # Decisions stay visible.


def test_the_view_uses_java_line_numbers(tmp_path):
    repository, alert = make(tmp_path, "/* \u2028 \x0c */ " + BODY)
    record = workflow(repository, Ollama()).start(alert)
    text = review_cli.render(record, "await_review", current=True)
    (line,) = [line for line in text.splitlines() if line.startswith("  !") and "|" in line]
    assert f"{alert.start.line} |" in line and "executeQuery" in line


def test_an_alert_with_an_uncertain_line_goes_to_a_person(tmp_path):
    repository, alert = make(tmp_path, "/* \r */ " + BODY)
    server = Ollama()
    record = workflow(repository, server).start(alert)
    trace = record.investigation
    assert (trace.termination_reason, trace.evidence, server.chats) == ("ambiguous_lines", (), [])
    assert record.guard.verdict == "NEEDS_REVIEW" and record.disposition == "PENDING"
    assert "carriage return" in review_cli.render(record, "await_review", current=True)


@pytest.mark.parametrize("closed", [False, True])
def test_an_existing_case_cannot_be_started_again(tmp_path, closed):
    repository, alert = make(tmp_path, BODY)
    service = workflow(repository, Ollama())
    key = service.start(alert).investigation.investigation_id
    if closed:
        service.submit(key, decision())
    before = service.get(key)
    with pytest.raises(ReviewConflict, match="already exists"):
        service.start(alert, investigation_id=key)
    assert service.get(key) == before


def test_source_and_model_text_cannot_control_the_terminal(tmp_path):
    assert review_cli.visible("a\x1b[2J\u202eb\u200b\tc") == "a\\u{001b}[2J\\u{202e}b\\u{200b}\tc"
    repository, alert = make(tmp_path, BODY + " // \u202e \x1b[31m")
    record = workflow(repository, Ollama(explanation="done\x1b[2J")).start(alert)
    text = review_cli.render(record, "await_review", current=True)
    assert "\x1b" not in text and "\u202e" not in text and "\\u{202e}" in text


def test_records_saved_before_this_workflow_still_load(tmp_path):
    repository, alert = make(tmp_path, BODY)
    record = workflow(repository, Ollama()).start(alert)
    saved = record.model_dump(mode="json")
    for event in saved["investigation"]["model_history"]:
        for name in set(event) - {"outcome", "context_bytes"}:
            del event[name]
    assert ReviewRecord.model_validate(saved).investigation.model_history[0].model is None
