"""The versioned HTTP API. Routes queue work and read results; they never run the model."""

import hashlib
import logging
import threading
import time
from collections.abc import Callable
from uuid import UUID

import psycopg
import sqlalchemy as sa
from fastapi import Depends, FastAPI, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from tainttrace.app import jobs, scripted_model, views
from tainttrace.app.cluster import APP, Database, DatabaseProblem
from tainttrace.app.config import AppConfig
from tainttrace.app.errors import ApiError, DatabaseStatus, install
from tainttrace.app.event_log import event
from tainttrace.app.presence import worker_connected
from tainttrace.app.schema import check_versions, engine_for
from tainttrace.app.schemas import (
    DatabaseState,
    DecisionOut,
    ErrorOut,
    FindingPage,
    HealthOut,
    InvestigationOut,
    JobAccepted,
    JobOut,
    JobPage,
    LineCount,
    ProjectOut,
    ReviewIn,
    Session,
    SessionIn,
    WorkerState,
)
from tainttrace.app.security import (
    HEADER_PARAMETER,
    SESSION_COOKIE,
    SESSION_SECONDS,
    LimitReviewJson,
    Sessions,
    check_host_and_origin,
    require_request_header,
    require_session,
    require_write,
    same_token,
)
from tainttrace.app.store import open_database_review
from tainttrace.app.tables import findings, investigations, review_events
from tainttrace.app.tables import jobs as job_table
from tainttrace.evidence import RepositoryEvidence
from tainttrace.local_model import DIGEST, NAME, LocalModel, free_memory
from tainttrace.review import ReviewSubmission
from tainttrace.semgrep import ScanError, ScanReport, parse_semgrep_json

MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_FINDINGS = 2000
PREFIX = "/api/v1"
ERRORS = {
    401: "There is no session, or the startup token is wrong.",
    403: "The host, the website or the X-TaintTrace-Request header is not accepted.",
    404: "No configured project has this item.",
    409: "The request does not fit the current state. Nothing was changed, except that a decision "
    "on changed source is recorded as refused.",
    413: "The request exceeds the body size limit for this route.",
    415: "The report is not sent as application/json.",
    422: "The request does not match the API.",
    500: "An unexpected failure. No private detail is included.",
    503: "The database or the project folder is not available.",
}
WRITE_HEADER = {"parameters": [HEADER_PARAMETER]}
IMPORT_BODY = {
    **WRITE_HEADER,
    "requestBody": {
        "required": True,
        "description": "A Semgrep JSON report of at most 2 MiB.",
        "content": {"application/json": {"schema": {"type": "object", "title": "SemgrepReport"}}},
    },
}


def errors(*codes: int) -> dict:
    """The failures of a route. Every route checks the caller and can fail unexpectedly."""
    return {code: {"model": ErrorOut, "description": ERRORS[code]}
            for code in sorted({401, 403, 500, *codes})}  # fmt: skip


def queued(*codes: int) -> dict:
    """A route that queues work also answers 200, with the work that is already there."""
    existing = {200: {"model": JobAccepted, "description": "The same work already exists."}}
    return {**existing, **errors(422, 503, *codes)}


def _cannot_be_stored(value: object) -> bool:
    """Whether a text holds a null character or half of a surrogate pair."""
    if isinstance(value, dict):
        return any(map(_cannot_be_stored, value.values()))
    if isinstance(value, list):
        return any(map(_cannot_be_stored, value))
    return isinstance(value, str) and (
        "\0" in value or any("\ud800" <= c <= "\udfff" for c in value)
    )


def parse_import(raw: bytes) -> tuple[ScanReport, str]:
    """Validate a Semgrep report with the existing schemas. Returns the report and its digest."""
    try:
        report = parse_semgrep_json(raw)
    except (ScanError, ValueError) as error:
        raise ApiError(
            422, "invalid_report", "This is not a Semgrep report that TaintTrace reads."
        ) from error
    if _cannot_be_stored(report.model_dump(mode="json")):
        raise ApiError(422, "invalid_report", "The report holds characters that cannot be stored.")
    if len(report.findings) > MAX_IMPORT_FINDINGS:
        raise ApiError(422, "report_too_large", "The report has too many alerts for one import.")
    return report, hashlib.sha256(raw).hexdigest()


