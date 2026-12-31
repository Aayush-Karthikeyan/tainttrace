"""Command line for the persistent review. It reads one authorized project and changes no source."""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from threading import Thread
from uuid import uuid4

from tainttrace.citations import lines as source_lines
from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.local_model import NAME, LocalModel, free_memory
from tainttrace.method_evidence import collect_methods
from tainttrace.method_review import STEPS, MethodReviewWorkflow
from tainttrace.project_check import check_project
from tainttrace.review import ReviewConflict, ReviewRecord, ReviewSubmission
from tainttrace.review_store import METHOD_REVIEWS, open_method_review
from tainttrace.semgrep import ScanError
from tainttrace.verdict import scan_for_review

RECOMMENDATION = {
    "TRUE_POSITIVE": "AI recommendation: likely vulnerable",
    "FALSE_POSITIVE": "AI recommendation: likely false alarm",
}
PROBLEMS = {
    "ambiguous_lines": "The file has a carriage return that the scanner does not count as a line "
    "end, so the reported line is uncertain.",
    "insufficient_memory": "There is not enough free memory for the model. Close programs first.",
    "invalid_model_response": "The model's reply did not have the required form.",
    "memory_unknown": "The free memory could not be measured, so the model was not started.",
    "method_unavailable": "The reported method could not be read completely.",
    "model_changed": "The installed model is not the one that was evaluated.",
    "model_failure": "The local model server reported an error.",
    "model_missing": f"{NAME} is not installed.",
    "model_requested_review": "The model said that it could not decide.",
    "model_server_unavailable": "Ollama is not running.",
    "model_timeout": "The model took too long.",
    "output_limit": "The model's reply was cut off.",
    "real_model_disabled": "The real model is switched off in containers. Use the Windows setup.",
    "source_access": "The source could not be read.",
    "source_integrity": "The project changed while it was being read.",
    "source_timeout": "Reading the source took too long.",
    "unsupported_finding": "Only SQL injection alerts (CWE-89) are supported.",
    "worker_capacity": "Too many earlier operations are still running.",
}
RETRY = {
    "insufficient_memory", "memory_unknown", "model_changed", "model_missing",
    "model_server_unavailable",
}  # fmt: skip
UNSUPPORTED = {
    "incomplete_evidence": "Unsupported: code that may matter is missing.",
    "no_relevant_citation": "Unsupported: no quote shows how the query is built.",
    "no_supporting_citation": "Unsupported: the model quoted no source.",
    "quote_not_on_line": "Unsupported: a quote does not match the source.",
    "unknown_evidence_id": "Unsupported: a quote names evidence that does not exist.",
}
GUARD = {
    "scanner_matched_literal_only_query": "Matches the fixed-text rule: the query is built only "
    "from fixed strings.",
    "source_integrity_unverified": "The source could not be verified.",
    "source_verification_timeout": "Checking the source took too long.",
}
DATABASE_MISSING = "The database packages are not installed. See docs/database-walkthrough.md."
OUTCOMES = {
    "retained": "Kept open",
    "dismissed": "Dismissed",
    "deferred": "Deferred",
    "source_unverified": "Rejected, because the source had changed",
}


def visible(text: str) -> str:
    """Show control, invisible and right-to-left characters as codes instead of obeying them."""
    return "".join(
        char if char.isprintable() or char in "\t" else f"\\u{{{ord(char):04x}}}" for char in text
    )


def _status(record: ReviewRecord, next_step: str | None) -> str:
    if record.disposition != "PENDING":
        event = record.human_history[-1]
        name = event.submission.reviewer or "the local operator"
        return f"{OUTCOMES[event.outcome]} by {visible(name)}"
    if next_step == "await_review":
        return "Waiting for your decision"
    return f"Not finished. Next step: {next_step}"


def _history(record: ReviewRecord, section: Callable[[str], None], lines: list[str]) -> None:
    section("6. History")
    for event in record.human_history:
        submission = event.submission
        name = visible(submission.reviewer or "local operator")
        time = event.recorded_at.astimezone().strftime("%Y-%m-%d %H:%M")
        lines.append(f"{time}  {name}: {submission.action} -> {OUTCOMES[event.outcome]}")
        lines.append(f"    {visible(submission.rationale)}")
    if not record.human_history:
        lines.append("No decision yet.")


