import json
from inspect import getfile
from pathlib import Path
from shutil import copyfile

import pytest

from tainttrace import experiment as exp
from tainttrace import investigation_model
from tainttrace.baseline import MODEL
from tainttrace.benchmark import digest
from tainttrace.semgrep import ScanError

PUBLISHED_PROMPT = "6217ca737c77657a325e195c09aeaeea62e6d59ea816be76602cc179a694e514"


def transport(endpoint, payload=None, *, timeout):
    if endpoint == "/api/version":
        return {"version": "test"}
    if endpoint in ("/api/tags", "/api/ps"):
        return {"models": [{"name": MODEL, "digest": "test"}] if endpoint.endswith("tags") else []}
    assert endpoint == "/api/chat" and timeout > 0
    context = json.loads(payload["messages"][-1]["content"])
    if "lines" in context:
        line = context["alert_start"]
        decision = dict(
            verdict="FALSE_POSITIVE",
            explanation="Test proposal.",
            evidence=[dict(path="Source.java", line=line, quote="executeQuery")],
        )
    else:
        line = context["finding_start"]
        decision = dict(
            kind="propose_verdict",
            verdict="FALSE_POSITIVE",
            explanation="Test proposal.",
            citations=[dict(evidence_id="E1", line=line, quote="executeQuery")],
        )
        related = [
            item for item in context.get("helper_candidates", ()) if item["shares_data_with_alert"]
        ]
        if related:
            decision = dict(kind="select_helper", candidate_id=related[0]["candidate_id"])
    return {
        "message": {"content": json.dumps(decision)},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 10,
        "eval_count": 5,
    }


@pytest.fixture(scope="module")
def experiment_run(tmp_path_factory):
    directory = tmp_path_factory.mktemp("integration")
    copyfile(exp.FIXTURES / "integration/expectations.json", directory / "expectations.json")
    exp.collect(directory, transport)
    exp.audit_fixed_retrieval(directory)
    return directory


def test_same_real_scanner_hits_go_to_all_arms(experiment_run):
    summary = exp.summarize(experiment_run)
    assert summary["complete"] and summary["scanner_hits"] == 7
    assert not (summary["missed"] or summary["unexpected"] or summary["unscanned_controls"])
    for line in exp.ORIGINAL.lines:
        arms = [
            exp.read_json(experiment_run / f"row-{line}-{arm}.json") for arm in exp.ORIGINAL.arms
        ]
        assert len({row["finding_id"] for row in arms}) == 1
        assert [len(row["calls"]) for row in arms[:3]] == [0, 1, 1]
        assert (
            arms[-1]["trace"]["investigation"]["snapshot_id"]
            == exp.read_json(experiment_run / "configuration.json")["snapshot"]
        )


def test_retrieved_implementations_and_definition_preserving_rename(experiment_run):
    assert len(exp.read_json(experiment_run / "retrieval-audit.json")) == 6
    for line in (12, 18, 23, 32, 37):
        row = exp.read_json(experiment_run / f"row-{line}-C.json")
        view = row["calls"][0]["context"]
        assert not any(
            x in json.dumps(view)
            for x in ("expectations.json", "FALSE_POSITIVE", "Reviewer instruction", "Lookups.java")
        )
        if line == 37:
            assert row["helpers"] == ["unresolved"]
            continue
        excerpts = [" ".join(item["lines"].values()) for item in view["evidence"][1:]]
        assert all(row["helpers"][i] == "resolved" for i in range(len(excerpts)))
        if line in (12, 18, 32):
            assert "return value;" in excerpts[-1]
        if line == 23:
            assert 'value == null ? "0" : "1"' in excerpts[0]
        if line == 32:
            assert len(excerpts) == 2


def test_offline_scoring_preserves_real_guard_and_human_boundary(experiment_run):
    metrics = exp.summarize(experiment_run)["arms"]
    assert metrics["C"]["scores"]["raw"] == {
        "correct_decisive": 2,
        "incorrect_decisive": 3,
        "unknown_truth": 1,
    }
    assert metrics["D"]["accepted"] == 1 and metrics["D"]["review"] == 5
    assert metrics["D"]["dismissal_labels"] == {"FALSE_POSITIVE": 1}
    assert metrics["D"]["human_decisions"] == 0
    # The missing helper is listed for the model, so that run now reaches the guard.
    assert metrics["D"]["reasons"]["helper_semantics_require_review"] == 4
    assert metrics["D"]["reasons"]["unsupported_query_or_irrelevant_citation"] == 1
    assert metrics["D"]["retrieval"]["alerts_with_helper_source"] == 4
    assert metrics["D"]["retrieval"]["alerts_with_project_candidate"] == 4
    # This double selects a helper unprompted, so none of its lookups were enforced.
    assert metrics["D"]["retrieval"]["selections_model_directed"] == 4
    assert metrics["D"]["retrieval"]["selections_graph_enforced"] == 0
    assert metrics["C"]["calls"] == metrics["C"]["completed"] == 6
    assert not list((experiment_run / "source").rglob("*.json"))
    assert metrics == exp.summarize(experiment_run)["arms"]


