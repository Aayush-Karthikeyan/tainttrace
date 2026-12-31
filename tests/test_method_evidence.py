import json

import pytest

from tainttrace import method_evidence, verdict
from tainttrace.evidence import EvidenceLocationError, RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.investigation import InvestigationState
from tainttrace.java_resolution import resolve_call
from tainttrace.method_evidence import collect_methods, model_context
from tainttrace.phase3 import review_methods
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import scan_for_review, snapshot_digest, validate_verdict

SINK = "statement.executeQuery(sql);"
RULE = "java-jdbc-query-concatenation"


def make(tmp_path, body, members="", *, sink=SINK, rule="jdbc-sqli", extra=None, reported=None):
    """Write one servlet and return its evidence reader and the alert on the sink."""
    source = f"""package app;
import javax.servlet.http.HttpServlet; import javax.servlet.http.HttpServletRequest;
class Case extends HttpServlet {{
    void run(HttpServletRequest request, java.sql.Statement statement) throws Exception {{
        String value = request.getParameter("q");
        {body}
        {sink}
    }}
    {members}
}}
"""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Case.java").write_text(source, encoding="utf-8", newline="\n")
    for name, text in (extra or {}).items():
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    call = reported or sink.rstrip(";")
    start = source.index(call)
    line, column = source[:start].count("\n") + 1, start - source.rfind("\n", 0, start)
    alert = Finding(
        rule_id=rule,
        path="Case.java",
        start={"line": line, "col": column},
        end={"line": line + call.count("\n"), "col": column + len(call.rsplit("\n")[-1])},
        cwe_ids=("CWE-89",),
        message="synthetic",
        severity="WARNING",
    )
    return RepositoryEvidence(root), alert


def model(answer, citations=(), sent=None):
    def request(endpoint, payload, *, timeout):
        if sent is not None:
            sent.append(json.loads(payload["messages"][1]["content"]))
        content = {
            "kind": "propose_verdict",
            "verdict": answer,
            "explanation": "x",
            "citations": [dict(zip(("evidence_id", "line", "quote"), c)) for c in citations],
        }
        return {"message": {"content": json.dumps(content)}, "done": True, "done_reason": "stop"}

    return request


def review(repository, alert, request):
    return review_methods(
        alert, repository, snapshot_id=snapshot_digest(repository), request=request
    )


# Complete methods and named gaps


def test_reported_method_and_nested_helpers_are_complete(tmp_path):
    repository, alert = make(
        tmp_path,
        "String sql = new Inner().pick(value);",
        """private static String keep(String text) { return text; }
    private class Inner {
        String pick(String text) {
            java.util.List<String> list = new java.util.ArrayList<String>();
            list.add(text);
            return "x";
        }
    }""",
    )
    evidence = collect_methods(repository, alert)
    assert evidence.gaps == ()
    assert [record.helper_level for record in evidence.records] == [0, 1]
    assert 'return "x";' in evidence.records[1].span.text
    assert evidence.scanner_location.reference.start_line == alert.start.line


@pytest.mark.parametrize(
    "body, members, gap",
    [
        ("String sql = Missing.build(value);", "", "body of build"),
        ("String sql = helper(value);", "native String helper(String text);", "body of helper"),
        ("String sql = keep(value);", "", "body of keep"),
        ("String sql = new Thing(value).toString();", "", "constructor"),
        ("String sql = PREFIX + value;", 'static final String PREFIX = "a";', "PREFIX"),
        ("String sql = INHERITED + value;", "", "INHERITED"),
        ("String sql = Names.PREFIX + value;", "", "constant"),
        ('String sql = "a"; if (Missing.on()) sql = value;', "", "body of on"),
        ('String sql = "a"; switch (Missing.on()) { case 1: sql = value; }', "", "body of on"),
        (
            "java.util.List<String> all = new java.util.ArrayList<>(); Missing.fill(all); "
            "String sql = all.get(0);",
            "",
            "body of fill",
        ),
        (
            "String sql = outer(value);",
            "private static String outer(String text) { return Missing.build(text); }",
            "inside a helper",
        ),
        (
            "String sql = outer(value);",
            "static String saved; private static String outer(String text) { return saved; }",
            "field saved",
        ),
    ],
)
def test_missing_source_that_can_affect_the_query_is_a_gap(tmp_path, body, members, gap):
    repository, alert = make(tmp_path, body, members)
    gaps = collect_methods(repository, alert).gaps
    assert any(gap in item for item in gaps), gaps


def test_resource_declaration_links_the_statement_to_its_query(tmp_path):
    sink = (
        "try (java.sql.PreparedStatement ps = statement.getConnection().prepareStatement(sql)) {\n"
        "            ps.executeQuery();\n        }"
    )
    repository, alert = make(
        tmp_path, "String sql = Missing.build(value);", sink=sink, reported="ps.executeQuery()"
    )
    assert any("body of build" in item for item in collect_methods(repository, alert).gaps)


