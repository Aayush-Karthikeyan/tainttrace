"""The container demonstration: no real model, a scripted answer, and narrow settings."""

import http.client
import json
import os
import threading

import pytest
from app_support import (
    API,
    HOST,
    PROJECT,
    ROOM,
    TOKEN,
    ContractClient,
    config_for,
    fake_scan,
    job_of,
    login,
    project_with_alert,
    queued_investigation,
    scanned,
    serving,
)
from test_method_evidence import make
from test_method_review import BODY, Ollama, decision, workflow

from tainttrace import baseline, local_model
from tainttrace.app import container, scripted_model
from tainttrace.app import worker as worker_module
from tainttrace.app.api import create_app
from tainttrace.app.cli import main as app_main
from tainttrace.app.cluster import ADMIN, APP, OWNER, Database, DatabaseProblem
from tainttrace.app.config import AppConfig, ConfigProblem, load
from tainttrace.app.scripted_model import NAME, NO_DIGEST, UNAVAILABLE, ScriptedModel
from tainttrace.local_model import LocalModel
from tainttrace.method_evidence import collect_methods, model_context
from tainttrace.method_review import MethodReviewWorkflow
from tainttrace.runtime import SETTING, in_container


@pytest.fixture
def in_docker(monkeypatch):
    monkeypatch.setenv(SETTING, "container")


@pytest.fixture
def scripted(monkeypatch):
    """The scripted server on a free port of this computer."""
    monkeypatch.setattr(scripted_model, "ANSWER_SECONDS", 0)
    server = scripted_model.server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield ScriptedModel(*server.server_address)
    server.shutdown()
    thread.join()
    server.server_close()


# The real model


def test_the_runtime_is_native_unless_an_image_says_otherwise(monkeypatch):
    monkeypatch.delenv(SETTING, raising=False)
    assert not in_container()
    monkeypatch.setenv(SETTING, "container")
    assert in_container()


@pytest.mark.parametrize("value", ["", "docker", "Container", "native "])
def test_an_unknown_runtime_is_an_error_and_never_means_native(monkeypatch, value):
    monkeypatch.setenv(SETTING, value)
    with pytest.raises(ValueError, match="native or container"):
        LocalModel(Ollama(), lambda: ROOM).problem()


@pytest.mark.parametrize("memory", [None, 4 * 1024**3, ROOM])
def test_a_container_never_asks_the_real_model_whatever_memory_it_sees(in_docker, memory):
    def request(*_, **__):
        raise AssertionError("The model server was contacted.")

    assert LocalModel(request, lambda: memory).capacity() == "real_model_disabled"


def test_no_other_command_can_reach_the_model_server_from_a_container(in_docker, monkeypatch):
    def connect(*_, **__):
        raise AssertionError("A connection was opened.")

    monkeypatch.setattr(http.client, "HTTPConnection", connect)
    with pytest.raises(baseline.LocalResponseError, match="switched off"):
        baseline.local_request("/api/chat", {})


def test_a_refused_model_leaves_the_alert_open_for_a_person(in_docker, tmp_path):
    repository, alert = make(tmp_path, BODY)
    server = Ollama(loaded=[local_model.NAME])
    service = workflow(repository, server)
    record = service.start(alert)
    assert record.guard.reason == "real_model_disabled" and record.disposition == "PENDING"
    assert record.investigation.proposed_verdict is None and not server.chats
    key = record.investigation.investigation_id
    assert service.submit(key, decision()).disposition == "RETAINED"


@pytest.mark.parametrize(
    "runtime, memory, reason",
    [
        ("container", ROOM, "real_model_disabled"),
        ("native", None, "memory_unknown"),
        ("native", 4 * 1024**3, "insufficient_memory"),
    ],
)
def test_a_worker_waits_without_an_attempt(
    migrated_database, tmp_path, monkeypatch, runtime, memory, reason
):
    with serving(migrated_database, tmp_path, monkeypatch) as served:
        queued = queued_investigation(served, scanned(served))
        monkeypatch.setenv(SETTING, runtime)
        assert served.new_worker(memory=memory).run_once()
        row = job_of(served, queued["id"])
        assert (row["state"], row["wait_reason"], row["attempts"]) == ("waiting", reason, 0)
        assert not served.server.chats


