"""Command line entry point for the local benchmark development pilot."""

import argparse
import sys
from pathlib import Path

from pydantic import BaseModel

from tainttrace.benchmark import (
    RULE_FILES,
    RULE_REVISION,
    PilotManifest,
    check_sources,
    digest,
    load_labels,
    pinned_rules,
    prepare_pilot,
    prepare_rules,
)
from tainttrace.evaluation import MappingResult, Score, map_cases, score_cases
from tainttrace.semgrep import EvaluationScan, ScanError, ScanIssue, ScanReport, scan_for_evaluation


class BenchmarkRun(BaseModel):
    manifest_hash: str
    rule_revision: str
    rule_hashes: dict[str, str]
    scanner_version: str | None
    scanner_errors: tuple[ScanIssue, ...]
    mapping: MappingResult
    score: Score


def write_result(path: Path, result: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")


def run_scanner(root: Path) -> BenchmarkRun:
    raw_manifest = (root / "scorer" / "manifest.json").read_bytes()
    manifest = PilotManifest.model_validate_json(raw_manifest)
    labels = load_labels(root)
    source_root = root / "source"
    check_sources(manifest, source_root)
    rules = pinned_rules(root)
    try:
        scan = scan_for_evaluation(source_root, rules)
    except ScanError as exc:
        scan = EvaluationScan(
            report=ScanReport(findings=(), scanner_version=None, scanned_paths=None),
            errors=(ScanIssue(path=None, message=str(exc)),),
        )
    mapping = map_cases(manifest, scan, source_root)
    return BenchmarkRun(
        manifest_hash=digest(raw_manifest),
        rule_revision=RULE_REVISION,
        rule_hashes=RULE_FILES,
        scanner_version=scan.report.scanner_version,
        scanner_errors=scan.errors,
        mapping=mapping,
        score=score_cases(mapping, labels),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "scan"])
    parser.add_argument("--dataset", type=Path, default=Path("datasets/benchmarkjava"))
    parser.add_argument(
        "--scanner-report", type=Path, default=Path("artifacts/benchmark-scanner.json")
    )
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            manifest = prepare_pilot(args.dataset)
            prepare_rules(args.dataset)
            print(
                f"Frozen {len(manifest.development)} development cases and "
                f"reserved {len(manifest.held_out)} held-out cases."
            )
        else:
            result = run_scanner(args.dataset)
            write_result(args.scanner_report, result)
            print(result.score.model_dump_json(indent=2))
            if not result.score.scored:
                print(f"No cases could be scored. See {args.scanner_report}.", file=sys.stderr)
                return 1
    except (OSError, ValueError, ScanError) as exc:
        print(f"tainttrace benchmark: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