def test_code_that_cannot_affect_the_query_is_not_a_gap(tmp_path):
    repository, alert = make(
        tmp_path, 'Missing.log("start"); String sql = "a" + value; Missing.log("end");'
    )
    assert collect_methods(repository, alert).gaps == ()


def test_only_a_callback_after_the_query_text_is_ignored(tmp_path):
    callback = "new Mapper() { public String map() { return Missing.name(); } }"
    for number, (sink, complete) in enumerate(
        ((f"template.query(sql, {callback});", True), (f"template.query({callback});", False))
    ):
        folder = tmp_path / str(number)
        folder.mkdir()
        repository, alert = make(folder, 'String sql = "a" + value;', sink=sink)
        assert (collect_methods(repository, alert).gaps == ()) is complete


def test_oversized_methods_are_marked_and_not_cut_silently(tmp_path):
    filler = "\n".join(f'        String s{n} = "{"x" * 60}";' for n in range(120))
    repository, alert = make(
        tmp_path,
        "String sql = big(value);",
        "private static String big(String text) {\n"
        + "\n".join(f'        text = text + "{"x" * 150}";' for _ in range(60))
        + "\n        return text;\n    }",
    )
    evidence = collect_methods(repository, alert)
    assert any("exceeds the source budget" in item for item in evidence.gaps)
    assert all("xxx" not in record.span.text for record in evidence.records)
    other = tmp_path / "caller"
    other.mkdir()
    repository, alert = make(other, filler + '\n        String sql = "a";')
    evidence = collect_methods(repository, alert)
    assert evidence.gaps == ("The reported method is larger than the source budget.",)
    assert [record.span for record in evidence.records] == [evidence.scanner_location]


def test_unparseable_or_unsupported_source_is_a_gap(tmp_path):
    repository, alert = make(tmp_path, "String sql = value;", extra={"Bad.java": "class {{{"})
    assert collect_methods(repository, alert).gaps


# The attached location and the model's own citations


def test_attached_location_is_labelled_apart_from_evidence(tmp_path):
    repository, alert = make(tmp_path, 'String sql = "a" + value;')
    sent = []
    state = review(repository, alert, model("NEEDS_REVIEW", sent=sent))
    location = sent[0]["scanner_location"]
    assert location["attached_by"] == "application"
    assert list(location["lines"]) == [str(alert.start.line)]
    assert state.scanner_location.reference.start_line == alert.start.line
    assert state.proposed_verdict.citations == []


LINE = 6  # The line of `body` in the synthetic servlet.


@pytest.mark.parametrize(
    "citations, reason",
    [
        ((), "no_supporting_citation"),
        ((("E9", LINE, "String sql"),), "unknown_evidence_id"),
        ((("E1", LINE, "String sql = value"),), "quote_not_on_line"),
        ((("E1", LINE + 1, 'String sql = "a"'),), "quote_not_on_line"),
        ((("E1", 900, "String sql"),), "quote_not_on_line"),
        ((("E1", LINE, "= "),), "no_relevant_citation"),
        ((("E1", LINE + 2, "}"),), "no_relevant_citation"),
        ((("E1", LINE, 'String sql = "a"'), ("E1", LINE, "invented")), "quote_not_on_line"),
    ],
)
@pytest.mark.parametrize("answer", ["FALSE_POSITIVE", "TRUE_POSITIVE"])
def test_attached_location_never_replaces_a_model_citation(tmp_path, answer, citations, reason):
    repository, alert = make(tmp_path, 'String sql = "a" + value;')
    state = review(repository, alert, model(answer, citations))
    assert state.scanner_location is not None
    assert state.termination_reason == reason
    assert state.accepted_verdict == "NEEDS_REVIEW"


def test_gap_sends_a_well_cited_verdict_to_review(tmp_path):
    repository, alert = make(tmp_path, "String sql = Missing.build(value);")
    cited = model("FALSE_POSITIVE", [("E1", LINE, "String sql = Missing.build(value)")])
    state = review(repository, alert, cited)
    assert state.termination_reason == "incomplete_evidence" and state.uncertainty
    guard = validate_verdict(repository, state, snapshot_digest(repository), None)
    assert guard.verdict == "NEEDS_REVIEW"


@pytest.mark.parametrize(
    "query, citations, accepted",
    [
        ('"select " + "1"', True, True),
        ('"select " + "1"', False, False),
        ('"select " + value', True, False),
        ('"select " + value', False, False),
    ],
)
def test_guard_decides_the_same_with_or_without_the_attached_location(
    tmp_path, monkeypatch, query, citations, accepted
):
    sink = f"statement.executeQuery({query});"
    repository, alert = make(tmp_path, "", sink=sink, rule=RULE)
    monkeypatch.setattr(
        verdict,
        "scan_directory",
        lambda root, *, timeout_seconds: ScanReport(
            findings=(alert,), scanned_paths=("Case.java",), scanner_version="1.190.0"
        ),
    )
    _, binding = scan_for_review(tmp_path / "repo")
    quotes = [("E1", alert.start.line, sink.rstrip(";"))] if citations else []
    state = review(repository, alert, model("FALSE_POSITIVE", quotes))
    bare = state.model_copy(update={"scanner_location": None})
    expected = snapshot_digest(repository)
    results = [validate_verdict(repository, item, expected, binding) for item in (state, bare)]
    assert results[0] == results[1]
    assert (results[0].verdict == "FALSE_POSITIVE") is accepted