def render(record: ReviewRecord, next_step: str | None, *, current: bool) -> str:
    """Describe a case with the evidence first and the recommendation after it."""
    lines: list[str] = []
    trace = record.investigation
    finding = trace.finding
    event = trace.model_history[-1] if trace.model_history else None

    def section(title: str) -> None:
        lines.extend(("", title, "-" * len(title)))

    lines.append(f"Case {trace.investigation_id}")
    lines.append(f"Status: {_status(record, next_step)}")
    section("1. The alert (location from the scanner)")
    lines.append(
        f"{visible(finding.path)}, line {finding.start.line}. Rule {visible(finding.rule_id)}"
    )
    lines.append(visible(finding.message))
    if not current:
        lines.append("")
        lines.append("WARNING: the project has changed since this case was opened.")
        lines.append("The evidence and the AI result are hidden, because they may no longer match.")
        if record.disposition == "PENDING":
            lines.append("No decision will be accepted. Scan again and start a new case.")
        _history(record, section, lines)
        return "\n".join(lines)
    section("2. Missing code")
    if trace.uncertainty:
        lines.extend(f"- {visible(gap)}" for gap in trace.uncertainty)
    elif trace.evidence and next_step != "collect_evidence":
        lines.append("No missing code was detected.")
    else:
        lines.append("Unknown. No evidence was collected.")
    section("3. Evidence")
    cited = {
        (check.source.path, check.source.start_line)
        for check in trace.citation_checks
        if check.source
    }
    for item in trace.evidence:
        reference = item.span.reference
        kind = "helper" if item.helper_level else "reported method"
        lines.append(f"{item.evidence_id}  {visible(reference.path)}  ({kind})")
        for number, text in enumerate(source_lines(item.span.text), reference.start_line):
            alert = item.helper_level == 0 and finding.start.line <= number <= finding.end.line
            mark = "!" if alert else " "
            mark += ">" if (reference.path, number) in cited else " "
            lines.append(f"  {mark} {number:4} | {visible(text)}")
    lines.append("  ! reported by the scanner   > quoted by the model")
    section("4. AI recommendation (not a decision)")
    proposal = trace.proposed_verdict
    reason = trace.termination_reason
    if proposal is None or proposal.verdict == "NEEDS_REVIEW":
        lines.append("No AI recommendation.")
        if reason in PROBLEMS:
            lines.append(PROBLEMS[reason])
            if reason in RETRY:
                lines.append("Fix this, then use `start` to open a new case for the alert.")
        elif next_step in ("collect_evidence", "recommend"):
            lines.append("The model has not been asked yet.")
    else:
        lines.append(RECOMMENDATION[proposal.verdict])
        if reason in UNSUPPORTED:
            lines.append(UNSUPPORTED[reason])
        elif reason is None:
            lines.append("Its quotes have not been checked yet.")
        elif reason in PROBLEMS:
            lines.append(PROBLEMS[reason])
        else:
            lines.append("Quotes match the source and no missing code was detected.")
            lines.append("This does not confirm the recommendation.")
    if proposal is not None:
        lines.append(f"Model's explanation: {visible(proposal.explanation)}")
    for check in trace.citation_checks:
        citation = check.citation
        place = f"{visible(citation.evidence_id)} line {citation.line}"
        if check.problem:
            lines.append(f"  [does not match]   {place}: {visible(citation.quote)}")
        elif check.redacted:
            lines.append(f"  [matches after a hidden name was restored]   {place}")
            lines.append(f"      model saw: {visible(citation.quote)}")
            lines.append(f"      original : {visible(check.original_text or '')}")
        else:
            lines.append(f"  [matches source]   {place}: {visible(citation.quote)}")
    if event and event.digest:  # Set only when the model was really asked.
        lines.append(f"Model: {event.model}, {event.seconds or 0:.0f} s")
    section("5. Fixed-text rule")
    if record.guard is None:
        lines.append("Not checked yet.")
    else:
        accepted = record.guard.verdict == "FALSE_POSITIVE"
        default = GUARD["scanner_matched_literal_only_query"] if accepted else "Does not apply."
        lines.append(GUARD.get(record.guard.reason, default))
        if accepted:
            lines.append("A person must still confirm.")
    _history(record, section, lines)
    return "\n".join(lines)


def interruptible[T](operation: Callable[[], T]) -> T:
    """Run a slow step so that Ctrl+C stops the program at once on Windows."""
    result: list[T] = []
    failure: list[BaseException] = []

    def work() -> None:
        try:
            result.append(operation())
        except BaseException as error:
            failure.append(error)

    thread = Thread(target=work, daemon=True)
    thread.start()
    while thread.is_alive():
        thread.join(0.2)
    if failure:
        raise failure[0]
    return result[0]


def _progress(key: str, step: str) -> None:
    if step == "started":
        print(f"Case {key}", flush=True)
        return
    print(f"  saved: {step}", flush=True)


def _find(workflow: MethodReviewWorkflow, prefix: str) -> str:
    matches = [key for key in workflow.case_ids() if key.startswith(prefix)]
    if len(matches) != 1:
        problem = "No case starts" if not matches else "More than one case starts"
        raise ReviewConflict(f"{problem} with {visible(prefix)!r}.")
    return matches[0]


def _announce(pause_after: str | None) -> None:
    if pause_after != "collect_evidence":
        print("The local model can take two minutes. Press Ctrl+C to stop.", flush=True)


def _show(workflow: MethodReviewWorkflow, record: ReviewRecord) -> None:
    key = record.investigation.investigation_id
    step, problem = workflow.next_step(key), workflow.problem(key)
    if problem:
        print(f"WARNING: {problem} No decision will be accepted.")
    print(render(record, step, current=workflow.source_is_current(record)))


