"""Resumable Phase 3 evaluation on the development split. Labels are read only by `score`."""

import argparse
import ctypes
import http.client
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from tainttrace import baseline
from tainttrace.benchmark import PilotManifest, digest, prepare_context
from tainttrace.benchmark_run import BenchmarkRun
from tainttrace.citations import check_citations
from tainttrace.evidence import RepositoryEvidence, SourceSpan
from tainttrace.experiment import MeasuredRequest, read_json, write_json
from tainttrace.findings import Finding
from tainttrace.investigation import InvestigationState, RemainingBudget, _walk_calls
from tainttrace.investigation_model import ModelEvidence, VerdictProposal
from tainttrace.java_resolution import find_candidates, resolve_call
from tainttrace.legacy_agent import (
    InvestigationContext,
    InvestigationLimits,
    OllamaInvestigationModel,
    investigate,
)
from tainttrace.local_model import unload_models
from tainttrace.method_evidence import (
    MODEL_ERRORS,
    ask,
    collect_methods,
    failure_code,
    model_context,
    outcome,
)
from tainttrace.redaction import anonymize_source
from tainttrace.verdict import ScanBinding, _finding_hash, snapshot_digest, validate_verdict

ARMS = ("B", "C", "D", "R", "E")  # R is D-replay. E is one prompt over complete methods.
SOURCE_BYTES = 8192
_GUIDANCE = (
    " Decide when the shown source determines what reaches the query text. If data from the request "
    "can reach the SQL text through string building, use TRUE_POSITIVE. If the query text cannot "
    "contain request data, or the data is only passed as a bound parameter, use FALSE_POSITIVE. "
    "Use NEEDS_REVIEW only when an implementation or line needed for that decision is missing."
)
# States the existing citation check in words. The check itself is the same for every setting.
_CITATION_RULE = (
    " At least one citation must quote text from a line numbered finding_start to finding_end. "
    "Each quote must be copied exactly from the single line it names."
)
# Phase 3.1 gives both models the same context and output budget. Reasoning counts as output.
_SHARED = {"num_ctx": 8192, "num_predict": 2048}
_GPT_OSS = {**_SHARED, "model": "gpt-oss:20b"}
# S0 to S3 were fixed before the first Phase 3 model run.
SETTINGS = {
    "S0": {"num_predict": 180, "guidance": ""},
    "S1": {"num_predict": 400, "guidance": ""},
    "S2": {"num_predict": 180, "guidance": _GUIDANCE},
    "S3": {"num_predict": 400, "guidance": _GUIDANCE},
    "Q-guided": {**_SHARED, "model": baseline.MODEL, "guidance": _GUIDANCE},
    "Q-plain": {**_SHARED, "model": baseline.MODEL, "guidance": ""},
    "G-low-guided": {**_GPT_OSS, "think": "low", "guidance": _GUIDANCE},
    "G-low-plain": {**_GPT_OSS, "think": "low", "guidance": ""},
    "G-medium-guided": {**_GPT_OSS, "think": "medium", "guidance": _GUIDANCE},
    "Q-cited": {**_SHARED, "model": baseline.MODEL, "guidance": _GUIDANCE + _CITATION_RULE},
    "G-medium-cited": {
        **_GPT_OSS,
        "think": "medium",
        "guidance": _GUIDANCE + _CITATION_RULE,
    },
    # Phase 3.2. The method prompt already holds its decision rule, so nothing is added.
    "Q-methods": {**_SHARED, "model": baseline.MODEL, "guidance": ""},
    "G-methods": {**_GPT_OSS, "think": "medium", "guidance": ""},
}
_SUPPORTED = {"proposal_requires_review", "dismissal_requires_deterministic_guard"}
_TRANSPORT_FAILURES = {
    "model_timeout",
    "local_server_error",
    "model_failure",
    "TimeoutError",
    "timeout",
}


