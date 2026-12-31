"""The background worker. It runs scans, imports and investigations, one job at a time per process.

The API only queues work. The worker claims a job, renews its lease while it runs, and writes its
result with the fence it was given. Heavy investigations also wait for one shared lock, so two
workers, or a worker and a command-line review, never run the model together.
"""

import logging
import os
import threading
from time import monotonic
from uuid import uuid4

import psycopg
import sqlalchemy as sa

from tainttrace.app import jobs
from tainttrace.app.cluster import APP, Database, DatabaseProblem
from tainttrace.app.config import AppConfig, Project
from tainttrace.app.event_log import event
from tainttrace.app.presence import register_worker
from tainttrace.app.records import RecordConflict
from tainttrace.app.schema import engine_for
from tainttrace.app.store import DatabaseReviewWorkflow, SourceChanged, open_database_review
from tainttrace.app.tables import findings, scans
from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.local_model import LocalModel
from tainttrace.method_review import BUSY, CaseExists
from tainttrace.review import ReviewConflict
from tainttrace.semgrep import ScanError, ScanReport, ignore_interrupts
from tainttrace.verdict import ScanBinding, scan_for_review, snapshot_digest

WAIT_MODEL, WAIT_BUSY, RETRY = 30, 15, 5
WAIT_CODES = {
    "model_server_unavailable", "model_missing", "model_changed", "insufficient_memory",
    "memory_unknown", "real_model_disabled", "scripted_model_unavailable",
}  # fmt: skip
DATABASE_ERRORS = (DatabaseProblem, sa.exc.SQLAlchemyError, psycopg.Error)
MODEL_STEPS = ("collect_evidence", "recommend")  # A later step has its reply and needs no model.
FAILURE_CODES: dict[type[Exception] | tuple[type[Exception], ...], str] = {
    DATABASE_ERRORS: "database_unavailable",
    ScanError: "scan_failed",
    EvidenceError: "source_unreadable",
    RecordConflict: "case_blocked",
    ReviewConflict: "conflict",
}


class _Heartbeat:
    """Renews the lease in the background. If the lease is lost, the worker stops writing.

    A renewal that fails is tried again. When none succeeds before the lease ends, the lease counts
    as lost, because another worker may own the job by then.
    """

    def __init__(self, engine: sa.Engine, job: jobs.Claim, lease: int) -> None:
        self._engine, self._job, self._lease = engine, job, lease
        self._stop = threading.Event()
        self._refused, self._until = False, monotonic() + lease
        self._thread = threading.Thread(target=self._beat, daemon=True)

    @property
    def lost(self) -> bool:
        return self._refused or monotonic() > self._until

    def _beat(self) -> None:
        while not self._stop.wait(self._lease / 3):
            asked = monotonic()
            try:
                renewed = jobs.renew(self._engine, self._job, self._lease)
            except DATABASE_ERRORS:
                continue
            except Exception as error:
                event("lease_renewal_failed", level=logging.ERROR, job=self._job.id, error=error)
                return
            if not renewed:
                self._refused = True
                return
            self._until = asked + self._lease

    def __enter__(self) -> "_Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