def test_wrong_verdict_with_real_quotes_is_still_not_accepted(tmp_path):
    repository, alert = make(tmp_path, 'String sql = "a" + value;')
    wrong = model("FALSE_POSITIVE", [("E1", LINE, 'String sql = "a" + value')])
    state = review(repository, alert, wrong)
    assert state.termination_reason == "dismissal_requires_deterministic_guard"
    assert state.accepted_verdict == "NEEDS_REVIEW"
    guard = validate_verdict(repository, state, snapshot_digest(repository), None)
    assert guard.verdict == "NEEDS_REVIEW"


def test_model_failures_and_old_records(tmp_path):
    repository, alert = make(tmp_path, 'String sql = "a" + value;')

    def broken(endpoint, payload, *, timeout):
        raise TimeoutError

    state = review(repository, alert, broken)
    assert state.termination_reason == "model_timeout" and state.proposed_verdict is None
    saved = state.model_dump(mode="json")
    del saved["scanner_location"]  # Records written before Phase 3.2 have no such field.
    assert InvestigationState.model_validate(saved).scanner_location is None


def test_redacted_text_and_original_text_must_both_hold_the_quote(tmp_path):
    repository, alert = make(tmp_path, 'String sql = "a" + value; // secret remark')
    evidence = collect_methods(repository, alert)
    context = model_context(alert, evidence).model_dump_json()
    assert "secret remark" not in context
    state = review(repository, alert, model("TRUE_POSITIVE", [("E1", LINE, "// secret remark")]))
    assert state.termination_reason == "quote_not_on_line"
    assert method_evidence.SOURCE_BYTES == 8192


# Member classes that the resolver may and may not follow


@pytest.mark.parametrize(
    "member, call, status",
    [
        ("class Inner { String go(String t) { return t; } }", "new Inner().go(value)", True),
        ("static class Inner { String go(String t) { return t; } }", "new Inner().go(value)", True),
        ("class Inner { int n; String go(String t) { return t; } }", "new Inner().go(value)", False),
        ("class Inner { Inner() {} String go(String t) { return t; } }", "new Inner().go(value)", False),
        ("class Inner { { } String go(String t) { return t; } }", "new Inner().go(value)", False),
        ("class Inner extends Other { String go(String t) { return t; } }", "new Inner().go(value)", False),
        ("abstract class Inner { String go(String t) { return t; } }", "new Inner().go(value)", False),
        ("class Inner { String go(String t) { return t; } }", "new Inner(1).go(value)", False),
        ("class Inner { String go(String t) { return t; } }", "new Inner() { }.go(value)", False),
        ("class Inner { String go(String t) { return t; } }", "this.new Inner().go(value)", False),
        ("class Inner { String go(int t) { return null; } }", "new Inner().go(value)", False),
    ],
)  # fmt: skip
def test_member_class_calls(tmp_path, member, call, status):
    repository, alert = make(tmp_path, f"String sql = {call};", member)
    result = resolve_call(repository, "Case.java", LINE)
    assert (result.status == "resolved") is status


def test_local_class_hides_a_member_class(tmp_path):
    repository, alert = make(
        tmp_path,
        "class Inner { String go(String t) { return null; } } String sql = new Inner().go(value);",
        "class Inner { String go(String t) { return t; } }",
    )
    assert collect_methods(repository, alert).gaps


def test_loop_variable_has_its_declared_type_only_inside_the_loop(tmp_path):
    keep = "private static String keep(String text) { return text; }"
    repository, alert = make(
        tmp_path,
        'String sql = "a"; for (String item : request.getParameterValues("q")) sql = keep(item);',
        keep,
    )
    assert collect_methods(repository, alert).gaps == ()


# Line numbers


@pytest.mark.parametrize("character", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\x1e"])
def test_only_java_line_ends_move_the_alert(tmp_path, character):
    repository, alert = make(tmp_path, f'/* {character} */ String sql = "a" + value;')
    evidence = collect_methods(repository, alert)
    assert evidence.scanner_location.text.strip() == SINK
    (method,) = evidence.records
    line = alert.start.line - method.span.reference.start_line
    assert SINK in method.model_lines[line]


def test_a_lone_carriage_return_cannot_move_the_alert_to_other_code(tmp_path):
    """Semgrep counts only line feeds. Java also ends a line at a lone carriage return, so the
    reported line number would name the harmless query above the reported one."""
    body = 'statement.executeQuery("a" + "b"); /* \r */ String sql = "a" + value;'
    repository, alert = make(tmp_path, body)
    assert "\r" in (tmp_path / "repo" / "Case.java").read_bytes().decode()
    with pytest.raises(EvidenceLocationError):
        collect_methods(repository, alert)
    with pytest.raises(EvidenceLocationError):
        repository.read_alert("Case.java", alert.start.line, alert.end.line)