class Development:
    """The frozen development cases, their pinned helpers and the recorded scanner alerts."""

    def __init__(self, dataset: Path, scanner: Path) -> None:
        raw = (dataset / "scorer" / "manifest.json").read_bytes()
        scan = BenchmarkRun.model_validate_json(scanner.read_bytes())
        if scan.manifest_hash != digest(raw):
            raise ValueError("The scanner report does not match the frozen manifest.")
        self.manifest = PilotManifest.model_validate_json(raw)
        self.repository = RepositoryEvidence(prepare_context(dataset, self.manifest))
        self.snapshot = snapshot_digest(self.repository)
        self.findings = sorted(
            (finding for case in scan.mapping.cases for finding in case.findings),
            key=lambda item: (item.path, item.start.line, item.start.col, item.rule_id),
        )


def request_options(setting: dict) -> dict:
    changed = {key: setting[key] for key in ("num_ctx", "num_predict") if key in setting}
    return {**baseline.OPTIONS, **changed}


def apply_setting(transport, setting: dict):
    """Change only the model, its token budgets and the decision guidance of a chat request."""

    def request(endpoint, payload, *, timeout):
        if endpoint == "/api/chat":
            system, user = payload["messages"]
            payload = {
                **payload,
                "model": setting.get("model", payload["model"]),
                "options": request_options(setting),
                "messages": [
                    {**system, "content": system["content"] + setting["guidance"]},
                    user,
                ],
            }
            if "think" in setting:
                payload["think"] = setting["think"]
        return transport(endpoint, payload, timeout=timeout)

    return request


def _source_text(repository: RepositoryEvidence, finding: Finding) -> str:
    return repository._decode(repository._read_file(finding.path))


def _numbered(repository, spans: list[tuple[SourceSpan, int]]) -> tuple[ModelEvidence, ...]:
    evidence = []
    for index, (span, level) in enumerate(spans, 1):
        ref = span.reference
        lines = anonymize_source(repository._decode(repository._read_file(ref.path))).splitlines()
        evidence.append(
            ModelEvidence(
                evidence_id=f"E{index}",
                helper_level=level,
                start_line=ref.start_line,
                lines=dict(enumerate(lines[ref.start_line - 1 : ref.end_line], ref.start_line)),
            )
        )
    return tuple(evidence)


def fixed_evidence(
    repository: RepositoryEvidence, finding: Finding
) -> tuple[tuple[ModelEvidence, ...], list[str], bool]:
    """C: the caller excerpt B sees plus every relevant project helper the finder can name."""
    view = baseline.make_context(finding, _source_text(repository, finding))
    first, last = min(view.lines), max(view.lines)
    caller = ModelEvidence(evidence_id="E1", helper_level=0, start_line=first, lines=view.lines)
    used = sum(len(line.encode()) + 1 for line in view.lines.values())
    reference = repository.read_span(finding.path, finding.start.line, finding.end.line).reference
    search = find_candidates(
        repository,
        reference,
        ((first, last),),
        alert=(
            (finding.start.line, finding.start.col),
            (finding.end.line, finding.end.col),
        ),
    )
    spans: list[tuple[SourceSpan, int]] = []
    helpers: list[str] = []
    truncated = view.context_truncated and len(view.lines) < last - first + 1
    for candidate in search.candidates:
        if candidate.kind != "project" or not candidate.relevant:
            continue
        result = resolve_call(
            repository, finding.path, candidate.call.line, column=candidate.call.column
        )
        for call, level in _walk_calls(result, 1):
            if not call.target:
                continue
            span = call.target.implementation
            if any(span.reference == other.reference for other, _ in spans):
                continue
            size = len(span.text.encode())
            if used + size > SOURCE_BYTES:
                truncated = True
                continue
            used += size
            spans.append((span, level))
            helpers.append(f"{call.target.owner}.{call.target.method}")
    numbered = _numbered(repository, spans)
    renumbered = tuple(
        item.model_copy(update={"evidence_id": f"E{index}"})
        for index, item in enumerate(numbered, 2)
    )
    return (caller, *renumbered), helpers, truncated


