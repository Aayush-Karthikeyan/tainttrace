"""Source-only development pilot for the official OWASP Java Benchmark."""

import csv
import hashlib
import io
import random
import re
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.error import URLError
from urllib.request import urlopen

from pydantic import BaseModel, Field, model_validator

BENCHMARK_REVISION = "86d670ff5ef683a73ba81926c7ba69412e77d364"
BENCHMARK_URL = "https://raw.githubusercontent.com/OWASP-Benchmark/BenchmarkJava"
LABEL_PATH = "expectedresults-1.2.csv"
LABEL_HASH = "1809f6a690c6cf7dd6685df6ebe2eef8fe3ca93d19a7ca0ce45987ca4f5d78e1"
RULE_REVISION = "bcee624f7732fd29d7fea9a3256a4aa9d3a9bbe3"
RULE_URL = "https://raw.githubusercontent.com/semgrep/semgrep-rules"
RULE_FILES = {
    "jdbc-sqli.yaml": "37ace89ff03ccf9384e0187f6b03a53e97838d902f8b3ca14e1223bd279956b5",
    "tainted-sql-from-http-request.yaml": (
        "29e9de156fe5a3e04c574b8dc3f25c309d1da53f8dc7af11bc636675c03e76a8"
    ),
}
RULE_IDS = frozenset(Path(name).stem for name in RULE_FILES)
SEED = 42
_CASE_DIRECTORY = "src/main/java/org/owasp/benchmark/testcode"
CaseId = Annotated[str, Field(pattern=r"^BenchmarkTest[0-9]{5}$")]
_CASE_ID = re.compile(r"\bBenchmarkTest[0-9]{5}\b")
_JAVA_TEXT = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:(?:\\.)|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_MEMBER_CALL = re.compile(r"\.\s*([A-Za-z_$][\w$]*)\s*\(")
_INPUT_CALLS = frozenset(
    "getInputStream getParameter getParameterMap getParameterValues getReader getCookies "
    "getHeader getHeaderNames getHeaders getPart getParts getQueryString".split()
)
_SQL_CALLS = frozenset(
    "executeQuery execute executeUpdate executeLargeUpdate addBatch nativeSQL prepareStatement "
    "prepareCall query queryForObject queryForMap queryForRowSet queryForList batchUpdate update".split()
)


class PilotCase(BaseModel):
    case_id: CaseId
    source_hash: str
    sql_lines: tuple[int, ...]
    family: str


class PilotManifest(BaseModel):
    revision: str = BENCHMARK_REVISION
    label_hash: str = LABEL_HASH
    seed: Literal[42] = SEED
    development: tuple[PilotCase, ...]
    held_out: tuple[CaseId, ...]
    unused_development_count: int

    @model_validator(mode="after")
    def validate_split(self) -> Self:
        if self.revision != BENCHMARK_REVISION or self.label_hash != LABEL_HASH:
            raise ValueError("Pilot manifest does not match the pinned benchmark inputs.")
        development_ids = {case.case_id for case in self.development}
        if (
            not 1 <= len(self.development) <= 20
            or len(development_ids) != len(self.development)
            or development_ids.intersection(self.held_out)
            or len(set(self.held_out)) != len(self.held_out)
        ):
            raise ValueError(
                "Pilot manifest requires up to twenty unique cases and a disjoint split."
            )
        return self


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_labels(data: bytes) -> dict[str, bool]:
    """Read the four-column expected-results format and return the CWE-89 labels."""
    labels = {}
    seen = set()
    for row in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
        if not row or row[0].lstrip().startswith("#"):
            continue
        if len(row) != 4:
            raise ValueError("Expected a four-column OWASP benchmark label row.")
        case_id, category, truth, cwe = (field.strip() for field in row)
        if not _CASE_ID.fullmatch(case_id) or truth not in {"true", "false"} or not cwe.isdecimal():
            raise ValueError(f"Invalid OWASP benchmark label row for {case_id!r}.")
        if case_id in seen:
            raise ValueError(f"Duplicate benchmark case {case_id}.")
        seen.add(case_id)
        if cwe == "89":
            if category != "sqli":
                raise ValueError(f"Unexpected category for CWE-89 case {case_id}.")
            labels[case_id] = truth == "true"
    if not labels:
        raise ValueError("The label file contains no CWE-89 cases.")
    return labels


def _blank_java_text(source: str, *, only_comments: bool = False) -> str:
    def replace(match: re.Match[str]) -> str:
        token = match[0]
        if only_comments and not token.startswith("/"):
            return token
        return "".join("\n" if char == "\n" else " " for char in token)

    return _JAVA_TEXT.sub(replace, source)


def anonymize_source(source: str) -> str:
    """Remove comments and benchmark identifiers while retaining original line numbers."""
    return _CASE_ID.sub("SourceCase", _blank_java_text(source, only_comments=True))


def describe_case(case_id: str, content: bytes) -> PilotCase:
    """Group by input and SQL APIs, and index SQL call sites without using labels."""
    source = _blank_java_text(content.decode("utf-8-sig"))
    methods = list(_MEMBER_CALL.finditer(source))
    inputs = sorted({match[1] for match in methods if match[1] in _INPUT_CALLS})
    sinks = sorted({match[1] for match in methods if match[1] in _SQL_CALLS})
    lines = sorted(
        {source.count("\n", 0, match.start(1)) + 1 for match in methods if match[1] in _SQL_CALLS}
    )
    return PilotCase(
        case_id=case_id,
        source_hash=digest(content),
        sql_lines=tuple(lines),
        family=f"{','.join(inputs)} -> {','.join(sinks)}",
    )


