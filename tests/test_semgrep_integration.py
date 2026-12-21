from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

from tainttrace.semgrep import scan_directory

FIXTURES = Path(__file__).parent / "fixtures" / "java"


@pytest.fixture
def live_scanner_version():
    try:
        return version("semgrep")
    except PackageNotFoundError:
        pytest.skip("Semgrep CE is an optional dependency")


def test_live_scan_with_both_java_fixtures(live_scanner_version):
    report = scan_directory(FIXTURES)
    assert report.scanner_version == live_scanner_version
    assert set(report.scanned_paths or ()) == {"ConcatenatedQuery.java", "ParameterizedQuery.java"}
    (finding,) = report.findings
    assert finding.path == "ConcatenatedQuery.java"
    assert finding.rule_id == "java-jdbc-query-concatenation"
    assert finding.start.line == 6
    assert finding.cwe_ids == ("CWE-89",)
    assert finding.snippet is None


def test_live_scan_can_return_no_findings(tmp_path, live_scanner_version):
    safe_case = "ParameterizedQuery.java"
    (tmp_path / safe_case).write_bytes((FIXTURES / safe_case).read_bytes())
    report = scan_directory(tmp_path)
    assert report.scanner_version == live_scanner_version
    assert report.scanned_paths == (safe_case,)
    assert report.findings == ()
