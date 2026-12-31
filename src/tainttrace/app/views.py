"""Read models for the API: queries on the tables, and views built from the engine's records.

Nothing here changes data, except that a read may copy a finished checkpoint into its rows, which
is safe because the copy is repeatable and checked.
"""

import base64
import binascii
import json
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import cast
from uuid import UUID

import sqlalchemy as sa

from tainttrace.app.config import AppConfig, Project
from tainttrace.app.errors import ApiError
from tainttrace.app.jobs import ACTIVE
from tainttrace.app.schemas import (
    CitationOut,
    CitationState,
    DecisionOut,
    EvidenceKind,
    EvidenceOut,
    FindingPage,
    FindingSummary,
    GuardOut,
    InvestigationOut,
    InvestigationState,
    JobOut,
    JobPage,
    LineOut,
    ModelOut,
    RecommendationOut,
    Step,
)
from tainttrace.app.scripted_model import NAME as SCRIPTED
from tainttrace.app.tables import findings, investigations, jobs, scans
from tainttrace.citations import lines as source_lines
from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.review import ReviewRecord
from tainttrace.verdict import verify_source

LABELS = {
    "TRUE_POSITIVE": "AI recommendation: likely vulnerable",
    "FALSE_POSITIVE": "AI recommendation: likely false alarm",
    "NEEDS_REVIEW": "No decisive AI recommendation",
}
MAX_PAGE = 100


