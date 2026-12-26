import math
import os
import re
import stat
import subprocess
import sysconfig
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel, Field, ValidationError

from tainttrace.findings import Finding, NonEmptyText, SourcePosition, normalize_source_path

_RULES = Path(__file__).with_name("rules") / "java-sql.yaml"
_MAX_REPORT_BYTES = 16 * 1024 * 1024
_MAX_DIAGNOSTIC_CHARS = 1500
# A terminal sends Ctrl+C to every program in it. A worker that finishes its scan before it stops
# sets this, so that the scanner is not stopped underneath it.
ignore_interrupts = ContextVar("ignore_interrupts", default=False)
_CWE_ID = re.compile(r"\bCWE-[1-9][0-9]*\b", re.IGNORECASE)


class ScanError(Exception):
    """Semgrep could not produce a complete, valid scan report."""


class _Extra(BaseModel):
    severity: NonEmptyText
    message: NonEmptyText
    metadata: dict[str, object] | None = None
    lines: str | None = None


class _Match(BaseModel):
    check_id: NonEmptyText
    path: str
    start: SourcePosition
    end: SourcePosition
    extra: _Extra

    def normalize(self) -> Finding:
        cwe = (self.extra.metadata or {}).get("cwe")
        entries = cwe if isinstance(cwe, list) else [cwe]
        identifiers = dict.fromkeys(
            match.upper()
            for entry in entries
            if isinstance(entry, str)
            for match in _CWE_ID.findall(entry)
        )
        return Finding(
            rule_id=self.check_id,
            path=self.path,
            start=self.start,
            end=self.end,
            severity=self.extra.severity,
            message=self.extra.message,
            cwe_ids=tuple(identifiers),
            snippet=self.extra.lines if self.extra.lines not in ("", "requires login") else None,
        )


class _Paths(BaseModel):
    scanned: list[str] | None = None
    skipped: list[dict[str, object]] = Field(default_factory=list)


class _SemgrepOutput(BaseModel):
    results: list[_Match]
    errors: list[dict[str, object]] = Field(default_factory=list)
    paths: _Paths | None = None
    version: NonEmptyText | None = None
    skipped_rules: list[object] = Field(default_factory=list)

    def error_summary(self) -> str:
        if not self.errors:
            return ""
        first = self.errors[0]
        detail = _diagnostic(str(first.get("message") or first.get("type") or "unknown error"))
        return f"Semgrep reported {len(self.errors)} scan error(s). {detail}"


class ScanReport(BaseModel):
    findings: tuple[Finding, ...]
    scanner_version: str | None
    scanned_paths: tuple[str, ...] | None


class ScanIssue(BaseModel):
    path: str | None
    message: str


class EvaluationScan(BaseModel):
    report: ScanReport
    errors: tuple[ScanIssue, ...] = ()
    skipped: tuple[ScanIssue, ...] = ()


def _diagnostic(value: str) -> str:
    return "".join(char if char.isprintable() else " " for char in value).strip()[
        :_MAX_DIAGNOSTIC_CHARS
    ]


def parse_semgrep_json(raw: str | bytes) -> ScanReport:
    """Read a Semgrep CE JSON report without opening any of its cited paths."""
    try:
        report = _SemgrepOutput.model_validate_json(raw)
        if error := report.error_summary():
            raise ScanError(error)

        return _normalize_report(report)
    except ValidationError as exc:
        first = exc.errors(include_input=False, include_url=False)[0]
        location = ".".join(map(str, first["loc"])) or "report"
        raise ScanError(f"Invalid Semgrep output at {location}. {first['msg']}") from exc
    except ValueError as exc:
        raise ScanError(f"Invalid Semgrep output. {exc}") from exc


def _normalize_report(report: _SemgrepOutput) -> ScanReport:
    scanned = report.paths.scanned if report.paths else None
    return ScanReport(
        findings=tuple(match.normalize() for match in report.results),
        scanner_version=report.version,
        scanned_paths=None if scanned is None else tuple(map(normalize_source_path, scanned)),
    )


def _check_file_kind(path: Path) -> None:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ScanError(
            f"Scan roots cannot contain symbolic links or reparse points. {_diagnostic(path.name)}"
        )
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise ScanError(
            f"Scan roots must contain regular files and directories. {_diagnostic(path.name)}"
        )


def _raise_walk_error(error: OSError) -> None:
    raise error


def _validate_root(directory: Path) -> Path:
    candidate = directory.absolute()
    if str(candidate).startswith(("\\\\", "//")) or ".." in candidate.parts:
        raise ScanError("Choose a local source directory without parent traversal.")
    try:
        for ancestor in reversed(candidate.parents):
            _check_file_kind(ancestor)
        _check_file_kind(candidate)
        root = candidate.resolve(strict=True)
        if not root.is_dir() or root == root.parent:
            raise ScanError("Choose an existing source directory below the filesystem root.")
        for folder, directories, files in root.walk(on_error=_raise_walk_error):
            for name in directories + files:
                _check_file_kind(folder / name)
            for name in files:
                if name.casefold() == ".semgrepignore":
                    with (folder / name).open(encoding="utf-8-sig") as ignore_file:
                        if any(line.lstrip().startswith(":") for line in ignore_file):
                            raise ScanError("Semgrep ignore-file directives are unsupported.")
    except UnicodeError as exc:
        raise ScanError("Semgrep ignore files must be UTF-8.") from exc
    except OSError as exc:
        raise ScanError(f"Cannot inspect the requested source directory. {exc.strerror}") from exc
    return root


