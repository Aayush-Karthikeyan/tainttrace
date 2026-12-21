"""Measure the Ollama smoke test and compare triage against the frozen Semgrep run."""

import argparse
import http.client
import sys
from collections import Counter
from pathlib import Path

from pydantic import BaseModel

from tainttrace.baseline import (
    MODEL,
    OPTIONS,
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    Decision,
    LocalResponseError,
    classify,
    local_request,
    make_context,
)
from tainttrace.benchmark import PilotManifest, check_sources, digest, load_labels
from tainttrace.benchmark_run import BenchmarkRun
from tainttrace.evaluation import Rate, Score, rate, score_cases


class InstalledModel(BaseModel):
    name: str
    digest: str
    size: int


class RunningModel(BaseModel):
    name: str
    size: int
    size_vram: int | None = None


class Attempt(BaseModel):
    finding_id: str
    stage: str
    decision: Decision
    running_model: RunningModel | None = None


class BaselineRun(BaseModel):
    scanner_report_hash: str
    ollama_version: str
    model_digest: str
    prompt_hash: str
    prompt_version: int
    options: dict[str, int]
    installed_models: list[InstalledModel]
    attempts: list[Attempt]


class Comparison(BaseModel):
    semgrep: Score
    assisted: Score
    eligible_findings: int
    verdicts: dict[str, int]
    reasons: dict[str, int]
    attempt_coverage: Rate
    review_rate: Rate
    automated_coverage: Rate
    unattempted: int


def _running() -> RunningModel | None:
    for entry in local_request("/api/ps").get("models", []):
        model = RunningModel.model_validate(entry)
        if model.name == MODEL:
            return model
    return None


def _observe_runtime() -> RunningModel | None:
    try:
        return _running()
    except (OSError, ValueError, http.client.HTTPException, LocalResponseError):
        return None


def _write(path: Path, result: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    working = path.with_suffix(".tmp")
    working.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    working.replace(path)


def run_baseline(
    dataset: Path,
    scanner_report: Path,
    trace_file: Path,
    *,
    smoke_only: bool,
) -> Comparison:
    raw_manifest = (dataset / "scorer" / "manifest.json").read_bytes()
    manifest = PilotManifest.model_validate_json(raw_manifest)
    raw_scanner_report = scanner_report.read_bytes()
    scan = BenchmarkRun.model_validate_json(raw_scanner_report)
    if scan.manifest_hash != digest(raw_manifest):
        raise ValueError("The scanner report does not match the frozen pilot manifest.")
    check_sources(manifest, dataset / "source")
    # Cases and alerts are sorted by location without access to any benchmark labels.
    findings = sorted(
        (item for case in scan.mapping.cases for item in case.findings),
        key=lambda item: (item.path, item.start.line, item.start.col, item.rule_id),
    )
    if not findings:
        raise ValueError("The scanner report has no eligible findings for the baseline.")
    model_entries = local_request("/api/tags").get("models", [])
    installed = [InstalledModel.model_validate(model) for model in model_entries]
    active = next((model for model in installed if model.name == MODEL), None)
    if active is None:
        raise ValueError(f"{MODEL} is missing from the local Ollama model list.")
    run = BaselineRun(
        scanner_report_hash=digest(raw_scanner_report),
        ollama_version=str(local_request("/api/version")["version"]),
        model_digest=active.digest,
        prompt_hash=digest(SYSTEM_PROMPT.encode()),
        prompt_version=PROMPT_VERSION,
        options=OPTIONS,
        installed_models=installed,
        attempts=[],
    )
    if trace_file.exists():
        recorded = BaselineRun.model_validate_json(trace_file.read_bytes())
        if recorded.model_dump(exclude={"attempts"}) != run.model_dump(exclude={"attempts"}):
            raise ValueError("Run inputs changed. Choose a new trace file.")
        run = recorded
    if not run.attempts and _running():
        local_request("/api/generate", {"model": MODEL, "keep_alive": 0})
        if _running():
            raise LocalResponseError("The local model was still loaded before the cold run.")

    completed = {item.finding_id for item in run.attempts}
    for index, finding in enumerate(findings[:3] if smoke_only else findings):
        if finding.id in completed:
            continue
        source = (dataset / "source" / finding.path).read_text(encoding="utf-8-sig")
        context = make_context(finding, source)
        stage = "pilot"
        if index < 3:
            stage = "warm" if _observe_runtime() else "cold"
        decision = classify(context)
        run.attempts.append(
            Attempt(
                finding_id=finding.id,
                stage=stage,
                decision=decision,
                running_model=_observe_runtime(),
            )
        )
        _write(trace_file, run)
        print(
            f"{stage} {index + 1}/{len(findings)} {decision.verdict} {decision.wall_seconds:.2f}s",
            flush=True,
        )

    verdicts = Counter(attempt.decision.verdict for attempt in run.attempts)
    dismissed = {
        item.finding_id for item in run.attempts if item.decision.verdict == "FALSE_POSITIVE"
    }
    labels = load_labels(dataset)
    return Comparison(
        semgrep=score_cases(scan.mapping, labels),
        assisted=score_cases(scan.mapping, labels, dismissed),
        eligible_findings=len(findings),
        verdicts=dict(verdicts),
        reasons=dict(Counter(item.decision.reason for item in run.attempts)),
        attempt_coverage=rate(len(run.attempts), len(findings)),
        review_rate=rate(verdicts["NEEDS_REVIEW"], len(run.attempts)),
        automated_coverage=rate(
            verdicts["TRUE_POSITIVE"] + verdicts["FALSE_POSITIVE"], len(findings)
        ),
        unattempted=len(findings) - len(run.attempts),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["smoke", "compare"])
    parser.add_argument("--dataset", type=Path, default=Path("datasets/benchmarkjava"))
    parser.add_argument(
        "--scanner-report", type=Path, default=Path("artifacts/benchmark-scanner.json")
    )
    parser.add_argument("--trace", type=Path, default=Path("artifacts/benchmark-ollama-trace.json"))
    parser.add_argument(
        "--comparison", type=Path, default=Path("artifacts/benchmark-comparison.json")
    )
    args = parser.parse_args()
    try:
        comparison = run_baseline(
            args.dataset, args.scanner_report, args.trace, smoke_only=args.mode == "smoke"
        )
        if args.mode == "compare":
            _write(args.comparison, comparison)
        print(comparison.model_dump_json(indent=2))
    except (OSError, ValueError, KeyError, http.client.HTTPException, LocalResponseError) as exc:
        print(f"tainttrace baseline: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
