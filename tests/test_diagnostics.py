"""What a log may say about a failure: its kind and the place in this program, and nothing else."""

import re

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

from tainttrace.app import errors, jobs, worker
from tainttrace.app.api import ModelStatus
from tainttrace.app.diagnostics import MAX_PLACES, describe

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
    answer = errors.unexpected(secret_failure())
    printed = capfd.readouterr().err
    assert re.fullmatch(
        r"api: KeyError after PermissionError at app\.worker\._checked:\d+\r?\n", printed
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
    for _ in range(4):
        status._refresh()
        printed.append((status._value, capfd.readouterr().err.count("api: KeyError")))
    assert printed == [
        ("model_check_failed", 1), ("model_check_failed", 0), ("ready", 0),
        ("model_check_failed", 1),
    ]  # fmt: skip
