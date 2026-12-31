"""Bounded, read-only evidence retrieval for an explicitly authorized Java tree."""

import ctypes
import hashlib
import io
import ntpath
import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tainttrace.findings import normalize_source_path

_SENSITIVE = {
    "scorer",
    "scoring",
    "benchmark-scorer",
    "benchmark_scorer",
    "labels",
    "ground-truth",
    "ground_truth",
    "secrets",
    "credentials",
}
_EXCLUDED = _SENSITIVE | {
    "artifacts",
    "build",
    "coverage",
    "datasets",
    "dist",
    "generated",
    "generated-sources",
    "generated-test-sources",
    "models",
    "node_modules",
    "out",
    "target",
    "vendor",
    "venv",
    "__pycache__",
}
_SENSITIVE_FILES = {"credentials.java", "secrets.java", "privatekey.java"}
_SENSITIVE_ANCESTORS = _SENSITIVE | {".git", ".ssh", ".aws", ".gnupg", ".env", ".secrets"}
_LOCAL_WINDOWS_DRIVES = {2, 3, 6}  # Removable, fixed and RAM disks.
_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,127}")
_NON_CODE = re.compile(
    r'"""(?:\\[\s\S]|(?!""")[^\\]|\\(?=\Z))*(?:"""|\Z)'
    r"|//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)"
    r'|"(?:\\[^\r\n]|[^"\\\r\n])*"?'
    r"|'(?:\\[^\r\n]|[^'\\\r\n])*'?"
)
_MODIFIERS = "public|protected|private|static|final|synchronized|native|abstract|strictfp|default"
_STATEMENTS = "return|throw|new|if|else|while|switch|case|yield|assert|for|break|continue"
_TYPE = r"[\w$][\w$.]*(?:[ \t]*<[^;={}()\r\n]+>)?(?:[ \t]*\[[ \t]*\])*"
_OPEN_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_BINARY", 0)
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
)

_LONE_CR = re.compile(rb"\r(?!\n)")

