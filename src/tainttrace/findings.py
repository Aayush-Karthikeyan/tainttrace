import hashlib
import json
import ntpath
from pathlib import PurePosixPath
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

NonEmptyText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]


def normalize_source_path(value: str) -> str:
    """Normalize a relative scanner path and reject paths unsafe on Windows or POSIX."""
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if ntpath.splitdrive(value)[0] or path.is_absolute() or not path.parts or value.endswith("/"):
        raise ValueError("expected a nonempty repository-relative path")
    if any(part == ".." or ntpath.isreserved(part) for part in path.parts):
        raise ValueError("path contains traversal or a reserved component")
    return path.as_posix()


class SourcePosition(BaseModel):
    model_config = ConfigDict(frozen=True)

    line: int = Field(strict=True, ge=1)
    col: int = Field(strict=True, ge=1)


class Finding(BaseModel):
    """A scanner alert at a source location."""

    model_config = ConfigDict(frozen=True)

    scanner: Literal["semgrep"] = "semgrep"
    rule_id: NonEmptyText
    path: str
    start: SourcePosition
    end: SourcePosition
    severity: NonEmptyText
    message: NonEmptyText
    cwe_ids: tuple[str, ...] = ()
    snippet: str | None = None

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return normalize_source_path(value)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if (self.end.line, self.end.col) < (self.start.line, self.start.col):
            raise ValueError("finding end precedes its start")
        return self

    @computed_field  # type: ignore[prop-decorator]  # As the Pydantic manual advises.
    @property
    def id(self) -> str:
        identity = (
            self.scanner,
            self.rule_id,
            self.path,
            self.start.line,
            self.start.col,
            self.end.line,
            self.end.col,
        )
        return hashlib.sha256(json.dumps(identity).encode("utf-8")).hexdigest()