def scan_directory(directory: Path, *, timeout_seconds: float = 60) -> ScanReport:
    """Run local Semgrep CE on a caller-authorized, stable source directory."""
    raw, status, detail = _run_scan(directory, _RULES, timeout_seconds=timeout_seconds, strict=True)
    if status:
        try:
            detail = _SemgrepOutput.model_validate_json(raw).error_summary() or detail
        except ValidationError:
            pass
        raise ScanError(f"Semgrep exited with status {status}. {detail}".rstrip())
    return parse_semgrep_json(raw)


def _issue(item: dict[str, object]) -> ScanIssue:
    path = item.get("path")
    return ScanIssue(
        path=normalize_source_path(path) if isinstance(path, str) and path else None,
        message=_diagnostic(
            str(
                item.get("message")
                or item.get("reason")
                or item.get("type")
                or "unspecified scanner diagnostic"
            )
        ),
    )


def parse_evaluation_scan(raw: bytes, status: int = 0, detail: str = "") -> EvaluationScan:
    """Retain coverage diagnostics from a partial scan for the benchmark scorer."""
    try:
        parsed = _SemgrepOutput.model_validate_json(raw)
        report = _normalize_report(parsed)
        errors = tuple(map(_issue, parsed.errors))
        if parsed.skipped_rules:
            errors += (
                ScanIssue(path=None, message=f"{len(parsed.skipped_rules)} rule(s) skipped"),
            )
        if status and not errors:
            errors = (ScanIssue(path=None, message=f"Scanner exit {status}. {detail}".rstrip()),)
        return EvaluationScan(
            report=report,
            errors=errors,
            skipped=tuple(map(_issue, parsed.paths.skipped)) if parsed.paths else (),
        )
    except ValueError as exc:
        raise ScanError(f"Invalid evaluation scan report. {detail}".rstrip()) from exc


def scan_for_evaluation(
    directory: Path,
    rules: Path,
    *,
    timeout_seconds: float = 60,
) -> EvaluationScan:
    raw, status, detail = _run_scan(directory, rules, timeout_seconds=timeout_seconds, strict=False)
    return parse_evaluation_scan(raw, status, detail)


def _run_scan(
    directory: Path,
    rules: Path,
    *,
    timeout_seconds: float,
    strict: bool,
) -> tuple[bytes, int, str]:
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("scanner timeout must be positive and finite")
    root = _validate_root(directory)
    executable = Path(sysconfig.get_path("scripts")) / (
        "semgrep.exe" if os.name == "nt" else "semgrep"
    )
    if not executable.is_file():
        raise ScanError("Semgrep is unavailable. Install the project's scanner extra.")
    command = [
        str(executable),
        "scan",
        "--config",
        str(rules.resolve(strict=True)),
        "--json",
        "--strict" if strict else "--verbose",
        "--metrics=off",
        "--disable-version-check",
        "--no-rewrite-rule-ids",
        "--project-root=.",
        "--no-git-ignore",
        "--include=*.java",
        "--jobs=1",
        "--timeout=5",
        ".",
    ]
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("SEMGREP_", "OTEL_", "PYTHON"))
    }
    separate: dict = {}
    if ignore_interrupts.get():
        group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", None)
        separate = {"creationflags": group} if group else {"start_new_session": True}
    try:
        # File-backed output lets the timeout terminate the launcher without waiting on pipes
        # that a scanner child process may still hold.
        with TemporaryDirectory(prefix="tainttrace-scan-", ignore_cleanup_errors=True) as work_dir:
            scratch = Path(work_dir)
            environment.update(
                SEMGREP_SETTINGS_FILE=str(scratch / "settings.yml"),
                SEMGREP_LOG_FILE=str(scratch / "semgrep.log"),
                PYTHONUTF8="1",
                PYTHONSAFEPATH="1",
            )
            with (
                (scratch / "report.json").open("w+b") as output,
                (scratch / "stderr.log").open("w+b") as diagnostics,
            ):
                process = subprocess.run(
                    command,
                    cwd=root,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=diagnostics,
                    timeout=timeout_seconds,
                    check=False,
                    **separate,
                )
                diagnostics.seek(0)
                detail = _diagnostic(diagnostics.read(4096).decode("utf-8", errors="replace"))
                output.seek(0)
                raw = output.read(_MAX_REPORT_BYTES + 1)
    except subprocess.TimeoutExpired as exc:
        raise ScanError(f"Semgrep timed out after {timeout_seconds:g} seconds.") from exc
    except OSError as exc:
        raise ScanError(f"Could not run Semgrep. {exc.strerror}") from exc

    if len(raw) > _MAX_REPORT_BYTES:
        raise ScanError("Semgrep output exceeds the 16 MiB report limit.")
    return raw, process.returncode, detail