def cited(finding: Finding, evidence, proposal: VerdictProposal) -> bool:
    """Every quote must exist, and at least one must come from the alert lines."""
    sources = {item.evidence_id: item for item in evidence}
    alert = False
    for item in proposal.citations:
        record = sources.get(item.evidence_id)
        if record is None or item.quote not in record.lines.get(item.line, ""):
            return False
        alert |= record.helper_level == 0 and finding.start.line <= item.line <= finding.end.line
    return alert


def single_prompt(finding: Finding, evidence, transport) -> dict:
    """One prompt with C's instructions, used by C and D-replay."""
    context = InvestigationContext(
        objective="Gather verifiable evidence for developer review of this existing Java CWE-89 alert.",
        finding_start=finding.start.line,
        finding_end=finding.end.line,
        model_calls_remaining_after_this_request=0,
        evidence=evidence,
    )
    request = MeasuredRequest(transport, "C")
    row = {"proposed": None, "cited": None, "reason": "proposal", "calls": request.calls}
    try:
        reply = OllamaInvestigationModel(request).respond(context, timeout=180)
        proposal = VerdictProposal.model_validate_json(reply)
    except TimeoutError:
        return {**row, "reason": "TimeoutError"}
    except (ValidationError, ValueError):
        return {**row, "reason": "invalid_response"}
    except (OSError, http.client.HTTPException, baseline.LocalResponseError) as error:
        limited = "token limit" in str(error)
        return {**row, "reason": "output_limit" if limited else "local_server_error"}
    row["proposed"] = proposal.verdict
    if cited(finding, evidence, proposal):
        row["cited"] = proposal.verdict
    return {**row, "proposal": proposal.model_dump(mode="json")}


def run_b(data: Development, finding: Finding, transport) -> dict:
    view = baseline.make_context(finding, _source_text(data.repository, finding))
    request = MeasuredRequest(transport, "B")
    decision = baseline.classify(view, timeout=180, request=request)
    proposed = decision.proposed.verdict if decision.proposed else None
    valid = decision.reason in {"model_verdict", "unsupported_dismissal"}
    return {
        "proposed": proposed,
        "cited": proposed if valid and decision.proposed.evidence else None,
        "reason": decision.reason,
        "calls": request.calls,
    }


def run_c(data: Development, finding: Finding, transport) -> dict:
    evidence, helpers, truncated = fixed_evidence(data.repository, finding)
    row = single_prompt(finding, evidence, transport)
    return {**row, "helpers": helpers, "truncated": truncated}


def run_d(data: Development, finding: Finding, transport, follow_ups: int = 1) -> dict:
    request = MeasuredRequest(transport, "D")
    state = investigate(
        finding,
        data.repository,
        snapshot_id=data.snapshot,
        model=OllamaInvestigationModel(request),
        limits=InvestigationLimits(evidence_follow_ups=follow_ups, model_timeout=180, deadline=600),
    )
    proposal = state.proposed_verdict
    accepted = state.termination_reason in {
        "proposal_requires_review",
        "dismissal_requires_deterministic_guard",
        "model_requested_review",
    }
    return {
        "proposed": proposal.verdict if proposal else None,
        "cited": proposal.verdict if proposal and accepted and proposal.citations else None,
        "reason": state.termination_reason,
        "calls": request.calls,
        "helpers": [
            f"{call.implementation.path}:{call.implementation.start_line}"
            for call in state.helper_calls
            if call.implementation
        ],
        "state": state.model_dump(mode="json"),
    }


