"""The health questions of the container services: light, and with a clear difference between
"the program runs" and "it can do its work now"."""

import socket
import threading
import time
from dataclasses import replace
from subprocess import run
from sys import executable

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import uvicorn
from app_support import TOKEN, config_for, project_with_alert

from tainttrace.app import health, scripted_model
from tainttrace.app.api import create_app
from tainttrace.app.cluster import APP
from tainttrace.app.presence import register_worker

HEAVY = ("alembic", "fastapi", "langgraph", "mcp", "pydantic", "sqlalchemy", "tree_sitter")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def ask(kind, service):
    """What the command answers in a container: its exit code."""
    return health.main([kind, service])


@pytest.fixture
def inside(monkeypatch, migrated_database):
    """A container whose database is the temporary one."""
    monkeypatch.setenv("TAINTTRACE_RUNTIME", "container")
    monkeypatch.setattr(health, "DATABASE", migrated_database)
    return migrated_database


@pytest.fixture
def api(inside, tmp_path, monkeypatch):
    """The real API behind a real port, as in its container."""
    project, *_ = project_with_alert(tmp_path)
    app = create_app(config_for(project), inside, token=TOKEN, scripted=True)
    port = free_port()
    app.state.config = replace(app.state.config, names=(f"127.0.0.1:{port}",))
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="critical", lifespan="off"))
    runner = threading.Thread(target=server.run, daemon=True)
    runner.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    monkeypatch.setattr(health, "API_PORT", port)
    yield server
    server.should_exit = True
    runner.join(timeout=20)
    app.state.engine.dispose()


def test_the_api_is_live_and_ready_with_its_database(api, capsys):
    assert (ask("live", "api"), ask("ready", "api")) == (0, 0)
    assert capsys.readouterr().out == ""


def test_an_unreachable_database_ends_readiness_and_not_liveness(api, inside, monkeypatch, capsys):
    monkeypatch.setattr(health, "DATABASE", replace(inside, port=free_port()))
    assert (ask("live", "api"), ask("ready", "api")) == (0, 1)
    assert capsys.readouterr().out == "The database is not available.\n"
    monkeypatch.setattr(health, "DATABASE", inside)
    assert ask("ready", "api") == 0  # Nothing had to be started again.


def test_an_api_that_does_not_answer_is_neither_live_nor_ready(inside, monkeypatch, capsys):
    monkeypatch.setattr(health, "API_PORT", free_port())
    assert (ask("live", "api"), ask("ready", "api")) == (1, 1)
    assert capsys.readouterr().out == "The API does not answer.\n" * 2


def test_a_worker_is_ready_while_it_is_registered(inside, monkeypatch, capsys):
    assert ask("ready", "worker") == 1
    with inside.connect(APP, autocommit=True) as registration:
        register_worker(registration)
        assert ask("ready", "worker") == 0
        monkeypatch.setattr(health, "DATABASE", replace(inside, port=free_port()))
        assert ask("ready", "worker") == 1
    assert capsys.readouterr().out == (
        "No worker is registered in the database.\nThe database is not available.\n"
    )


def test_the_scripted_service_is_ready_when_it_names_itself(monkeypatch, capsys):
    assert health.MODEL_PORT == scripted_model.PORT
    monkeypatch.setenv("TAINTTRACE_RUNTIME", "container")
    server = scripted_model.server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(health, "MODEL_PORT", server.server_address[1])
    try:
        assert ask("ready", "model") == 0
        monkeypatch.setitem(scripted_model._IDENTITY, "kind", "another")
        assert ask("ready", "model") == 1
    finally:
        server.shutdown()
        server.server_close()
    assert ask("ready", "model") == 1
    assert capsys.readouterr().out == "The scripted service does not answer.\n" * 2


def test_a_check_does_not_load_the_application():
    """Docker starts one every 30 seconds in each container, next to the running program."""
    code = f"""if True:
        import sys, tainttrace.app.health
        print([name for name in {HEAVY} if name in sys.modules], len(sys.modules) < 450)"""
    result = run([executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.stdout.strip() == "[] True", result.stderr


@pytest.mark.parametrize("words", [["ready", "api"], ["live", "api"], [], ["ready"]])
def test_the_checks_do_nothing_outside_a_container(words, monkeypatch, capsys):
    monkeypatch.delenv("TAINTTRACE_RUNTIME", raising=False)
    monkeypatch.setattr(health, "CHECKS", {("ready", "api"): [pytest.fail]})
    assert health.main(words) == 1
    assert "container demonstration" in capsys.readouterr().err


@pytest.mark.parametrize("words", [[], ["ready"], ["ready", "db"], ["live", "worker"], ["api"]])
def test_an_unknown_question_is_an_error_and_not_an_answer(words, monkeypatch, capsys):
    monkeypatch.setenv("TAINTTRACE_RUNTIME", "container")
    assert health.main(words) == 2
    assert "ready worker" in capsys.readouterr().err