class ModelStatus:
    """Checks the local model server in the background, so /health never waits for it.

    The first answer is "checking". Later calls return the last answer, refreshed
    at most once every `every` seconds, by one background thread at a time.
    """

    def __init__(self, check: Callable[[], str | None], every: float = 10.0) -> None:
        self._check, self._every = check, every
        self._value, self._busy = "checking", False
        self._at: float | None = None
        self._lock = threading.Lock()

    def value(self) -> str:
        with self._lock:
            stale = self._at is None or time.monotonic() - self._at > self._every
            if stale and not self._busy:
                self._busy = True
                threading.Thread(target=self._refresh, daemon=True).start()
            return self._value

    def _refresh(self) -> None:
        try:
            result = self._check()
            value = "ready" if result is None else result
        except Exception as error:  # The status page must never fail because of the model server.
            value = "model_check_failed"
            if self._value != value:  # Once, and not again at every refresh.
                event("model_check_failed", level=logging.WARNING, error=error)
        with self._lock:
            self._value, self._at, self._busy = value, time.monotonic(), False


def create_app(
    config: AppConfig, database: Database, *, token: str, scripted: bool = False
) -> FastAPI:
    model = scripted_model.ScriptedModel() if scripted else LocalModel()
    app = FastAPI(
        title="TaintTrace local API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        generate_unique_id_function=lambda route: route.name,
    )
    app.state.config = config
    app.state.database = database
    app.state.engine = engine_for(database, APP)
    app.state.sessions = Sessions()
    app.state.token = token
    app.state.model_status = ModelStatus(model.problem)
    app.add_middleware(LimitReviewJson)
    app.middleware("http")(check_host_and_origin)
    database_status = DatabaseStatus()
    install(app, database_status)
    router_prefix = PREFIX

    def projects_by_key():
        return config.projects

    def project_or_404(key: str):
        project = projects_by_key().get(key)
        if project is None:
            raise ApiError(404, "project_not_found", "No project has that name.")
        return project

    def engine() -> sa.Engine:
        return app.state.engine

    def workflow_for(project, repository=None):
        """Without a repository, saved cases can be read even if the project folder is missing."""
        return open_database_review(
            repository, database=database, project=project.database_key, catch_up=False
        )

    def newest_job(connection, investigation_id):
        query = sa.select(job_table).where(job_table.c.investigation_id == investigation_id)
        return (
            connection.execute(query.order_by(job_table.c.created_at.desc()).limit(1))
            .mappings()
            .first()
        )

    @app.post(f"{router_prefix}/session", response_model=Session, tags=["session"],
              responses=errors(413, 422), openapi_extra=WRITE_HEADER,
              dependencies=[Depends(require_request_header)])  # fmt: skip
    def start_session(body: SessionIn, response: Response) -> Session:
        """Exchange the startup token for a session cookie. The token is in a local file."""
        if not same_token(body.token, app.state.token):
            raise ApiError(401, "invalid_token", "The startup token is not valid.")
        response.set_cookie(
            SESSION_COOKIE,
            app.state.sessions.issue(),
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return Session(expires_in=SESSION_SECONDS)

    @app.get(f"{router_prefix}/projects", response_model=list[ProjectOut], tags=["projects"],
             responses=errors(), dependencies=[Depends(require_session)])  # fmt: skip
    def list_projects() -> list[ProjectOut]:
        """The projects in the local configuration. Folder paths are never shown."""
        return [ProjectOut(key=p.key, label=p.label) for p in projects_by_key().values()]

    @app.post(f"{router_prefix}/projects/{{key}}/scans", response_model=JobAccepted,
              status_code=202, responses=queued(404, 409), openapi_extra=WRITE_HEADER,
              tags=["projects"], dependencies=[Depends(require_write)])  # fmt: skip
    def queue_scan(key: str, response: Response) -> JobAccepted:
        """Queue a scan. While one is active, the same request returns it and an import is refused."""
        project = project_or_404(key)
        row, created = jobs.enqueue_project_job(engine(), project.database_key, "scan", None)
        response.status_code = 202 if created else 200
        return JobAccepted(job=views.job_out(row, config), created=created)

    @app.post(f"{router_prefix}/projects/{{key}}/imports", response_model=JobAccepted,
              status_code=202, responses=queued(404, 409, 413, 415), openapi_extra=IMPORT_BODY,
              tags=["projects"], dependencies=[Depends(require_write)])  # fmt: skip
    async def queue_import(key: str, request: Request, response: Response) -> JobAccepted:
        """Accept a Semgrep JSON report of at most 2 MiB. Nothing is parsed before the size check."""
        project = project_or_404(key)
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise ApiError(415, "json_required", "Send the report as application/json.")
        declared = request.headers.get("content-length", "0")
        if declared.isdigit() and int(declared) > MAX_IMPORT_BYTES:
            raise ApiError(413, "import_too_large", "The report is larger than 2 MiB.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_IMPORT_BYTES:
                raise ApiError(413, "import_too_large", "The report is larger than 2 MiB.")
        report, digest = await run_in_threadpool(parse_import, bytes(body))
        payload = {"digest": digest, "report": report.model_dump(mode="json")}
        row, created = await run_in_threadpool(
            jobs.enqueue_project_job, engine(), project.database_key, "import", payload
        )
        response.status_code = 202 if created else 200
        return JobAccepted(job=views.job_out(row, config), created=created)

    @app.get(f"{router_prefix}/projects/{{key}}/jobs", response_model=JobPage, tags=["projects"],
             responses=errors(404, 422, 503), dependencies=[Depends(require_session)])  # fmt: skip
    def list_jobs(key: str, limit: int = Query(25, ge=1, le=views.MAX_PAGE),
                  cursor: str | None = None) -> JobPage:  # fmt: skip
        project = project_or_404(key)
        with engine().connect() as connection:
            return views.job_page(connection, config, project, cursor, limit)

    @app.get(f"{router_prefix}/findings", response_model=FindingPage, tags=["findings"],
             responses=errors(404, 422, 503), dependencies=[Depends(require_session)])  # fmt: skip
    def list_findings(project: str = Query(..., max_length=40),
                      limit: int = Query(25, ge=1, le=views.MAX_PAGE),
                      cursor: str | None = None) -> FindingPage:  # fmt: skip
        """Findings of one project, in path order, with the newest investigation of each."""
        found = project_or_404(project)
        with engine().connect() as connection:
            return views.finding_page(connection, config, found, cursor, limit)

    @app.post(f"{router_prefix}/findings/{{finding_id}}/investigations", response_model=JobAccepted,
              status_code=202, responses=queued(404), openapi_extra=WRITE_HEADER,
              tags=["investigations"], dependencies=[Depends(require_write)])  # fmt: skip
    def queue_investigation(finding_id: UUID, response: Response) -> JobAccepted:
        """Queue one investigation, or continue the open one. An open case is never opened twice."""
        with engine().connect() as connection:
            row = (
                connection.execute(sa.select(findings).where(findings.c.id == finding_id))
                .mappings()
                .first()
            )
        if row is None or row["project_key"] not in config.by_database_key():
            raise ApiError(404, "finding_not_found", "No alert has that identifier.")
        job, created = jobs.enqueue_investigation(engine(), row["project_key"], str(finding_id))
        response.status_code = 202 if created else 200
        return JobAccepted(job=views.job_out(job, config), created=created)

    @app.get(f"{router_prefix}/investigations/{{investigation_id}}", response_model=InvestigationOut,
             responses=errors(404, 409, 422, 503), tags=["investigations"], dependencies=[Depends(require_session)])  # fmt: skip
    def read_investigation(investigation_id: UUID) -> InvestigationOut:
        return _investigation(investigation_id)

    def _investigation(investigation_id: UUID) -> InvestigationOut:
        key = str(investigation_id)
        with engine().connect() as connection:
            job = newest_job(connection, investigation_id)
            query = sa.select(investigations.c.finding_id, investigations.c.project_key)
            case = (
                connection.execute(query.where(investigations.c.id == investigation_id))
                .mappings()
                .first()
            )
        known = case or job
        project = config.by_database_key().get(known["project_key"]) if known else None
        if known is None or project is None:
            raise ApiError(404, "investigation_not_found", "No investigation has that identifier.")
        record = blocked = None
        with workflow_for(project) as workflow:
            if workflow.has_case(key) and (blocked := workflow.problem(key)) is None:
                record, step = workflow.get(key), workflow.next_step(key)
        with engine().connect() as connection:
            query = sa.select(findings).where(findings.c.id == known["finding_id"])
            finding = connection.execute(query).mappings().first()
            summary = views.summaries(connection, config, [finding])[0] if finding else None
            history = []
            if record is None and case is not None:
                events = (
                    sa.select(review_events)
                    .where(review_events.c.investigation_id == investigation_id)
                    .order_by(review_events.c.revision)
                )
                history = [
                    DecisionOut.model_validate({key: row[key] for key in DecisionOut.model_fields})
                    for row in connection.execute(events).mappings()
                ]
        if record is None:
            return views.without_case(investigation_id, project, summary, job, blocked, history)
        return views.build_investigation(
            investigation_id, project, record, step, summary, job,
            current=views.source_is_current(project, record),
        )  # fmt: skip

    @app.post(f"{router_prefix}/investigations/{{investigation_id}}/reviews",
              response_model=InvestigationOut, tags=["investigations"],
              responses=errors(404, 409, 413, 422, 503), openapi_extra=WRITE_HEADER,
              dependencies=[Depends(require_write)])  # fmt: skip
    def submit_review(investigation_id: UUID, body: ReviewIn) -> InvestigationOut:
        """Record a person's decision. It needs the revision that was shown and a reason."""
        with engine().connect() as connection:
            row = (
                connection.execute(
                    sa.select(investigations).where(investigations.c.id == investigation_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            raise ApiError(409, "not_ready", "This investigation has no review yet.")
        project = config.by_database_key().get(row["project_key"])
        if project is None:
            raise ApiError(404, "investigation_not_found", "No investigation has that identifier.")
        submission = ReviewSubmission(**body.model_dump())
        with workflow_for(project, RepositoryEvidence(project.path)) as workflow:
            record = workflow.submit(str(investigation_id), submission)
        last = record.human_history[-1] if record.human_history else None
        if last and last.outcome == "source_unverified" and last.submission == submission:
            raise ApiError(
                409, "source_changed",
                "The project changed after this case was opened. The attempt is recorded. "
                "Restore the files, or scan the project again and investigate the new alert.",
            )  # fmt: skip
        return _investigation(investigation_id)

    @app.get(f"{router_prefix}/jobs/{{job_id}}", response_model=JobOut, tags=["jobs"],
             responses=errors(404, 422, 503), dependencies=[Depends(require_session)])  # fmt: skip
    def read_job(job_id: UUID) -> JobOut:
        """Poll a job. This works before its investigation identifier is known to the page."""
        with engine().connect() as connection:
            row = (
                connection.execute(sa.select(*views.JOB_COLUMNS).where(job_table.c.id == job_id))
                .mappings()
                .first()
            )
        if row is None or row["project_key"] not in config.by_database_key():
            raise ApiError(404, "job_not_found", "No job has that identifier.")
        return views.job_out(row, config)

    @app.get(f"{router_prefix}/health", response_model=HealthOut, tags=["system"],
             responses=errors(), dependencies=[Depends(require_session)])  # fmt: skip
    def health() -> HealthOut:
        """Database, model and queue state. It never changes anything."""
        database_state: DatabaseState = "ok"
        worker: WorkerState = "unknown"
        try:
            with engine().connect() as connection:
                check_versions(connection)
                counts = connection.execute(
                    sa.select(job_table.c.state, sa.func.count()).group_by(job_table.c.state)
                ).all()
                worker = "connected" if worker_connected(connection) else "not_connected"
        except DatabaseProblem as error:
            database_state = "out_of_date" if "does not fit" in str(error) else "unavailable"
            database_status.observe(database_state, error)
            counts = []
        except (sa.exc.SQLAlchemyError, psycopg.Error) as error:
            database_state, counts = "unavailable", []
            database_status.observe(database_state, error)
        else:
            database_status.observe(database_state)
        free = free_memory()
        model_status = app.state.model_status.value()
        return HealthOut(
            database=database_state,
            model=model_status,
            model_name=scripted_model.NAME if scripted else NAME,
            model_digest=DIGEST if model_status == "ready" and not scripted else None,
            scripted=scripted,
            worker=worker,
            free_memory_gb=round(free / 1024**3, 1) if free is not None else None,
            jobs=[LineCount(state=state, count=count) for state, count in counts],
        )

    return app