def run_replay(data: Development, finding: Finding, transport, source_row: dict) -> dict:
    """D's final evidence in one prompt."""
    spans = [
        (SourceSpan.model_validate(record["span"]), record["helper_level"])
        for record in source_row["state"]["evidence"]
    ]
    if not spans:
        return {"proposed": None, "cited": None, "reason": "no_evidence", "calls": []}
    for span, _ in spans:
        if data.repository.read_reference(span.reference) != span:
            raise ValueError("Saved evidence no longer matches the snapshot.")
    return single_prompt(finding, _numbered(data.repository, spans), transport)


def review_methods(
    finding: Finding,
    repository: RepositoryEvidence,
    *,
    snapshot_id: str,
    request: baseline.LocalRequest = baseline.local_request,
    timeout: float = 180,
) -> InvestigationState:
    """Produce an investigation record that always needs review unless the separate guard accepts it."""
    started = monotonic()
    evidence = collect_methods(repository, finding)
    proposal = None
    errors: tuple[str, ...] = ()
    try:
        context = model_context(finding, evidence)
        proposal = ask(context, request, timeout, model=baseline.MODEL, options=baseline.OPTIONS)
    except MODEL_ERRORS as error:
        errors = (failure_code(error),)
    checks = check_citations(repository, evidence.records, proposal.citations if proposal else ())
    reason = outcome(evidence, proposal, checks) if proposal else errors[0]
    return InvestigationState(
        investigation_id=str(uuid4()),
        finding=finding,
        snapshot_id=snapshot_id,
        scanner_location=evidence.scanner_location,
        evidence=evidence.records,
        helper_calls=evidence.helper_calls,
        proposed_verdict=proposal,
        citation_checks=checks,
        accepted_verdict="NEEDS_REVIEW",
        remaining=RemainingBudget(
            model_calls=0, tool_calls=0, helper_depth=0, context_bytes=0, evidence_bytes=0
        ),
        errors=errors,
        uncertainty=evidence.gaps,
        termination_reason=reason,
        deadline_seconds=timeout,
        elapsed_seconds=monotonic() - started,
    )


def run_methods(data: Development, finding: Finding, transport) -> dict:
    """Phase 3.2: complete methods, an attached scanner location and the real dismissal guard."""
    request = MeasuredRequest(transport, "E")
    state = review_methods(finding, data.repository, snapshot_id=data.snapshot, request=request)
    binding = ScanBinding(
        snapshot_sha256=data.snapshot,
        finding_hashes=tuple(_finding_hash(item) for item in data.findings),
    )
    guard = validate_verdict(data.repository, state, data.snapshot, binding)
    proposed = state.proposed_verdict.verdict if state.proposed_verdict else None
    reason = state.termination_reason
    supported = reason in _SUPPORTED
    return {
        "proposed": proposed,
        "cited": proposed if supported or reason == "incomplete_evidence" else None,
        "supported": proposed if supported else None,
        "accepted": guard.verdict,
        "guard_reason": guard.reason,
        "reason": reason,
        "calls": request.calls,
        "state": state.model_dump(mode="json"),
    }


def configuration(data: Development, transport, name: str) -> dict:
    version = transport("/api/version", None, timeout=5)["version"]
    models = transport("/api/tags", None, timeout=5)["models"]
    wanted = SETTINGS[name].get("model", baseline.MODEL)
    model = next((item for item in models if item["name"] == wanted), None)
    if model is None:
        raise ValueError("Required local model is unavailable.")
    root = Path(__file__).parent
    code = "".join(path.read_text(encoding="utf-8") for path in sorted(root.glob("*.py")))
    return {
        "model": model["name"],
        "digest": model["digest"],
        "ollama": version,
        "setting": name,
        "options": request_options(SETTINGS[name]),
        "think": SETTINGS[name].get("think"),
        "guidance": SETTINGS[name]["guidance"],
        "snapshot": data.snapshot,
        "code_sha256": digest(code.encode()),
        "alerts": len(data.findings),
    }


