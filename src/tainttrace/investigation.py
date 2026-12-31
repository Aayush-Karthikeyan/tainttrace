"""What the application records about one investigation, and the bounded wait for a slow step.

The first agent loop, which also fills these records, is in `legacy_agent.py`. Only the closed
evaluation runs it.
"""

from collections.abc import Callable, Iterator
from contextvars import copy_context
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from time import monotonic
from typing import Literal

from pydantic import BaseModel, Field

from tainttrace.citations import CitationCheck, EvidenceRecord, model_view
from tainttrace.citations import lines as _lines  # noqa: F401  (used by the verdict guard)
from tainttrace.evidence import RepositoryEvidence, SourceReference, SourceSpan
from tainttrace.findings import Finding
from tainttrace.investigation_model import ToolRequest, VerdictProposal
from tainttrace.java_resolution import CallCandidate, CallSite, JavaResolution, Status

_OBJECTIVE = "Gather verifiable evidence for developer review of this existing Java CWE-89 alert."
_WORKER_SLOTS = BoundedSemaphore(4)


class RemainingBudget(BaseModel):
    model_calls: int
    tool_calls: int
    helper_depth: int
    context_bytes: int
    evidence_bytes: int


class HelperCall(BaseModel):
    level: int
    status: Status
    reason: str
    call: CallSite | None
    alternatives: tuple[CallSite, ...]
    implementation: SourceReference | None
    library: bool = False


class HelperCandidate(BaseModel):
    """A classified call from captured source with the ID shown to the model."""

    candidate_id: str
    evidence_id: str
    level: int
    found: CallCandidate

    @property
    def critical(self) -> bool:
        """A call that may affect the alert and whose implementation cannot be established."""
        return self.found.relevant and self.found.kind not in ("project", "library")


class ToolEvent(BaseModel):
    operation: str
    outcome: str
    request: ToolRequest | None = None
    evidence_ids: tuple[str, ...] = ()
    candidate_ids: tuple[str, ...] = ()
    output_bytes: int = 0


class RejectedRequest(BaseModel):
    """A harmless lookup that was refused without running a tool."""

    request: ToolRequest
    reason: Literal["library_call", "irrelevant_unavailable_call", "source_already_captured"]


class ModelEvent(BaseModel):
    outcome: str
    context_bytes: int
    # Filled in by the method review, so that a record names the exact model that was used.
    model: str | None = None
    digest: str | None = None
    prompt_sha256: str | None = None
    seconds: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class InvestigationState(BaseModel):
    investigation_id: str
    finding: Finding
    snapshot_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    objective: str = _OBJECTIVE
    # Attached by the application from the scanner report. It never counts as a model citation.
    scanner_location: SourceSpan | None = None
    evidence: tuple[EvidenceRecord, ...] = ()
    helper_calls: tuple[HelperCall, ...] = ()
    proposed_verdict: VerdictProposal | None = None
    citation_checks: tuple[CitationCheck, ...] = ()
    accepted_verdict: Literal["NEEDS_REVIEW"] | None = None
    tool_history: tuple[ToolEvent, ...] = ()
    model_history: tuple[ModelEvent, ...] = ()
    remaining: RemainingBudget
    errors: tuple[str, ...] = ()
    uncertainty: tuple[str, ...] = ()
    termination_reason: str | None = None
    deadline_seconds: float
    elapsed_seconds: float = 0
    pending_request: ToolRequest | None = None
    request_keys: tuple[str, ...] = ()
    candidates: tuple[HelperCandidate, ...] = ()
    selected_candidates: tuple[str, ...] = ()
    unread_call_lines: tuple[int, ...] = ()
    candidate_gaps: tuple[str, ...] = ()
    rejected_requests: tuple[RejectedRequest, ...] = ()
    returned_proposals: tuple[VerdictProposal, ...] = ()
    verdict_withheld: bool = False

    def readable_helpers(self) -> tuple[str, ...]:
        """Candidate IDs that may affect the alert, can be read and were not read."""
        return tuple(
            item.candidate_id
            for item in self.candidates
            if item.found.relevant
            and item.found.kind == "project"
            and item.level < self.remaining.helper_depth
            and item.candidate_id not in self.selected_candidates
        )

    def open_questions(self) -> tuple[str, ...]:
        """Describe calls that may matter and were not established by the evidence."""
        questions = [f"Candidate calls may be incomplete: {gap}." for gap in self.candidate_gaps]
        questions.extend(
            f"A relevant call on line {line} was not read." for line in self.unread_call_lines
        )
        for item in self.candidates:
            call = f"{item.found.label} on line {item.found.call.line}"
            if item.critical:
                questions.append(f"{call} is {item.found.kind}. {item.found.reason}")
            elif (
                item.found.relevant
                and item.found.kind == "project"
                and item.candidate_id not in self.selected_candidates
            ):
                questions.append(f"{call} was available and was not read.")
        return tuple(questions)


class _Deadline(TimeoutError):
    pass


class _WorkerCapacity(TimeoutError):
    pass


def _wait_bounded[T](operation: Callable[[float], T], timeout: float, deadline: float) -> T:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _Deadline
    if not _WORKER_SLOTS.acquire(blocking=False):
        raise _WorkerCapacity
    wait = min(remaining, timeout)
    stop_waiting = monotonic() + wait
    replies: Queue[T | Exception] = Queue(maxsize=1)

    def work() -> None:
        try:
            replies.put(operation(wait))
        except Exception as error:
            replies.put(error)
        finally:
            _WORKER_SLOTS.release()

    # The slot is held until the underlying operation exits, even if the waiter times out.
    context = copy_context()
    try:
        Thread(target=context.run, args=(work,), daemon=True).start()
    except RuntimeError:
        _WORKER_SLOTS.release()
        raise _WorkerCapacity from None
    try:
        result = replies.get(timeout=max(0, stop_waiting - monotonic()))
    except Empty as exc:
        if remaining <= timeout:
            raise _Deadline from exc
        raise TimeoutError from exc
    if monotonic() >= deadline:
        raise _Deadline
    if monotonic() >= stop_waiting:
        raise TimeoutError
    if isinstance(result, Exception):
        raise result
    return result


def _walk_calls(result: JavaResolution, level: int) -> Iterator[tuple[JavaResolution, int]]:
    yield result, level
    for child in result.calls:
        yield from _walk_calls(child, level + 1)


def capture_spans(
    repository: RepositoryEvidence,
    existing: tuple[EvidenceRecord, ...],
    spans: list[tuple[SourceSpan, int]],
) -> tuple[EvidenceRecord, ...]:
    """Number new spans as evidence and pair each with its redacted model view."""
    records: list[EvidenceRecord] = []
    known = {(item.span.reference, item.helper_level) for item in existing}
    for span, level in spans:
        ref = span.reference
        if (ref, level) in known:
            continue
        known.add((ref, level))
        records.append(
            EvidenceRecord(
                evidence_id=f"E{len(existing) + len(records) + 1}",
                span=span,
                helper_level=level,
                model_lines=model_view(repository, ref).model,
            )
        )
    return tuple(records)
