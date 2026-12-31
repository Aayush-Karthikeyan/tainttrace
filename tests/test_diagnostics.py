"""What a log may say about a failure: its kind and the place in this program, and nothing else."""

import json
import logging
import re
import threading
import warnings
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

from tainttrace.app import cli, errors, jobs, worker
from tainttrace.app.api import ModelStatus
from tainttrace.app.cluster import DatabaseProblem
from tainttrace.app.diagnostics import MAX_PLACES, describe
from tainttrace.app.event_log import event, service_logging

SECRET = "hunter2 SELECT * FROM users D:\\private\\Case.java /srv/private"
ALLOWED = re.compile(
    r"\w+( after \w+)?( at [\w.<>]+:\d+( > [\w.<>]+:\d+){0,2})?", re.ASCII
)  # No space inside a name, no quote, no slash and no backslash.


def caught(action) -> Exception:
    with pytest.raises(Exception) as error:
        action()
    return error.value


def secret_failure() -> Exception:
    """An error from our own code. Its message, its cause and local variables hold private text."""

    def broken(name):
        private = SECRET
        try:
            raise PermissionError(13, private, private)
        except PermissionError as error:
            raise KeyError(private) from error

    class Beat:
        lost = property(lambda self: broken(SECRET))

    return caught(lambda: worker.Worker._checked(None, None, Beat()))


def test_a_failure_names_its_kind_and_place_without_any_private_text():
    text = describe(secret_failure())
    assert re.fullmatch(r"KeyError after PermissionError at app\.worker\._checked:\d+", text)
    assert ALLOWED.fullmatch(text)
    for private in ("hunter2", "SELECT", "private", "Case", "test_diagnostics", "lambda"):
        assert private not in text


def test_the_place_is_the_line_that_failed():
    error = caught(lambda: jobs.renew(None, None, 1))
    place = describe(error).rsplit(":", 1)
    last = error.__traceback__
    ours = []
    while last:
        ours.append(last.tb_lineno)
        last = last.tb_next
    assert int(place[1]) == ours[-1] and "app.jobs." in place[0]


def test_an_error_from_elsewhere_names_only_its_kind():
    assert describe(ValueError(SECRET)) == "ValueError"
    assert describe(caught(lambda: int(SECRET))) == "ValueError"


def test_an_endless_recursion_stays_one_short_line():
    def repeat(state):
        return worker.Worker._checked(None, None, state)

    class Again:
        lost = property(repeat)

    text = describe(caught(lambda: repeat(Again())))
    assert text.count(":") == MAX_PLACES and len(text) < 200 and ALLOWED.fullmatch(text)


def test_the_api_log_has_one_line_and_the_answer_does_not_repeat_it(capfd):
    with service_logging("api", json_lines=False):
        answer = errors.unexpected(secret_failure())
    printed = capfd.readouterr().err
    assert re.fullmatch(
        r"\S+ ERROR api request_failed error=KeyError after PermissionError at "
        r"app\.worker\._checked:\d+\r?\n",
        printed,
    )
    assert b"KeyError" not in answer.body and b"hunter2" not in answer.body


def test_a_failed_model_check_is_logged_once_until_it_works_again(capfd):
    answers = [secret_failure(), secret_failure(), None, secret_failure()]

    def check():
        answer = answers.pop(0)
        if answer is not None:
            raise answer
        return None

    status = ModelStatus(check)
    printed = []
    with service_logging("api", json_lines=False):
        for _ in range(4):
            status._refresh()
            printed.append((status._value, capfd.readouterr().err.count("api model_check_failed")))
    assert printed == [
        ("model_check_failed", 1), ("model_check_failed", 0), ("ready", 0),
        ("model_check_failed", 1),
    ]  # fmt: skip


def test_json_output_uses_only_operational_fields_and_ignores_raw_dependency_logs(capsys):
    marked = (
        "password-marker startup-token-marker postgresql://user:password@host/db "
        "private-source-marker D:/private/path user-data-marker\nforged-log-line"
    )
    with service_logging("worker", json_lines=True):
        event("job_finished", outcome="failed", duration_ms=23, kind="scan",
              job="010203ab-0000-0000-0000-000000000000", error=ValueError(marked))  # fmt: skip
        try:
            raise RuntimeError(marked)
        except RuntimeError:
            logging.getLogger("uvicorn.error").exception("raw request %s", marked)
        warnings.warn(marked, stacklevel=1)
    captured = capsys.readouterr()
    assert not captured.out and all(value not in captured.err for value in marked.split())
    first, second, third = map(json.loads, captured.err.splitlines())
    assert datetime.fromisoformat(first.pop("time")).utcoffset() == timedelta(0)
    assert first == dict(level="INFO", service="worker", event="job_finished", outcome="failed",
                         job="010203ab", kind="scan", duration_ms=23, error="ValueError")  # fmt: skip
    assert second["event"] == "dependency_error" and second["level"] == "ERROR"
    assert third["event"] == "dependency_warning" and third["level"] == "WARNING"


def test_a_service_start_failure_is_structured_and_sanitized(monkeypatch, capsys):
    monkeypatch.setenv("TAINTTRACE_RUNTIME", "container")

    def unavailable(*args):
        raise DatabaseProblem(SECRET)

    monkeypatch.setattr(cli, "serve", unavailable)
    assert cli.main(["serve"]) == 1
    output = capsys.readouterr()
    assert SECRET not in output.err and not output.out
    start, failure = map(json.loads, output.err.splitlines())
    assert (start["event"], failure["event"], failure["level"]) == (
        "service_starting", "database_unavailable", "ERROR",
    )  # fmt: skip


def test_worker_logs_one_outage_and_one_recovery_without_the_connection_details(
    capsys, monkeypatch
):
    stop = threading.Event()
    replies = iter((False, False, True))

    @contextmanager
    def connect(*args, **kwargs):
        if not next(replies):
            raise DatabaseProblem(SECRET)
        yield SimpleNamespace(execute=lambda sql: stop.set())

    monkeypatch.setattr(worker, "RETRY", 0)
    monkeypatch.setattr(worker, "register_worker", lambda session: None)
    instance = worker.Worker.__new__(worker.Worker)
    instance.database = SimpleNamespace(connect=connect)
    instance.run_once = lambda: True
    with service_logging("worker", json_lines=True):
        instance.run_forever(stop)
    output = capsys.readouterr().err
    assert SECRET not in output
    assert [json.loads(line)["event"] for line in output.splitlines()] == [
        "database_unavailable", "database_recovered",
    ]  # fmt: skip
