"""Checks of the container files that need neither Docker nor a network."""

import importlib.util
import re
import sysconfig
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = {name: (ROOT / name).read_text(encoding="utf-8") for name in (
    "Dockerfile", "frontend/Dockerfile", ".dockerignore", "frontend/.dockerignore")}  # fmt: skip
spec = importlib.util.spec_from_file_location("linux_locks", ROOT / "scripts/linux_locks.py")
linux_locks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linux_locks)
SIZES = {"build": 1, "api": 55, "worker": 103, "test": 109}


def stages(name):
    """Every build stage with its instructions."""
    parts = re.split(r"^FROM (\S+) AS (\S+)$", FILES[name], flags=re.M)[1:]
    return {parts[i + 1]: (parts[i], parts[i + 2]) for i in range(0, len(parts), 3)}


@pytest.mark.parametrize("name", ["Dockerfile", "frontend/Dockerfile"])
def test_every_base_image_is_fixed_by_a_digest(name):
    known = stages(name)
    assert len(known) == len(re.findall(r"^FROM", FILES[name], re.M))
    outside = [base for base, _ in known.values() if base not in known]
    assert outside and all(re.fullmatch(r"\w+:[\w.-]+@sha256:[0-9a-f]{64}", b) for b in outside)


def test_the_programs_never_run_as_root():
    python, web = stages("Dockerfile"), stages("frontend/Dockerfile")["web"][1]
    assert python["api"][0] == python["worker"][0] == "runtime"
    for text in (python["runtime"][1], web):
        assert re.findall(r"^USER (.+)$", text, re.M) == ["10001:10001"]
    assert not any("USER" in python[name][1] for name in ("api", "worker"))


def test_no_image_publishes_a_port_or_receives_a_secret():
    for name in ("Dockerfile", "frontend/Dockerfile"):
        assert not re.search(r"^(EXPOSE|VOLUME|ARG|ADD)|--mount=type=secret", FILES[name], re.M)
        assert not re.search(r"pgpass|startup-token|\.local/(postgres|app)", FILES[name])


def test_the_build_context_is_a_list_of_file_types_and_never_of_folders():
    for name, expected in {
        ".dockerignore": {
            "pyproject.toml", "containers/requirements-*-linux.lock", "src/tainttrace/**/*.py",
            "src/tainttrace/rules/java-sql.yaml",
        },
        "frontend/.dockerignore": {
            "package.json", "package-lock.json", "next.config.ts", "postcss.config.mjs",
            "tsconfig.json", "scripts/next.mjs", "src/**/*.ts", "src/**/*.tsx", "src/**/*.css",
        },
    }.items():  # fmt: skip
        lines = [x for x in FILES[name].splitlines() if x and not x.startswith("#")]
        assert lines[0] == "**"
        assert {line[1:] for line in lines if line.startswith("!")} == expected


@pytest.mark.parametrize("name", SIZES)
def test_a_linux_lockfile_has_the_windows_versions_and_one_hash_for_each_package(name):
    packages = linux_locks.read(name)
    assert len(packages) == SIZES[name]
    assert linux_locks.problems(name, packages) == []


def test_the_api_lockfile_is_the_worker_lockfile_without_the_scanner():
    api, worker = linux_locks.read("api"), linux_locks.read("worker")
    assert api.items() <= worker.items()
    assert {"semgrep", "mcp", "wcmatch"} <= worker.keys() - api.keys()
    assert worker["semgrep"][0] == "1.190.0"


def test_the_lockfile_check_notices_a_changed_version_and_a_forbidden_package():
    packages = {**linux_locks.read("api"), "fastapi": ("0.0.1", "0" * 64), "mcp": ("1.29.0", "0")}
    found = linux_locks.problems("api", packages)
    assert len(found) == 2 and "fastapi" in found[0] and "mcp must not be here" in found[1]


def test_the_images_run_in_container_mode_and_the_test_image_does_not():
    python, web = stages("Dockerfile"), stages("frontend/Dockerfile")["web"][1]
    assert "TAINTTRACE_RUNTIME=container" in python["runtime"][1]
    assert re.search(r"TAINTTRACE_RUNTIME=container", web)
    assert "TAINTTRACE_RUNTIME" not in python["test"][1] + python["build"][1]


def test_the_installed_package_metadata_names_this_version():
    """TaintTrace stores its own version with every case, so a missing entry stops every review.

    Only the folder of the installed packages counts. A local build leaves a second, ignored copy
    beside the source, which hid the missing entry of the Linux test image on the developer's computer.
    """
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    installed = [sysconfig.get_path("purelib")]
    found = [item.version for item in metadata.distributions(name="tainttrace", path=installed)]
    assert found == [project["version"]]


def test_a_new_application_version_does_not_copy_the_packages_again():
    python = stages("Dockerfile")
    for name in ("api", "worker"):
        copies = re.findall(r"^COPY --from=(\S+) (\S+)", python[name][1], re.M)
        assert copies == [
            (f"{name}-packages", "/opt/tainttrace"),
            (f"{name}-checked", "/application"),
        ]
        assert "src" not in python[f"{name}-packages"][1]
        assert "python check" in python[f"{name}-checked"][1]


def test_only_the_image_build_asks_for_the_standalone_website():
    config = (ROOT / "frontend/next.config.ts").read_text(encoding="utf-8")
    assert "TAINTTRACE_IMAGE_BUILD === '1' ? 'standalone' : undefined" in config
    assert "TAINTTRACE_IMAGE_BUILD=1" in stages("frontend/Dockerfile")["build"][1]
    assert "TAINTTRACE_IMAGE_BUILD" not in (ROOT / "scripts/local.py").read_text(encoding="utf-8")
