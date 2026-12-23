"""Four-arm, local evaluation on fixed source-only Java fixtures."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from shutil import copyfile
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from tainttrace import baseline
from tainttrace.benchmark import anonymize_source
from tainttrace.evidence import RepositoryEvidence, SourceSpan
from tainttrace.findings import Finding
from tainttrace.investigation import InvestigationLimits, _walk_calls
from tainttrace.investigation_model import (
    InvestigationContext,
    ModelEvidence,
    OllamaInvestigationModel,
    VerdictProposal,
)
from tainttrace.java_resolution import resolve_call
from tainttrace.review import ReviewWorkflow
from tainttrace.review_store import open_review_workflow
from tainttrace.semgrep import ScanError
from tainttrace.verdict import _RULE, ScanBinding, _literal_query, scan_for_review, snapshot_digest

FIXTURES = Path("tests/fixtures")
CALLER = "app/Lookups.java"
LINES = (12, 18, 23, 27, 32, 37)
ARMS = "ABCD"
WALL_LIMIT = 900
MODEL_ERRORS = {
    "LocalResponseError",
    "ValidationError",
    "TimeoutError",
    "invalid_model_response",
    "invalid_response",
    "local_server_error",
    "model_failure",
    "model_timeout",
    "output_limit",
    "timeout",
}
FILES = {
    "integration/Lookups.java": CALLER,
    "integration/Values.java": "helpers/Values.java",
    "java_resolution/helpers/SqlHelpers.java": "helpers/SqlHelpers.java",
    "java/ConcatenatedQuery.java": "ConcatenatedQuery.java",
    "java/ParameterizedQuery.java": "ParameterizedQuery.java",
}


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False), encoding="utf-8"
    )
    temporary.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare(directory: Path) -> RepositoryEvidence:
    root = directory / "source"
    root.mkdir()
    templates = RepositoryEvidence(FIXTURES.resolve())
    for source, target in FILES.items():
        path = root / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(templates._read_file(source))
    return RepositoryEvidence(root)


def fixed_context(
    repository: RepositoryEvidence, finding: Finding
) -> tuple[InvestigationContext, list[str], int]:
    """Follow a helper assignment in the three lines before this controlled sink."""
    start = max(1, finding.start.line - 3)
    spans: list[tuple[SourceSpan, int]] = [
        (repository.read_span(finding.path, start, finding.end.line), 0)
    ]
    statuses = []
    operations = 1
    for line, content in reversed(
        list(enumerate(anonymize_source(spans[0][0].text).splitlines(), start))
    ):
        if line < finding.start.line and content.strip().startswith("String part = "):
            result = resolve_call(repository, finding.path, line, max_depth=2)
            operations += 1
            for call, level in _walk_calls(result, 1):
                statuses.append(call.status)
                if call.target:
                    spans.append((call.target.implementation, level))
            break
    evidence = []
    for i, (span, level) in enumerate(spans, 1):
        ref = span.reference
        if repository.read_reference(ref) != span:
            raise ValueError("Evidence changed before inference.")
        lines = anonymize_source(repository._decode(repository._read_file(ref.path))).splitlines()
        evidence.append(
            ModelEvidence(
                evidence_id=f"E{i}",
                helper_level=level,
                start_line=ref.start_line,
                lines=dict(enumerate(lines[ref.start_line - 1 : ref.end_line], ref.start_line)),
            )
        )
    context = InvestigationContext(
        objective="Gather verifiable evidence for developer review of this existing Java CWE-89 alert.",
        finding_start=finding.start.line,
        finding_end=finding.end.line,
        model_calls_remaining_after_this_request=0,
        evidence=tuple(evidence),
    )
    return context, statuses, operations


class MeasuredRequest:
    def __init__(self, transport: baseline.LocalRequest, arm: str):
        self.transport = transport
        self.arm = arm
        self.calls = []

    def __call__(self, endpoint, payload, *, timeout):
        if self.arm == "C":
            payload = {
                **payload,
                "format": VerdictProposal.model_json_schema(),
                "messages": [dict(message) for message in payload["messages"]],
            }
            payload["messages"][0]["content"] += (
                " Retrieval is complete. Return one verdict proposal."
            )
        user = payload["messages"][-1]["content"]
        call = {"context_bytes": len(user.encode()), "context": json.loads(user)}
        self.calls.append(call)
        start = monotonic()
        try:
            reply = self.transport(endpoint, payload, timeout=timeout)
            call.update(
                {
                    key: reply.get(key)
                    for key in (
                        "prompt_eval_count",
                        "eval_count",
                        "load_duration",
                        "total_duration",
                        "done_reason",
                    )
                }
            )
            return reply
        finally:
            call["seconds"] = monotonic() - start


def run_arm(
    arm: str,
    finding: Finding,
    repository: RepositoryEvidence,
    workflow: ReviewWorkflow,
    binding: ScanBinding,
    request: MeasuredRequest,
) -> dict:
    row = dict(
        raw=None,
        cited=None,
        accepted=None,
        review=True,
        reason="scanner_alert",
        helpers=[],
        tools=0,
        human=None,
    )
    if arm == "A":
        return row
    if arm == "B":
        source = repository._decode(repository._read_file(finding.path))
        context = baseline.make_context(finding, source)
        decision = baseline.classify(context, timeout=90, request=request)
        row.update(reason=decision.reason, trace=decision.model_dump(mode="json"))
        if decision.proposed:
            row["raw"] = decision.proposed.verdict
            if decision.proposed.evidence and decision.reason in {
                "model_verdict",
                "unsupported_dismissal",
            }:
                row["cited"] = row["raw"]
        if decision.verdict != "NEEDS_REVIEW":
            row.update(accepted=decision.verdict, review=False)
        return row
    model = OllamaInvestigationModel(request)
    if arm == "C":
        context, helpers, operations = fixed_context(repository, finding)
        row.update(helpers=helpers, tools=operations)
        if len(context.model_dump_json().encode()) > 8192:
            return {**row, "reason": "source_context_budget"}
        try:
            proposal = VerdictProposal.model_validate_json(model.respond(context, timeout=90))
        except (OSError, baseline.LocalResponseError, ValidationError) as error:
            return {**row, "reason": type(error).__name__}
        row.update(raw=proposal.verdict, trace=proposal.model_dump(mode="json"))
        sources = {item.evidence_id: item.lines for item in context.evidence}
        valid = (
            proposal.citations
            and all(
                item.quote in sources.get(item.evidence_id, {}).get(item.line, "")
                for item in proposal.citations
            )
            and any(
                item.evidence_id == "E1" and finding.start.line <= item.line <= finding.end.line
                for item in proposal.citations
            )
        )
        row.update(
            cited=proposal.verdict if valid else None,
            reason="proposal_only" if valid else "insufficient_citation",
        )
        return row
    record = workflow.start(
        finding, snapshot_id=binding.snapshot_sha256, scan_binding=binding, model=model
    )
    trace = record.investigation
    proposal = trace.proposed_verdict
    if proposal:
        row["raw"] = proposal.verdict
        if proposal.citations and trace.termination_reason in {
            "proposal_requires_review",
            "dismissal_requires_deterministic_guard",
            "model_requested_review",
        }:
            row["cited"] = proposal.verdict
    row.update(
        accepted=record.automated_verdict if record.disposition != "PENDING" else None,
        review=record.disposition == "PENDING",
        reason=record.guard.reason,
        tools=len(trace.tool_history),
        helpers=[call.status for call in trace.helper_calls],
        trace=record.model_dump(mode="json"),
    )
    return row


def collect(
    directory: Path,
    transport=baseline.local_request,
    *,
    source_parent: Path | None = None,
    resume: bool = False,
) -> None:
    parent = source_parent or directory
    repository = prepare(parent)
    scan_start = monotonic()
    try:
        report, binding = scan_for_review(parent / "source")
    except (ScanError, OSError, ValueError) as error:
        write_json(directory / "scan-error.json", {"reason": type(error).__name__})
        raise
    if resume:
        if report.model_dump(mode="json") != read_json(directory / "scanner.json"):
            raise ValueError("Recovery scan differs from the saved scanner report.")
    else:
        write_json(directory / "scanner.json", report.model_dump(mode="json"))
    write_json(
        directory / "scan-timing.json", {"seconds": monotonic() - scan_start, "repeat": resume}
    )
    try:
        version = transport("/api/version", None, timeout=5)["version"]
        models = transport("/api/tags", None, timeout=5)["models"]
        model = next((item for item in models if item["name"] == baseline.MODEL), None)
        if model is None:
            raise ValueError("Required local model is unavailable.")
        resident = transport("/api/ps", None, timeout=5)["models"]
    except (OSError, baseline.LocalResponseError, ValueError, KeyError) as error:
        write_json(directory / "model-error.json", {"reason": type(error).__name__})
        raise
    configuration = {
        "model": model["name"],
        "digest": model["digest"],
        "ollama": version,
        "resident_at_start": any(m["name"] == baseline.MODEL for m in resident),
        "options": baseline.OPTIONS,
        "snapshot": binding.snapshot_sha256,
        "limits": InvestigationLimits().model_dump(),
        "overall_seconds": WALL_LIMIT,
    }
    if resume:
        previous = read_json(directory / "configuration.json")
        keys = ("model", "digest", "ollama", "options", "snapshot", "limits", "overall_seconds")
        if any(configuration[key] != previous[key] for key in keys):
            raise ValueError("Recovery configuration differs from the original run.")
    else:
        write_json(directory / "configuration.json", configuration)
    targets = [f for f in report.findings if f.path == CALLER and f.start.line in LINES]
    if len({f.start.line for f in targets}) != len(targets):
        raise ValueError("Multiple scanner hits at a predeclared target.")
    with open_review_workflow(repository, directory=directory / "review") as workflow:
        for finding in sorted(targets, key=lambda f: f.start.line):
            for arm in ARMS:
                path = directory / f"row-{finding.start.line:02}-{arm}.json"
                if resume and path.exists():
                    prior = read_json(path)
                    if (prior["finding_id"], prior["arm"], prior["line"]) != (
                        finding.id,
                        arm,
                        finding.start.line,
                    ):
                        raise ValueError("Saved arm identity differs from recovery input.")
                    continue
                measured = MeasuredRequest(transport, arm)
                start = monotonic()
                if snapshot_digest(repository) != binding.snapshot_sha256:
                    raise ValueError("Snapshot changed after scanning.")
                try:
                    row = run_arm(arm, finding, repository, workflow, binding, measured)
                except (OSError, baseline.LocalResponseError, ValidationError) as error:
                    row = dict(
                        raw=None,
                        cited=None,
                        accepted=None,
                        review=True,
                        reason=type(error).__name__,
                        helpers=[],
                        tools=0,
                        human=None,
                    )
                row.update(
                    arm=arm,
                    line=finding.start.line,
                    finding_id=finding.id,
                    seconds=monotonic() - start,
                    calls=measured.calls,
                )
                write_json(path, row)
                if row["reason"] in {
                    "model_timeout",
                    "overall_deadline",
                    "timeout",
                    "TimeoutError",
                }:
                    raise TimeoutError("Stopped serial dispatch after an operation timed out.")


def audit_fixed_retrieval(directory: Path) -> None:
    """Rebuild each recorded C context without inference and compare it to what was sent."""
    repository = RepositoryEvidence(directory / "source")
    if snapshot_digest(repository) != read_json(directory / "configuration.json")["snapshot"]:
        raise ValueError("Cannot replay evidence against a changed snapshot.")
    findings = {
        item["id"]: Finding.model_validate(item)
        for item in read_json(directory / "scanner.json")["findings"]
    }
    audit = {}
    for path in sorted(directory.glob("row-*-C.json")):
        row = read_json(path)
        if row["calls"]:
            context, helpers, operations = fixed_context(repository, findings[row["finding_id"]])
            if context.model_dump(mode="json") != row["calls"][0]["context"]:
                raise ValueError("Replayed evidence differs from the context supplied to C.")
            audit[row["finding_id"]] = {"tools": operations, "helpers": helpers}
    write_json(directory / "retrieval-audit.json", audit)


def guard_eligibility(directory: Path) -> dict[int, bool]:
    """Apply the guard's syntax rule to each selected alert, independent of any proposal."""
    if not (directory / "scanner.json").exists() or not (directory / "source").is_dir():
        return {}
    repository = RepositoryEvidence(directory / "source")
    eligible = {}
    for item in read_json(directory / "scanner.json")["findings"]:
        finding = Finding.model_validate(item)
        if finding.path == CALLER and finding.start.line in LINES:
            raw = repository._read_file(finding.path)
            # An empty quote on the alert line stands in for a valid citation.
            eligible[finding.start.line] = finding.rule_id == _RULE and _literal_query(
                raw, finding, [(finding.start.line, "")]
            )
    return eligible


