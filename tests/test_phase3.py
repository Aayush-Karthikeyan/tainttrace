import json

import pytest

from tainttrace import baseline, local_model, phase3, phase3_score
from tainttrace.benchmark import PilotManifest
from tainttrace.evidence import RepositoryEvidence
from tainttrace.experiment import read_json
from tainttrace.findings import Finding
from tainttrace.verdict import snapshot_digest

CASE = """import javax.servlet.http.HttpServlet;

public class SourceCase extends HttpServlet {
    void run(java.sql.Statement statement, String value) throws Exception {
        String part = shape(value);

        // one
        // two
        // three
        statement.executeQuery("select " + part);
    }

    private static String shape(String value) {
        return value;
    }
}
"""


@pytest.fixture
def data(tmp_path):
    root = tmp_path / "context"
    root.mkdir()
    (root / "Case.java").write_text(CASE, encoding="utf-8")
    repository = RepositoryEvidence(root)
    line = next(n for n, text in enumerate(CASE.splitlines(), 1) if "executeQuery" in text)
    finding = Finding(
        id="one",
        rule_id="jdbc-sqli",
        path="Case.java",
        start={"line": line, "col": 9},
        end={"line": line, "col": 52},
        cwe_ids=["CWE-89"],
        message="synthetic",
        severity="WARNING",
    )
    value = object.__new__(phase3.Development)
    value.repository = repository
    value.snapshot = snapshot_digest(repository)
    value.findings = [finding]
    value.manifest = PilotManifest.model_construct(development=())
    return value


class FakeOllama:
    def __init__(self, reply=None, fail=False):
        self.reply = reply
        self.fail = fail
        self.chats = []
        self.loaded = {"another-model"}

    def __call__(self, endpoint, payload, *, timeout):
        if endpoint == "/api/version":
            return {"version": "test"}
        if endpoint == "/api/tags":
            return {"models": [{"name": baseline.MODEL, "digest": "abc"}]}
        if endpoint == "/api/ps":
            return {"models": [{"name": name} for name in self.loaded]}
        if endpoint == "/api/generate":
            if payload.get("keep_alive") == 0:
                self.loaded.discard(payload["model"])
            return {}
        if self.fail:
            raise OSError("down")
        self.chats.append(payload)
        content = self.reply or json.dumps(
            {
                "kind": "propose_verdict",
                "verdict": "NEEDS_REVIEW",
                "explanation": "x",
                "citations": [],
            }
        )
        return {"message": {"content": content}, "done": True, "done_reason": "stop"}


def _run(data, directory, transport, arms="CDR", setting="S0", **kwargs):
    return phase3.run(
        data, directory, setting=setting, arms=tuple(arms), transport=transport, **kwargs
    )


def test_c_reads_the_relevant_helper_and_replay_uses_d_evidence(data, tmp_path):
    fake = FakeOllama()
    assert _run(data, tmp_path / "run", fake) == 0
    c = read_json(tmp_path / "run" / "r1-C-00.json")
    assert c["helpers"] == ["SourceCase.shape"] and not c["truncated"]
    assert "return value;" in json.dumps(c["calls"][0]["context"])
    assert read_json(tmp_path / "run" / "r1-R-00.json")["proposed"] == "NEEDS_REVIEW"


def test_finished_rows_are_not_rerun_and_changed_inputs_stop(data, tmp_path):
    fake = FakeOllama()
    _run(data, tmp_path / "run", fake, "C")
    count = len(fake.chats)
    assert _run(data, tmp_path / "run", fake, "C") == 0
    assert len(fake.chats) == count
    with pytest.raises(ValueError, match="inputs changed"):
        _run(data, tmp_path / "run", fake, "C", setting="S1")


def test_setting_changes_only_output_limit_and_guidance(data, tmp_path):
    fake = FakeOllama()
    _run(data, tmp_path / "run", fake, "C", setting="S3")
    payload = fake.chats[0]
    assert payload["options"] == {**baseline.OPTIONS, "num_predict": 400}
    assert payload["messages"][0]["content"].endswith(phase3.SETTINGS["S3"]["guidance"])


def test_time_budget_leaves_rows_to_resume(data, tmp_path):
    assert _run(data, tmp_path / "run", FakeOllama(), "C", seconds=-1) == 1


def test_model_failures_are_recorded_as_review(data, tmp_path):
    _run(data, tmp_path / "run", FakeOllama(fail=True), "C")
    row = read_json(tmp_path / "run" / "r1-C-00.json")
    assert row["reason"] == "local_server_error" and row["cited"] is None


def test_statistics():
    low, high = phase3_score.wilson(0, 62)
    assert low == 0 and 0.05 < high < 0.06
    assert phase3_score.mcnemar_exact(0, 0) == 1
    assert phase3_score.mcnemar_exact(0, 6) == pytest.approx(0.03125)
    assert phase3_score.family_bootstrap([("a", False), ("b", False)]) == (0, 0)


def test_gate_counts_only_helpers_that_take_arguments(data):
    assert phase3_score.reachable_helpers(data, data.findings[0])
    assert phase3_score.takes_arguments("static String f(String a) {")
    assert not phase3_score.takes_arguments("public static java.sql.Statement get() {")


