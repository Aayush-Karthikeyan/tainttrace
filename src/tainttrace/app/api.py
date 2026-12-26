"""The versioned HTTP API. Routes queue work and read results; they never run the model."""

import hashlib
import threading
import time
from collections.abc import Callable
from uuid import UUID

import psycopg
import sqlalchemy as sa
from fastapi import Depends, FastAPI, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from tainttrace.app import jobs, views
from tainttrace.app.cluster import APP, Database, DatabaseProblem
from tainttrace.app.config import AppConfig
from tainttrace.app.errors import ApiError, install
from tainttrace.app.schema import check_versions, engine_for
from tainttrace.app.schemas import (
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
)
from tainttrace.app.security import (
    SESSION_COOKIE,
    SESSION_SECONDS,
    Sessions,
    check_host_and_origin,
    require_request_header,
    require_session,
    require_write,
    same_token,
)
from tainttrace.app.store import open_database_review
from tainttrace.app.tables import findings, investigations
from tainttrace.app.tables import jobs as job_table
from tainttrace.evidence import RepositoryEvidence
from tainttrace.local_model import NAME, LocalModel, free_memory
from tainttrace.review import ReviewSubmission
from tainttrace.semgrep import ScanError, ScanReport, parse_semgrep_json

MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_FINDINGS = 2000
PREFIX = "/api/v1"


def parse_import(raw: bytes) -> tuple[ScanReport, str]:
    """Validate a Semgrep report with the existing schemas. Returns the report and its digest."""
    try:
        report = parse_semgrep_json(raw)
    except (ScanError, ValueError) as error:
        raise ApiError(
            422, "invalid_report", "This is not a Semgrep report that TaintTrace reads."
        ) from error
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
        self._value, self._at, self._busy = "checking", None, False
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
        except Exception:  # The status page must never fail because of the model server.
            value = "model_check_failed"
        with self._lock:
            self._value, self._at, self._busy = value, time.monotonic(), False