class Worker:
    def __init__(
        self,
        config: AppConfig,
        database: Database,
        *,
        model=None,
        owner: str | None = None,
        lease: int = jobs.LEASE_SECONDS,
        poll: float = 1.0,
    ) -> None:
        self.config, self.database = config, database
        self.owner = owner or f"worker-{os.getpid()}-{uuid4().hex[:6]}"
        self._model = model or LocalModel
        self._lease, self._poll = lease, poll
        self._engine = engine_for(database, APP)
        self._by_key = config.by_database_key()
        self._counted = False  # Whether the current run has used up an attempt.

    def close(self) -> None:
        self._engine.dispose()

    def run_once(self) -> bool:
        """Handle one job if one is due. Return False when the queue had nothing to do."""
        job = jobs.claim(self._engine, self.owner, self._lease, list(self._by_key))
        if job is None:
            return False
        started = monotonic()
        event("job_started", job=job.id, kind=job.kind)
        self._counted = False
        with _Heartbeat(self._engine, job, self._lease) as beat:
            try:
                outcome = self._dispatch(job, beat)
            except jobs.StaleJob:
                outcome = "stale"
            except Exception as error:
                event("job_error", level=logging.WARNING, job=job.id, kind=job.kind, error=error)
                outcome = self._failed(job, error)
        duration = monotonic() - started
        jobs.observe("run", job.kind, outcome, duration)
        event(
            "job_finished",
            level=logging.WARNING if outcome in ("failed", "unrecorded", "stale") else logging.INFO,
            outcome=outcome,
            job=job.id,
            kind=job.kind,
            duration_ms=round(duration * 1000),
        )
        return True

    def run_forever(self, stop: threading.Event) -> None:
        """Run jobs until `stop` is set. The job that is running then is finished first."""
        unavailable = False
        while not stop.is_set():
            try:
                with self.database.connect(APP, autocommit=True) as registration:
                    register_worker(registration)
                    if unavailable:
                        event("database_recovered")
                        unavailable = False
                    else:
                        event("worker_registered")
                    while not stop.is_set():
                        registration.execute("SELECT 1")
                        if not self.run_once():
                            stop.wait(self._poll)
            except DATABASE_ERRORS as error:
                if not unavailable:
                    event(
                        "database_unavailable",
                        level=logging.WARNING,
                        outcome="retrying",
                        error=error,
                    )
                    unavailable = True
                stop.wait(RETRY)

    def _failed(self, job: jobs.Claim, error: Exception) -> str:
        code = next((c for kind, c in FAILURE_CODES.items() if isinstance(error, kind)), None)
        code = code or "internal_error"
        try:
            return jobs.retry_or_fail(self._engine, job, code, RETRY, counted=self._counted)
        except jobs.StaleJob:
            return "stale"
        except DATABASE_ERRORS:
            return "unrecorded"  # The lease expires, and another claim will retry the job.

    def _dispatch(self, job: jobs.Claim, beat: _Heartbeat) -> str:
        project = self._by_key.get(job.project)
        if project is None:
            return self._finish_failed(job, "project_not_configured")
        if job.kind == "scan":
            return self._scan(job, beat, project)
        if job.kind == "import":
            return self._import(job, beat, project)
        return self._investigate(job, beat, project)

    def _finish_failed(self, job: jobs.Claim, reason: str) -> str:
        return "failed" if jobs.fail(self._engine, job, reason) else "stale"

    def _checked(self, job: jobs.Claim, beat: _Heartbeat) -> None:
        if beat.lost:
            raise jobs.StaleJob(job.id)

    def _wait(self, job: jobs.Claim, reason: str, seconds: int, *, refund=False) -> str:
        return (
            "waiting" if jobs.wait(self._engine, job, reason, seconds, refund=refund) else "stale"
        )

    def _begin(self, job: jobs.Claim, beat: _Heartbeat) -> str | None:
        """Count the attempt. Returns an outcome to report, or None to go on."""
        self._checked(job, beat)
        started = jobs.begin_attempt(self._engine, job)
        if started == "stale":
            raise jobs.StaleJob(job.id)
        if started == "exhausted":
            return self._finish_failed(job, "attempts_exhausted")
        self._counted = True
        return None

    def _scan(self, job: jobs.Claim, beat: _Heartbeat, project: Project) -> str:
        if (outcome := self._begin(job, beat)) is not None:
            return outcome
        shield = ignore_interrupts.set(True)
        try:
            report, binding = scan_for_review(project.path)
        finally:
            ignore_interrupts.reset(shield)
        self._checked(job, beat)
        with self._store(project) as workflow:
            scan = workflow.record_scan(report, binding)
        self._checked(job, beat)
        return "done" if jobs.finish(self._engine, job, scan) else "stale"

    def _import(self, job: jobs.Claim, beat: _Heartbeat, project: Project) -> str:
        if (outcome := self._begin(job, beat)) is not None:
            return outcome
        payload = job.payload or {}
        report = ScanReport.model_validate(payload["report"])
        with self._store(project) as workflow:
            scan = workflow.record_import(report, payload["digest"])
        self._checked(job, beat)
        return "done" if jobs.finish(self._engine, job, scan) else "stale"

    def _investigate(self, job: jobs.Claim, beat: _Heartbeat, project: Project) -> str:
        finding_row, scan_row = self._load(job.finding_id)
        if finding_row is None:
            return self._finish_failed(job, "finding_missing")
        finding = Finding.model_validate(finding_row["finding"])
        binding = None
        if scan_row["source"] == "local":
            binding = ScanBinding(
                snapshot_sha256=scan_row["snapshot_sha256"],
                finding_hashes=tuple(scan_row["finding_hashes"]),
            )
        repository = RepositoryEvidence(project.path)
        with open_database_review(
            repository, database=self.database, project=project.database_key,
            model=self._model(), catch_up=False,
        ) as workflow:  # fmt: skip
            try:
                # Nothing is counted yet, so a wait is free. An error here still uses up an attempt.
                if (outcome := self._first_checks(job, workflow, repository, scan_row)) is not None:
                    return outcome
                if (outcome := self._begin(job, beat)) is not None:
                    return outcome
                self._run_case(job, workflow, finding, binding, str(finding_row["scan_id"]))
            except SourceChanged:
                return self._finish_failed(job, "source_changed")
            except ReviewConflict as error:
                if str(error) != BUSY:
                    raise
                reason = "another_investigation_running"
                return self._wait(job, reason, WAIT_BUSY, refund=self._counted)
        self._checked(job, beat)
        return "done" if jobs.finish(self._engine, job) else "stale"

    def _first_checks(
        self,
        job: jobs.Claim,
        workflow: DatabaseReviewWorkflow,
        repository: RepositoryEvidence,
        scan_row,
    ) -> str | None:
        """Look for reasons not to start. Returns an outcome to report, or None to go on."""
        key = job.investigation_id
        assert key is not None  # The queue names one for every investigation.
        step: str | None = MODEL_STEPS[0]
        if workflow.has_case(key):
            step = workflow.next_step(key)
        elif snapshot_digest(repository) != scan_row["snapshot_sha256"]:
            raise SourceChanged("The project changed after this scan.")
        if step in MODEL_STEPS and (reason := workflow.model_problem()) is not None:
            code = reason if reason in WAIT_CODES else "model_server_unavailable"
            return self._wait(job, code, WAIT_MODEL)
        return None

    @staticmethod
    def _run_case(
        job: jobs.Claim,
        workflow: DatabaseReviewWorkflow,
        finding: Finding,
        binding: ScanBinding | None,
        scan: str,
    ) -> None:
        key = job.investigation_id
        assert key is not None  # `_first_checks` has used it already.
        if not workflow.has_case(key):
            try:
                workflow.start(finding, scan_binding=binding, scan_id=scan, investigation_id=key)
                return
            except CaseExists:  # Another process opened it after the check above.
                pass
        workflow.resume(key)

    def _load(self, finding_id: str | None):
        with self._engine.connect() as connection:
            finding = (
                connection.execute(sa.select(findings).where(findings.c.id == finding_id))
                .mappings()
                .first()
            )
            if finding is None:
                return None, None
            scan = (
                connection.execute(sa.select(scans).where(scans.c.id == finding["scan_id"]))
                .mappings()
                .one()
            )
        return finding, scan

    def _store(self, project: Project):
        return open_database_review(
            RepositoryEvidence(project.path), database=self.database,
            project=project.database_key, catch_up=False,
        )  # fmt: skip