def test_second_model_gets_the_same_budgets_and_prompt(data, tmp_path):
    class TwoModels(FakeOllama):
        def __call__(self, endpoint, payload, *, timeout):
            if endpoint == "/api/tags":
                names = (baseline.MODEL, "gpt-oss:20b")
                return {"models": [{"name": name, "digest": name} for name in names]}
            return super().__call__(endpoint, payload, timeout=timeout)

    sent = {}
    for setting in ("Q-guided", "G-low-guided"):
        fake = TwoModels()
        _run(data, tmp_path / setting, fake, "C", setting=setting, indexes=(0,))
        sent[setting] = fake.chats[0]
    qwen, gpt = sent.values()
    assert (qwen["model"], gpt["model"]) == (baseline.MODEL, "gpt-oss:20b")
    assert "think" not in qwen and gpt["think"] == "low"
    for key in ("options", "messages", "format"):
        assert qwen[key] == gpt[key]
    assert qwen["options"] == {**baseline.OPTIONS, "num_ctx": 8192, "num_predict": 2048}


@pytest.mark.parametrize(
    "citation, problem",
    [
        ({"line": 10, "quote": "statement.executeQuery"}, None),
        ({"line": 5, "quote": "shape(value)"}, "alert_line_not_cited"),
        ({"line": 9, "quote": "statement.executeQuery"}, "quote_on_other_line"),
        ({"line": 5, "quote": "shape(other)"}, "misquoted"),
        ({"line": 4, "quote": "throws Exception { String part"}, "joined_lines"),
        ({"evidence_id": "E9", "line": 10, "quote": "x"}, "unknown_evidence_id"),
    ],
)
def test_citation_faults_are_named_apart_from_the_verdict(data, tmp_path, citation, problem):
    reply = {
        "kind": "propose_verdict",
        "verdict": "TRUE_POSITIVE",
        "explanation": "x",
        "citations": [{"evidence_id": "E1", **citation}],
    }
    _run(data, tmp_path / "run", FakeOllama(json.dumps(reply)), "C")
    row = read_json(tmp_path / "run" / "r1-C-00.json")
    assert phase3_score.citation_problem(row) == problem
    assert (row["cited"] is None) == (problem is not None)
    table = phase3_score.reasoning_and_citations({0: row}, {row["finding_id"]: False})
    assert table == {f"wrong/{problem or 'valid_citation'}": 1}


def test_other_loaded_models_are_freed_before_a_run(data, tmp_path, monkeypatch):
    fake = FakeOllama()
    _run(data, tmp_path / "run", fake, "C")
    assert not fake.loaded
    monkeypatch.setattr(local_model, "sleep", lambda seconds: None)
    stuck = FakeOllama()
    stuck.loaded = frozenset({"stuck"})
    monkeypatch.setattr(
        stuck.__class__,
        "__call__",
        lambda self, endpoint, payload, *, timeout: {"models": [{"name": "stuck"}]},
    )
    with pytest.raises(ValueError, match="could not be freed"):
        phase3.unload_models(stuck)


@pytest.mark.parametrize("answer", ["TRUE_POSITIVE", "FALSE_POSITIVE"])
def test_method_arm_reports_proposed_supported_and_accepted_apart(data, tmp_path, answer):
    quote = 'statement.executeQuery("select " + part)'
    line = data.findings[0].start.line
    reply = {
        "kind": "propose_verdict",
        "verdict": answer,
        "explanation": "x",
        "citations": [{"evidence_id": "E1", "line": line, "quote": quote}],
    }
    fake = FakeOllama(json.dumps(reply))
    assert _run(data, tmp_path / "run", fake, "E", "Q-methods") == 0
    row = read_json(tmp_path / "run" / "r1-E-00.json")
    assert (row["proposed"], row["cited"], row["supported"]) == (answer,) * 3
    assert row["accepted"] == "NEEDS_REVIEW"  # The guard does not support this rule.
    assert row["state"]["uncertainty"] == []
    assert fake.chats[0]["options"]["num_ctx"] == 8192 and len(fake.chats) == 1
    table = phase3_score.reasoning_and_citations({0: row}, {row["finding_id"]: False})
    assert sum(table.values()) == 1 and next(iter(table)).endswith("valid_citation")


def _rows(verdicts):
    return {
        n: {"finding_id": str(n), **dict.fromkeys(phase3_score.VIEWS, value)}
        for n, value in enumerate(verdicts)
    }


def test_method_gate_thresholds():
    yes, no, review = "TRUE_POSITIVE", "FALSE_POSITIVE", "NEEDS_REVIEW"
    truth = {str(n): n < 12 for n in range(21)}  # 12 vulnerable alerts, then 9 safe alerts.

    def gate(verdicts, stage="development"):
        return phase3_score.method_gate(_rows(verdicts), truth, 21, stage)

    passing = [yes] * 6 + [no] * 2 + [review] * 4 + [no] * 3 + [review] * 6
    assert gate(passing)["passed"]
    assert not gate(passing, "validation")["passed"]  # Two of 12 is more than one in ten.
    assert not gate([review, *passing[1:]])["checks"]["coverage"]
    assert not gate([no, *passing[1:]])["checks"]["vulnerable"]
    assert not gate([*passing[:12], review, *passing[13:]])["checks"]["safe"]
    assert not gate([yes] * 21)["passed"]  # Always answering "vulnerable" is not enough.
    assert not gate(passing[:20])["checks"]["complete"]