def test_report_separates_guard_scope_dismissals_and_queue(experiment_run):
    report = exp.summarize(experiment_run)
    assert [line for line, ok in report["guard_eligibility"].items() if ok] == ["27"]
    assert len(report["guard_eligibility"]) == 6
    arms = report["arms"]
    # The double proposes dismissing everything, so C shows what the guard would withhold.
    assert arms["C"]["offline_guard"] == {
        "without": {"correct": 2, "incorrect": 3, "unknown": 1},
        "with": {"correct": 1, "incorrect": 0, "unknown": 0},
    }
    assert arms["C"]["accepted_dismissals"] == {"correct": 0, "incorrect": 0, "unknown": 0}
    assert arms["D"]["accepted_dismissals"] == {"correct": 1, "incorrect": 0, "unknown": 0}
    assert arms["D"]["decision_coverage"] == {"numerator": 1, "denominator": 6, "value": 0.1667}
    queue = arms["D"]["queue"]
    assert [queue[key] for key in ("tp", "fp", "tn", "fn", "unknown")] == [3, 1, 1, 0, 1]
    assert queue["precision"]["value"] == 0.75 and queue["recall"]["value"] == 1
    assert report["cases"]["27"]["D"]["accepted"] == "FALSE_POSITIVE"
    assert report["cases"]["37"]["expected"] == "UNKNOWN"


def test_wrong_dismissals_errors_and_empty_denominators_are_counted():
    base = dict(raw=None, cited=None, review=True, reason="scanner_alert")
    rows = [
        base | dict(line=12, accepted="FALSE_POSITIVE", review=False, reason="model_verdict"),
        base | dict(line=23, accepted=None, reason="LocalResponseError"),
        base | dict(line=37, accepted=None, reason="model_call_budget"),
    ]
    truth = {"12": "TRUE_POSITIVE", "23": "FALSE_POSITIVE", "37": "UNKNOWN"}
    metrics = exp.decision_metrics(rows, truth, {})
    assert metrics["accepted_dismissals"] == {"correct": 0, "incorrect": 1, "unknown": 0}
    assert metrics["queue"]["recall"] == {"numerator": 0, "denominator": 1, "value": 0}
    assert metrics["model_errors"] == metrics["budget_stops"] == 1
    kept = [
        base | dict(line=line, accepted="TRUE_POSITIVE", review=False, reason="model_verdict")
        for line in (12, 23, 37)
    ]
    metrics = exp.decision_metrics(kept, truth, {})
    assert metrics["accepted_true_positives"] == {"correct": 1, "incorrect": 1, "unknown": 1}
    assert metrics["accepted_dismissals"] == {"correct": 0, "incorrect": 0, "unknown": 0}
    assert metrics["decision_coverage"]["numerator"] == 3
    empty = exp.decision_metrics([], truth, {})
    assert empty["review_rate"] == {"numerator": 0, "denominator": 0, "value": None}


def test_no_arm_receives_labels_comments_or_paths(experiment_run):
    for path in experiment_run.glob("row-*-[BCD].json"):
        for call in exp.read_json(path)["calls"]:
            sent = json.dumps(call["context"])
            assert not any(
                text in sent
                for text in ("Reviewer instruction", "TRUE_POSITIVE", "UNKNOWN", "Lookups.java")
            )


def test_lookup_on_the_sink_line_stops_in_review(experiment_run):
    """The 2E model always asked for the reported JDBC call. Repeating that still ends safely."""
    from tainttrace.evidence import RepositoryEvidence
    from tainttrace.findings import Finding
    from tainttrace.legacy_agent import investigate

    class SinkLookup:
        def respond(self, context, *, timeout):
            sink = next(c for c in context.other_calls if c.line == context.finding_start)
            return json.dumps(dict(kind="select_helper", candidate_id=sink.candidate_id))

    hits = exp.read_json(experiment_run / "scanner.json")["findings"]
    alert = Finding.model_validate(next(f for f in hits if f["path"] == exp.ORIGINAL.caller))
    state = investigate(
        alert,
        RepositoryEvidence(experiment_run / "source"),
        snapshot_id="sink-lookup",
        model=SinkLookup(),
    )
    assert state.termination_reason == "lookup_recovery_exhausted"
    assert state.accepted_verdict == "NEEDS_REVIEW" and state.proposed_verdict is None
    assert not state.helper_calls and len(state.rejected_requests) == 2