def _check(repository: RepositoryEvidence, model: LocalModel) -> int:
    for line in check_project(repository).describe():
        print(visible(line))
    problem = model.problem()
    print(f"Model: {PROBLEMS[problem] if problem else NAME + ' is installed and unchanged.'}")
    free = free_memory()
    if free is not None:
        print(f"Free memory: {free / 1024**3:.1f} GB. About 16 GB is needed to load the model.")
    return 0


def _alerts(directory: Path, repository: RepositoryEvidence) -> int:
    report, _ = scan_for_review(directory)
    if not report.findings:
        print("The scanner reported no alerts.")
    for number, finding in enumerate(report.findings, 1):
        gaps = collect_methods(repository, finding).gaps
        state = f"{len(gaps)} missing part(s)" if gaps else "complete method"
        print(f"{number:3}  {visible(finding.path)}:{finding.start.line}  {state}")
    return 0


def _store(args: argparse.Namespace, repository: RepositoryEvidence, model: LocalModel):
    if not args.postgres:
        return open_method_review(repository, directory=args.store, model=model)
    try:
        from tainttrace.app.store import open_database_review
    except ImportError as error:
        raise ReviewConflict(DATABASE_MISSING) from error

    return open_database_review(repository, model=model)


def _run(args: argparse.Namespace, model: LocalModel) -> int:
    repository = RepositoryEvidence(args.directory)
    if args.action == "check":
        return _check(repository, model)
    if args.action == "alerts":
        return _alerts(args.directory, repository)
    with _store(args, repository, model) as workflow:
        if args.action == "list":
            for key in workflow.case_ids():
                problem = workflow.problem(key)
                if problem:
                    print(problem)
                    continue
                record = workflow.get(key)
                trace = record.investigation
                place = f"{visible(trace.finding.path)}:{trace.finding.start.line}"
                step = workflow.next_step(trace.investigation_id)
                print(f"{trace.investigation_id[:8]}  {place}  {_status(record, step)}")
            return 0
        if args.action == "start":
            report, binding = scan_for_review(args.directory)
            if not 1 <= args.alert <= len(report.findings):
                raise ReviewConflict(f"Choose an alert from 1 to {len(report.findings)}.")
            finding = report.findings[args.alert - 1]
            workflow.record_scan(report, binding)
            _announce(args.pause_after)
            record = interruptible(
                lambda: workflow.start(
                    finding,
                    scan_binding=binding,
                    pause_after=args.pause_after,
                    progress=_progress,
                )
            )
        else:
            key = _find(workflow, args.case)
            if args.action == "resume":
                if workflow.next_step(key) in ("collect_evidence", "recommend"):
                    _announce(args.pause_after)
                record = interruptible(
                    lambda: workflow.resume(key, pause_after=args.pause_after, progress=_progress)
                )
            elif args.action == "decide":
                before = workflow.get(key)
                revision = len(before.human_history) if args.revision is None else args.revision
                record = workflow.submit(
                    key,
                    ReviewSubmission(
                        request_id=args.request_id or uuid4().hex,
                        revision=revision,
                        action=args.decision,
                        rationale=args.reason,
                        reviewer=args.reviewer,
                    ),
                )
                event = record.human_history[-1]
                if record.disposition == "PENDING":
                    print(f"{OUTCOMES[event.outcome]}.")
                print(f"{_status(record, workflow.next_step(key))}.")
                return 0 if event.outcome != "source_unverified" else 1
            else:
                record = workflow.get(key)
        print()
        _show(workflow, record)
    return 0


def add_arguments(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def add(name: str, text: str) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        command.add_argument("directory", type=Path, help="your authorized Java project")
        command.add_argument(
            "--store", type=Path, default=METHOD_REVIEWS, help="where cases are saved"
        )
        command.add_argument(
            "--postgres", action="store_true", help="use the private database instead of --store"
        )
        return command

    add("check", "show whether the project and the model are ready")
    add("alerts", "scan and number the alerts, without a model")
    add("list", "list saved cases")
    start = add("start", "open a case for one alert")
    start.add_argument("--alert", type=int, required=True, help="a number from `alerts`")
    resume = add("resume", "continue a case that stopped")
    show = add("show", "show a case")
    decide = add("decide", "record your decision")
    for command in (resume, show, decide):
        command.add_argument("case", help="the case ID, or its first characters")
    for command in (start, resume):
        command.add_argument(
            "--pause-after", choices=STEPS[:2], help="stop after this step to try recovery"
        )
    decide.add_argument("decision", choices=("retain", "dismiss", "defer"))
    decide.add_argument("--reason", required=True)
    decide.add_argument("--reviewer", help="a name for the history. It is not checked")
    decide.add_argument("--revision", type=int, help="the number of history entries you have seen")
    decide.add_argument("--request-id", help="repeat this value to send the same decision again")


def run(args: argparse.Namespace, *, model: LocalModel | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        return _run(args, model or LocalModel())
    except KeyboardInterrupt:
        print("\nStopped. Saved steps are kept. Use `list` and `resume`.", file=sys.stderr)
        return 130
    except (EvidenceError, OSError, ScanError, ValueError) as error:
        print(f"tainttrace: {visible(str(error))}", file=sys.stderr)
        return 1
