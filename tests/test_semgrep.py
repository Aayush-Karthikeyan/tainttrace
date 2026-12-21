import json
import subprocess
from pathlib import Path

import pytest

from tainttrace import semgrep
from tainttrace.semgrep import ScanError, parse_semgrep_json, scan_directory

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def recorded_report():
    return json.loads((FIXTURES / "semgrep-ce-1.190.0.json").read_bytes())


def test_parses_recorded_ce_output(recorded_report):
    report = parse_semgrep_json(json.dumps(recorded_report))
    assert report.scanner_version == "1.190.0"
    assert report.scanned_paths == ("ConcatenatedQuery.java", "ParameterizedQuery.java")
    (finding,) = report.findings
    assert finding.model_dump(exclude={"id"}) == {
        "scanner": "semgrep",
        "rule_id": "java-jdbc-query-concatenation",
        "path": "ConcatenatedQuery.java",
        "start": {"line": 6, "col": 9},
        "end": {"line": 6, "col": 82},
        "severity": "WARNING",
        "message": "Review SQL assembled by concatenation. Use a parameterized query for values.",
        "cwe_ids": ("CWE-89",),
        "snippet": None,
    }


def test_location_id_is_stable_across_path_spellings_and_message_changes(recorded_report):
    match = recorded_report["results"][0]
    match["path"] = "src/ConcatenatedQuery.java"
    expected = parse_semgrep_json(json.dumps(recorded_report)).findings[0]
    match["path"] = r".\src\ConcatenatedQuery.java"
    match["extra"]["message"] = "Revised text"
    normalized = parse_semgrep_json(json.dumps(recorded_report)).findings[0]
    assert normalized.path == expected.path
    assert normalized.id == expected.id
    match["end"]["col"] += 1
    assert parse_semgrep_json(json.dumps(recorded_report)).findings[0].id != expected.id


def test_empty_results_show_whether_files_were_scanned():
    report = parse_semgrep_json('{"results":[],"errors":[],"paths":{"scanned":["Clean.java"]}}')
    assert report.findings == ()
    assert report.scanned_paths == ("Clean.java",)
    assert parse_semgrep_json('{"results":[]}').scanned_paths is None
    assert parse_semgrep_json('{"results":[],"paths":{"scanned":[]}}').scanned_paths == ()


def test_optional_fields_may_be_missing(recorded_report):
    match = recorded_report["results"][0]
    del match["extra"]["metadata"]
    del match["extra"]["lines"]
    (finding,) = parse_semgrep_json(json.dumps(recorded_report)).findings
    assert finding.cwe_ids == ()
    assert finding.snippet is None


def test_accepts_available_snippet_and_single_cwe_string(recorded_report):
    extra = recorded_report["results"][0]["extra"]
    extra["lines"] = "statement.executeQuery(query)"
    extra["metadata"]["cwe"] = "cwe-89: SQL Injection"
    (finding,) = parse_semgrep_json(json.dumps(recorded_report)).findings
    assert finding.cwe_ids == ("CWE-89",)
    assert finding.snippet == "statement.executeQuery(query)"


@pytest.mark.parametrize("raw", ["", "not JSON", "[]", "{}", '{"results": {}}', '{"results":[{}]}'])
def test_rejects_invalid_report(raw):
    with pytest.raises(ScanError, match="Invalid Semgrep output"):
        parse_semgrep_json(raw)


@pytest.mark.parametrize(
    "path",
    [
        "../outside.java",
        r"src\..\outside.java",
        r"C:\outside.java",
        r"C:outside.java",
        r"\\host\share\outside.java",
        "/outside.java",
        "src/File.java:stream",
        "src/NUL.java",
        "src/File.java/",
        "",
    ],
)
def test_rejects_unsafe_finding_paths(recorded_report, path):
    recorded_report["results"][0]["path"] = path
    with pytest.raises(ScanError, match="Invalid Semgrep output"):
        parse_semgrep_json(json.dumps(recorded_report))


def test_rejects_unsafe_scanned_path(recorded_report):
    recorded_report["paths"]["scanned"] = ["../outside.java"]
    with pytest.raises(ScanError, match="Invalid Semgrep output"):
        parse_semgrep_json(json.dumps(recorded_report))


@pytest.mark.parametrize("start", [{"line": "6", "col": 9}, {"line": 7, "col": 9}])
def test_rejects_noninteger_or_backwards_ranges(recorded_report, start):
    recorded_report["results"][0]["start"] = start
    with pytest.raises(ScanError, match="Invalid Semgrep output"):
        parse_semgrep_json(json.dumps(recorded_report))


def test_json_scan_errors_do_not_become_empty_success():
    raw = '{"results":[],"errors":[{"type":"Parse error","message":"Cannot parse Java."}]}'
    with pytest.raises(ScanError, match="Cannot parse Java"):
        parse_semgrep_json(raw)


def test_rejects_missing_scan_root(tmp_path):
    with pytest.raises(ScanError, match="Cannot inspect"):
        scan_directory(tmp_path / "missing")


def test_rejects_ignore_directives_before_invocation(tmp_path):
    (tmp_path / ".semgrepignore").write_text(":include ../external-ignore\n", encoding="utf-8")
    with pytest.raises(ScanError, match="directives are unsupported"):
        scan_directory(tmp_path)


@pytest.fixture
def fake_scanner_install(tmp_path, monkeypatch):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in ("semgrep", "semgrep.exe"):
        (scripts / name).touch()
    monkeypatch.setattr(semgrep.sysconfig, "get_path", lambda _: str(scripts))
    root = tmp_path / "sources"
    root.mkdir()
    return root


def test_reports_subprocess_error(fake_scanner_install, monkeypatch):
    def fail(command, **arguments):
        assert arguments["cwd"] == fake_scanner_install
        assert arguments["timeout"] == 60
        assert "--metrics=off" in command
        assert "--no-git-ignore" in command
        assert not arguments.get("shell")
        arguments["stdout"].write(b'{"results":[],"errors":[{"message":"bad rule"}]}')
        return subprocess.CompletedProcess(command, 2)

    monkeypatch.setattr(semgrep.subprocess, "run", fail)
    with pytest.raises(ScanError, match="status 2.*bad rule"):
        scan_directory(fake_scanner_install)


def test_reports_subprocess_timeout(fake_scanner_install, monkeypatch):
    def time_out(command, **arguments):
        raise subprocess.TimeoutExpired(command, arguments["timeout"])

    monkeypatch.setattr(semgrep.subprocess, "run", time_out)
    with pytest.raises(ScanError, match="timed out after 0.1 seconds"):
        scan_directory(fake_scanner_install, timeout_seconds=0.1)