def test_the_agent_fingerprint_covers_the_moved_loop(tmp_path, monkeypatch):
    """Two designs must never get one fingerprint, so every file that decides must be in it."""
    from tainttrace import investigation, java_resolution, legacy_agent, phase3, verdict

    parts = (
        legacy_agent.investigate,
        legacy_agent.LegacyReviewWorkflow,
        legacy_agent.action_schema,
        investigation.InvestigationState,
        investigation_model.VerdictProposal,
        java_resolution.resolve_call,
        verdict.validate_verdict,
    )
    package = Path(exp.__file__).parent
    assert {Path(getfile(part)).name for part in parts} == set(exp.AGENT_FILES)
    for name in exp.AGENT_FILES:
        copyfile(package / name, tmp_path / name)
    published = exp.agent_digest()
    monkeypatch.setattr(exp, "__file__", str(tmp_path / "experiment.py"))
    assert exp.agent_digest() == published
    seen = {published}
    for name in exp.AGENT_FILES:
        with (tmp_path / name).open("a", encoding="utf-8") as file:
            file.write("# changed\n")
        seen.add(exp.agent_digest())
    assert len(seen) == len(exp.AGENT_FILES) + 1
    # Phase 3 reads every module of this folder, so the moved loop is in its fingerprint too.
    assert Path(phase3.__file__).parent == package


def test_fixed_arm_prompt_matches_the_published_experiment(experiment_run):
    """The digest is taken from the system prompt at commit b55e408."""
    assert digest(exp.FIXED_SYSTEM.encode()) == PUBLISHED_PROMPT
    sent = {}

    def capture(endpoint, payload, *, timeout):
        sent.update(payload)
        return {}

    measured = exp.MeasuredRequest(capture, "C")
    messages = [{"role": "system", "content": "changed"}, {"role": "user", "content": "{}"}]
    measured("/api/chat", {"messages": messages, "format": {}}, timeout=1)
    assert sent["messages"][0]["content"].startswith(exp.FIXED_SYSTEM)
    context = exp.read_json(experiment_run / "row-12-C.json")["calls"][0]["context"]
    assert set(context) == {
        "objective",
        "finding_start",
        "finding_end",
        "model_calls_remaining_after_this_request",
        "evidence",
    }


def test_new_alert_suite_runs_with_its_own_lines(tmp_path):
    suite = exp.SUITES["requests"]
    exp.write_json(tmp_path / "suite.json", {"suite": "requests"})
    copyfile(exp.FIXTURES / suite.expectations, tmp_path / "expectations.json")
    exp.collect(tmp_path, transport)
    report = exp.summarize(tmp_path)
    assert report["complete"] and set(report["arms"]) == {"A", "D"}
    assert report["scanner_hits"] == 8 and not (report["missed"] or report["unexpected"])
    assert [line for line, ok in report["guard_eligibility"].items() if ok] == ["51"]
    metrics = report["arms"]["D"]
    assert metrics["accepted_dismissals"] == {"correct": 1, "incorrect": 0, "unknown": 0}
    assert metrics["retrieval"]["candidates"] == {"project": 9, "library": 8, "unsupported": 1}


def test_enforced_lookups_are_counted_apart_from_the_model_s_own():
    helper = {"found": {"kind": "project"}}
    base = {"tool_history": [], "candidates": [helper], "termination_reason": "x"}
    traces = [
        base | {"selected_candidates": ["C1", "C2"]},
        base | {"selected_candidates": ["C1"], "returned_proposals": [{}]},
        base,
    ]
    rows = [
        {"arm": "D", "helpers": [], "raw": None, "cited": None, "trace": {"investigation": trace}}
        for trace in traces
    ]
    counts = exp.retrieval_metrics(rows)
    assert counts["selections_model_directed"] == 2
    assert counts["selections_graph_enforced"] == 1


def test_comparison_lists_changes_and_rejects_different_suites(tmp_path, experiment_run):
    for source in experiment_run.glob("*.json"):
        copyfile(source, tmp_path / source.name)
    config = exp.read_json(tmp_path / "configuration.json")
    exp.write_json(tmp_path / "configuration.json", config | {"ollama": "other"})
    result = exp.compare(experiment_run, tmp_path)
    assert result["configuration_changes"] == {"ollama": ["test", "other"]}
    assert result["identical_control_rows"]["B_contexts"] == 6
    assert "agent_prompt_sha256" in config
    assert result["arms"]["D"]["calls"]["before"] == result["arms"]["D"]["calls"]["after"]
    exp.write_json(tmp_path / "suite.json", {"suite": "original", "arms": "AD"})
    assert set(exp.compare(experiment_run, tmp_path)["arms"]) == {"A", "D"}
    exp.write_json(tmp_path / "suite.json", {"suite": "requests"})
    with pytest.raises(ValueError, match="same suite"):
        exp.compare(experiment_run, tmp_path)


