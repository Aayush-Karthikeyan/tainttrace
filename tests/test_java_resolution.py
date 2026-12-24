from pathlib import Path

import pytest

from tainttrace.evidence import EvidenceError, EvidenceLimits, RepositoryEvidence
from tainttrace.java_resolution import resolve_call

FIXTURE = Path(__file__).with_name("fixtures") / "java_resolution"
REQUESTS = "app/Requests.java"


def _line(root, path, code):
    return next(
        number
        for number, line in enumerate((root / path).read_text(encoding="utf-8").splitlines(), 1)
        if code in line
    )


def _fixture_call(code, **kwargs):
    return resolve_call(
        RepositoryEvidence(FIXTURE), REQUESTS, _line(FIXTURE, REQUESTS, code), **kwargs
    )


def test_imported_helper_returns_actual_implementation_and_verified_provenance():
    result = _fixture_call("return SqlHelpers.sanitizeForSql")
    assert result.status == "resolved" and result.complete
    assert result.caller == "app.Requests.start"
    assert result.target.owner == "helpers.SqlHelpers"
    assert result.target.parameter_types == ("java.lang.String",)
    assert result.target.implementation.reference.path == "helpers/SqlHelpers.java"
    assert "return value;" in result.target.implementation.text
    assert RepositoryEvidence(FIXTURE).read_reference(result.target.implementation.reference) == (
        result.target.implementation
    )


def test_retrieves_parameter_binding_with_unknown_library_calls():
    result = _fixture_call("return SqlHelpers.parameterizedLookup")
    assert result.status == "resolved" and not result.complete
    assert "WHERE name = ?" in result.target.implementation.text
    assert "statement.setString(1, account)" in result.target.implementation.text
    assert {item.call.method: item.status for item in result.calls} == {
        "prepareStatement": "unresolved",
        "setString": "unresolved",
    }


def test_overloads_require_an_exact_known_signature():
    unknown = _fixture_call("return SqlHelpers.choose(null)")
    assert unknown.status == "ambiguous" and unknown.target is None
    exact = _fixture_call('return SqlHelpers.choose("account")')
    assert exact.status == "resolved"
    assert exact.target.parameter_types == ("java.lang.String",)


def test_qualified_and_implicit_calls_follow_a_bounded_chain():
    result = _fixture_call("return helpers.SqlHelpers.forward")
    assert result.complete and result.target.method == "forward"
    assert result.calls[0].target.method == "sanitizeForSql"
    assert result.calls[0].caller == "helpers.SqlHelpers.forward"
    limited = _fixture_call("return helpers.SqlHelpers.forward", max_depth=1)
    assert not limited.complete and limited.calls[0].status == "limit"


def test_missing_receiver_and_recursion_are_explicit():
    missing = _fixture_call("return External.clean")
    assert missing.status == "unresolved" and missing.target is None
    recursive = _fixture_call("return SqlHelpers.repeat")
    assert recursive.status == "resolved" and not recursive.complete
    assert recursive.calls[0].status == "recursive"
    assert recursive.calls[0].target is None


def test_final_class_instance_receiver():
    result = _fixture_call("return helper.passThrough")
    assert result.complete and result.target.method == "passThrough"


def test_column_disambiguates_calls_on_the_same_line():
    result = _fixture_call('return SqlHelpers.choose("x")')
    assert result.status == "ambiguous"
    assert [site.method for site in result.alternatives] == ["choose", "sanitizeForSql"]
    exact = _fixture_call('return SqlHelpers.choose("x")', column=result.alternatives[1].column)
    assert exact.complete and exact.target.method == "sanitizeForSql"


def _write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def test_duplicate_class_and_overrideable_method_are_not_resolved(tmp_path):
    _write(tmp_path, "Caller.java", "class Caller { String f(A x) { return x.clean(); } }\n")
    _write(tmp_path, "A.java", 'class A { String clean() { return "a"; } }\n')
    evidence = RepositoryEvidence(tmp_path)
    assert resolve_call(evidence, "Caller.java", 1).status == "unsupported"
    _write(tmp_path, "Duplicate.java", 'class A { String clean() { return "again"; } }\n')
    assert resolve_call(evidence, "Caller.java", 1).status == "ambiguous"


def test_local_variable_shadows_class_name(tmp_path):
    _write(tmp_path, "Caller.java", "class Caller { String f(B A) { return A.clean(); } }\n")
    _write(tmp_path, "A.java", 'class A { static String clean() { return "class"; } }\n')
    _write(tmp_path, "B.java", 'final class B { String clean() { return "instance"; } }\n')
    result = resolve_call(RepositoryEvidence(tmp_path), "Caller.java", 1)
    assert result.complete and result.target.owner == "B"


def test_parse_error_and_missing_body_are_conservative(tmp_path):
    _write(
        tmp_path,
        "Caller.java",
        "class Caller { static native String clean(); String f() { return clean(); } }\n",
    )
    evidence = RepositoryEvidence(tmp_path)
    assert resolve_call(evidence, "Caller.java", 1).status == "unresolved"
    _write(tmp_path, "Broken.java", "class Broken {\n")
    assert resolve_call(evidence, "Caller.java", 1).status == "unsupported"


def test_parser_respects_evidence_paths_and_cumulative_bytes():
    evidence = RepositoryEvidence(FIXTURE)
    with pytest.raises(EvidenceError):
        resolve_call(evidence, "../Outside.java", 1)
    restricted = RepositoryEvidence(FIXTURE, limits=EvidenceLimits(max_search_bytes=32))
    with pytest.raises(EvidenceError, match="Total search input"):
        resolve_call(
            restricted, REQUESTS, _line(FIXTURE, REQUESTS, "return SqlHelpers.sanitizeForSql")
        )