def run(
    data: Development,
    directory: Path,
    *,
    setting: str,
    arms: tuple[str, ...],
    repeat: int = 1,
    seconds: float = 3600,
    follow_ups: int = 1,
    indexes: tuple[int, ...] | None = None,
    transport=baseline.local_request,
) -> int:
    """Fill in missing rows until done or out of time. Return the number still missing."""
    directory.mkdir(parents=True, exist_ok=True)
    chosen = range(len(data.findings)) if indexes is None else indexes
    wanted = {**configuration(data, transport, setting), "follow_ups": follow_ups}
    if indexes is not None:
        wanted["indexes"] = list(indexes)
    saved = directory / "configuration.json"
    if saved.exists():
        if read_json(saved) != wanted:
            raise ValueError("Run inputs changed. Use a new run directory.")
    else:
        write_json(saved, wanted)
    request = apply_setting(transport, SETTINGS[setting])
    started = monotonic()
    failures = 0
    shift = (repeat - 1) % len(arms)
    order = arms[shift:] + arms[:shift]
    total = len(order) * len(chosen)
    model = wanted["model"]
    for arm in order:
        fresh = True
        for index in chosen:
            finding = data.findings[index]
            path = directory / f"r{repeat}-{arm}-{index:02}.json"
            if path.exists():
                if read_json(path)["finding_id"] != finding.id:
                    raise ValueError("Saved row does not match its alert.")
                continue
            source = directory / f"r{repeat}-D-{index:02}.json"
            if arm == "R" and not source.exists():
                continue
            if monotonic() - started > seconds:
                return total - len(list(directory.glob(f"r{repeat}-*.json")))
            if fresh:
                unload_models(transport)
                if "model" in SETTINGS[setting]:
                    # Load first, so that a timeout measures inference and not disk reads.
                    options = request_options(SETTINGS[setting])
                    transport("/api/generate", {"model": model, "options": options}, timeout=300)
                fresh = False
            if snapshot_digest(data.repository) != data.snapshot:
                raise ValueError("The snapshot changed during the run.")
            begun = monotonic()
            if arm == "B":
                row = run_b(data, finding, request)
            elif arm == "C":
                row = run_c(data, finding, request)
            elif arm == "D":
                row = run_d(data, finding, request, follow_ups)
            elif arm == "E":
                row = run_methods(data, finding, request)
            else:
                row = run_replay(data, finding, request, read_json(source))
            row.update(
                arm=arm,
                repeat=repeat,
                index=index,
                finding_id=finding.id,
                path=finding.path,
                seconds=monotonic() - begun,
            )
            write_json(path, row)
            print(f"r{repeat} {arm} {index:02} {row['proposed']} {row['reason']}", flush=True)
            failures = failures + 1 if row["reason"] in _TRANSPORT_FAILURES else 0
            if failures >= 3:
                raise ValueError("Three model failures in a row. Check the local server.")
    return total - len(list(directory.glob(f"r{repeat}-*.json")))


def _keep_awake() -> None:
    if sys.platform == "win32":  # Lasts only while this process runs.
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--setting", choices=SETTINGS, required=True)
    parser.add_argument("--arms", default="BCDR")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=3600)
    parser.add_argument("--follow-ups", type=int, default=1, choices=(0, 1))
    parser.add_argument("--indexes", help="Comma-separated alert indexes. Default: all.")
    parser.add_argument("--dataset", type=Path, default=Path("datasets/benchmarkjava"))
    parser.add_argument("--scanner", type=Path, default=Path("artifacts/benchmark-scanner.json"))
    args = parser.parse_args()
    arms = tuple(args.arms)
    if not arms or set(arms) - set(ARMS):
        parser.error("--arms uses the letters B, C, D, R and E.")
    _keep_awake()
    missing = run(
        Development(args.dataset, args.scanner),
        args.directory,
        setting=args.setting,
        arms=arms,
        repeat=args.repeat,
        seconds=args.seconds,
        follow_ups=args.follow_ups,
        indexes=tuple(map(int, args.indexes.split(","))) if args.indexes else None,
    )
    print(f"missing={missing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
