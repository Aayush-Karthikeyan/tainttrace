"""The project tool settings choose one PostgreSQL or Node.js folder and never guess."""

import importlib.util
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tainttrace.app import cluster, tools
from tainttrace.app.tools import NODE, POSTGRES, ToolProblem, chosen_folder


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(POSTGRES, raising=False)
    monkeypatch.delenv(NODE, raising=False)
    tools.CONFIG.parent.mkdir(parents=True)
    return tmp_path


def save(value):
    tools.CONFIG.write_text(json.dumps(value), encoding="utf-8")


def test_nothing_is_configured():
    assert chosen_folder(POSTGRES) is None


def test_the_file_keeps_the_choice_and_the_environment_wins(project, monkeypatch):
    save({POSTGRES: str(project / "saved")})
    assert chosen_folder(POSTGRES) == project / "saved"
    assert chosen_folder(NODE) is None
    monkeypatch.setenv(POSTGRES, str(project / "terminal"))
    assert chosen_folder(POSTGRES) == project / "terminal"


def test_a_file_from_windows_notepad_or_powershell_is_readable(project):
    text = json.dumps({NODE: str(project)})
    tools.CONFIG.write_bytes(b"\xef\xbb\xbf" + text.encode())
    assert chosen_folder(NODE) == project


@pytest.mark.parametrize("value", [[], {"PATH": "C:/x"}, {POSTGRES: "bin"}, {POSTGRES: 17}])
def test_an_unusable_setting_is_an_error(value):
    save(value)
    with pytest.raises(ToolProblem):
        chosen_folder(POSTGRES)


def test_damaged_json_is_an_error():
    tools.CONFIG.write_text("{", encoding="utf-8")
    with pytest.raises(ToolProblem):
        chosen_folder(POSTGRES)


def test_a_missing_folder_never_falls_back_to_the_installed_server(project, monkeypatch):
    installed = project / "installed"
    installed.mkdir()
    (installed / "initdb.exe").touch()
    monkeypatch.setattr(cluster, "_INSTALLED", installed)
    monkeypatch.setattr(cluster, "version", lambda folder: "postgres (PostgreSQL) 17.9")
    assert cluster.programs() == installed
    save({POSTGRES: str(project / "removed")})
    with pytest.raises(cluster.DatabaseProblem, match="removed"):
        cluster.programs()
    save({"other": "C:/x"})
    with pytest.raises(cluster.DatabaseProblem, match="may only contain"):
        cluster.programs()


# Windows lets a program open 127.0.0.1 beside one that listens on every address, so it is not tested.
ADDRESSES = ["127.0.0.1", "0.0.0.0"] if sys.platform == "linux" else ["127.0.0.1"]


@pytest.mark.parametrize("address", ADDRESSES)
def test_a_port_with_a_listening_program_is_never_free(address):
    with socket.create_server((address, 0)) as program:  # On Linux it also allows a quick restart.
        port = program.getsockname()[1]
        assert not tools.port_is_free(port)
        with socket.create_connection(("127.0.0.1", port)), program.accept()[0]:
            assert not tools.port_is_free(port)
    assert tools.port_is_free(port)


@pytest.mark.skipif(sys.platform != "linux", reason="The connection table of Linux")
def test_a_browser_connection_that_docker_closed_does_not_occupy_the_port():
    """Docker's proxy on native Linux closes first. The port then rests for a minute (TIME_WAIT)."""
    program = socket.create_server(("127.0.0.1", 0))
    port = program.getsockname()[1]
    browser = socket.create_connection(("127.0.0.1", port))
    proxy, _ = program.accept()
    program.close()
    proxy.close()
    assert browser.recv(1) == b""
    browser.close()
    rows = [line.split() for line in Path("/proc/net/tcp").read_text().splitlines()[1:]]
    assert [row[3] for row in rows if row[1].endswith(f":{port:04X}")] == ["06"]  # TIME_WAIT
    with socket.socket() as strict, pytest.raises(OSError):
        strict.bind(("127.0.0.1", port))
    assert tools.port_is_free(port)
    with socket.create_server(("127.0.0.1", port)):  # The next server can really open it.
        assert not tools.port_is_free(port)


@pytest.fixture
def launcher():
    path = Path(__file__).resolve().parents[1] / "scripts/local.py"
    spec = importlib.util.spec_from_file_location("tainttrace_launcher", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_launcher_uses_only_the_configured_node(launcher, project, monkeypatch):
    asked = []
    monkeypatch.setattr(launcher.shutil, "which", lambda name, path=None: asked.append(path))
    save({NODE: str(project / "node")})
    with pytest.raises(RuntimeError, match="was not found in"):
        launcher.find_node()
    assert asked == [project / "node"]


@pytest.mark.parametrize(
    ("version", "accepted"),
    [("v24.13.1", False), ("v24.23.9", False), ("v24.24.0", True), ("v24.30.0", True), ("v25.0.0", False)],
)  # fmt: skip
def test_the_launcher_requires_a_patched_node(launcher, monkeypatch, version, accepted):
    monkeypatch.setattr(launcher.shutil, "which", lambda name, path=None: "node")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: version + "\n")
    if accepted:
        assert launcher.find_node() == ("node", version)
    else:
        with pytest.raises(RuntimeError, match="24.24.0 or later"):
            launcher.find_node()