def create_app(config: AppConfig, database: Database, *, token: str) -> FastAPI:
    app = FastAPI(
        title="TaintTrace local API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.config = config
    app.state.database = database
    app.state.engine = engine_for(database, APP)
    app.state.sessions = Sessions()
    app.state.token = token
    app.state.model_status = ModelStatus(lambda: LocalModel().problem())
    app.middleware("http")(check_host_and_origin)
    install(app)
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
        return open_database_review(
            repository or RepositoryEvidence(project.path),
            database=database,
            project=project.database_key,
            catch_up=False,
        )

    @app.post(f"{router_prefix}/session", response_model=Session, tags=["session"])
    def start_session(body: SessionIn, request: Request, response: Response) -> Session:
        """Exchange the startup token for a session cookie. The token is in a local file."""
        require_request_header(request)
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
             dependencies=[Depends(require_session)])  # fmt: skip
    def list_projects() -> list[ProjectOut]:
        """The projects in the local configuration. Folder paths are never shown."""
        return [ProjectOut(key=p.key, label=p.label) for p in projects_by_key().values()]

    @app.post(f"{router_prefix}/projects/{{key}}/scans", response_model=JobAccepted,
              tags=["projects"], dependencies=[Depends(require_write)])  # fmt: skip
    def queue_scan(key: str, response: Response) -> JobAccepted:
        project = project_or_404(key)
        row, created = jobs.enqueue_project_job(engine(), project.database_key, "scan", None)
        response.status_code = 202 if created else 200
        return JobAccepted(job=views.job_out(row, config), created=created)

    @app.post(f"{router_prefix}/projects/{{key}}/imports", response_model=JobAccepted,
              status_code=202, tags=["projects"], dependencies=[Depends(require_write)])  # fmt: skip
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
             dependencies=[Depends(require_session)])  # fmt: skip
    def list_jobs(key: str, limit: int = Query(25, ge=1, le=views.MAX_PAGE),
                  cursor: str | None = None) -> JobPage:  # fmt: skip
        project = project_or_404(key)
        with engine().connect() as connection:
            return views.job_page(connection, config, project, cursor, limit)

    @app.get(f"{router_prefix}/findings", response_model=FindingPage, tags=["findings"],
             dependencies=[Depends(require_session)])  # fmt: skip
    def list_findings(project: str = Query(..., max_length=40),
                      limit: int = Query(25, ge=1, le=views.MAX_PAGE),
                      cursor: str | None = None) -> FindingPage:  # fmt: skip
        """Findings of one project, in path order, with the newest investigation of each."""
        found = project_or_404(project)
        with engine().connect() as connection:
            return views.finding_page(connection, config, found, cursor, limit)

    @app.post(f"{router_prefix}/findings/{{finding_id}}/investigations", response_model=JobAccepted,
              tags=["investigations"], dependencies=[Depends(require_write)])  # fmt: skip
    def queue_investigation(finding_id: UUID, response: Response) -> JobAccepted:
        """Queue one investigation. The job holds the investigation's identifier from the start."""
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
             tags=["investigations"], dependencies=[Depends(require_session)])  # fmt: skip
    def read_investigation(investigation_id: UUID) -> InvestigationOut:
        return _investigation(investigation_id)

    def _investigation(investigation_id: UUID) -> InvestigationOut:
        with engine().connect() as connection:
            row = (
                connection.execute(
                    sa.select(investigations).where(investigations.c.id == investigation_id)
                )
                .mappings()
                .first()
            )
            job_row = (
                connection.execute(
                    sa.select(job_table).where(job_table.c.investigation_id == investigation_id)
                )
                .mappings()
                .first()
            )
            finding = None
            if row is not None or job_row is not None:
                finding = (
                    connection.execute(
                        sa.select(findings).where(findings.c.id == (row or job_row)["finding_id"])
                    )
                    .mappings()
                    .first()
                )
        if row is None and job_row is None:
            raise ApiError(404, "investigation_not_found", "No investigation has that identifier.")
        key = (row or job_row)["project_key"]
        project = config.by_database_key().get(key)
        if project is None:
            raise ApiError(404, "investigation_not_found", "No investigation has that identifier.")
        with workflow_for(project) as workflow:
            sid = str(investigation_id)
            if not workflow.has_case(sid):
                return _queued_view(investigation_id, job_row, project, finding)
            blocked = workflow.problem(sid)
            if blocked:
                return _blocked_view(investigation_id, project, blocked, finding)
            record = workflow.get(sid)
            step = workflow.next_step(sid)
            with engine().connect() as connection:
                summary = views.summaries(connection, config, [finding])[0]
            return views.build_investigation(
                investigation_id, project, record, step, summary,
                current=views.source_is_current(project, record),
            )  # fmt: skip

    def _queued_view(investigation_id, job_row, project, finding) -> InvestigationOut:
        """A job that has not started its investigation yet, or one that failed before a checkpoint."""
        failed = job_row is not None and job_row["state"] == "failed"
        summary = None
        if finding is not None:
            with engine().connect() as connection:
                summary = views.summaries(connection, config, [finding])[0]
        return InvestigationOut(
            id=investigation_id, project=project.key,
            state=job_row["state"] if job_row else "missing", next_step=None,
            disposition=None, revision=0,
            wait_reason=job_row["wait_reason"] if job_row else None,
            failure_reason=job_row["last_error"] if failed else None,
            blocked_reason=None, finding=summary, missing_code=[], source_current=False,
            evidence=None, recommendation=None, guard=None, model=None, history=[],
        )  # fmt: skip

    def _blocked_view(investigation_id, project, reason, finding) -> InvestigationOut:
        with engine().connect() as connection:
            summary = views.summaries(connection, config, [finding])[0] if finding else None
        return InvestigationOut(
            id=investigation_id, project=project.key, state="blocked", next_step=None,
            disposition=None, revision=0, wait_reason=None, failure_reason=None,
            blocked_reason=reason, finding=summary, missing_code=[], source_current=False,
            evidence=None, recommendation=None, guard=None, model=None, history=[],
        )  # fmt: skip

    @app.post(f"{router_prefix}/investigations/{{investigation_id}}/reviews",
              response_model=InvestigationOut, tags=["investigations"],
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
        with workflow_for(project) as workflow:
            record = workflow.submit(str(investigation_id), submission)
        last = record.human_history[-1] if record.human_history else None
        if last and last.outcome == "source_unverified" and last.submission == submission:
            raise ApiError(
                409, "source_changed",
                "The project changed after this case was opened. The attempt is recorded. "
                "Restore the files or open a new case.",
            )  # fmt: skip
        return _investigation(investigation_id)

    @app.get(f"{router_prefix}/jobs/{{job_id}}", response_model=JobOut, tags=["jobs"],
             dependencies=[Depends(require_session)])  # fmt: skip
    def read_job(job_id: UUID) -> JobOut:
        """Poll a job. This works before its investigation identifier is known to the page."""
        with engine().connect() as connection:
            row = (
                connection.execute(sa.select(job_table).where(job_table.c.id == job_id))
                .mappings()
                .first()
            )
        if row is None or row["project_key"] not in config.by_database_key():
            raise ApiError(404, "job_not_found", "No job has that identifier.")
        return views.job_out(row, config)

    @app.get(f"{router_prefix}/health", response_model=HealthOut, tags=["system"],
             dependencies=[Depends(require_session)])  # fmt: skip
    def health() -> HealthOut:
        """Database, model and queue state. It never changes anything."""
        database_state = "ok"
        try:
            with engine().connect() as connection:
                check_versions(connection)
                counts = connection.execute(
                    sa.select(job_table.c.state, sa.func.count()).group_by(job_table.c.state)
                ).all()
        except DatabaseProblem as error:
            database_state = "out_of_date" if "does not fit" in str(error) else "unavailable"
            counts = []
        except (sa.exc.SQLAlchemyError, psycopg.Error):
            database_state, counts = "unavailable", []
        free = free_memory()
        return HealthOut(
            database=database_state,
            model=app.state.model_status.value(),
            model_name=NAME,
            free_memory_gb=round(free / 1024**3, 1) if free is not None else None,
            jobs=[LineCount(state=state, count=count) for state, count in counts],
        )

    return app
