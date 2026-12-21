import json
from importlib.metadata import PackageNotFoundError, version

import pytest

from tainttrace.benchmark import PilotManifest, describe_case
from tainttrace.evaluation import map_cases, score_cases
from tainttrace.semgrep import parse_evaluation_scan, scan_for_evaluation


def _manifest(root, sources):
    cases = []
    for cid, code in sources.items():
        (root / f"{cid}.java").write_text(code, encoding="utf-8")
        cases.append(describe_case(cid, code.encode()))
    return PilotManifest(development=tuple(cases), held_out=(), unused_development_count=0)


def _match(cid, line=2, cwe="CWE-89", end_col=18):
    return {
        "check_id": "jdbc-sqli",
        "path": f"{cid}.java",
        "start": {"line": line, "col": 1},
        "end": {"line": line, "col": end_col},
        "extra": {"severity": "WARNING", "message": "SQL review", "metadata": {"cwe": cwe}},
    }


def test_scored_misses_skips_errors_and_dismissals_use_distinct_denominators(tmp_path):
    hit, miss, safe, skip, error = [f"BenchmarkTest{i:05}" for i in range(1, 6)]
    code = "class Example {\n  stmt.executeQuery(sql);\n}\n"
    manifest = _manifest(tmp_path, dict.fromkeys((hit, miss, safe, skip, error), code))
    scan = parse_evaluation_scan(
        json.dumps(
            {
                "results": [
                    _match(hit),
                    _match(safe, cwe="CWE-78"),
                    _match(safe, line=1, end_col=8),
                    _match(safe, end_col=90),
                ],
                "paths": {
                    "scanned": [f"{cid}.java" for cid in (hit, miss, safe, error)],
                    "skipped": [{"path": f"{skip}.java", "reason": "ignored"}],
                },
                "errors": [{"path": f"{error}.java", "message": "parse failure"}],
            }
        ).encode()
    )
    mapped = map_cases(manifest, scan, tmp_path)
    assert [case.status for case in mapped.cases] == [
        "scanned",
        "scanned",
        "scanned",
        "skipped",
        "errored",
    ]
    assert len(mapped.rejected) == 3
    labels = {hit: True, miss: True, safe: False, skip: False, error: True}
    baseline = score_cases(mapped, labels)
    assert (baseline.tp, baseline.fp, baseline.tn, baseline.fn) == (1, 0, 1, 1)
    assert baseline.scanner_misses == 1
    assert baseline.scoring_coverage.denominator == 5
    assert baseline.recall.denominator == 2
    assert baseline.genuine_vulnerability_retention.value == 1
    dismissed = {mapped.cases[0].findings[0].id}
    assisted = score_cases(mapped, labels, dismissed)
    assert assisted.scanner_misses == 1
    assert assisted.incorrect_dismissals == 1
    assert assisted.incorrect_dismissal_rate.value == 1
    assert assisted.precision.value is None


@pytest.mark.parametrize("paths", [{}, {"scanned": ["BenchmarkTest00001.java"]}])
def test_unscorable_coverage_is_not_a_true_negative(tmp_path, paths):
    cid = "BenchmarkTest00001"
    manifest = _manifest(tmp_path, {cid: "class Example {}\n"})
    raw = json.dumps({"results": [], "paths": paths}).encode()
    mapped = map_cases(manifest, parse_evaluation_scan(raw), tmp_path)
    scored = score_cases(mapped, {cid: False})
    assert scored.selected == 1 and scored.scored == 0
    assert scored.tn == scored.fn == 0
    assert scored.recall.value is None
    assert scored.false_positive_rate.denominator == 0


def test_a_second_alert_keeps_the_case_in_review(tmp_path):
    cid = "BenchmarkTest00001"
    code = "class Example {\n  stmt.executeQuery(sql);\n  stmt.executeUpdate(sql);\n}\n"
    manifest = _manifest(tmp_path, {cid: code})
    scan = parse_evaluation_scan(
        json.dumps(
            {
                "results": [_match(cid, line=2), _match(cid, line=3)],
                "paths": {"scanned": [f"{cid}.java"]},
            }
        ).encode()
    )
    mapping = map_cases(manifest, scan, tmp_path)
    findings = mapping.cases[0].findings
    assert len(findings) == 2
    assert score_cases(mapping, {cid: True}, {findings[0].id}).tp == 1
    assert (
        score_cases(mapping, {cid: True}, {item.id for item in findings}).incorrect_dismissals == 1
    )


def test_live_evaluation_scan_to_case_score(tmp_path):
    try:
        version("semgrep")
    except PackageNotFoundError:
        pytest.skip("Semgrep CE is an optional dependency")
    root = tmp_path / "source"
    root.mkdir()
    positive, negative = "BenchmarkTest00001", "BenchmarkTest00002"
    manifest = _manifest(
        root,
        {
            positive: 'class Example { void run() { stmt.executeQuery("test" + input); } }\n',
            negative: 'class Example { void run() { conn.prepareStatement("test"); } }\n',
        },
    )
    rule = tmp_path / "fixture-rule.yaml"
    rule.write_text(
        "rules:\n- id: jdbc-sqli\n  languages: [java]\n  severity: WARNING\n"
        "  message: Fixture-only SQL review\n  metadata: {cwe: CWE-89}\n"
        "  pattern: $STMT.executeQuery($LEFT + $RIGHT)\n",
        encoding="utf-8",
    )
    found = scan_for_evaluation(root, rule)
    result = score_cases(map_cases(manifest, found, root), {positive: True, negative: False})
    assert result.scored == 2
    assert (result.tp, result.fp, result.tn, result.fn) == (1, 0, 1, 0)
