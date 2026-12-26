"""Every workflow test again, on PostgreSQL instead of memory or SQLite."""

from contextlib import contextmanager

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import test_method_review as suite
from test_method_review import *  # noqa: F403  (collects the same tests in this module)

from tainttrace.app import store
from tainttrace.app.store import open_database_review
from tainttrace.local_model import LocalModel

OPENER = """
from tainttrace.app.cluster import Database
from tainttrace.app.store import open_database_review
def open_method_review(repository, directory, model):
    database = Database(Path({home!r}), {port}, {name!r})
    return open_database_review(repository, database=database, model=model)
"""


@pytest.fixture(autouse=True)
def on_postgres(database, monkeypatch):
    """Replace the two ways in which the suite opens a workflow."""
    opened = []

    def open_method_review(repository, *, directory=None, model=None):
        return open_database_review(repository, database=database, model=model)

    def workflow(repository, server, memory=lambda: 64 * 1024**3, **options):
        model = LocalModel(server, memory)
        opened.append(open_method_review(repository, model=model, **options))
        return opened[-1].__enter__()

    @contextmanager
    def private(repository, *, model=None):
        with open_database_review(repository, database=database, model=model) as service:
            yield service

    line = "from tainttrace.review_store import open_method_review\n"
    assert suite.CRASH.count(line) == 1
    opener = OPENER.format(home=str(database.home), port=database.port, name=database.name)
    monkeypatch.setattr(suite, "CRASH", suite.CRASH.replace(line, opener))
    monkeypatch.setattr(suite, "open_method_review", open_method_review)
    monkeypatch.setattr(suite, "workflow", workflow)
    # The command line opens the database itself, so it is pointed at the test database.
    monkeypatch.setattr(suite.review_cli, "open_method_review", None)
    monkeypatch.setattr(store, "open_database_review", private)
    parse = suite.review_cli.add_arguments

    def add_arguments(parser):
        parse(parser)
        original = parser.parse_args
        parser.parse_args = lambda words: original([*words, "--postgres"])

    monkeypatch.setattr(suite.review_cli, "add_arguments", add_arguments)
    yield
    for service in reversed(opened):
        service.__exit__(None, None, None)