Positive = Annotated[int, Field(strict=True, gt=0)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class EvidenceError(Exception):
    """Evidence cannot be obtained or verified within the authorized tree."""


class EvidenceLimitError(EvidenceError):
    """A configured evidence budget was exceeded."""


class EvidenceIntegrityError(EvidenceError):
    """The authorized directory or cited source changed."""


class EvidenceLocationError(EvidenceError):
    """The scanner and Java count the lines of this file differently."""


class EvidenceLimits(BaseModel):
    model_config = ConfigDict(frozen=True)

    max_entries: Positive = 4096
    max_files: Positive = 256
    max_file_bytes: Positive = 256 * 1024
    max_span_lines: Positive = 80
    max_search_bytes: Positive = 4 * 1024 * 1024
    max_matches: Positive = 20
    max_output_bytes: Positive = 32 * 1024


def java_path(value: str) -> str:
    try:
        path = normalize_source_path(value)
    except ValueError as exc:
        raise EvidenceError("Expected a safe repository-relative Java path.") from exc
    parts = path.split("/")
    if (
        len(path) > 1024
        or len(parts) > 32
        or any(_excluded(part) for part in parts)
        or not path.casefold().endswith(".java")
    ):
        raise EvidenceError("Path is outside the supported Java source scope.")
    return path


class SourceReference(BaseModel):
    """One-based inclusive line range tied to the complete original file bytes."""

    model_config = ConfigDict(frozen=True)

    path: str
    start_line: Positive
    end_line: Positive
    file_sha256: Sha256

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        try:
            return java_path(value)
        except EvidenceError as exc:
            raise ValueError(str(exc)) from exc

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end_line < self.start_line:
            raise ValueError("The end line must be at or after the start line.")
        return self


class SourceSpan(BaseModel):
    model_config = ConfigDict(frozen=True)

    reference: SourceReference
    text: str


class SourceInventory(BaseModel):
    model_config = ConfigDict(frozen=True)

    paths: tuple[str, ...]


class SourceSearch(BaseModel):
    model_config = ConfigDict(frozen=True)

    matches: tuple[SourceSpan, ...]
    complete: bool


def _excluded(name: str) -> bool:
    return (
        name.startswith(".") or name.casefold() in _EXCLUDED or name.casefold() in _SENSITIVE_FILES
    )


def _safe_stat(path: Path) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError as exc:
        raise EvidenceError("Cannot access a path in the authorized source tree.") from exc
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise EvidenceError("Symbolic links, junctions and other reparse points are excluded.")
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise EvidenceError("Hard-linked source files are excluded.")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise EvidenceError("Only regular files and directories are supported.")
    return info


def _resolve(path: Path) -> Path:
    try:
        return path.resolve(strict=True)
    except OSError as exc:
        raise EvidenceError("Cannot resolve a path in the authorized source tree.") from exc


def _identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def _file_stamp(info: os.stat_result) -> tuple[int, ...]:
    return (*_identity(info), info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns)


def _json_bytes(result: BaseModel) -> int:
    return len(result.model_dump_json().encode("utf-8"))


def _mask_text(text: str) -> str:
    return _NON_CODE.sub(
        lambda match: re.sub(r"[^\r\n]", " ", match[0]),
        text,
    )


class RepositoryEvidence:
    """Use against a stable local snapshot selected by the calling application."""

    def __init__(self, root: Path, *, limits: EvidenceLimits | None = None) -> None:
        candidate = root.absolute()
        self._validate_root_path(candidate)
        for path in reversed(candidate.parents):
            self._directory_identity(path)
        authorized_identity = self._directory_identity(candidate)
        self._root = _resolve(candidate)
        self._validate_root_path(self._root)
        self._limits = limits or EvidenceLimits()
        self._root_chain = tuple(self._directory_identity(path) for path in self._root_paths())
        if self._root_chain[-1] != authorized_identity:
            raise EvidenceIntegrityError("The authorized directory changed during initialization.")

    @staticmethod
    def _validate_root_path(candidate: Path) -> None:
        if (
            str(candidate).startswith(("\\\\", "//"))
            or ".." in candidate.parts
            or candidate == candidate.parent
            or _excluded(candidate.name)
            or any(
                ntpath.isreserved(part) or part.casefold() in _SENSITIVE_ANCESTORS
                for part in candidate.parts[1:]
            )
        ):
            raise EvidenceError("Choose a local, authorized Java source directory.")
        if (
            os.name == "nt"
            and ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(candidate.anchor))
            not in _LOCAL_WINDOWS_DRIVES
        ):
            raise EvidenceError("The authorized root must be on a local Windows drive.")

    def _root_paths(self) -> tuple[Path, ...]:
        return (*reversed(self._root.parents), self._root)

    @staticmethod
    def _directory_identity(path: Path) -> tuple[int, int]:
        info = _safe_stat(path)
        if not stat.S_ISDIR(info.st_mode):
            raise EvidenceError("Expected a directory inside the authorized source tree.")
        return _identity(info)

    def _inspect(self, path: Path) -> os.stat_result:
        chain = tuple(self._directory_identity(parent) for parent in self._root_paths())
        if chain != self._root_chain:
            raise EvidenceIntegrityError("The authorized directory has changed.")
        relative = path.relative_to(self._root)
        for parent in reversed(relative.parents):
            if parent.parts and self._directory_identity(self._root / parent)[0] != chain[-1][0]:
                raise EvidenceError("Source paths on a different filesystem are excluded.")
        info = _safe_stat(path)
        if info.st_dev != self._root_chain[-1][0]:
            raise EvidenceError("Source paths on a different filesystem are excluded.")
        return info

    def _java_files(self) -> tuple[str, ...]:
        directories = [self._root]
        paths = []
        entries = 0
        while directories:
            folder = directories.pop()
            before = self._inspect(folder)
            if not stat.S_ISDIR(before.st_mode):
                raise EvidenceIntegrityError("A source directory changed during enumeration.")
            try:
                with os.scandir(folder) as scan:
                    for entry in scan:
                        entries += 1
                        if entries > self._limits.max_entries:
                            raise EvidenceLimitError("Directory entry limit exceeded.")
                        if _excluded(entry.name):
                            continue
                        child = folder / entry.name
                        info = _safe_stat(child)
                        if info.st_dev != self._root_chain[-1][0]:
                            raise EvidenceError(
                                "Source paths on a different filesystem are excluded."
                            )
                        if stat.S_ISDIR(info.st_mode):
                            if len(child.relative_to(self._root).parts) >= 32:
                                raise EvidenceLimitError("Directory nesting limit exceeded.")
                            directories.append(child)
                        elif child.suffix.casefold() == ".java":
                            paths.append(java_path(child.relative_to(self._root).as_posix()))
                            if len(paths) > self._limits.max_files:
                                raise EvidenceLimitError("Java source file count limit exceeded.")
            except OSError as exc:
                raise EvidenceError("Cannot enumerate an authorized source directory.") from exc
            if _identity(self._inspect(folder)) != _identity(before):
                raise EvidenceIntegrityError("A source directory changed during enumeration.")
        return tuple(sorted(paths))

    def _bound_output[T: BaseModel](self, result: T) -> T:
        if _json_bytes(result) > self._limits.max_output_bytes:
            raise EvidenceLimitError("Evidence output byte limit exceeded.")
        return result

    def list_java_files(self) -> SourceInventory:
        """List Java paths without reading their content."""
        return self._bound_output(SourceInventory(paths=self._java_files()))

    def _java_source_bytes(self) -> Iterator[tuple[str, bytes]]:
        """Stream authorized parse inputs within the same cumulative budget as search."""
        remaining = self._limits.max_search_bytes
        for path in self._java_files():
            data = self._read_file(path, remaining=remaining)
            remaining -= len(data)
            yield path, data

    def _read_file(self, path: str, *, remaining: int | None = None) -> bytes:
        local = self._root / path
        info = self._inspect(local)
        if not stat.S_ISREG(info.st_mode):
            raise EvidenceError("The Java source path must be a regular file.")
        limit = self._limits.max_file_bytes
        if remaining is not None and info.st_size > remaining:
            raise EvidenceLimitError("Total search input byte limit exceeded.")
        if info.st_size > limit:
            raise EvidenceLimitError("Java source file byte limit exceeded.")
        stamp = _file_stamp(info)
        try:
            with open(local, "rb", opener=lambda name, _: os.open(name, _OPEN_FLAGS)) as source:
                opened = os.fstat(source.fileno())
                if _file_stamp(opened) != stamp:
                    raise EvidenceIntegrityError("The source file changed before it could be read.")
                cap = limit if remaining is None else min(limit, remaining)
                data = source.read(cap + 1)
                after = os.fstat(source.fileno())
                if (
                    len(data) != info.st_size
                    or _file_stamp(after) != stamp
                    or after.st_ctime_ns != opened.st_ctime_ns
                ):
                    raise EvidenceIntegrityError("The source file changed during the read.")
        except OSError as exc:
            raise EvidenceError("Cannot read the requested Java source.") from exc
        after_path = self._inspect(local)
        # Windows path and descriptor stats can expose different creation/change timestamps.
        if _file_stamp(after_path) != stamp or after_path.st_ctime_ns != info.st_ctime_ns:
            raise EvidenceIntegrityError("The source path changed during the read.")
        return data

    @staticmethod
    def _decode(data: bytes) -> str:
        try:
            source = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EvidenceError("Java source must be UTF-8.") from exc
        if "\0" in source:
            raise EvidenceError("Java source contains binary data.")
        return source

    @staticmethod
    def _span(path: str, start: int, end: int, file_hash: str, text: str) -> SourceSpan:
        return SourceSpan(
            reference=SourceReference(
                path=path,
                start_line=start,
                end_line=end,
                file_sha256=file_hash,
            ),
            text=text,
        )

    def _read_span(
        self,
        path: str,
        start: int,
        end: int,
        expected_hash: str | None = None,
    ) -> SourceSpan:
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            raise EvidenceError("Expected a valid one-based inclusive line range.")
        if end - start + 1 > self._limits.max_span_lines:
            raise EvidenceLimitError("Source span line limit exceeded.")
        local = self._root / path
        self._inspect(local)
        try:
            canonical = _resolve(local).relative_to(self._root)
        except ValueError as exc:
            raise EvidenceError(
                "The Java path resolves outside the authorized source tree."
            ) from exc
        # Windows aliases can conceal the spelling of an excluded directory.
        path = java_path(canonical.as_posix())
        data = self._read_file(path)
        file_hash = hashlib.sha256(data).hexdigest()
        if expected_hash is not None and file_hash != expected_hash:
            raise EvidenceIntegrityError("The cited source file has changed since capture.")
        lines = io.StringIO(self._decode(data), newline="").readlines()
        if end > len(lines):
            raise EvidenceError("The requested line range is outside the source file.")
        return self._bound_output(
            self._span(path, start, end, file_hash, "".join(lines[start - 1 : end]))
        )

    def read_span(self, path: str, start_line: int, end_line: int) -> SourceSpan:
        return self._read_span(java_path(path), start_line, end_line)

    def read_alert(self, path: str, start_line: int, end_line: int) -> SourceSpan:
        """Read lines that a scanner named.

        Semgrep ends a line only at a line feed. Java also ends one at a lone carriage return, so in
        such a file the scanner's number can name other code, even a harmless query.
        """
        if _LONE_CR.search(self._read_file(java_path(path))):
            raise EvidenceLocationError("The scanner's line numbers do not fit this file.")
        return self.read_span(path, start_line, end_line)

    def read_reference(self, reference: SourceReference) -> SourceSpan:
        return self._read_span(
            java_path(reference.path),
            reference.start_line,
            reference.end_line,
            reference.file_sha256,
        )

    def search_identifier(self, identifier: str) -> SourceSearch:
        """Locate exact code identifiers, excluding comments and string literals."""
        token = self._search_token(identifier)
        return self._search(re.compile(rf"(?<![\w$]){token}(?![\w$])"))

    def find_declarations(self, method: str) -> SourceSearch:
        """Return candidate Java method headers for common declaration shapes."""
        token = self._search_token(method)
        pattern = re.compile(
            rf"^[ \t]*(?:(?:{_MODIFIERS})[ \t]+)*"
            rf"(?!(?:{_STATEMENTS})\b){_TYPE}[ \t]+{token}[ \t]*\("
        )
        return self._search(pattern)

    @staticmethod
    def _search_token(identifier: str) -> str:
        if not _IDENTIFIER.fullmatch(identifier):
            raise EvidenceError("Expected a simple Java identifier of up to 128 characters.")
        return re.escape(identifier)

    def _search(self, pattern: re.Pattern[str]) -> SourceSearch:
        matches: list[SourceSpan] = []
        for path, data in self._java_source_bytes():
            text = self._decode(data)
            file_hash = hashlib.sha256(data).hexdigest()
            for number, (line, code) in enumerate(
                zip(
                    io.StringIO(text, newline=""),
                    io.StringIO(_mask_text(text), newline=""),
                    strict=True,
                ),
                1,
            ):
                if not pattern.search(code):
                    continue
                if len(matches) == self._limits.max_matches:
                    return self._bound_output(SourceSearch(matches=tuple(matches), complete=False))
                item = self._span(path, number, number, file_hash, line)
                prospective = SourceSearch(matches=(*matches, item), complete=False)
                if _json_bytes(prospective) > self._limits.max_output_bytes:
                    return self._bound_output(SourceSearch(matches=tuple(matches), complete=False))
                matches.append(item)
        return self._bound_output(SourceSearch(matches=tuple(matches), complete=True))
