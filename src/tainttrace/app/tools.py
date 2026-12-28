"""Project-specific folders for PostgreSQL and Node.js.

An environment variable wins. Otherwise the ignored file .local/app/tools.json supplies the same
setting, so a new terminal keeps using the chosen programs. A setting that cannot be used is an
error. It never falls back to another installed version without saying so.

This module needs no installed package, so the launchers can use it too.
"""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

CONFIG = Path(".local/app/tools.json")
POSTGRES, NODE = "TAINTTRACE_PG_BIN", "TAINTTRACE_NODE_BIN"
HOST = "127.0.0.1"


class ToolProblem(ValueError):
    """The tool configuration cannot be used."""


def chosen_folder(name: str) -> Path | None:
    """Return the configured folder, or None when nothing is configured."""
    if value := os.environ.get(name):
        return Path(value)
    try:
        settings = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ToolProblem(f"{CONFIG} cannot be read as JSON.") from error
    if not isinstance(settings, dict) or not settings.keys() <= {POSTGRES, NODE}:
        raise ToolProblem(f"{CONFIG} may only contain {POSTGRES} and {NODE}.")
    value = settings.get(name)
    if value is None:
        return None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ToolProblem(f"{name} in {CONFIG} must be an absolute folder path.")
    return Path(value)


def port_is_free(port: int) -> bool:
    """Whether a server could open this port of this computer now."""
    with socket.socket() as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform == "linux":
            # A closed connection occupies its port for another minute. Docker, PostgreSQL and the API
            # set this option and can open the port at once. Linux still refuses a port on which any
            # program listens. Other systems do not promise that, so they keep the stricter check.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return False
        return True


def restrict(folder: Path) -> None:
    """Allow only this Windows account, the system and administrators."""
    if os.name != "nt":
        folder.chmod(0o700)
        return
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    # Replace the DACL in one operation. A grant with icacls leaves other explicit ACEs intact.
    # Refuse an unrelated owner, who could otherwise change the DACL and grant themselves access.
    command = """
$ErrorActionPreference = 'Stop'
$PSModuleAutoLoadingPreference = 'None'
$folder = $env:TAINTTRACE_ACL_FOLDER
$sections = [Security.AccessControl.AccessControlSections]::Owner -bor
    [Security.AccessControl.AccessControlSections]::Access
$acl = [IO.Directory]::GetAccessControl($folder, $sections)
$user = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$trusted = @('S-1-5-18', 'S-1-5-32-544')
if ($user -notin $trusted) { $trusted += $user }
$owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
if ($owner -notin $trusted) { exit 3 }
# D:P blocks inheritance. OICI makes each allowed SID's full access inheritable by files and folders.
$entries = foreach ($sid in $trusted) { "(A;OICI;FA;;;$sid)" }
$dacl = 'D:P' + ($entries -join '')
$acl.SetSecurityDescriptorSddlForm($dacl, [Security.AccessControl.AccessControlSections]::Access)
[IO.Directory]::SetAccessControl($folder, $acl)
"""
    changed = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
        env=os.environ | {"TAINTTRACE_ACL_FOLDER": str(folder.absolute())},
        capture_output=True,
    )
    if changed.returncode == 3:
        raise PermissionError("The private folder is owned by an unauthorized Windows principal.")
    changed.check_returncode()