# The scripted model


def test_the_scripted_answer_passes_the_same_checks_and_names_its_source(scripted, tmp_path):
    repository, alert = make(tmp_path, BODY)
    record = MethodReviewWorkflow(repository, model=scripted).start(alert)
    trace = record.investigation
    (event,) = trace.model_history
    assert (event.model, event.digest, event.outcome) == (NAME, NO_DIGEST, "ok")
    assert event.prompt_sha256 is None and event.input_tokens is None
    assert trace.proposed_verdict.verdict == "TRUE_POSITIVE" and record.disposition == "PENDING"
    assert trace.citation_checks[0].source.start_line == alert.start.line
    assert trace.termination_reason == "proposal_requires_review"


def test_the_scripted_rule_asks_for_a_review_when_evidence_is_missing(tmp_path):
    repository, alert = make(tmp_path, BODY)
    context = model_context(alert, collect_methods(repository, alert))
    complete = scripted_model.answer(context)
    missing = scripted_model.answer(context.model_copy(update={"incomplete_evidence": ("gap",)}))
    assert (complete.verdict, missing.verdict) == ("TRUE_POSITIVE", "NEEDS_REVIEW")
    assert not missing.citations
    for proposal in (complete, missing):
        assert proposal.explanation.startswith("Scripted demonstration answer. No AI model")


def test_the_scripted_client_asks_nobody_else(tmp_path, monkeypatch):
    """A real model server at the same address does not identify itself as scripted."""
    seen = []

    class Other(scripted_model._Handler):
        def do_GET(self):
            seen.append(self.path)
            self._reply(200, {"models": [{"name": local_model.NAME}]})

        def do_POST(self):
            seen.append(self.path)

    repository, alert = make(tmp_path, BODY)
    context = model_context(alert, collect_methods(repository, alert))
    server = scripted_model.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    client = ScriptedModel(*server.server_address)
    try:
        assert client.capacity() == UNAVAILABLE
        proposal, event = client.recommend(context)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    assert proposal is None and event.outcome == UNAVAILABLE and event.digest is None
    assert seen == ["/identity", "/identity"]
    assert client.capacity() == UNAVAILABLE  # Nothing listens there now.


def test_the_scripted_server_refuses_other_requests_and_logs_nothing(scripted, capfd):
    def status(method, path, body=None, **headers):
        connection = http.client.HTTPConnection(*scripted._address, timeout=5)
        connection.request(method, path, body, headers)
        answer = connection.getresponse().status
        connection.close()
        return answer

    assert status("GET", "/api/tags") == 404
    assert status("POST", "/api/chat", "{}") == 404
    assert status("POST", "/recommend", "secret source") == 422
    assert status("POST", "/recommend", **{"Content-Length": str(2 * 1024 * 1024)}) == 404
    assert capfd.readouterr() == ("", "")


def test_the_application_marks_a_scripted_recommendation(
    migrated_database, scripted, tmp_path, monkeypatch
):
    project, _, alert, report, binding = project_with_alert(tmp_path)
    fake_scan(monkeypatch, report, binding)
    config = config_for(project)
    monkeypatch.setattr(scripted_model, "ScriptedModel", lambda: scripted)
    app = create_app(config, migrated_database, token=TOKEN, scripted=True)
    worker = worker_module.Worker(config, migrated_database, model=lambda: scripted)
    try:
        with ContractClient(app, base_url=HOST) as client:
            login(client)
            client.post(f"{API}/projects/{PROJECT}/scans", headers={"X-TaintTrace-Request": "1"})
            assert worker.run_once()
            items = client.get(f"{API}/findings", params={"project": PROJECT}).json()["items"]
            queued = client.post(
                f"{API}/findings/{items[0]['id']}/investigations",
                headers={"X-TaintTrace-Request": "1"},
            ).json()["job"]
            assert worker.run_once()
            job = client.get(f"{API}/jobs/{queued['id']}").json()
            report = client.get(f"{API}/investigations/{job['investigation_id']}").json()
            assert report["model"]["scripted"] is True and report["model"]["name"] == NAME
            assert report["model"]["digest"] == NO_DIGEST
            health = client.get(f"{API}/health").json()
            assert health["scripted"] is True and health["model_name"] == NAME
            assert health["model_digest"] is None
    finally:
        app.state.engine.dispose()
        worker.close()


