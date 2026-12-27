"""Test the advisory decision paths without a scanner, images or advisory network."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import ci_advisories  # noqa: E402


def test_only_the_reviewed_identity_is_accepted(capsys):
    identity = "sample==1.0"
    accepted = {identity: ["GHSA-reviewed"]}
    reviewed = {(identity, "GHSA-reviewed")}
    assert not ci_advisories.report("PyPI", reviewed, accepted, "2099-01-01")
    assert ci_advisories.report("PyPI", reviewed, accepted, "2000-01-01")
    new_version = {("sample==1.1", "GHSA-reviewed")}
    new_advisory = {(identity, "GHSA-new")}
    assert ci_advisories.report(
        "PyPI", reviewed | new_version | new_advisory, accepted, "2099-01-01"
    )
    log = capsys.readouterr().out
    assert "open, reviewed sample==1.0 GHSA-reviewed" in log
    assert "REVIEW REQUIRED sample==1.1 GHSA-reviewed" in log
    assert "REVIEW REQUIRED sample==1.0 GHSA-new" in log


@pytest.mark.parametrize(
    "response",
    [{"results": []}, {"results": [{"vulns": [], "next_page_token": "more"}]}],
)
def test_incomplete_osv_responses_fail(monkeypatch, response):
    monkeypatch.setattr(ci_advisories, "fetch", lambda *args: json.dumps(response))
    with pytest.raises(ValueError, match="[Ii]ncomplete"):
        ci_advisories.python_findings({"sample": "1.0"})


def test_osv_outage_returns_a_failing_command_status(monkeypatch, capsys, tmp_path):
    def offline(*args):
        raise OSError("fixture advisory service offline")

    monkeypatch.setattr(ci_advisories, "fetch", offline)
    policy = {"python": {}, "review_by": "2099-01-01"}
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy), encoding="utf-8")
    monkeypatch.setattr(ci_advisories, "POLICY", path)
    monkeypatch.setattr(sys, "argv", ["ci_advisories.py", "python"])
    with pytest.raises(SystemExit, match="1"):
        ci_advisories.main()
    assert "security check failed" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("exit_code", "stderr", "message"),
    [
        (127, "", "could not complete"),
        (0, "ERROR: advisory service unavailable", "could not complete"),
        (1, "", "report and exit code disagree"),
    ],
)
def test_image_scanner_errors_cannot_pass_the_gate(
    monkeypatch, tmp_path, exit_code, stderr, message
):
    report = {"results": [], "image_metadata": {"os": "Debian GNU/Linux 13 (trixie)"}}

    def run(command, **kwargs):
        if command[0] == "docker":
            return subprocess.CompletedProcess(command, 0)
        return subprocess.CompletedProcess(command, exit_code, json.dumps(report), stderr)

    monkeypatch.setattr(ci_advisories.subprocess, "run", run)
    with pytest.raises(ValueError, match=message):
        ci_advisories.scan_image("osv-scanner", "fixture:local", tmp_path / "image.tar")
