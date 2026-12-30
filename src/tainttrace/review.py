"""Local LangGraph review interrupts and an application-side decision interface."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from threading import Lock
from time import monotonic
from typing import Annotated, Literal, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, StateSnapshot, interrupt
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from tainttrace.evidence import EvidenceError, RepositoryEvidence, Sha256
from tainttrace.findings import Finding
from tainttrace.investigation import (
    EvidenceRecord,
    InvestigationLimits,
    InvestigationState,
    _wait_bounded,
    investigate,
)
from tainttrace.investigation_model import InvestigationModel, VerdictProposal
from tainttrace.verdict import (
    Disposition,
    GuardResult,
    ScanBinding,
    snapshot_digest,
    validate_verdict,
    verify_source,
)

_SOURCE_TIMEOUT = 10
_MAX_REVIEW_EVENTS = 32
_REVIEW_LOCK = Lock()
_SOURCE_ERRORS = (EvidenceError, OSError, ValueError)

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
RequestId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
ReviewAction = Literal["retain", "dismiss", "defer"]
FinalDisposition = Literal["PENDING", "RETAINED", "DISMISSED"]


class ReviewConflict(ValueError):
    """A review submission cannot apply to the current checkpoint."""


class ReviewSubmission(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    request_id: RequestId
    revision: Annotated[int, Field(ge=0)]
    action: ReviewAction
    rationale: ShortText
    # A label typed by the operator. It is not a proven identity.
    reviewer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class ReviewEvent(BaseModel):
    model_config = ConfigDict(frozen=True)
    submission: ReviewSubmission
    recorded_at: datetime
    outcome: Literal["retained", "dismissed", "deferred", "source_unverified"]


class ReviewRequest(BaseModel):
    investigation_id: str
    snapshot_id: str
    finding: Finding
    proposal: VerdictProposal | None
    guard: GuardResult
    evidence: tuple[EvidenceRecord, ...]
    unresolved_questions: tuple[str, ...]
    reason: str
    revision: int


class ReviewRecord(BaseModel):
    investigation: InvestigationState
    snapshot_sha256: Sha256 | None = None
    scan_binding: ScanBinding | None = None
    guard: GuardResult | None = None
    automated_verdict: Disposition = "NEEDS_REVIEW"
    human_history: tuple[ReviewEvent, ...] = ()
    disposition: FinalDisposition = "PENDING"

    def request(self) -> ReviewRequest:
        if self.guard is None or self.disposition != "PENDING":
            raise ReviewConflict("This investigation is not awaiting review.")
        trace = self.investigation
        questions = [self.guard.reason]
        questions.extend(item.reason for item in trace.helper_calls if item.status != "resolved")
        questions.extend(trace.open_questions())
        source_unverified = self.guard.reason in {
            "source_integrity_unverified",
            "source_verification_timeout",
        } or any(event.outcome == "source_unverified" for event in self.human_history)
        if source_unverified:
            questions.append("The original Java snapshot could not be verified at review time.")
        return ReviewRequest(
            investigation_id=trace.investigation_id,
            snapshot_id=trace.snapshot_id,
            finding=trace.finding,
            proposal=trace.proposed_verdict,
            guard=self.guard,
            evidence=() if source_unverified else trace.evidence,
            unresolved_questions=tuple(dict.fromkeys(questions)),
            reason=trace.termination_reason or self.guard.reason,
            revision=len(self.human_history),
        )


class _ReviewState(TypedDict):
    record: dict


def _serialized(record: ReviewRecord) -> _ReviewState:
    return {"record": record.model_dump(mode="json")}


def _thread_config(investigation_id: str) -> dict:
    return {"configurable": {"thread_id": str(UUID(investigation_id))}}


def _check_source[T](operation: Callable[[], T]) -> T:
    return _wait_bounded(lambda _: operation(), _SOURCE_TIMEOUT, monotonic() + _SOURCE_TIMEOUT)


class ReviewWorkflow:
    """Give this application-side interface only to the authorized local operator."""

    _state_type: type = _ReviewState
    _guard_closes = True  # Whether a guard result can close a case without a person.

    def __init__(
        self,
        repository: RepositoryEvidence,
        *,
        checkpointer: BaseCheckpointSaver | None = None,
        submission_lock: Callable[[], AbstractContextManager] | None = None,
    ) -> None:
        self._repository = repository
        self._submission_lock = submission_lock or (lambda: _REVIEW_LOCK)
        workflow = StateGraph(self._state_type)
        workflow.add_node("validate_verdict", self._guard)
        workflow.add_node("await_review", self._await_review)
        self._add_first_steps(workflow)
        workflow.add_conditional_edges("validate_verdict", self._route)
        workflow.add_conditional_edges("await_review", self._route)
        saver = (
            checkpointer
            if checkpointer is not None
            else InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        )
        self._graph = workflow.compile(checkpointer=saver)

    def _add_first_steps(self, workflow: StateGraph) -> None:
        workflow.add_edge(START, "validate_verdict")

    def _next_step(self, state: StateSnapshot) -> str | None:
        """The step that has not finished, or None for a closed case.

        A process can stop after the result of a step is saved and before its checkpoint is. LangGraph
        then names no next step, although the case is open. The saved record names it instead.
        """
        record = state.values.get("record")
        if state.next or record is None or record["disposition"] != "PENDING":
            return state.next[0] if state.next else None
        return self._open_step(state.values)

    def _open_step(self, values: dict) -> str:
        return "await_review" if values["record"]["guard"] else "validate_verdict"

    def _continue_before_review(self, config: dict, step: str) -> None:
        """Finish a run that stopped before its pause, so that a decision can be applied."""
        self._graph.invoke(None, config, durability="sync")

    @staticmethod
    def _route(state: _ReviewState) -> Literal["await_review", "__end__"]:
        return "await_review" if state["record"]["disposition"] == "PENDING" else END

    def _guard(self, state: _ReviewState) -> _ReviewState:
        record = ReviewRecord.model_validate(state["record"])
        try:
            result = _check_source(
                lambda: validate_verdict(
                    self._repository,
                    record.investigation,
                    record.snapshot_sha256,
                    record.scan_binding,
                )
            )
        except TimeoutError:
            result = GuardResult(reason="source_verification_timeout")
        record.guard = result
        if result.verdict == "FALSE_POSITIVE":
            record.automated_verdict = "FALSE_POSITIVE"
            if self._guard_closes:
                record.disposition = "DISMISSED"
        return _serialized(record)

    def _await_review(self, state: _ReviewState) -> _ReviewState:
        record = ReviewRecord.model_validate(state["record"])
        submission = ReviewSubmission.model_validate(
            interrupt(record.request().model_dump(mode="json"))
        )
        if submission.revision != len(record.human_history):
            raise ReviewConflict("Review revision differs from the current checkpoint.")
        outcome = "deferred"
        if submission.action != "defer":
            try:
                _check_source(
                    lambda: verify_source(
                        self._repository, record.investigation, record.snapshot_sha256
                    )
                )
            except _SOURCE_ERRORS:
                outcome = "source_unverified"
            else:
                outcome = "retained" if submission.action == "retain" else "dismissed"
                record.disposition = "RETAINED" if submission.action == "retain" else "DISMISSED"
        record.human_history += (
            ReviewEvent(submission=submission, recorded_at=datetime.now(UTC), outcome=outcome),
        )
        return _serialized(record)

    def start(
        self,
        finding: Finding,
        *,
        snapshot_id: str,
        scan_binding: ScanBinding | None = None,
        model: InvestigationModel | None = None,
        limits: InvestigationLimits | None = None,
    ) -> ReviewRecord:
        try:
            before = _check_source(lambda: snapshot_digest(self._repository))
        except _SOURCE_ERRORS:
            before = None
        investigation = investigate(
            finding, self._repository, snapshot_id=snapshot_id, model=model, limits=limits
        )
        record = ReviewRecord(
            investigation=investigation,
            snapshot_sha256=before,
            scan_binding=scan_binding,
        )
        config = _thread_config(investigation.investigation_id)
        with tracing_context(enabled=False):
            result = self._graph.invoke(_serialized(record), config, durability="sync")
        return ReviewRecord.model_validate(result["record"])

    def get(self, investigation_id: str) -> ReviewRecord:
        """Return the latest checkpoint for this thread by investigation identifier."""
        with tracing_context(enabled=False):
            state = self._graph.get_state(_thread_config(investigation_id))
        if "record" not in state.values:
            raise KeyError(investigation_id)
        return ReviewRecord.model_validate(state.values["record"])

    def submit(self, investigation_id: str, submission: ReviewSubmission) -> ReviewRecord:
        """Apply an authorized human decision once against its expected review revision."""
        submission = ReviewSubmission.model_validate(submission.model_dump())
        with self._submission_lock(), tracing_context(enabled=False):
            config = _thread_config(investigation_id)
            state = self._graph.get_state(config)
            if "record" not in state.values:
                raise KeyError(investigation_id)
            step = self._next_step(state)
            if step and not state.interrupts:
                self._continue_before_review(config, step)
            latest = self.get(investigation_id)
            for event in latest.human_history:
                if event.submission.request_id == submission.request_id:
                    if event.submission == submission:
                        return latest
                    raise ReviewConflict("Submission identifier was already used.")
            if latest.disposition != "PENDING" or submission.revision != len(latest.human_history):
                raise ReviewConflict("The review has closed or its revision has changed.")
            if len(latest.human_history) >= _MAX_REVIEW_EVENTS:
                raise ReviewConflict(
                    "The review history limit was reached. Start a new investigation."
                )
            # "exit" saves the decision and its checkpoint in one write, so a crash leaves both or none.
            self._graph.invoke(
                Command(resume=submission.model_dump(mode="json")), config, durability="exit"
            )
            saved = self.get(investigation_id)
        if all(event.submission != submission for event in saved.human_history):
            raise ReviewConflict("The decision was not saved. Open the case again.")
        return saved
