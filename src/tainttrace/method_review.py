"""The persistent review of one alert: evidence, one recommendation, checks, then a person.

Each step is saved before the next one starts. A run that stops continues from its last saved step,
so a saved model reply is never asked for again. Only a person can close a case.
"""

import http.client
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from threading import Lock
from typing import Literal, Protocol
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.graph import START, StateGraph
from langsmith import tracing_context

from tainttrace.citations import check_citations
from tainttrace.evidence import (
    EvidenceError,
    EvidenceIntegrityError,
    EvidenceLocationError,
    RepositoryEvidence,
)
from tainttrace.findings import Finding
from tainttrace.investigation import (
    InvestigationState,
    ModelEvent,
    RemainingBudget,
    WorkerCapacity,
)
from tainttrace.investigation_model import VerdictProposal
from tainttrace.local_model import LocalModel
from tainttrace.method_evidence import (
    MethodContext,
    MethodEvidence,
    collect_methods,
    model_context,
    outcome,
)
from tainttrace.review import (
    SOURCE_ERRORS,
    ReviewConflict,
    ReviewRecord,
    ReviewState,
    ReviewWorkflow,
    check_source,
    serialized,
    thread_config,
)
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, snapshot_digest, verify_source

Pause = Literal["collect_evidence", "recommend"]
Progress = Callable[[str, str], None]
BUSY = "Another investigation is running."
STEPS = ("collect_evidence", "recommend", "check_citations", "validate_verdict", "await_review")
_RUN_LOCK = Lock()


def open_step(record: dict, collected: dict | None) -> str:
    """Name the next step of an open case from its saved record alone."""
    if record["guard"]:
        return "await_review"
    if record["investigation"]["termination_reason"]:
        return "validate_verdict"
    if record["investigation"]["model_history"]:
        return "check_citations"
    return "recommend" if collected else "collect_evidence"


class CaseExists(ReviewConflict):
    """An investigation identifier names one case. A second start would erase its history."""


class Recommender(Protocol):
    def recommend(self, context: MethodContext) -> tuple[VerdictProposal | None, ModelEvent]: ...

    def capacity(self) -> str | None:
        """Why the model cannot run now, or None."""


class _MethodState(ReviewState):
    collected: dict | None
    origin: dict | None  # Where the case came from, for a store that serves several projects.


@contextmanager
def _local_run_lock() -> Iterator[None]:
    if not _RUN_LOCK.acquire(blocking=False):
        raise ReviewConflict(BUSY)
    try:
        yield
    finally:
        _RUN_LOCK.release()


def _source_problem(error: Exception) -> str:
    if isinstance(error, EvidenceIntegrityError):
        return "source_integrity"
    if isinstance(error, EvidenceLocationError):
        return "ambiguous_lines"
    if isinstance(error, WorkerCapacity):
        return "worker_capacity"
    if isinstance(error, TimeoutError):
        return "source_timeout"
    return "source_access"


