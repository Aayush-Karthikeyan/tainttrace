"""Report whether a project fits the engine's limits, before any alert is investigated."""

from pydantic import BaseModel
from tree_sitter import Parser

from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.java_syntax import _JAVA, _read_unit


class ProjectCheck(BaseModel):
    files: int = 0
    source_bytes: int = 0
    unreadable: tuple[str, ...] = ()  # Each of these makes every alert in the project incomplete.
    problem: str | None = None

    @property
    def ready(self) -> bool:
        return self.problem is None and not self.unreadable

    def describe(self) -> list[str]:
        found = [f"Java files: {self.files}, {self.source_bytes / 1024:.0f} KiB"]
        if self.problem:
            found.append(f"The project cannot be indexed: {self.problem}")
        if self.unreadable:
            found.append(f"Java files that cannot be parsed safely: {len(self.unreadable)}")
            found.extend(f"  {path}" for path in self.unreadable[:10])
        if self.ready:
            found.append("Every Java file can be parsed.")
        else:
            found.append("Every alert in this project will be marked incomplete.")
        return found


def check_project(repository: RepositoryEvidence) -> ProjectCheck:
    result = ProjectCheck()
    parser, unreadable = Parser(_JAVA), []
    try:
        result.files = len(repository._java_files())
        for path, raw in repository._java_source_bytes():
            result.source_bytes += len(raw)
            try:
                if _read_unit(parser, path, raw).unsupported:
                    unreadable.append(path)
            except EvidenceError:  # Not UTF-8, or binary data.
                unreadable.append(path)
    except EvidenceError as error:
        result.problem = str(error)
    result.unreadable = tuple(unreadable)
    return result
