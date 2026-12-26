"""Shared helpers for the application tests: a project with one alert, and a slow scripted model."""

import time
from pathlib import Path

from test_method_evidence import make
from test_method_review import BODY, Ollama

from tainttrace.app.config import AppConfig, Project
from tainttrace.app.records import project_key
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, _finding_hash, snapshot_digest

PROJECT = "orders"


def project_with_alert(tmp_path: Path, key: str = PROJECT, body: str = BODY):
    """A servlet with one SQL alert, and the matching scan that the worker would record."""
    repository, alert = make(tmp_path, body)
    root = tmp_path / "repo"
    project = Project(key, key.title(), root, project_key(root))
    binding = ScanBinding(
        snapshot_sha256=snapshot_digest(repository), finding_hashes=(_finding_hash(alert),)
    )
    report = ScanReport(findings=(alert,), scanner_version="test", scanned_paths=("Case.java",))
    return project, repository, alert, report, binding


def config_for(*projects: Project) -> AppConfig:
    return AppConfig({project.key: project for project in projects})


def fake_scan(monkeypatch, report: ScanReport, binding: ScanBinding) -> None:
    """Replace the Semgrep run with its known result, so that tests do not depend on Semgrep."""
    from tainttrace.app import worker

    monkeypatch.setattr(worker, "scan_for_review", lambda directory, **_: (report, binding))


class Slow(Ollama):
    """A scripted model that takes a while to answer, as a real one does."""

    def __init__(self, seconds: float, **changes) -> None:
        super().__init__(**changes)
        self.seconds = seconds

    def __call__(self, endpoint, payload, *, timeout):
        if endpoint == "/api/chat":
            time.sleep(self.seconds)
        return super().__call__(endpoint, payload, timeout=timeout)