class MethodReviewWorkflow(ReviewWorkflow):
    """Review one alert with complete methods. The guard informs the reviewer and closes nothing."""

    _state_type = _MethodState
    _guard_closes = False

    def __init__(
        self,
        repository: RepositoryEvidence,
        *,
        model: Recommender | None = None,
        run_lock: Callable[[], AbstractContextManager] | None = None,
        **options,
    ) -> None:
        self._model = model if model is not None else LocalModel()
        self._run_lock = run_lock or _local_run_lock
        super().__init__(repository, **options)

    def record_scan(self, report: ScanReport, binding: ScanBinding) -> str | None:
        """A store that keeps a list of alerts saves it here and names the saved scan."""
        return None

    def has_case(self, investigation_id: str) -> bool:
        """Whether a saved step exists, so that the case must be resumed and not started."""
        return "record" in self._graph.get_state(thread_config(investigation_id)).values

    def _origin(self, record: ReviewRecord) -> dict | None:
        return None

    def problem(self, investigation_id: str) -> str | None:
        """Why decisions on this case are blocked, for a store that keeps a second copy."""
        return None

    def _add_first_steps(self, workflow: StateGraph) -> None:
        workflow.add_node("collect_evidence", self._collect)
        workflow.add_node("recommend", self._recommend)
        workflow.add_node("check_citations", self._check)
        workflow.add_edge(START, "collect_evidence")
        workflow.add_conditional_edges(
            "collect_evidence", self._after("recommend"), ["recommend", "validate_verdict"]
        )
        workflow.add_conditional_edges(
            "recommend", self._after("check_citations"), ["check_citations", "validate_verdict"]
        )
        workflow.add_edge("check_citations", "validate_verdict")

    @staticmethod
    def _after(step: str) -> Callable[[_MethodState], str]:
        """Go straight to the guard and the reviewer once a reason to stop is recorded."""

        def route(state: _MethodState) -> str:
            stopped = state["record"]["investigation"]["termination_reason"]
            return "validate_verdict" if stopped else step

        return route

    def _collect(self, state: _MethodState) -> dict:
        record = ReviewRecord.model_validate(state["record"])
        trace = record.investigation
        if "CWE-89" not in trace.finding.cwe_ids:
            return self._stop(record, "unsupported_finding")
        try:
            evidence = check_source(lambda: collect_methods(self._repository, trace.finding))
        except (*SOURCE_ERRORS, EvidenceError) as error:
            return self._stop(record, _source_problem(error))
        trace.scanner_location = evidence.scanner_location
        trace.evidence = evidence.records
        trace.helper_calls = evidence.helper_calls
        trace.uncertainty = evidence.gaps
        if not evidence.relevant_lines:
            # Without the reported method no answer could be supported, so the model is not asked.
            return self._stop(record, "method_unavailable")
        return {**serialized(record), "collected": evidence.model_dump(mode="json")}

    def _recommend(self, state: _MethodState) -> dict:
        record = ReviewRecord.model_validate(state["record"])
        trace = record.investigation
        try:  # A changed project is found before the slow step and not after it.
            check_source(lambda: verify_source(self._repository, trace, record.snapshot_sha256))
        except SOURCE_ERRORS as error:
            return self._stop(record, _source_problem(error))
        evidence = MethodEvidence.model_validate(state["collected"])
        try:
            proposal, event = self._model.recommend(model_context(trace.finding, evidence))
        except http.client.HTTPException:
            proposal, event = None, ModelEvent(outcome="model_failure", context_bytes=0)
        trace.model_history = (*trace.model_history, event)
        trace.elapsed_seconds += event.seconds or 0
        trace.proposed_verdict = proposal
        return self._stop(record, event.outcome) if proposal is None else dict(serialized(record))

    def _check(self, state: _MethodState) -> dict:
        record = ReviewRecord.model_validate(state["record"])
        trace = record.investigation
        proposal = trace.proposed_verdict
        assert proposal is not None
        try:
            checks = check_source(
                lambda: check_citations(self._repository, trace.evidence, proposal.citations)
            )
        except SOURCE_ERRORS as error:
            return self._stop(record, _source_problem(error))
        trace.citation_checks = checks
        trace.termination_reason = outcome(
            MethodEvidence.model_validate(state["collected"]), proposal, checks
        )
        return dict(serialized(record))

    @staticmethod
    def _stop(record: ReviewRecord, reason: str) -> dict:
        record.investigation.errors = (*record.investigation.errors, reason)
        record.investigation.termination_reason = reason
        return dict(serialized(record))

    def _open_step(self, values: dict) -> str:
        return open_step(values["record"], values.get("collected"))

    def _continue_before_review(self, config: RunnableConfig, step: str) -> None:
        if step != "await_review":
            raise ReviewConflict("This investigation is not finished. Resume it before deciding.")
        super()._continue_before_review(config, step)

    def _advance(
        self,
        value: dict | None,
        config: RunnableConfig,
        pause_after: Pause | None,
        progress: Progress | None,
    ) -> ReviewRecord:
        key = config["configurable"]["thread_id"]
        with tracing_context(enabled=False):
            for update in self._graph.stream(
                value,
                config,
                stream_mode="updates",
                durability="sync",
                interrupt_after=[pause_after] if pause_after else None,
            ):
                for step in update:
                    if progress and step in STEPS:
                        progress(key, step)
        return self.get(key)

    def start(
        self,
        finding: Finding,
        *,
        scan_binding: ScanBinding | None = None,
        pause_after: Pause | None = None,
        progress: Progress | None = None,
        investigation_id: str | None = None,
    ) -> ReviewRecord:
        """Open a new case and run it until it needs a person."""
        with self._run_lock():
            snapshot = check_source(lambda: snapshot_digest(self._repository))
            key = investigation_id or str(uuid4())
            if investigation_id and self.has_case(key):
                raise CaseExists("This investigation already exists. Resume it instead.")
            record = ReviewRecord(
                investigation=InvestigationState(
                    investigation_id=key,
                    finding=finding,
                    snapshot_id=f"sha256:{snapshot}",
                    accepted_verdict="NEEDS_REVIEW",
                    remaining=RemainingBudget(
                        model_calls=1,
                        tool_calls=0,
                        helper_depth=0,
                        context_bytes=0,
                        evidence_bytes=0,
                    ),
                    deadline_seconds=180,
                ),
                snapshot_sha256=snapshot,
                scan_binding=scan_binding,
            )
            if progress:
                progress(key, "started")
            return self._advance(
                {**serialized(record), "collected": None, "origin": self._origin(record)},
                thread_config(key),
                pause_after,
                progress,
            )

    def next_step(self, investigation_id: str) -> str | None:
        """The step that has not finished, or None for a closed case."""
        return self._next_step(self._graph.get_state(thread_config(investigation_id)))

    def resume(
        self,
        investigation_id: str,
        *,
        pause_after: Pause | None = None,
        progress: Progress | None = None,
    ) -> ReviewRecord:
        """Continue after the last saved step. A case that waits for a person is left as it is."""
        with self._run_lock():
            record = self.get(investigation_id)
            config = thread_config(investigation_id)
            state = self._graph.get_state(config)
            if self._next_step(state) is None or state.interrupts:
                return record
            return self._advance(None, config, pause_after, progress)

    def source_is_current(self, record: ReviewRecord) -> bool:
        """Whether the project and the captured text still match what was reviewed."""
        try:
            check_source(
                lambda: verify_source(
                    self._repository, record.investigation, record.snapshot_sha256
                )
            )
        except SOURCE_ERRORS:
            return False
        return True

    def case_ids(self) -> list[str]:
        """Every case that can be named, newest first."""
        return [record.investigation.investigation_id for record in self.records()]

    def records(self) -> list[ReviewRecord]:
        """Every saved case, newest first."""
        keys = dict.fromkeys(
            item.config["configurable"]["thread_id"] for item in self._saver.list(None)
        )
        found = []
        for key in keys:
            try:
                found.append(self.get(key))
            except KeyError:  # Stopped before its first state was saved.
                continue
        return found
