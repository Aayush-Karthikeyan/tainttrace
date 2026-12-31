"""Response and request shapes of the HTTP API. They are not the engine's or the database's records."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
RequestId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Step = Literal[
    "collect_evidence", "recommend", "check_citations", "validate_verdict", "await_review"
]
InvestigationState = Literal[
    "queued", "running", "waiting", "failed",  # From the job, until the case can be decided.
    "in_progress", "awaiting_review", "closed",  # From the saved case.
    "blocked",  # The saved case and its rows disagree, so no decision is accepted.
]  # fmt: skip

EvidenceKind = Literal["reported method", "helper"]
CitationState = Literal["matches_source", "matches_after_redaction", "does_not_match"]
DatabaseState = Literal["ok", "unavailable", "out_of_date"]
WorkerState = Literal["connected", "not_connected", "unknown"]


class Out(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ErrorDetail(Out):
    field: str
    problem: str


class ErrorBody(Out):
    code: str  # A fixed word for programs, such as session_required.
    message: str  # A sentence for people.
    details: list[ErrorDetail] | None = None  # Only for validation_error.


class ErrorOut(Out):
    """The body of every answer that is not a success."""

    error: ErrorBody


class Session(Out):
    expires_in: int


class ProjectOut(Out):
    key: str
    label: str


class JobOut(Out):
    id: UUID
    kind: Literal["investigation", "scan", "import"]
    project: str
    state: Literal["queued", "running", "waiting", "done", "failed"]
    attempts: int
    max_attempts: int = 2
    wait_reason: str | None
    last_error: str | None
    finding_id: UUID | None
    investigation_id: UUID | None
    scan_id: UUID | None
    created_at: datetime
    updated_at: datetime


class JobAccepted(Out):
    job: JobOut
    created: bool  # False when an active job already existed and was returned instead.


class FindingSummary(Out):
    id: UUID
    project: str
    path: str
    start_line: int
    end_line: int
    rule_id: str
    severity: str
    message: str
    scan_id: UUID
    latest_investigation_id: UUID | None
    scan_source: Literal["local", "imported"]
    latest_state: InvestigationState | None
    active_job: JobOut | None


class FindingPage(Out):
    items: list[FindingSummary]
    next_cursor: str | None


class JobPage(Out):
    items: list[JobOut]
    next_cursor: str | None


class LineOut(Out):
    number: int
    text: str
    alert: bool  # On the line that the scanner reported.
    quoted: bool  # Quoted by the model.


class EvidenceOut(Out):
    evidence_id: str
    path: str
    kind: EvidenceKind
    lines: list[LineOut]


class CitationOut(Out):
    evidence_id: str
    line: int
    quote: str
    original_text: str | None
    start_column: int | None
    end_column: int | None
    state: CitationState


class RecommendationOut(Out):
    verdict: Literal["TRUE_POSITIVE", "FALSE_POSITIVE", "NEEDS_REVIEW"]
    label: str
    explanation: str
    support: str | None  # The engine's reason code, such as incomplete_evidence.
    citations: list[CitationOut]
    note: str = "This is a recommendation. A person decides every case."


class GuardOut(Out):
    verdict: Literal["NEEDS_REVIEW", "FALSE_POSITIVE"]
    reason: str


class ModelOut(Out):
    name: str
    digest: str
    seconds: float | None
    scripted: bool  # A fixed demonstration rule answered, and no AI model.


class DecisionOut(Out):
    revision: int
    request_id: str
    action: Literal["retain", "dismiss", "defer"]
    outcome: Literal["retained", "dismissed", "deferred", "source_unverified"]
    rationale: str
    reviewer: str | None
    recorded_at: datetime


class InvestigationOut(Out):
    id: UUID
    project: str
    state: InvestigationState
    next_step: Step | None
    disposition: Literal["PENDING", "RETAINED", "DISMISSED"] | None
    revision: int
    wait_reason: str | None
    failure_reason: str | None
    blocked_reason: str | None
    finding: FindingSummary | None
    # False hides every field that depends on the source. None means that there is nothing to compare.
    source_current: bool | None
    missing_code: list[str] | None
    evidence: list[EvidenceOut] | None
    recommendation: RecommendationOut | None
    guard: GuardOut | None
    model: ModelOut | None
    history: list[DecisionOut]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: RequestId
    revision: Annotated[int, Field(ge=0, le=32)]
    action: Literal["retain", "dismiss", "defer"]
    rationale: Text
    reviewer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, StringConstraints(min_length=10, max_length=200)]


class LineCount(Out):
    state: str
    count: int


class HealthOut(Out):
    database: DatabaseState
    model: str  # "ready", or a short reason such as model_missing.
    model_name: str
    model_digest: str | None
    scripted: bool  # The container demonstration answers with a fixed rule.
    worker: WorkerState
    free_memory_gb: float | None
    jobs: list[LineCount]
