"""Browser-facing evidence, provenance and worker status on the real PostgreSQL fixture."""

import threading

from app_support import API, WRITE, login, queued_investigation, scanned, serving
from test_method_review import Ollama


def test_worker_presence_comes_and_goes(migrated_database, tmp_path, monkeypatch):
    with serving(migrated_database, tmp_path, monkeypatch) as app:
        login(app.client)

        def worker_state():
            return app.client.get(f"{API}/health").json()["worker"]

        assert worker_state() == "not_connected"
        started, stop = threading.Event(), threading.Event()
        monkeypatch.setattr(app.worker, "run_once", lambda: started.set() or False)
        worker = threading.Thread(target=app.worker.run_forever, args=(stop,))
        worker.start()
        try:
            assert started.wait(10)
            assert worker_state() == "connected"
        finally:
            stop.set()
            worker.join(10)
        assert not worker.is_alive()
        assert worker_state() == "not_connected"


def test_citation_columns_and_stale_source_keep_review_history(
    migrated_database, tmp_path, monkeypatch
):
    original = 'String BenchmarkTest31415 = "fixture";'
    body = original + '\n        String sql = "a" + value;'
    quotes = (
        ("E1", 6, 'String SourceCase = "fixture";'),
        ("E1", 7, 'String sql = "a" + value;'),
        ("E1", 8, "This is absent from the source."),
    )
    with serving(migrated_database, tmp_path, monkeypatch, body=body) as app:
        finding = scanned(app)
        job = queued_investigation(app, finding)
        assert app.new_worker(Ollama(citations=quotes)).run_once()
        url = f"{API}/investigations/{job['investigation_id']}"
        review = app.client.get(url).json()
        assert review["finding"]["scan_source"] == "local"
        assert review["finding"]["latest_state"] == "awaiting_review"
        after_redaction, exact, invalid = review["recommendation"]["citations"]
        assert after_redaction["state"] == "matches_after_redaction"
        assert exact["state"] == "matches_source"
        assert invalid["state"] == "does_not_match"
        assert invalid["original_text"] is invalid["start_column"] is invalid["end_column"] is None
        lines = {line["number"]: line for line in review["evidence"][0]["lines"]}
        for citation in (after_redaction, exact):
            line = lines[citation["line"]]
            assert line["quoted"]
            assert (
                line["text"][citation["start_column"] - 1 : citation["end_column"]]
                == citation["original_text"]
            )
        assert after_redaction["original_text"] == original

        decision = {
            "action": "defer",
            "rationale": "Read the fixture.",
            "reviewer": "Test reviewer",
            "revision": review["revision"],
            "request_id": "first-decision",
        }
        assert app.client.post(url + "/reviews", json=decision, headers=WRITE).status_code == 200
        path = app.project.path / "Case.java"
        path.write_text(
            path.read_text(encoding="utf-8") + "\n// A source revision.\n", encoding="utf-8"
        )
        stale = app.client.get(url).json()
        assert stale["source_current"] is False
        assert stale["evidence"] is stale["recommendation"] is stale["guard"] is None
        assert [event["request_id"] for event in stale["history"]] == ["first-decision"]


def test_empty_authorized_project_configuration(tmp_path):
    from tainttrace.app.config import load

    path = tmp_path / "projects.json"
    path.write_text('{"projects": {}}', encoding="utf-8")
    assert load(path).projects == {}