def rate(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": round(numerator / denominator, 4) if denominator else None,
    }


def decision_metrics(subset: list[dict], truth: dict[str, str], eligible: dict[int, bool]) -> dict:
    """Score decisions and the remaining queue. An unknown label is never scored."""
    known = [(truth[str(row["line"])], row) for row in subset]
    dismissed = [(label, row) for label, row in known if row["accepted"] == "FALSE_POSITIVE"]
    confirmed = [(label, row) for label, row in known if row["accepted"] == "TRUE_POSITIVE"]
    proposed = [(label, row) for label, row in known if row["cited"] == "FALSE_POSITIVE"]
    guarded = [(label, row) for label, row in proposed if eligible.get(row["line"])]
    kept = Counter(label for label, row in known if row["accepted"] != "FALSE_POSITIVE")
    gone = Counter(label for label, _ in dismissed)
    tp, fp = kept["TRUE_POSITIVE"], kept["FALSE_POSITIVE"]
    fn, tn = gone["TRUE_POSITIVE"], gone["FALSE_POSITIVE"]

    def split(rows: list, correct: str = "FALSE_POSITIVE") -> dict:
        labels = Counter(label for label, _ in rows)
        known_labels = labels["TRUE_POSITIVE"] + labels["FALSE_POSITIVE"]
        return {
            "correct": labels[correct],
            "incorrect": known_labels - labels[correct],
            "unknown": labels["UNKNOWN"],
        }

    return {
        "decision_coverage": rate(sum(r["accepted"] is not None for r in subset), len(subset)),
        "review_rate": rate(sum(r["review"] for r in subset), len(subset)),
        "accepted_true_positives": split(confirmed, "TRUE_POSITIVE"),
        "accepted_dismissals": split(dismissed),
        "offline_guard": {"without": split(proposed), "with": split(guarded)},
        "queue": {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "unknown": kept["UNKNOWN"] + gone["UNKNOWN"],
            "precision": rate(tp, tp + fp),
            "recall": rate(tp, tp + fn),
        },
        "model_errors": sum(row["reason"] in MODEL_ERRORS for row in subset),
        "budget_stops": sum(
            row["reason"].endswith("_budget") or row["reason"] == "overall_deadline"
            for row in subset
        ),
    }


