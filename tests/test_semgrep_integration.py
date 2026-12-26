import os
import signal
import subprocess
import sys
import time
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


SCAN = """
import signal, sys, threading
from pathlib import Path
from tainttrace.semgrep import ignore_interrupts, scan_directory

signal.signal(signal.SIGBREAK, lambda *_: print("interrupted", flush=True))

def scan():
    ignore_interrupts.set(True)
    print("scanning", flush=True)
    print(len(scan_directory(Path(sys.argv[1])).findings), "alert", flush=True)

thread = threading.Thread(target=scan)
thread.start()
while thread.is_alive():
    thread.join(0.1)
"""


@pytest.mark.skipif(os.name != "nt", reason="Windows sends Ctrl+C to every program in a console.")
def test_an_interrupt_does_not_stop_a_scan_that_a_worker_will_finish(live_scanner_version):
    process = subprocess.Popen(
        [sys.executable, "-c", SCAN, str(FIXTURES)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )  # fmt: skip
    assert process.stdout.readline().strip() == "scanning"
    time.sleep(1.5)  # Semgrep is running now.
    process.send_signal(signal.CTRL_BREAK_EVENT)
    output = process.communicate(timeout=90)[0]
    assert output.split("\n")[:2] == ["interrupted", "1 alert"], output
