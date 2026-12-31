"""Checks of the GitHub workflows that need no network. They cannot replace a hosted run."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TEXTS = {
    path.name: path.read_text(encoding="utf-8")
    for path in sorted((ROOT / ".github/workflows").glob("*.yml"))
}
FILES = {name: yaml.safe_load(text) for name, text in TEXTS.items()}


def commands(name, job):
    return [step["run"] for step in FILES[name]["jobs"][job]["steps"] if "run" in step]


def test_all_four_workflows_are_here():
    assert list(FILES) == ["containers.yml", "frontend.yml", "python.yml", "security.yml"]


@pytest.mark.parametrize("name", TEXTS)
def test_a_failure_cannot_be_hidden_and_a_job_can_only_read(name):
    text, file = TEXTS[name], FILES[name]
    assert not re.search(r"continue-on-error|\|\|\s*(true|:|exit 0)|set \+e|--exitfirst", text)
    assert file["permissions"] == {"contents": "read"} and "secrets." not in text
    for job in file["jobs"].values():
        assert "permissions" not in job and job["timeout-minutes"] <= 40
    for action in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", action)


def test_both_python_jobs_run_every_test():
    for job in ("windows", "linux"):
        (suite,) = [text for text in commands("python.yml", job) if "-m pytest" in text]
        words = re.search(r"-m pytest (.+)", suite)[1].split()
        assert words == ["-q", "-rs", "-p", "no:cacheprovider"]  # No selection and no early stop.


def test_the_linux_job_gives_the_tests_every_file_that_they_read():
    (suite,) = [text for text in commands("python.yml", "linux") if "-m pytest" in text]
    listed = re.search(r"paths=\((.*?)\)", suite, re.S)[1].split()
    assert all((ROOT / path).exists() for path in listed)
    assert {
        ".github", "compose.yaml", "containers", "docs/api", "docs/configuration.md", "src", "tests",
        "frontend/scripts/next.mjs", "frontend/tests/e2e/services.py",
    } <= set(listed)  # fmt: skip


def test_the_browser_gets_a_project_without_earlier_investigations():
    steps = commands("containers.yml", "integration")
    (checks,) = [
        i
        for i, text in enumerate(steps)
        if "security workflow recovery outage logs restart" in text
    ]
    (fresh,) = [i for i, text in enumerate(steps) if text.endswith("check_compose.py remove start")]
    (browser,) = [i for i, text in enumerate(steps) if "playwright test" in text]
    assert checks < fresh < browser == fresh + 1
    assert steps[-1].endswith("check_compose.py remove")
