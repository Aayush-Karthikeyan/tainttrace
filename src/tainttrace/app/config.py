"""Which local projects the application may read. Folder paths come only from this file."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from tainttrace.app.records import project_key
from tainttrace.evidence import EvidenceError, RepositoryEvidence

CONFIG = Path(".local/app/projects.json")
KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
HOSTS = ("127.0.0.1", "localhost")
PORTS = (8000, 3000)  # The API, and the Next.js development server that proxies to it.


class ConfigProblem(ValueError):
    """The configuration file cannot be used. The message names the setting, not a secret."""


@dataclass(frozen=True)
class Project:
    key: str  # The name that the browser and the API use.
    label: str
    path: Path  # Never sent to the browser.
    database_key: str  # The name stored in the database. It is derived from the path.


@dataclass(frozen=True)
class AppConfig:
    projects: dict[str, Project]
    ports: tuple[int, int] = PORTS
    names: tuple[str, ...] = ()  # More Host values. They are never accepted as an Origin.

    def by_database_key(self) -> dict[str, Project]:
        return {project.database_key: project for project in self.projects.values()}

    @property
    def _loopback(self) -> frozenset[str]:
        return frozenset(f"{host}:{port}" for host in HOSTS for port in self.ports)

    @property
    def hosts(self) -> frozenset[str]:
        return self._loopback | frozenset(self.names)

    @property
    def origins(self) -> frozenset[str]:
        return frozenset(f"http://{host}" for host in self._loopback)


def load(path: Path = CONFIG, *, within: Path | None = None) -> AppConfig:
    """Read the projects. Each folder must be an existing, authorized Java source root.

    `within` names a folder that must contain all of them, after links are resolved.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigProblem(f'Create {path} with a "projects" list first.') from error
    entries = raw.get("projects") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        raise ConfigProblem('The file needs a "projects" object.')
    projects = {}
    for key, entry in entries.items():
        if not KEY.match(key) or not isinstance(entry, dict):
            raise ConfigProblem(f"The project name {key!r} must be lowercase letters and digits.")
        folder = Path(str(entry.get("path", "")))
        if not folder.is_absolute():
            raise ConfigProblem(f"The folder for {key!r} must be an absolute path.")
        if within and within.resolve() not in folder.resolve().parents:
            raise ConfigProblem(f"The folder for {key!r} is outside {within}.")
        try:
            RepositoryEvidence(folder)
            database_key = project_key(folder)
        except (EvidenceError, OSError, ValueError) as error:
            raise ConfigProblem(
                f"The folder for {key!r} cannot be used as a source root."
            ) from error
        label = str(entry.get("label", key))[:80]
        projects[key] = Project(key, label, folder, database_key)
    return AppConfig(projects)
