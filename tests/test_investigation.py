import json
from pathlib import Path
from shutil import copytree
from threading import Event

import pytest
from langsmith.run_helpers import get_tracing_context

from tainttrace.evidence import RepositoryEvidence
from tainttrace.findings import Finding, SourcePosition
from tainttrace.investigation import InvestigationLimits, InvestigationState, investigate
from tainttrace.investigation_model import OllamaInvestigationModel

ROOT = Path(__file__).with_name("fixtures") / "java_resolution"
CALLER = "app/Requests.java"


def finding(line=10, path=CALLER, cwe=("CWE-89",)):
    return Finding(
        rule_id="fixture",
        severity="WARNING",
        message="scanner-answer-metadata",
        path=path,
        start=SourcePosition(line=line, col=1),
        end=SourcePosition(line=line, col=5),
        cwe_ids=cwe,
    )


def request(kind="resolve_helper", evidence_id="E1", **params):
    return {"kind": kind, "evidence_id": evidence_id, **params}


def verdict(value="NEEDS_REVIEW", citations=None):
    return {
        "kind": "propose_verdict",
        "verdict": value,
        "citations": citations or [],
        "explanation": "Review the captured source before making a decision.",
    }


class Scripted:
    """Play back actions. A scripted lookup names a line and is sent as that call's candidate ID.

    A script that ends with a verdict repeats it when the graph returns that verdict for evidence.
    """

    def __init__(self, *actions):
        self.actions = iter(actions)
        self.calls = []
        self.candidates = {}

    def select(self, context, action):
        for item in (*context.helper_candidates, *context.other_calls):
            self.candidates.setdefault(item.line, item.candidate_id)
        extra = {k: v for k, v in action.items() if k not in ("kind", "evidence_id", "line")}
        return {
            "kind": "select_helper",
            "candidate_id": self.candidates[action["line"]],
            **extra,
        }

    def respond(self, context, *, timeout):
        assert timeout > 0
        assert get_tracing_context()["enabled"] is False
        self.calls.append(context)
        returned = getattr(context, "verdict_withheld", False)
        action = next(self.actions, self.last) if returned else next(self.actions)
        self.last = action
        action = action(context) if callable(action) else action
        if isinstance(action, dict) and action["kind"] == "resolve_helper":
            action = self.select(context, action)
        return action if isinstance(action, str) else json.dumps(action)


def run(model, *, alert=None, root=ROOT, limits=None):
    return investigate(
        alert or finding(),
        RepositoryEvidence(root),
        snapshot_id="fixture-2c",
        model=model,
        limits=limits,
    )


