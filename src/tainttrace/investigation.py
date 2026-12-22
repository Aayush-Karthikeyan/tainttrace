"""A bounded StateGraph for defensive review of existing Java scanner findings."""

import http.client
import io
import json
from collections.abc import Callable, Iterator
from contextvars import copy_context
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tainttrace.baseline import LocalResponseError
from tainttrace.benchmark import anonymize_source, digest
from tainttrace.evidence import (
    EvidenceError,
    EvidenceIntegrityError,
    EvidenceLimitError,
    RepositoryEvidence,
    SourceReference,
    SourceSpan,
)
from tainttrace.findings import Finding
from tainttrace.investigation_model import (
    ACTION,
    InvestigationContext,
    InvestigationModel,
    ModelEvidence,
    OllamaInvestigationModel,
    ReadSource,
    ResolveHelper,
    ToolRequest,
    VerdictProposal,
)
from tainttrace.java_resolution import CallSite, JavaResolution, Status, resolve_call

_OBJECTIVE = "Gather verifiable evidence for developer review of this existing Java CWE-89 alert."
_MAX_REQUEST_CONTEXT_BYTES = 8192
_MAX_ACTION_BYTES = 8192
_WORKER_SLOTS = BoundedSemaphore(4)


class InvestigationLimits(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    model_calls: int = Field(default=3, ge=1, le=3)
    tool_calls: int = Field(default=6, ge=1, le=6)
    helper_depth: int = Field(default=2, ge=1, le=2)
    context_bytes: int = Field(default=16 * 1024, ge=1, le=64 * 1024)
    evidence_bytes: int = Field(default=64 * 1024, ge=1, le=128 * 1024)
    model_timeout: float = Field(default=90, gt=0, le=180)
    tool_timeout: float = Field(default=10, gt=0, le=60)
    deadline: float = Field(default=240, gt=0, le=600)
    recursion_limit: int = Field(default=24, ge=1, le=48)


class RemainingBudget(BaseModel):
    model_calls: int
    tool_calls: int
    helper_depth: int
    context_bytes: int
    evidence_bytes: int


class EvidenceRecord(BaseModel):
    evidence_id: str
    span: SourceSpan
    helper_level: int
    model_lines: tuple[str, ...]


class HelperCall(BaseModel):
    level: int
    status: Status
    reason: str
    call: CallSite | None
    alternatives: tuple[CallSite, ...]
    implementation: SourceReference | None


class ToolEvent(BaseModel):
    operation: str
    outcome: str
    request: ToolRequest | None = None
    evidence_ids: tuple[str, ...] = ()
    output_bytes: int = 0


class ModelEvent(BaseModel):
    outcome: str
    context_bytes: int


class InvestigationState(BaseModel):
    investigation_id: str
    finding: Finding
    snapshot_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    objective: str = _OBJECTIVE
    evidence: tuple[EvidenceRecord, ...] = ()
    helper_calls: tuple[HelperCall, ...] = ()
    proposed_verdict: VerdictProposal | None = None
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


class _Collection(BaseModel):
    evidence: tuple[EvidenceRecord, ...] = ()
    helpers: tuple[HelperCall, ...] = ()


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


def _lines(text: str) -> tuple[str, ...]:
    return tuple(line.rstrip("\r\n") for line in io.StringIO(text, newline=None))


def _walk_calls(result: JavaResolution, level: int) -> Iterator[tuple[JavaResolution, int]]:
    yield result, level
    for child in result.calls:
        yield from _walk_calls(child, level + 1)


class _Run:
    def __init__(
        self,
        repository: RepositoryEvidence,
        model: InvestigationModel,
        limits: InvestigationLimits,
    ) -> None:
        self.repository = repository
        self.model = model
        self.limits = limits
        self.started = monotonic()
        self.deadline = self.started + limits.deadline

    def bounded[T](self, operation: Callable[[float], T], timeout: float) -> T:
        return _wait_bounded(operation, timeout, self.deadline)

    @staticmethod
    def failure(state: InvestigationState, reason: str) -> dict:
        return {"termination_reason": reason, "errors": (*state.errors, reason)}

    def initialize(self, state: InvestigationState) -> dict:
        if monotonic() >= self.deadline:
            return self.failure(state, "overall_deadline")
        if "CWE-89" not in state.finding.cwe_ids:
            return self.failure(state, "unsupported_finding")
        return {}

    def capture(
        self, state: InvestigationState, spans: list[tuple[SourceSpan, int]]
    ) -> tuple[EvidenceRecord, ...]:
        records: list[EvidenceRecord] = []
        known = {(item.span.reference, item.helper_level) for item in state.evidence}
        for span, level in spans:
            ref = span.reference
            if (ref, level) in known:
                continue
            known.add((ref, level))
            raw = self.repository._read_file(ref.path)
            if digest(raw) != ref.file_sha256:
                raise EvidenceIntegrityError("Source changed during capture.")
            whole_file = io.StringIO(self.repository._decode(raw), newline=None).read()
            original = _lines(whole_file)
            redacted = _lines(anonymize_source(whole_file))
            if len(original) != len(redacted) or ref.end_line > len(redacted):
                raise EvidenceIntegrityError("Model view does not align with the source reference.")
            records.append(
                EvidenceRecord(
                    evidence_id=f"E{len(state.evidence) + len(records) + 1}",
                    span=span,
                    helper_level=level,
                    model_lines=redacted[ref.start_line - 1 : ref.end_line],
                )
            )
        return tuple(records)

    def tool(
        self,
        state: InvestigationState,
        name: str,
        operation: Callable[[], _Collection],
        *,
        request: ToolRequest | None = None,
    ) -> dict:
        if not state.remaining.tool_calls:
            return self.failure(state, "tool_call_budget")
        remaining = state.remaining.model_copy(
            update={"tool_calls": state.remaining.tool_calls - 1}
        )
        updates: dict = {"remaining": remaining}
        result = _Collection()
        reason = None
        observed = 0
        try:
            result = self.bounded(lambda _: operation(), self.limits.tool_timeout)
            observed = len(result.model_dump_json().encode("utf-8"))
            if observed > remaining.evidence_bytes:
                reason = "evidence_output_budget"
            else:
                updates.update(
                    remaining=remaining.model_copy(
                        update={"evidence_bytes": remaining.evidence_bytes - observed}
                    ),
                    evidence=(*state.evidence, *result.evidence),
                    helper_calls=(*state.helper_calls, *result.helpers),
                )
        except _Deadline:
            reason = "overall_deadline"
        except _WorkerCapacity:
            reason = "worker_capacity"
        except TimeoutError:
            reason = "tool_timeout"
        except EvidenceIntegrityError:
            reason = "source_integrity"
        except EvidenceLimitError:
            reason = "evidence_tool_limit"
        except EvidenceError:
            reason = "source_access"
        except (OSError, ValueError):
            reason = "tool_failure"
        event = ToolEvent(
            operation=name,
            outcome=reason or "ok",
            request=request,
            evidence_ids=tuple(item.evidence_id for item in result.evidence) if not reason else (),
            output_bytes=observed,
        )
        updates["tool_history"] = (*state.tool_history, event)
        if reason:
            updates.update(self.failure(state, reason))
        return updates

    def initial_context(self, state: InvestigationState) -> dict:
        finding = state.finding

        def read() -> _Collection:
            span = self.repository.read_span(
                finding.path,
                max(1, finding.start.line - 3),
                finding.end.line,
            )
            return _Collection(evidence=self.capture(state, [(span, 0)]))

        return self.tool(state, "initial_context", read)

    def assess(self, state: InvestigationState) -> dict:
        if not state.remaining.model_calls:
            return self.failure(state, "model_call_budget")
        context = InvestigationContext(
            objective=state.objective,
            finding_start=state.finding.start.line,
            finding_end=state.finding.end.line,
            model_calls_remaining_after_this_request=state.remaining.model_calls - 1,
            evidence=tuple(
                ModelEvidence(
                    evidence_id=item.evidence_id,
                    helper_level=item.helper_level,
                    start_line=item.span.reference.start_line,
                    lines=dict(enumerate(item.model_lines, start=item.span.reference.start_line)),
                )
                for item in state.evidence
            ),
        )
        size = len(context.model_dump_json().encode("utf-8"))
        if size > min(state.remaining.context_bytes, _MAX_REQUEST_CONTEXT_BYTES):
            return self.failure(state, "source_context_budget")
        remaining = state.remaining.model_copy(
            update={
                "model_calls": state.remaining.model_calls - 1,
                "context_bytes": state.remaining.context_bytes - size,
            }
        )
        reason = None
        updates: dict = {"remaining": remaining}
        try:

            def respond(timeout: float) -> str:
                return self.model.respond(context, timeout=timeout)

            raw = self.bounded(respond, self.limits.model_timeout)
            if not isinstance(raw, str) or len(raw.encode("utf-8")) > _MAX_ACTION_BYTES:
                raise ValueError("Invalid action size.")
            action = ACTION.validate_json(raw)
            if isinstance(action, VerdictProposal):
                updates["proposed_verdict"] = action
            else:
                updates["pending_request"] = action
        except _Deadline:
            reason = "overall_deadline"
        except _WorkerCapacity:
            reason = "worker_capacity"
        except TimeoutError:
            reason = "model_timeout"
        except (ValidationError, ValueError):
            reason = "invalid_model_response"
        except (OSError, http.client.HTTPException, LocalResponseError):
            reason = "model_failure"
        updates["model_history"] = (
            *state.model_history,
            ModelEvent(
                outcome=reason or "ok",
                context_bytes=size,
            ),
        )
        if reason:
            updates.update(self.failure(state, reason))
        return updates

    def validate_request(self, state: InvestigationState) -> dict:
        request = state.pending_request
        if request is None:
            return self.failure(state, "missing_model_action")
        if not state.remaining.model_calls:
            return self.failure(state, "model_call_budget")
        anchor = next(
            (item for item in state.evidence if item.evidence_id == request.evidence_id), None
        )
        if anchor is None:
            return self.failure(state, "unknown_evidence_id")
        ref = anchor.span.reference
        if isinstance(request, ResolveHelper):
            if not ref.start_line <= request.line <= ref.end_line:
                return self.failure(state, "unauthorized_call_location")
            if anchor.helper_level >= state.remaining.helper_depth:
                return self.failure(state, "helper_depth_budget")
            coordinates = (request.line,)
        else:
            if request.end_line < request.start_line:
                return self.failure(state, "invalid_source_range")
            coordinates = (request.start_line, request.end_line)
        key = json.dumps((request.kind, ref.path, ref.file_sha256, *coordinates))
        if key in state.request_keys:
            return self.failure(state, "repeated_tool_request")
        if isinstance(request, ReadSource) and any(
            item.span.reference.path == ref.path
            and item.span.reference.file_sha256 == ref.file_sha256
            and item.span.reference.start_line <= request.start_line
            and request.end_line <= item.span.reference.end_line
            for item in state.evidence
        ):
            return self.failure(state, "source_range_already_captured")
        return {"request_keys": (*state.request_keys, key)}

    def execute_tool(self, state: InvestigationState) -> dict:
        request = state.pending_request
        assert request is not None
        anchor = next(item for item in state.evidence if item.evidence_id == request.evidence_id)
        ref = anchor.span.reference

        def execute() -> _Collection:
            self.repository.read_reference(ref)
            if isinstance(request, ReadSource):
                span = self.repository.read_span(ref.path, request.start_line, request.end_line)
                self.repository.read_reference(ref)
                if span.reference.file_sha256 != ref.file_sha256:
                    raise EvidenceIntegrityError("The evidenced file changed.")
                return _Collection(evidence=self.capture(state, [(span, anchor.helper_level)]))
            result = resolve_call(
                self.repository,
                ref.path,
                request.line,
                max_depth=state.remaining.helper_depth - anchor.helper_level,
            )
            self.repository.read_reference(ref)
            spans = []
            helpers = []
            for call, level in _walk_calls(result, anchor.helper_level + 1):
                span = call.target.implementation if call.target else None
                if span:
                    spans.append((span, level))
                helpers.append(
                    HelperCall(
                        level=level,
                        status=call.status,
                        reason=call.reason,
                        call=call.call,
                        alternatives=call.alternatives,
                        implementation=span.reference if span else None,
                    )
                )
            return _Collection(evidence=self.capture(state, spans), helpers=tuple(helpers))

        return self.tool(state, request.kind, execute, request=request)

    def assess_evidence(self, state: InvestigationState) -> dict:
        uncertain = tuple(item.status for item in state.helper_calls if item.status != "resolved")
        if uncertain:
            return {
                "termination_reason": "unresolved_helper",
                "uncertainty": uncertain,
                "pending_request": None,
            }
        if not state.tool_history[-1].evidence_ids:
            return self.failure(state, "tool_produced_no_new_evidence")
        return {"pending_request": None}

    def finalize(self, state: InvestigationState) -> dict:
        result: dict = {"accepted_verdict": "NEEDS_REVIEW", "pending_request": None}
        if not state.termination_reason:
            proposal = state.proposed_verdict
            assert proposal is not None

            def verify() -> _Collection:
                for record in state.evidence:
                    if self.repository.read_reference(record.span.reference) != record.span:
                        raise EvidenceIntegrityError(
                            "Captured text no longer matches its reference."
                        )
                return _Collection()

            checked = self.tool(state, "verify_evidence", verify)
            result.update(checked)
            if not result.get("termination_reason"):
                result["termination_reason"] = self.check_proposal(state, proposal)
        result["elapsed_seconds"] = monotonic() - self.started
        return result

    @staticmethod
    def check_proposal(state: InvestigationState, proposal: VerdictProposal) -> str:
        by_id = {item.evidence_id: item for item in state.evidence}
        alert_cited = False
        for citation in proposal.citations:
            record = by_id.get(citation.evidence_id)
            if record is None:
                return "invalid_citation"
            ref = record.span.reference
            index = citation.line - ref.start_line
            if not 0 <= index < len(record.model_lines) or (
                citation.quote not in record.model_lines[index]
                or citation.quote not in _lines(record.span.text)[index]
            ):
                return "invalid_citation"
            alert_cited |= (
                ref.path == state.evidence[0].span.reference.path
                and state.finding.start.line <= citation.line <= state.finding.end.line
            )
        if proposal.verdict == "NEEDS_REVIEW":
            return "model_requested_review"
        if not alert_cited:
            return "insufficient_citation"
        if proposal.verdict == "FALSE_POSITIVE":
            return "dismissal_requires_deterministic_guard"
        return "proposal_requires_review"


def _route_to(node: str) -> Callable[[InvestigationState], str]:
    def route(state: InvestigationState) -> str:
        return "finalize" if state.termination_reason else node

    return route


def _after_assess(state: InvestigationState) -> str:
    return "finalize" if state.termination_reason or state.proposed_verdict else "validate_request"


def _build_graph(run: _Run):
    graph = StateGraph(InvestigationState)
    graph.add_node("initialize", run.initialize)
    graph.add_node("initial_context", run.initial_context)
    graph.add_node("assess", run.assess)
    graph.add_node("validate_request", run.validate_request)
    graph.add_node("execute_tool", run.execute_tool)
    graph.add_node("assess_evidence", run.assess_evidence)
    graph.add_node("finalize", run.finalize)
    graph.add_edge(START, "initialize")
    for origin, destination in (
        ("initialize", "initial_context"),
        ("initial_context", "assess"),
        ("validate_request", "execute_tool"),
        ("execute_tool", "assess_evidence"),
        ("assess_evidence", "assess"),
    ):
        graph.add_conditional_edges(origin, _route_to(destination), [destination, "finalize"])
    graph.add_conditional_edges(
        "assess",
        _after_assess,
        ["finalize", "validate_request"],
    )
    graph.add_edge("finalize", END)
    return graph.compile()


def investigate(
    finding: Finding,
    repository: RepositoryEvidence,
    *,
    snapshot_id: str,
    model: InvestigationModel | None = None,
    limits: InvestigationLimits | None = None,
) -> InvestigationState:
    """Collect source evidence for review. The caller authorizes the repository and snapshot ID."""
    limits = limits or InvestigationLimits()
    run = _Run(repository, model if model is not None else OllamaInvestigationModel(), limits)
    state = InvestigationState(
        investigation_id=str(uuid4()),
        finding=finding,
        snapshot_id=snapshot_id,
        deadline_seconds=limits.deadline,
        remaining=RemainingBudget(**limits.model_dump(include=set(RemainingBudget.model_fields))),
    )
    with tracing_context(enabled=False):
        graph = _build_graph(run)
        try:
            for value in graph.stream(
                state,
                config={"recursion_limit": limits.recursion_limit},
                stream_mode="values",
            ):
                state = InvestigationState.model_validate(value)
        except GraphRecursionError:
            state = state.model_copy(
                update={
                    **run.failure(state, "graph_recursion_limit"),
                    "accepted_verdict": "NEEDS_REVIEW",
                    "elapsed_seconds": monotonic() - run.started,
                    "pending_request": None,
                }
            )
    return state