def cursor_out(*values) -> str:
    raw = json.dumps(values, default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _text(value: object) -> str:
    if not isinstance(value, str) or "\0" in value:
        raise ValueError
    value.encode()  # Refuses half of a surrogate pair, which the database cannot store.
    return value


def _line(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**31:
        raise ValueError
    return value


def _moment(value: object) -> datetime:
    moment = datetime.fromisoformat(_text(value))
    if moment.tzinfo is None:
        raise ValueError
    return moment


def _identifier(value: object) -> UUID:
    return UUID(_text(value))


def cursor_in(text: str | None, *parts: Callable[[object], object]) -> tuple | None:
    """Read a cursor back. A client can send anything, so each part is checked for its type."""
    if text is None:
        return None
    try:
        values = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
        if not isinstance(values, list) or len(values) != len(parts):
            raise ValueError
        return tuple(part(value) for part, value in zip(parts, values, strict=True))
    except (ValueError, TypeError, RecursionError, binascii.Error) as error:
        raise ApiError(422, "invalid_cursor", "The page cursor is not valid.") from error


def _place(columns: Sequence[sa.Column], values: tuple) -> sa.Tuple:
    """The place where a page starts, compared with the types of its columns and not as text."""
    return sa.tuple_(*values, types=[column.type for column in columns])


# What `job_out` shows. The payload is not in it: a complete imported report can have megabytes.
JOB_COLUMNS = [
    jobs.c[name]
    for name in (
        "id", "kind", "project_key", "state", "attempts", "wait_reason", "last_error", "finding_id",
        "investigation_id", "scan_id", "created_at", "updated_at",
    )
]  # fmt: skip


def job_out(row, config: AppConfig) -> JobOut:
    project = config.by_database_key()[row["project_key"]].key
    return JobOut(
        id=row["id"],
        kind=row["kind"],
        project=project,
        state=row["state"],
        attempts=row["attempts"],
        wait_reason=row["wait_reason"],
        last_error=row["last_error"],
        finding_id=row["finding_id"],
        investigation_id=row["investigation_id"],
        scan_id=row["scan_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _progress(case, job) -> tuple[UUID | None, InvestigationState | None]:
    """The newest investigation of an alert. A failed job is shown as failed and not as unfinished."""
    if job is not None and job["state"] == "failed":
        same = case is not None and case["id"] == job["investigation_id"]
        decided = same and (case["disposition"] != "PENDING" or case["status"] == "await_review")
        if not decided and (case is None or same or job["created_at"] > case["created_at"]):
            return job["investigation_id"], "failed"
    if case is None:
        if job is None:
            return None, None
        return job["investigation_id"], "blocked" if job["state"] == "done" else job["state"]
    if case["disposition"] != "PENDING":
        return case["id"], "closed"
    if case["status"] == "await_review":
        return case["id"], "awaiting_review"
    if job is not None and job["state"] in ACTIVE:
        return case["id"], job["state"]
    return case["id"], "in_progress"


def summaries(connection, config: AppConfig, rows: Sequence) -> list[FindingSummary]:
    """Build findings with their newest investigation and any active job, in a fixed number of queries."""
    ids = [row["id"] for row in rows]
    cases, newest, scan_sources = {}, {}, {}
    if ids:
        scan_ids = {row["scan_id"] for row in rows}
        scan_sources = {
            scan_id: source
            for scan_id, source in connection.execute(
                sa.select(scans.c.id, scans.c.source).where(scans.c.id.in_(scan_ids))
            )
        }
        columns = ("id", "finding_id", "status", "disposition", "created_at")
        query = sa.select(*(investigations.c[name] for name in columns))
        # The newest one of each alert is read last.
        for row in connection.execute(
            query.where(investigations.c.finding_id.in_(ids)).order_by(investigations.c.created_at)
        ).mappings():
            cases[row["finding_id"]] = row
        for row in connection.execute(
            sa.select(jobs).where(jobs.c.finding_id.in_(ids)).order_by(jobs.c.created_at)
        ).mappings():
            newest[row["finding_id"]] = row
    items = []
    for row in rows:
        job = newest.get(row["id"])
        latest, state = _progress(cases.get(row["id"]), job)
        items.append(
            FindingSummary(
                id=row["id"],
                project=config.by_database_key()[row["project_key"]].key,
                path=row["path"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                rule_id=row["rule_id"],
                severity=row["severity"],
                message=row["message"],
                scan_id=row["scan_id"],
                scan_source=scan_sources[row["scan_id"]],
                latest_investigation_id=latest,
                latest_state=state,
                active_job=job_out(job, config) if job and job["state"] in ACTIVE else None,
            )
        )
    return items


def finding_page(
    connection: sa.Connection, config: AppConfig, project: Project, cursor, limit: int
) -> FindingPage:
    query = sa.select(findings).where(findings.c.project_key == project.database_key)
    order = (findings.c.path, findings.c.start_line, findings.c.id)
    if after := cursor_in(cursor, _text, _line, _identifier):
        query = query.where(sa.tuple_(*order) > _place(order, after))
    rows = connection.execute(query.order_by(*order).limit(limit + 1)).mappings().all()
    page, more = rows[:limit], len(rows) > limit
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = cursor_out(last["path"], last["start_line"], str(last["id"]))
    return FindingPage(items=summaries(connection, config, page), next_cursor=next_cursor)


def job_page(connection, config: AppConfig, project: Project, cursor, limit: int) -> JobPage:
    query = sa.select(*JOB_COLUMNS).where(jobs.c.project_key == project.database_key)
    order = (jobs.c.created_at, jobs.c.id)
    if after := cursor_in(cursor, _moment, _identifier):
        query = query.where(sa.tuple_(*order) < _place(order, after))
    rows = (
        connection.execute(
            query.order_by(jobs.c.created_at.desc(), jobs.c.id.desc()).limit(limit + 1)
        )
        .mappings()
        .all()
    )
    page, more = rows[:limit], len(rows) > limit
    next_cursor = None
    if more and page:
        next_cursor = cursor_out(page[-1]["created_at"].isoformat(), str(page[-1]["id"]))
    return JobPage(items=[job_out(row, config) for row in page], next_cursor=next_cursor)


def source_is_current(project: Project, record: ReviewRecord) -> bool:
    try:
        verify_source(
            RepositoryEvidence(project.path), record.investigation, record.snapshot_sha256
        )
    except (EvidenceError, OSError, ValueError):
        return False
    return True


def _lines(record: ReviewRecord) -> list[EvidenceOut]:
    trace = record.investigation
    finding: Finding = trace.finding
    cited = {
        (check.citation.evidence_id, check.source.start_line)
        for check in trace.citation_checks
        if check.source
    }
    out = []
    for item in trace.evidence:
        reference = item.span.reference
        lines = []
        for number, text in enumerate(source_lines(item.span.text), reference.start_line):
            lines.append(
                LineOut(
                    number=number,
                    text=text,
                    alert=item.helper_level == 0
                    and finding.start.line <= number <= finding.end.line,
                    quoted=(item.evidence_id, number) in cited,
                )
            )
        kind: EvidenceKind = "helper" if item.helper_level else "reported method"
        out.append(
            EvidenceOut(evidence_id=item.evidence_id, path=reference.path, kind=kind, lines=lines)
        )
    return out


def _recommendation(record: ReviewRecord) -> RecommendationOut | None:
    trace = record.investigation
    proposal = trace.proposed_verdict
    if proposal is None:
        return None
    citations = []
    for check in trace.citation_checks:
        citation = check.citation
        state: CitationState = (
            "does_not_match"
            if check.problem
            else "matches_after_redaction"
            if check.redacted
            else "matches_source"
        )
        citations.append(
            CitationOut(
                evidence_id=citation.evidence_id,
                line=citation.line,
                quote=citation.quote,
                original_text=check.original_text if check.source is not None else None,
                start_column=check.start_column if check.source is not None else None,
                end_column=check.end_column if check.source is not None else None,
                state=state,
            )
        )
    return RecommendationOut(
        verdict=proposal.verdict,
        label=LABELS[proposal.verdict],
        explanation=proposal.explanation,
        support=trace.termination_reason,
        citations=citations,
    )


def without_case(
    investigation_id: UUID,
    project: Project,
    finding: FindingSummary | None,
    job=None,
    blocked: str | None = None,
    history: list[DecisionOut] | None = None,
) -> InvestigationOut:
    """An investigation that has no saved step yet, or one whose saved steps cannot be trusted."""
    state: InvestigationState = "blocked"
    if job is not None and blocked is None:
        if job["state"] == "done":
            blocked = "The job is done, but no saved case exists."
        else:
            state = job["state"]
    return InvestigationOut(
        id=investigation_id, project=project.key, state=state, next_step=None, disposition=None,
        revision=0, wait_reason=job["wait_reason"] if state == "waiting" else None,
        failure_reason=job["last_error"] if state == "failed" else None, blocked_reason=blocked,
        finding=finding, source_current=None, missing_code=None, evidence=None,
        recommendation=None, guard=None, model=None, history=history or [],
    )  # fmt: skip


def build_investigation(
    investigation_id: UUID,
    project: Project,
    record: ReviewRecord,
    next_step: str | None,
    finding: FindingSummary | None,
    job,
    *,
    current: bool,
) -> InvestigationOut:
    """Show a saved case. When the source has changed, only the facts and the decisions remain."""
    trace = record.investigation
    state: InvestigationState
    if record.disposition != "PENDING":
        state = "closed"
    elif next_step == "await_review":
        state = "awaiting_review"
    elif job is not None and job["state"] in ("queued", "waiting", "failed"):
        state = job["state"]  # The case is not finished, and this says why.
    else:
        state = "in_progress"
    used = next((event for event in reversed(trace.model_history) if event.digest), None)
    model = None
    if used:
        assert used.model is not None and used.digest is not None  # Saved together.
        model = ModelOut(
            name=used.model,
            digest=used.digest,
            seconds=used.seconds,
            scripted=used.model == SCRIPTED,
        )
    history = [
        DecisionOut(
            revision=index,
            request_id=event.submission.request_id,
            action=event.submission.action,
            outcome=event.outcome,
            rationale=event.submission.rationale,
            reviewer=event.submission.reviewer,
            recorded_at=event.recorded_at,
        )
        for index, event in enumerate(record.human_history)
    ]
    return InvestigationOut(
        id=investigation_id,
        project=project.key,
        state=state,
        next_step=cast(Step | None, next_step),  # The response model refuses any other step.
        disposition=record.disposition,
        revision=len(record.human_history),
        wait_reason=job["wait_reason"] if state == "waiting" else None,
        failure_reason=job["last_error"] if state == "failed" else None,
        blocked_reason=None,
        finding=finding,
        source_current=current,
        missing_code=list(trace.uncertainty) if current else None,
        evidence=_lines(record) if current else None,
        recommendation=_recommendation(record) if current else None,
        guard=GuardOut(verdict=record.guard.verdict, reason=record.guard.reason)
        if current and record.guard
        else None,
        model=model,
        history=history,
    )