def summarize(directory: Path) -> dict:
    truth = read_json(directory / "expectations.json")
    rows = [read_json(path) for path in sorted(directory.glob("row-*.json"))]
    # The replay compares the actual prompt even when the model returned no proposal.
    audit_file = directory / "retrieval-audit.json"
    audit = read_json(audit_file) if audit_file.exists() else {}
    for row in rows:
        if row["arm"] == "C" and row["tools"] == 0 and row["finding_id"] in audit:
            row.update(audit[row["finding_id"]])
    eligible = guard_eligibility(directory)
    result = {}
    for arm in ARMS:
        subset = [row for row in rows if row["arm"] == arm]
        calls = [call for row in subset for call in row["calls"]]
        dismissed = [row for row in subset if row["accepted"] == "FALSE_POSITIVE"]
        scores = {}
        for stage in ("raw", "cited", "accepted"):
            counts = Counter((truth[CALLER][str(row["line"])], row[stage]) for row in subset)
            scores[stage] = {
                "correct_decisive": sum(
                    counts[label, label] for label in ("TRUE_POSITIVE", "FALSE_POSITIVE")
                ),
                "incorrect_decisive": counts["TRUE_POSITIVE", "FALSE_POSITIVE"]
                + counts["FALSE_POSITIVE", "TRUE_POSITIVE"],
                "unknown_truth": sum(n for (label, _), n in counts.items() if label == "UNKNOWN"),
            }
        result[arm] = dict(
            completed=len(subset),
            planned=len(LINES),
            calls=len(calls),
            tools=sum(row["tools"] for row in subset),
            review=sum(row["review"] for row in subset),
            accepted=sum(row["accepted"] is not None for row in subset),
            raw=dict(Counter(row["raw"] or "NONE" for row in subset)),
            scores=scores,
            cited=dict(Counter(row["cited"] or "NONE" for row in subset)),
            helper_status=dict(Counter(s for row in subset for s in row["helpers"])),
            output_limits=sum(call.get("done_reason") == "length" for call in calls),
            reasons=dict(Counter(row["reason"] for row in subset)),
            seconds=round(sum(row["seconds"] for row in subset), 3),
            context_bytes=sum(call["context_bytes"] for call in calls),
            tokens=[
                sum(call.get(key) or 0 for call in calls)
                for key in ("prompt_eval_count", "eval_count")
            ],
            token_measurements=sum(call.get("eval_count") is not None for call in calls),
            dismissal_labels=dict(Counter(truth[CALLER][str(row["line"])] for row in dismissed)),
            human_decisions=sum(row["human"] is not None for row in subset),
            **decision_metrics(subset, truth[CALLER], eligible),
        )
    scanner_file = directory / "scanner.json"
    scanner = read_json(scanner_file) if scanner_file.exists() else None
    hits = {(f["path"], f["start"]["line"]) for f in scanner["findings"]} if scanner else set()
    scanned = set(scanner["scanned_paths"] or []) if scanner else set()
    expected = {(path, int(line)) for path, lines in truth.items() for line in lines}
    calls_in_order = [call for row in rows for call in row["calls"]]
    configuration = (
        read_json(directory / "configuration.json")
        if (directory / "configuration.json").exists()
        else {}
    )
    first = calls_in_order[0] if calls_in_order else {}
    return {
        "scan_timing": read_json(directory / "scan-timing.json")
        if (directory / "scan-timing.json").exists()
        else None,
        "inference_latency": {
            "resident_at_start": configuration.get("resident_at_start"),
            "first_seconds": first.get("seconds"),
            "first_load_ns": first.get("load_duration"),
            "later_calls": max(0, len(calls_in_order) - 1),
            "later_median_seconds": median(c["seconds"] for c in calls_in_order[1:])
            if len(calls_in_order) > 1
            else None,
        },
        "arms": result,
        "guard_eligibility": {str(line): value for line, value in sorted(eligible.items())},
        "cases": {
            str(line): {
                "expected": truth[CALLER][str(line)],
                **{
                    row["arm"]: {key: row[key] for key in ("raw", "cited", "accepted", "reason")}
                    for row in rows
                    if row["line"] == line
                },
            }
            for line in LINES
        },
        "model_setup_error": read_json(directory / "model-error.json")
        if (directory / "model-error.json").exists()
        else None,
        "scanner_error": read_json(directory / "scan-error.json")
        if (directory / "scan-error.json").exists()
        else None,
        "scanner_available": scanner is not None,
        "scanner_hits": len(hits),
        "missed": sorted(p for p in expected - hits if p[0] in scanned),
        "unscanned_controls": sorted(set(truth) - scanned),
        "unexpected": sorted(hits - expected),
        "complete": all(result[a]["completed"] == len(LINES) for a in ARMS),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "resume", "report", "_worker", "_recover"))
    parser.add_argument("directory", type=Path, nargs="?")
    args = parser.parse_args()
    if args.action == "run" and args.directory is not None:
        parser.error("each live run creates a new artifact directory")
    if args.action != "run" and args.directory is None:
        parser.error("supply an experiment directory")
    if args.action in {"_worker", "_recover"}:
        with TemporaryDirectory(prefix="tainttrace-fixtures-") as temp:
            collect(args.directory, source_parent=Path(temp), resume=args.action == "_recover")
        return 0
    if args.action == "report":
        saved = (
            read_json(args.directory / "report.json")
            if (args.directory / "report.json").exists()
            else {}
        )
        print(
            json.dumps(
                {**summarize(args.directory), "status": saved.get("status", "incomplete")}, indent=2
            )
        )
        return 0
    directory = args.directory or Path("artifacts/integration") / uuid4().hex
    elapsed = 0.0
    if args.action == "resume":
        if directory.resolve().parent != Path("artifacts/integration").resolve():
            parser.error("resume requires a local integration run directory")
        previous = read_json(directory / "report.json")
        if previous["status"] != "worker_failed" or previous["complete"]:
            parser.error("resume requires an incomplete failed run")
        elapsed = previous.get(
            "elapsed_seconds",
            (directory / "report.json").stat().st_mtime
            - (directory / "expectations.json").stat().st_mtime,
        )
        if not 0 <= elapsed < WALL_LIMIT:
            parser.error("original experiment time budget exhausted")
        if read_json(directory / "expectations.json") != read_json(
            FIXTURES / "integration/expectations.json"
        ):
            parser.error("frozen expectations differ")
        write_json(directory / "prior-report.json", previous)
    else:
        directory.mkdir(parents=True)
        prepare(directory)
        copyfile(FIXTURES / "integration/expectations.json", directory / "expectations.json")
    print(directory, flush=True)
    started = monotonic()
    try:
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "tainttrace.experiment",
                "_recover" if args.action == "resume" else "_worker",
                str(directory),
            ],
            timeout=WALL_LIMIT - elapsed,
            check=False,
        )
        status = "worker_finished" if process.returncode == 0 else "worker_failed"
    except subprocess.TimeoutExpired:
        status = "experiment_timeout"
    if (directory / "configuration.json").exists():
        audit_fixed_retrieval(directory)
    report = summarize(directory)
    write_json(
        directory / "report.json",
        {**report, "status": status, "elapsed_seconds": elapsed + monotonic() - started},
    )
    print(status, flush=True)
    return int(status != "worker_finished" or not report["complete"])


if __name__ == "__main__":
    raise SystemExit(main())
