import json

import pytest

from tainttrace import baseline
from tainttrace.baseline import (
    Citation,
    FindingContext,
    VerdictResponse,
    classify,
    validate_evidence,
)
from tainttrace.findings import Finding, SourcePosition


@pytest.fixture
def context():
    return FindingContext(
        rule_id="jdbc-sqli",
        alert_start=2,
        alert_end=2,
        lines={1: "String sql = buildQuery();", 2: "stmt.executeQuery(sql);"},
        context_truncated=False,
    )


def test_structured_assessment_uses_only_sanitized_context(monkeypatch):
    finding = Finding(
        rule_id="jdbc-sqli",
        path="BenchmarkTest00042.java",
        start=SourcePosition(line=2, col=1),
        end=SourcePosition(line=2, col=28),
        message="private benchmark metadata",
        severity="WARNING",
    )
    source = "class BenchmarkTest00042 { // real vulnerability: true\nstmt.executeQuery(sql);\n}"

    def complete(endpoint, payload, *, timeout):
        assert endpoint == "/api/chat"
        assert payload["model"] == "qwen2.5:7b"
        assert timeout == 120
        assert "evidence" in payload["format"]["properties"]
        serialized = json.dumps(payload)
        assert "BenchmarkTest00042" not in serialized
        assert "private benchmark metadata" not in serialized
        assert "real vulnerability: true" not in serialized
        reply = {
            "verdict": "TRUE_POSITIVE",
            "explanation": "Evidence supports review.",
            "evidence": [{"path": "Source.java", "line": 2, "quote": "executeQuery(sql)"}],
        }
        return {
            "message": {"content": json.dumps(reply)},
            "done": True,
            "done_reason": "stop",
            "total_duration": 12,
            "load_duration": 3,
            "prompt_eval_count": 24,
            "eval_count": 10,
        }

    monkeypatch.setattr(baseline, "local_request", complete)
    result = classify(baseline.make_context(finding, source))
    assert result.verdict == "TRUE_POSITIVE" and result.reason == "model_verdict"
    assert result.model_load_ns == 3 and result.output_tokens == 10


def test_bad_json_and_transport_timeout_are_retained(monkeypatch, context):
    def invalid(*args, **kwargs):
        return {"message": {"content": "not JSON"}, "done": True}

    def timed_out(*args, **kwargs):
        raise TimeoutError

    for request, reason in ((invalid, "invalid_response"), (timed_out, "timeout")):
        monkeypatch.setattr(baseline, "local_request", request)
        result = classify(context)
        assert (result.verdict, result.reason) == ("NEEDS_REVIEW", reason)


def test_output_limit_counts_as_review(monkeypatch, context):
    monkeypatch.setattr(
        baseline,
        "local_request",
        lambda *args, **kwargs: {
            "message": {"content": ""},
            "done": True,
            "done_reason": "length",
        },
    )
    assert classify(context).reason == "output_limit"


@pytest.mark.parametrize(
    "line, quote, expected",
    [
        (3, "absent", "invalid_citation"),
        (2, "invented text", "invalid_citation"),
        (1, "buildQuery()", "insufficient_evidence"),
        (2, "executeQuery(sql)", "unsupported_dismissal"),
    ],
)
def test_dismissal_requires_in_scope_support(context, line, quote, expected):
    proposed = VerdictResponse(
        verdict="FALSE_POSITIVE",
        explanation="The query appears constant.",
        evidence=[Citation(path="Source.java", line=line, quote=quote)],
    )
    assert validate_evidence(proposed, context) == expected


def test_direct_literal_can_support_a_dismissal(context):
    line = 'stmt.executeQuery("SELECT id FROM accounts");'
    context.lines[2] = line
    proposed = VerdictResponse(
        verdict="FALSE_POSITIVE",
        explanation="The query is a fixed literal.",
        evidence=[Citation(path="Source.java", line=2, quote=line)],
    )
    assert validate_evidence(proposed, context) is None
    context.lines[2] += " stmt.executeQuery(sql);"
    assert validate_evidence(proposed, context) == "unsupported_dismissal"