def test_bare_cr_and_utf8_method_name_columns_match_evidence(tmp_path):
    line = '  String f() { String sample = "café"; return Helper.read(); }'
    _write(tmp_path, "Caller.java", "class Caller {\r" + line + "\r}\r")
    _write(tmp_path, "Helper.java", 'class Helper { static String read() { return "x"; } }\n')
    column = len(line.split("read")[0].encode()) + 1
    result = resolve_call(RepositoryEvidence(tmp_path), "Caller.java", 2, column=column)
    assert result.complete and result.call.column == column
    assert result.call.source.start_line == 2


def test_array_argument_is_not_treated_as_a_scalar(tmp_path):
    _write(
        tmp_path,
        "Caller.java",
        "class Caller { String f(String values[]) { return Lib.read(values); } }\n",
    )
    _write(
        tmp_path, "Lib.java", "class Lib { static String read(String value) { return value; } }\n"
    )
    result = resolve_call(RepositoryEvidence(tmp_path), "Caller.java", 1)
    assert result.status == "unresolved" and result.target is None


def test_nested_mutual_recursion_is_exposed_without_repeating_bodies(tmp_path):
    _write(tmp_path, "A.java", "class A { static String one() { return B.two(); } }\n")
    _write(tmp_path, "B.java", "class B { static String two() { return A.one(); } }\n")
    result = resolve_call(RepositoryEvidence(tmp_path), "A.java", 1)
    assert result.target.owner == "B"
    assert result.calls[0].status == "recursive"
    assert not result.complete


def test_resolver_never_expands_a_body_past_the_evidence_span_limit(tmp_path):
    _write(tmp_path, "Caller.java", "class Caller { String f() { return Lib.read(); } }\n")
    _write(tmp_path, "Lib.java", 'class Lib {\n  static String read() {\n    return "x";\n  }\n}\n')
    evidence = RepositoryEvidence(tmp_path, limits=EvidenceLimits(max_span_lines=2))
    result = resolve_call(evidence, "Caller.java", 1)
    assert result.status == "limit" and result.target is None


def test_call_budget_stops_a_broad_helper_body(tmp_path):
    _write(tmp_path, "Caller.java", "class Caller { void f() { Lib.fanOut(); } }\n")
    _write(
        tmp_path,
        "Lib.java",
        (
            "class Lib {\n  static void fanOut() {\n"
            + "    leaf();\n" * 20
            + "  }\n  static void leaf() {}\n}\n"
        ),
    )
    result = resolve_call(RepositoryEvidence(tmp_path), "Caller.java", 1)
    assert result.status == "resolved" and not result.complete
    assert len(result.calls) == 16
    assert result.calls[-1].status == "limit"


SERVLET = "import javax.servlet.http.HttpServlet;"


def _servlet(
    tmp_path, body, *, header="class Case extends HttpServlet", imports=SERVLET, extra=None
):
    source = f"""package app;
{imports}
{header} {{
    void run(String value) {{
        {body}
    }}
    private static String keep(String value) {{ return value; }}
    static String open(String value) {{ return value; }}
    private String own(String value) {{ return value; }}
}}
"""
    (tmp_path / "Case.java").write_text(source, encoding="utf-8")
    for name, text in (extra or {}).items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    line = next(n for n, text in enumerate(source.splitlines(), 1) if body in text)
    return resolve_call(RepositoryEvidence(tmp_path), "Case.java", line)


@pytest.mark.parametrize(
    "header, imports",
    [
        ("class Case extends HttpServlet", SERVLET),
        ("class Case extends javax.servlet.http.HttpServlet", ""),
    ],
)
def test_private_static_call_inside_a_reviewed_subclass(tmp_path, header, imports):
    result = _servlet(tmp_path, "keep(value);", header=header, imports=imports)
    assert result.status == "resolved" and result.target.method == "keep"


@pytest.mark.parametrize(
    "body",
    [
        "open(value);",
        "own(value);",
        "this.keep(value);",
        "Case.keep(value);",
        "log(value);",
        "keep(null);",
    ],
)
def test_other_targets_inside_a_reviewed_subclass_stay_unresolved(tmp_path, body):
    assert _servlet(tmp_path, body).status != "resolved"


@pytest.mark.parametrize(
    "header, imports",
    [
        ("class Case extends Base", SERVLET),
        ("class Case extends HttpServlet", "import javax.servlet.http.*;"),
        ("class Case extends HttpServlet", "import other.HttpServlet;"),
        ("class Case extends HttpServlet implements Runnable", SERVLET),
        ("class Case<T> extends HttpServlet", SERVLET),
    ],
)
def test_unreviewed_class_shapes_are_not_examined(tmp_path, header, imports):
    result = _servlet(tmp_path, "keep(value);", header=header, imports=imports)
    assert result.status == "unsupported"


def test_snapshot_declaration_of_a_reviewed_name_disables_the_rule(tmp_path):
    fake = "package javax.servlet.http; public class HttpServlet {}"
    result = _servlet(tmp_path, "keep(value);", extra={"HttpServlet.java": fake})
    assert result.status == "unsupported"


def test_supported_helper_resolves_from_a_reviewed_subclass_but_not_the_reverse(tmp_path):
    helper = """package app;
public class Helper {
    public static String pass(String value) { return value; }
    public static void back(String value) { Case.open(value); }
}
"""
    result = _servlet(tmp_path, "Helper.pass(value);", extra={"Helper.java": helper})
    assert result.status == "resolved" and result.target.owner == "app.Helper"
    chain = _servlet(tmp_path, "Helper.back(value);", extra={"Helper.java": helper})
    assert chain.calls[0].status == "unsupported"