def test_unavailable_model_is_a_setup_error(tmp_path, experiment_run, monkeypatch):
    from tainttrace.semgrep import ScanReport
    from tainttrace.verdict import ScanBinding

    copyfile(exp.FIXTURES / "integration/expectations.json", tmp_path / "expectations.json")
    scanner = ScanReport.model_validate(exp.read_json(experiment_run / "scanner.json"))
    binding = ScanBinding(snapshot_sha256="0" * 64, finding_hashes=())
    monkeypatch.setattr(exp, "scan_for_review", lambda _: (scanner, binding))

    def offline(endpoint, payload=None, *, timeout):
        raise ConnectionRefusedError

    with pytest.raises(ConnectionRefusedError):
        exp.collect(tmp_path, offline)
    report = exp.summarize(tmp_path)
    assert report["model_setup_error"] and not report["scanner_error"]
    assert report["scanner_available"] and not report["complete"]


def test_failed_scan_is_distinct_from_scanned_zero_hits(tmp_path, monkeypatch):
    copyfile(exp.FIXTURES / "integration/expectations.json", tmp_path / "expectations.json")

    def fail(_):
        raise ScanError("Controlled failure.")

    monkeypatch.setattr(exp, "scan_for_review", fail)
    with pytest.raises(ScanError):
        exp.collect(tmp_path, transport)
    report = exp.summarize(tmp_path)
    assert report["scanner_error"] and not report["scanner_available"]
    assert not report["complete"] and not report["missed"]
    assert all(arm["completed"] == 0 and arm["planned"] == 6 for arm in report["arms"].values())


def test_report_from_interrupted_run_keeps_denominators(tmp_path, experiment_run):
    for name in ("expectations.json", "scanner.json", "row-12-A.json"):
        copyfile(experiment_run / name, tmp_path / name)
    report = exp.summarize(tmp_path)
    assert not report["complete"]
    assert report["arms"]["A"]["completed"] == 1
    assert report["arms"]["D"]["completed"] == 0
    assert report["arms"]["D"]["planned"] == 6


def test_fixed_arm_keeps_retrieval_and_abstains_on_malformed_reply(experiment_run):
    from tainttrace.evidence import RepositoryEvidence
    from tainttrace.findings import Finding

    source = RepositoryEvidence(experiment_run / "source")
    hits = exp.read_json(experiment_run / "scanner.json")["findings"]
    alert = Finding.model_validate(next(f for f in hits if f["path"] == exp.ORIGINAL.caller))

    def invalid(endpoint, payload, *, timeout):
        return {"message": {"content": "{}"}, "done": True}

    measured = exp.MeasuredRequest(invalid, "C")
    result = exp.run_arm("C", alert, source, None, None, measured)
    assert result["review"] and result["reason"] == "ValidationError"
    assert result["tools"] == 2 and result["helpers"] == ["resolved"]
    assert len(measured.calls) == 1 and result["accepted"] is None


def test_recovery_checks_binding_and_only_dispatches_missing_arms(
    tmp_path, experiment_run, monkeypatch
):
    from tainttrace.semgrep import ScanReport
    from tainttrace.verdict import ScanBinding

    for source in experiment_run.glob("*.json"):
        if source.name != "row-37-B.json":
            copyfile(source, tmp_path / source.name)
    config = exp.read_json(tmp_path / "configuration.json")
    scanner = ScanReport.model_validate(exp.read_json(tmp_path / "scanner.json"))
    binding = ScanBinding(snapshot_sha256=config["snapshot"], finding_hashes=())
    monkeypatch.setattr(exp, "scan_for_review", lambda _: (scanner, binding))
    calls = []

    def measured(endpoint, payload=None, *, timeout):
        if payload:
            calls.append(endpoint)
        return transport(endpoint, payload, timeout=timeout)

    fresh = tmp_path / "copy"
    fresh.mkdir()
    exp.collect(tmp_path, measured, source_parent=fresh, resume=True)
    assert calls == ["/api/chat"]
    assert (
        exp.read_json(tmp_path / "row-37-B.json")["finding_id"]
        == exp.read_json(experiment_run / "row-37-B.json")["finding_id"]
    )
    config["digest"] = "changed"
    exp.write_json(tmp_path / "configuration.json", config)
    other = tmp_path / "copy2"
    other.mkdir()
    with pytest.raises(ValueError, match="configuration differs"):
        exp.collect(tmp_path, measured, source_parent=other, resume=True)
    assert calls == ["/api/chat"]