def select_pilot(cases: Mapping[str, PilotCase], labels: Mapping[str, bool]) -> PilotManifest:
    if cases.keys() != labels.keys() or len({case.family for case in cases.values()}) < 2:
        raise ValueError("Pilot selection requires all labelled cases and at least two families.")
    rng = random.Random(SEED)
    families = sorted({case.family for case in cases.values()})
    rng.shuffle(families)
    reserved = set(families[: max(1, len(families) // 4)])
    held_out = tuple(sorted(cid for cid, case in cases.items() if case.family in reserved))
    dev = sorted(cases.keys() - set(held_out))
    positive = [cid for cid in dev if labels[cid]]
    negative = [cid for cid in dev if not labels[cid]]
    sample = rng.sample(positive, min(10, len(positive))) + rng.sample(
        negative, min(10, len(negative))
    )
    remainder = sorted(set(dev) - set(sample))
    sample += rng.sample(remainder, min(20 - len(sample), len(remainder)))
    return PilotManifest(
        development=tuple(cases[cid] for cid in sorted(sample)),
        held_out=held_out,
        unused_development_count=len(dev) - len(sample),
    )


def verify_bytes(content: bytes, expected: str, name: str) -> bytes:
    if digest(content) != expected:
        raise ValueError(f"Unexpected content digest for {name}.")
    return content


def _download(url: str, maximum: int) -> bytes:
    for attempt in range(2):
        try:
            with urlopen(url, timeout=15) as response:
                content = response.read(maximum + 1)
            break
        except (OSError, URLError):
            if attempt:
                raise
    if len(content) > maximum:
        raise ValueError(f"Download exceeds its size limit: {url}")
    return content


def load_labels(root: Path) -> dict[str, bool]:
    path = root / "scorer" / LABEL_PATH
    return parse_labels(verify_bytes(path.read_bytes(), LABEL_HASH, LABEL_PATH))


def prepare_pilot(root: Path) -> PilotManifest:
    """Freeze one source-only pilot. Held-out source bytes are discarded after grouping."""
    scorer = root / "scorer"
    provenance = root / "provenance"
    sources = root / "source"
    for directory in (scorer, provenance, sources):
        directory.mkdir(parents=True, exist_ok=True)
    manifest_path = scorer / "manifest.json"
    if manifest_path.exists():
        manifest = PilotManifest.model_validate_json(manifest_path.read_bytes())
        load_labels(root)
        check_sources(manifest, sources)
        return manifest

    upstream = f"{BENCHMARK_URL}/{BENCHMARK_REVISION}"
    label_file = scorer / LABEL_PATH
    if not label_file.exists():
        labels = _download(f"{upstream}/{LABEL_PATH}", 128 * 1024)
        label_file.write_bytes(verify_bytes(labels, LABEL_HASH, LABEL_PATH))
    labels = load_labels(root)
    license_file = provenance / "LICENSE"
    if not license_file.exists():
        license_file.write_bytes(_download(f"{upstream}/LICENSE", 32 * 1024))

    def download_case(case_id: str) -> tuple[str, bytes]:
        return case_id, _download(f"{upstream}/{_CASE_DIRECTORY}/{case_id}.java", 12 * 1024)

    with ThreadPoolExecutor(max_workers=8) as pool:
        contents = dict(pool.map(download_case, sorted(labels)))
    cases = {cid: describe_case(cid, content) for cid, content in contents.items()}
    manifest = select_pilot(cases, labels)
    for case in manifest.development:
        (sources / f"{case.case_id}.java").write_bytes(contents[case.case_id])
    check_sources(manifest, sources)
    with manifest_path.open("x", encoding="utf-8") as output:
        output.write(manifest.model_dump_json(indent=2) + "\n")
    return manifest


def check_sources(manifest: PilotManifest, directory: Path) -> None:
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        raise ValueError("Expected a regular development source directory.")
    expected = {f"{case.case_id}.java" for case in manifest.development}
    if {entry.name for entry in directory.iterdir()} != expected:
        raise ValueError("The source directory must contain exactly the frozen development cases.")
    for case in manifest.development:
        path = directory / f"{case.case_id}.java"
        if path.is_symlink() or path.is_junction() or not path.is_file():
            raise ValueError(f"Expected a regular source file for {case.case_id}.")
        verify_bytes(path.read_bytes(), case.source_hash, path.name)


def prepare_rules(root: Path) -> Path:
    """Keep licensed upstream rules unchanged and outside version control."""
    rules = root / "provenance" / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    upstream = f"{RULE_URL}/{RULE_REVISION}"
    notice = rules.parent / "SEMGREP-LICENSE"
    if not notice.exists():
        notice.write_bytes(_download(f"{upstream}/LICENSE", 32 * 1024))
    for name, expected in RULE_FILES.items():
        path = rules / name
        cached = rules.parent / name
        if not path.exists():
            content = (
                cached.read_bytes()
                if cached.exists()
                else _download(f"{upstream}/java/lang/security/audit/sqli/{name}", 32 * 1024)
            )
            path.write_bytes(verify_bytes(content, expected, name))
    return pinned_rules(root)


def pinned_rules(root: Path) -> Path:
    rules = root / "provenance" / "rules"
    if {entry.name for entry in rules.iterdir()} != RULE_FILES.keys():
        raise ValueError("The rule directory must contain exactly the pinned inputs.")
    for name, expected in RULE_FILES.items():
        path = rules / name
        if path.is_symlink() or path.is_junction() or not path.is_file():
            raise ValueError(f"Expected a regular file for pinned rule {name}.")
        verify_bytes(path.read_bytes(), expected, name)
    return rules
