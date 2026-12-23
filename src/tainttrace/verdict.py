"""Deterministic checks for an existing alert and its captured source evidence."""

import hashlib
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from tree_sitter import Node, Parser

from tainttrace.evidence import EvidenceError, EvidenceIntegrityError, RepositoryEvidence, Sha256
from tainttrace.findings import Finding
from tainttrace.investigation import InvestigationState, _lines
from tainttrace.java_syntax import _JAVA, _read_unit, children, nodes
from tainttrace.semgrep import ScanReport, scan_directory

_RULE = "java-jdbc-query-concatenation"
_LITERAL = re.compile(rb'"[\x20-\x21\x23-\x5b\x5d-\x7e]*"')
Disposition = Literal["NEEDS_REVIEW", "FALSE_POSITIVE"]


class ScanBinding(BaseModel):
    """A trusted application-side record of the bounded Java tree around a scan."""

    model_config = ConfigDict(frozen=True)
    snapshot_sha256: Sha256
    finding_hashes: tuple[Sha256, ...]


class GuardResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    verdict: Disposition = "NEEDS_REVIEW"
    reason: str


def snapshot_digest(repository: RepositoryEvidence) -> str:
    files = [
        (path, hashlib.sha256(data).hexdigest()) for path, data in repository._java_source_bytes()
    ]
    return hashlib.sha256(json.dumps(files, separators=(",", ":")).encode()).hexdigest()


def _finding_hash(finding: Finding) -> str:
    return hashlib.sha256(finding.model_dump_json().encode()).hexdigest()


def scan_for_review(
    directory: Path, *, timeout_seconds: float = 60
) -> tuple[ScanReport, ScanBinding]:
    """Run the bundled scanner and bind its report to the Java inputs before and after."""
    repository = RepositoryEvidence(directory)
    before = snapshot_digest(repository)
    report = scan_directory(directory, timeout_seconds=timeout_seconds)
    if snapshot_digest(repository) != before:
        raise EvidenceIntegrityError("The authorized Java tree changed during the scan.")
    paths = set(report.scanned_paths or ())
    hashes = tuple(_finding_hash(finding) for finding in report.findings if finding.path in paths)
    return report, ScanBinding(snapshot_sha256=before, finding_hashes=hashes)


def verify_source(
    repository: RepositoryEvidence, investigation: InvestigationState, expected: str | None
) -> None:
    """Reopen the authorized Java tree and verify exact captured excerpts."""
    if expected is None or snapshot_digest(repository) != expected:
        raise EvidenceIntegrityError("The authorized Java tree differs from the recorded snapshot.")
    for record in investigation.evidence:
        if repository.read_reference(record.span.reference) != record.span:
            raise EvidenceIntegrityError("Captured source text differs from the original excerpt.")


def _literal_only(root: Node, raw: bytes) -> bool:
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type == "string_literal" and _LITERAL.fullmatch(
            raw[node.start_byte : node.end_byte]
        ):
            continue
        if node.type == "parenthesized_expression" and len(children(node)) == 1:
            pending.extend(children(node))
            continue
        operator = node.child_by_field_name("operator")
        if node.type != "binary_expression" or operator is None or operator.type != "+":
            return False
        pending.extend(children(node))
    return True


def _literal_query(raw: bytes, finding: Finding, citations: list[tuple[int, str]]) -> bool:
    unit = _read_unit(Parser(_JAVA), finding.path, raw)
    if unit.unsupported or unit.tree.has_error:
        return False
    start = (finding.start.line, finding.start.col)
    end = (finding.end.line, finding.end.col)
    for call in nodes(unit.tree):
        if (
            call.type != "method_invocation"
            or unit.location(call.start_byte) != start
            or unit.location(call.end_byte) != end
            or unit.text(call.child_by_field_name("name")) != "executeQuery"
            or call.child_by_field_name("object") is None
        ):
            continue
        args = children(call.child_by_field_name("arguments"))
        if (
            len(args) != 1
            or args[0].type != "binary_expression"
            or not _literal_only(args[0], unit.raw)
        ):
            return False
        operation = _lines(unit.text(call))
        return any(
            0 <= line - start[0] < len(operation) and quote in operation[line - start[0]]
            for line, quote in citations
        )
    return False


def validate_verdict(
    repository: RepositoryEvidence,
    investigation: InvestigationState,
    expected: str | None,
    binding: ScanBinding | None,
) -> GuardResult:
    """Accept only a bound, exact direct query built exclusively from string literals."""
    try:
        verify_source(repository, investigation, expected)
        finding = investigation.finding
        proposal = investigation.proposed_verdict
        if (
            not proposal
            or investigation.termination_reason != "dismissal_requires_deterministic_guard"
        ):
            return GuardResult(reason=investigation.termination_reason or "no_supported_proposal")
        if investigation.errors or investigation.uncertainty:
            return GuardResult(reason="incomplete_investigation")
        if investigation.rejected_requests:
            return GuardResult(reason="rejected_lookup_requires_review")
        # This proof never depends on a caller-to-callee assumption or helper implementation.
        if investigation.helper_calls:
            return GuardResult(reason="helper_semantics_require_review")
        if (
            not binding
            or binding.snapshot_sha256 != expected
            or _finding_hash(finding) not in binding.finding_hashes
        ):
            return GuardResult(reason="finding_not_bound_to_scan")
        if finding.rule_id != _RULE or "CWE-89" not in finding.cwe_ids:
            return GuardResult(reason="unsupported_rule")
        records = {record.evidence_id: record for record in investigation.evidence}
        relevant: list[tuple[int, str]] = []
        for citation in proposal.citations:
            record = records.get(citation.evidence_id)
            if not record:
                return GuardResult(reason="invalid_citation")
            reference = record.span.reference
            lines = _lines(record.span.text)
            offset = citation.line - reference.start_line
            if not 0 <= offset < len(lines) or citation.quote not in lines[offset]:
                return GuardResult(reason="invalid_citation")
            if reference.path == finding.path:
                relevant.append((citation.line, citation.quote))
        if proposal.verdict != "FALSE_POSITIVE" or not _literal_query(
            repository._read_file(finding.path), finding, relevant
        ):
            return GuardResult(reason="unsupported_query_or_irrelevant_citation")
        verify_source(repository, investigation, expected)
    except (EvidenceError, OSError, ValueError):
        return GuardResult(reason="source_integrity_unverified")
    return GuardResult(verdict="FALSE_POSITIVE", reason="scanner_matched_literal_only_query")