def test_graph_retrieves_cross_file_body_and_runs_multiple_iterations(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    model = Scripted(
        request("read_source", start_line=10, end_line=12),
        request(evidence_id="E2", line=10),
        verdict(
            "TRUE_POSITIVE",
            [
                {"evidence_id": "E2", "line": 10, "quote": "SqlHelpers.sanitizeForSql(account)"},
                {"evidence_id": "E3", "line": 9, "quote": "return value;"},
            ],
        ),
    )
    result = run(model)
    assert len(model.calls) == 3
    assert model.calls[0].evidence[0].lines[10].strip() == (
        "return SqlHelpers.sanitizeForSql(account);"
    )
    assert result.snapshot_id == "fixture-2c" and result.investigation_id
    assert len(result.evidence) == 3 and result.evidence[0].span.reference.path == CALLER
    assert result.evidence[2].span.reference.path == "helpers/SqlHelpers.java"
    assert "return value;" in result.evidence[2].span.text
    assert result.helper_calls[0].status == "resolved"
    assert result.proposed_verdict.verdict == "TRUE_POSITIVE"
    assert result.accepted_verdict == "NEEDS_REVIEW"
    assert result.termination_reason == "proposal_requires_review"
    assert [event.operation for event in result.tool_history] == [
        "initial_context",
        "read_source",
        "resolve_helper",
        "verify_evidence",
    ]
    assert result.remaining.model_calls == 0 and result.remaining.tool_calls == 2
    assert 16 * 1024 - result.remaining.context_bytes == sum(
        len(value.model_dump_json().encode()) for value in model.calls
    )
    assert 64 * 1024 - result.remaining.evidence_bytes == sum(
        event.output_bytes for event in result.tool_history
    )
    assert InvestigationState.model_validate_json(result.model_dump_json()) == result
    assert all("scanner-answer-metadata" not in call.model_dump_json() for call in model.calls)


def test_request_key_is_independent_of_the_evidence_id():
    model = Scripted(request(line=10), request(line=10))
    result = run(model)
    assert result.termination_reason == "repeated_tool_request"
    assert len(result.tool_history) == 2
    assert result.proposed_verdict is None


@pytest.mark.parametrize(
    ("action", "reason"),
    [
        (request(line=10, path="../private.java"), "invalid_model_response"),
        (request("read_source", "E4", start_line=1, end_line=2), "unknown_evidence_id"),
        ({"kind": "select_helper", "candidate_id": "C9"}, "unauthorized_candidate"),
        ({"kind": "resolve_line", "evidence_id": "E1", "line": 10}, "invalid_model_response"),
        (request("read_source", start_line=10, end_line=8), "invalid_source_range"),
        ("this is not JSON", "invalid_model_response"),
        ({"kind": "run_shell", "command": "irrelevant"}, "invalid_model_response"),
    ],
)
def test_invalid_requests_do_not_run_tools(action, reason):
    result = run(Scripted(action))
    assert result.termination_reason == reason
    assert result.accepted_verdict == "NEEDS_REVIEW"
    assert len(result.tool_history) == 1


def test_non_java_or_out_of_scope_findings_stay_in_review():
    model = Scripted()
    unauthorized = run(model, alert=finding(path="not.java"))
    assert unauthorized.termination_reason == "source_access"
    outside_cwe = run(model, alert=finding(cwe=("CWE-22",)))
    assert outside_cwe.termination_reason == "unsupported_finding"
    assert not model.calls


def test_unresolved_helper_ends_the_loop():
    lines = (ROOT / CALLER).read_text().splitlines()
    target = next(i for i, row in enumerate(lines, 1) if "External.clean" in row)
    result = run(Scripted(request(line=target)), alert=finding(line=target))
    assert result.termination_reason == "unresolved_helper"
    assert result.uncertainty == ("unresolved",)
    assert result.helper_calls[0].status == "unresolved"
    assert result.accepted_verdict == "NEEDS_REVIEW"


def test_line_with_multiple_method_calls_offers_each_call_separately():
    lines = (ROOT / CALLER).read_text().splitlines()
    target = next(i for i, row in enumerate(lines, 1) if 'return SqlHelpers.choose("x")' in row)
    model = Scripted({"kind": "select_helper", "candidate_id": "C2"}, verdict())
    result = run(model, alert=finding(line=target))
    options = model.calls[0].helper_candidates
    assert [(item.candidate_id, item.line, item.call) for item in options] == [
        ("C1", target, "SqlHelpers.choose"),
        ("C2", target, "SqlHelpers.sanitizeForSql"),
    ]
    assert [item.call.method for item in result.helper_calls] == ["sanitizeForSql"]
    assert not result.helper_calls[0].alternatives
    assert "SqlHelpers.choose on line 42 was available and was not read." in result.open_questions()
    assert result.accepted_verdict == "NEEDS_REVIEW"


def test_helper_depth_cannot_be_reset_by_targeting_a_returned_body():
    source = (ROOT / CALLER).read_text().splitlines()
    line = next(i for i, row in enumerate(source, 1) if "SqlHelpers.forward" in row)
    helpers = (ROOT / "helpers/SqlHelpers.java").read_text().splitlines()
    repeated = next(i for i, row in enumerate(helpers, 1) if "return repeat(value)" in row)
    result = run(
        Scripted(
            request(line=line),
            lambda context: request(
                "read_source",
                context.evidence[-1].evidence_id,
                start_line=repeated,
                end_line=repeated,
            ),
            request(line=repeated),
        ),
        alert=finding(line=line),
    )
    assert max(item.helper_level for item in result.evidence) == 2
    assert result.termination_reason == "helper_depth_budget"


def test_dismissal_proposal_with_exact_citation_is_never_accepted():
    result = run(
        Scripted(
            verdict(
                "FALSE_POSITIVE",
                [
                    {
                        "evidence_id": "E1",
                        "line": 10,
                        "quote": "SqlHelpers.sanitizeForSql(account)",
                    },
                ],
            )
        )
    )
    assert result.proposed_verdict.verdict == "FALSE_POSITIVE"
    assert result.accepted_verdict == "NEEDS_REVIEW"
    assert result.termination_reason == "dismissal_requires_deterministic_guard"


def test_fabricated_citation_remains_a_proposal():
    result = run(
        Scripted(
            verdict(
                "TRUE_POSITIVE",
                [
                    {"evidence_id": "E1", "line": 10, "quote": "invented_source"},
                ],
            )
        )
    )
    assert result.termination_reason == "invalid_citation"
    assert result.accepted_verdict == "NEEDS_REVIEW"


def test_changed_source_invalidates_proposal(tmp_path):
    root = tmp_path / "fixture"
    copytree(ROOT, root)

    def edit_after_capture(context):
        file = root / "helpers" / "SqlHelpers.java"
        file.write_bytes(file.read_bytes() + b"\n")
        return verdict()

    result = run(Scripted(request(line=10), edit_after_capture), root=root)
    assert result.termination_reason == "source_integrity"
    assert result.tool_history[-1].outcome == "source_integrity"
    assert result.accepted_verdict == "NEEDS_REVIEW"


def test_full_file_redaction_hides_comments_from_the_middle_of_a_block(tmp_path):
    path = tmp_path / "BenchmarkTest00001.java"
    path.write_text(
        "class BenchmarkTest00001 {\n/*\n\n\n\n\n answer label: true\n*/\n}",
        encoding="utf-8",
    )
    model = Scripted(verdict())
    result = run(model, root=tmp_path, alert=finding(7, path.name))
    assert "answer label" in result.evidence[0].span.text
    assert "answer label" not in model.calls[0].model_dump_json()
    assert "BenchmarkTest00001" not in model.calls[0].model_dump_json()


@pytest.mark.parametrize(
    ("config", "reason"),
    [
        ({"model_calls": 1}, "model_call_budget"),
        ({"tool_calls": 1}, "tool_call_budget"),
        ({"context_bytes": 1}, "source_context_budget"),
        ({"evidence_bytes": 1}, "evidence_output_budget"),
        ({"recursion_limit": 2}, "graph_recursion_limit"),
    ],
)
def test_budget_limits_terminate_conservatively(config, reason):
    result = run(Scripted(request(line=10)), limits=InvestigationLimits(**config))
    assert result.termination_reason == reason
    assert result.accepted_verdict == "NEEDS_REVIEW"
    assert result.elapsed_seconds >= 0


@pytest.mark.parametrize(
    ("limits", "reason"),
    [
        (InvestigationLimits(model_timeout=0.05, deadline=3), "model_timeout"),
        (InvestigationLimits(model_timeout=3, deadline=0.35), "overall_deadline"),
    ],
)
def test_deadline_stops_waiting_for_a_blocking_model(limits, reason):
    entered, release = Event(), Event()

    def block(context):
        entered.set()
        release.wait(5)
        return verdict()

    try:
        result = run(Scripted(block), limits=limits)
        assert entered.is_set() and not release.is_set()
        assert result.elapsed_seconds < 2
        assert result.termination_reason == reason
        assert result.proposed_verdict is None
    finally:
        release.set()


def test_tool_timeout_discards_a_late_read(monkeypatch):
    release = Event()
    reader = RepositoryEvidence(ROOT)
    original = reader.read_span

    def blocked(*args):
        release.wait(5)
        return original(*args)

    monkeypatch.setattr(reader, "read_span", blocked)
    try:
        result = investigate(
            finding(),
            reader,
            snapshot_id="fixture",
            limits=InvestigationLimits(tool_timeout=0.05),
            model=Scripted(),
        )
        assert result.termination_reason == "tool_timeout"
        assert not result.evidence and len(result.tool_history) == 1
    finally:
        release.set()


def test_local_model_adapter_uses_the_existing_loopback_client(monkeypatch):
    from tainttrace import investigation_model

    def complete(endpoint, payload, *, timeout):
        assert endpoint == "/api/chat" and timeout == 4
        assert payload["model"] == "qwen2.5:7b"
        assert payload["stream"] is False
        assert len(payload["format"]["oneOf"]) == 3
        return {"message": {"content": json.dumps(verdict())}, "done": True}

    class CapturingModel(Scripted):
        def respond(self, context, *, timeout):
            return OllamaInvestigationModel().respond(context, timeout=3.1)

    monkeypatch.setattr(investigation_model, "local_request", complete)
    limits = InvestigationLimits(evidence_follow_ups=0)
    result = run(CapturingModel(), limits=limits)
    assert result.termination_reason == "model_requested_review"