# Passwords, database and addresses of the containers


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    """A folder with secrets, as Compose mounts it."""
    folder = tmp_path / "secrets"
    folder.mkdir()
    monkeypatch.setattr(container, "SECRETS", folder)
    monkeypatch.setattr(container, "CREDENTIALS", tmp_path / "credentials")
    return folder


def test_a_service_gets_a_private_file_for_its_own_password_only(mounted, tmp_path):
    (mounted / "db_app_password").write_text("a" * 43 + "\n")
    for _ in range(2):  # A restarted container finds its earlier copy.
        target = container.database()
    files = list((tmp_path / "credentials").iterdir())
    assert files == [target.password_file(APP)]
    assert files[0].read_text() == f"db:5432:*:{APP}:{'a' * 43}\n"
    assert "host=db" in target.conninfo(APP) and "a" * 43 not in target.conninfo(APP)
    if os.name != "nt":
        assert files[0].stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("text", ["", "short", "p" * 20 + "\n*:*:*:*:other", "é" * 40])
def test_a_damaged_password_is_refused_and_not_repeated(mounted, text):
    (mounted / "db_app_password").write_text(text, encoding="utf-8")
    with pytest.raises(DatabaseProblem) as error:
        container.database()
    assert "db_app_password" in str(error.value)
    assert not text or text not in str(error.value)


def test_a_service_without_a_password_stops(mounted):
    with pytest.raises(DatabaseProblem, match="no database password"):
        container.database()


def test_the_preparation_adds_what_is_missing_and_keeps_everything_else(cluster):
    target = Database(cluster.home, cluster.port, "tainttrace_test_prepare")
    container.prepare(target)
    with target.connect(ADMIN, autocommit=True) as admin:
        kept = "SELECT id, project_key FROM tainttrace.scans"
        admin.execute(
            "INSERT INTO tainttrace.scans (id, project_key, snapshot_sha256, source,"
            " scanner_version, finding_hashes) VALUES (gen_random_uuid(), %s, %s, 'imported', '1', '[]')",
            ("a" * 64, "b" * 64),
        )
        scans = admin.execute(kept).fetchall()
        passwords = "SELECT rolname, rolpassword, rolsuper FROM pg_authid WHERE rolname = ANY(%s)"
        before = admin.execute(passwords, ([OWNER, APP],)).fetchall()
        container.prepare(target)
        assert admin.execute(passwords, ([OWNER, APP],)).fetchall() == before and len(before) == 2
        assert admin.execute(kept).fetchall() == scans and len(scans) == 1


def test_the_website_name_is_a_host_and_never_an_origin():
    config = AppConfig({}, names=(container.API_NAME,))
    assert "api:8000" in config.hosts and "http://api:8000" not in config.origins
    assert config.origins == AppConfig({}).origins
    assert "api:8000" not in AppConfig({}).hosts


def test_a_container_accepts_projects_below_its_source_folder_only(tmp_path):
    allowed, outside = tmp_path / "projects", tmp_path / "outside"
    for folder in (allowed / "one", outside):
        folder.mkdir(parents=True)
        (folder / "Case.java").write_text("class Case {}")

    def read(path):
        file = tmp_path / "projects.json"
        text = {"projects": {"one": {"label": "One", "path": str(path)}}}
        file.write_text(json.dumps(text), encoding="utf-8")
        return load(file, within=allowed)

    assert read(allowed / "one").projects["one"].path == (allowed / "one").resolve()
    for path in (outside, allowed, allowed / ".." / "outside"):
        with pytest.raises(ConfigProblem, match="outside"):
            read(path)
    link = allowed / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        return  # Windows allows links only for some accounts. Linux always runs this part.
    with pytest.raises(ConfigProblem, match="outside"):
        read(link)


@pytest.mark.parametrize("words", [["prepare"], ["scripted-model"]])
def test_the_container_commands_do_nothing_on_windows(words, capsys, monkeypatch):
    monkeypatch.setenv("TAINTTRACE_RUNTIME", "native")
    assert app_main(words) == 1
    assert "ERROR" in (output := capsys.readouterr().err)
    assert "service_failed outcome=container_required" in output
