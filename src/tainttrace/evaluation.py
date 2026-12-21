"""Deterministic benchmark mapping and case-level scoring."""

from collections import Counter
from collections.abc import Mapping, Set
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from tainttrace.benchmark import RULE_IDS, PilotManifest
from tainttrace.findings import Finding, SourcePosition
from tainttrace.semgrep import EvaluationScan

CaseStatus = Literal["scanned", "skipped", "errored", "unmapped"]


class CaseResult(BaseModel):
    case_id: str
    status: CaseStatus
    findings: tuple[Finding, ...] = ()
    detail: str | None = None


class MappingResult(BaseModel):
    cases: tuple[CaseResult, ...]
    rejected: dict[str, str]


class Rate(BaseModel):
    numerator: int
    denominator: int
    value: float | None


def rate(numerator: int, denominator: int) -> Rate:
    return Rate(
        numerator=numerator,
        denominator=denominator,
        value=numerator / denominator if denominator else None,
    )


def _valid_position(position: SourcePosition, lines: list[str]) -> bool:
    return position.line <= len(lines) and position.col <= (
        len(lines[position.line - 1].encode("utf-8")) + 1
    )


def map_cases(
    manifest: PilotManifest,
    scan: EvaluationScan,
    source_root: Path,
) -> MappingResult:
    """Map an alert only to its exact frozen path and an indexed SQL call-site line."""
    inputs = {f"{case.case_id}.java": case for case in manifest.development}
    scanned = scan.report.scanned_paths
    by_path: dict[str, list[Finding]] = {}
    rejected = {}
    for finding in scan.report.findings:
        if finding.path in inputs:
            by_path.setdefault(finding.path, []).append(finding)
        else:
            rejected[finding.id] = "path outside the pilot"

    issues = {issue.path: issue.message for issue in scan.errors}
    skips = {issue.path: issue.message for issue in scan.skipped}
    global_issue = next((issue.message for issue in scan.errors if issue.path not in inputs), None)
    results = []
    for path, case in inputs.items():
        detail = global_issue or issues.get(path)
        if detail or scanned is None:
            status = "errored"
            detail = detail or "scanner did not report file coverage"
        elif path not in scanned or path in skips:
            status = "skipped"
            detail = skips.get(path) or "file absent from scanned paths"
        elif not case.sql_lines:
            status = "unmapped"
            detail = "no indexed SQL call sites"
        else:
            status = "scanned"
        matches: dict[str, Finding] = {}
        if status == "scanned" and path in by_path:
            lines = (source_root / path).read_text(encoding="utf-8-sig").splitlines()
            for finding in by_path[path]:
                if finding.rule_id not in RULE_IDS or "CWE-89" not in finding.cwe_ids:
                    reason = "finding is outside the pinned CWE-89 rules"
                elif not (
                    _valid_position(finding.start, lines) and _valid_position(finding.end, lines)
                ):
                    reason = "finding range is outside the snapshot"
                elif not any(
                    finding.start.line <= anchor <= finding.end.line for anchor in case.sql_lines
                ):
                    reason = "finding does not overlap an indexed SQL call-site line"
                else:
                    matches[finding.id] = finding
                    continue
                rejected[finding.id] = reason
        results.append(
            CaseResult(
                case_id=case.case_id,
                status=status,
                detail=detail,
                findings=tuple(matches[key] for key in sorted(matches)),
            )
        )
    return MappingResult(cases=tuple(results), rejected=rejected)


class Score(BaseModel):
    selected: int
    scored: int
    positives_selected: int
    negatives_selected: int
    positives_scored: int
    negatives_scored: int
    status_counts: dict[str, int]
    scan_coverage: Rate
    scoring_coverage: Rate
    tp: int
    fp: int
    tn: int
    fn: int
    precision: Rate
    recall: Rate
    f1: Rate
    false_positive_rate: Rate
    scanner_misses: int
    incorrect_dismissals: int
    genuine_vulnerability_retention: Rate
    incorrect_dismissal_rate: Rate


def score_cases(
    mapping: MappingResult,
    labels: Mapping[str, bool],
    dismissed: Set[str] = frozenset(),
) -> Score:
    """Treat any remaining alert, including uncertain or unattempted alerts, as retained."""
    cases = mapping.cases
    status_counts = Counter(case.status for case in cases)
    positives_selected = sum(labels[case.case_id] for case in cases)
    tp = fp = tn = fn = scanner_misses = positive_hits = incorrect_dismissals = 0
    for case in cases:
        if case.status != "scanned":
            continue
        truth = labels[case.case_id]
        retained = any(alert.id not in dismissed for alert in case.findings)
        if truth:
            positive_hits += bool(case.findings)
            scanner_misses += not case.findings
            incorrect_dismissals += bool(case.findings) and not retained
            tp += retained
            fn += not retained
        else:
            fp += retained
            tn += not retained
    scored = tp + fp + tn + fn
    return Score(
        selected=len(cases),
        scored=scored,
        positives_selected=positives_selected,
        negatives_selected=len(cases) - positives_selected,
        positives_scored=tp + fn,
        negatives_scored=fp + tn,
        status_counts=dict(status_counts),
        scan_coverage=rate(status_counts["scanned"] + status_counts["unmapped"], len(cases)),
        scoring_coverage=rate(scored, len(cases)),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        precision=rate(tp, tp + fp),
        recall=rate(tp, tp + fn),
        f1=rate(2 * tp, 2 * tp + fp + fn),
        false_positive_rate=rate(fp, fp + tn),
        scanner_misses=scanner_misses,
        incorrect_dismissals=incorrect_dismissals,
        genuine_vulnerability_retention=rate(tp, positive_hits),
        incorrect_dismissal_rate=rate(incorrect_dismissals, positive_hits),
    )
