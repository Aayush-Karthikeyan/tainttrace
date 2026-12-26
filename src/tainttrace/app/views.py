"""Read models for the API: queries on the tables, and views built from the engine's records.

Nothing here changes data, except that a read may copy a finished checkpoint into its rows, which
is safe because the copy is repeatable and checked.
"""

import base64
import binascii
import json
from collections.abc import Sequence
from uuid import UUID

import sqlalchemy as sa

from tainttrace.app.config import AppConfig, Project
from tainttrace.app.errors import ApiError
from tainttrace.app.jobs import ACTIVE
from tainttrace.app.schemas import (
    CitationOut,
    DecisionOut,
    EvidenceOut,
    FindingPage,
    FindingSummary,
    GuardOut,
    InvestigationOut,
    JobOut,
    JobPage,
    LineOut,
    ModelOut,
    RecommendationOut,
)
from tainttrace.app.tables import findings, investigations, jobs
from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.review import ReviewRecord
from tainttrace.verdict import verify_source

LABELS = {
    "TRUE_POSITIVE": "AI recommendation: likely vulnerable",
    "FALSE_POSITIVE": "AI recommendation: likely false alarm",
    "NEEDS_REVIEW": "No AI recommendation",
}
MAX_PAGE = 100


def cursor_out(*values) -> str:
    raw = json.dumps(values, default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def cursor_in(text: str | None, size: int) -> tuple | None:
    if text is None:
        return None
    try:
        values = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
    except (ValueError, TypeError, binascii.Error) as error:
        raise ApiError(422, "invalid_cursor", "The page cursor is not valid.") from error
    if not isinstance(values, list) or len(values) != size:
        raise ApiError(422, "invalid_cursor", "The page cursor is not valid.")
    return tuple(values)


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


def summaries(connection, config: AppConfig, rows: Sequence) -> list[FindingSummary]:
    """Build findings with their newest investigation and any active job, in a fixed number of queries."""
    ids = [row["id"] for row in rows]
    latest, active = {}, {}
    if ids:
        for row in connection.execute(
            sa.select(investigations)
            .where(investigations.c.finding_id.in_(ids))
            .order_by(investigations.c.created_at)
        ).mappings():
            latest[row["finding_id"]] = row  # The newest one is read last.
        for row in connection.execute(
            sa.select(jobs).where(jobs.c.finding_id.in_(ids), jobs.c.state.in_(ACTIVE))
        ).mappings():
            active[row["finding_id"]] = job_out(row, config)
    items = []
    for row in rows:
        last = latest.get(row["id"])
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
                latest_investigation_id=last["id"] if last else None,
                latest_state=_state_of(last) if last else None,
                active_job=active.get(row["id"]),
            )
        )
    return items


def finding_page(
    connection: sa.Connection, config: AppConfig, project: Project, cursor, limit: int
) -> FindingPage:
    query = sa.select(findings).where(findings.c.project_key == project.database_key)
    if after := cursor_in(cursor, 3):
        query = query.where(
            sa.tuple_(findings.c.path, findings.c.start_line, findings.c.id) > sa.tuple_(*after)
        )
    rows = (
        connection.execute(
            query.order_by(findings.c.path, findings.c.start_line, findings.c.id).limit(limit + 1)
        )
        .mappings()
        .all()
    )
    page, more = rows[:limit], len(rows) > limit
    next_cursor = None
    if more and page:
        last = page[-1]
        next_cursor = cursor_out(last["path"], last["start_line"], str(last["id"]))
    return FindingPage(items=summaries(connection, config, page), next_cursor=next_cursor)


def _state_of(row) -> str:
    return "closed" if row["disposition"] != "PENDING" else row["status"]


def job_page(connection, config: AppConfig, project: Project, cursor, limit: int) -> JobPage:
    query = sa.select(jobs).where(jobs.c.project_key == project.database_key)
    if after := cursor_in(cursor, 2):
        query = query.where(sa.tuple_(jobs.c.created_at, jobs.c.id) < sa.tuple_(*after))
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
        (check.source.path, check.source.start_line)
        for check in trace.citation_checks
        if check.source
    }
    out = []
    for item in trace.evidence:
        reference = item.span.reference
        lines = []
        for number, text in enumerate(item.span.text.splitlines(), reference.start_line):
            lines.append(
                LineOut(
                    number=number,
                    text=text,
                    alert=item.helper_level == 0
                    and finding.start.line <= number <= finding.end.line,
                    quoted=(reference.path, number) in cited,
                )
            )
        kind = "helper" if item.helper_level else "reported method"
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
        state = (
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


def build_investigation(
    investigation_id: UUID,
    project: Project,
    record: ReviewRecord,
    next_step: str | None,
    finding: FindingSummary,
    *,
    current: bool,
) -> InvestigationOut:
    trace = record.investigation
    if record.disposition != "PENDING":
        state = "closed"
    elif next_step == "await_review":
        state = "awaiting_review"
    else:
        state = "in_progress"
    model = next((event for event in reversed(trace.model_history) if event.digest), None)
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
        next_step=next_step,
        disposition=record.disposition,
        revision=len(record.human_history),
        wait_reason=None,
        failure_reason=None,
        blocked_reason=None,
        finding=finding,
        missing_code=list(trace.uncertainty),
        source_current=current,
        evidence=_lines(record) if current else None,
        recommendation=_recommendation(record),
        guard=GuardOut(verdict=record.guard.verdict, reason=record.guard.reason)
        if record.guard
        else None,
        model=ModelOut(name=model.model, digest=model.digest, seconds=model.seconds)
        if model
        else None,
        history=history,
    )
