"""The background worker. It runs scans, imports and investigations, one job at a time per process.

The API only queues work. The worker claims a job, renews its lease while it runs, and writes its
result with the fence it was given. Heavy investigations also wait for one shared lock, so two
workers, or a worker and a command-line review, never run the model together.
"""

import hashlib
import os
import sys
import threading
from uuid import uuid4

import psycopg
import sqlalchemy as sa

from tainttrace.app import jobs
from tainttrace.app.cluster import APP, Database, DatabaseProblem
from tainttrace.app.config import AppConfig, Project
from tainttrace.app.records import RecordConflict
from tainttrace.app.schema import engine_for
from tainttrace.app.store import open_database_review
from tainttrace.app.tables import findings, scans
from tainttrace.evidence import EvidenceError, RepositoryEvidence
from tainttrace.findings import Finding
from tainttrace.local_model import LocalModel
from tainttrace.review import ReviewConflict
from tainttrace.semgrep import ScanError, ScanReport
from tainttrace.verdict import ScanBinding, scan_for_review

WAIT_MODEL, WAIT_BUSY, RETRY = 30, 15, 5
WAIT_CODES = {
    "model_server_unavailable", "model_missing", "model_changed", "insufficient_memory",
}  # fmt: skip
FAILURE_CODES = {
    DatabaseProblem: "database_unavailable",
    ScanError: "scan_failed",
    EvidenceError: "source_unreadable",
    RecordConflict: "case_blocked",
    ReviewConflict: "conflict",
}


class _Heartbeat:
    """Renews the lease in the background. If the lease is lost, the worker stops writing."""

    def __init__(self, engine: sa.Engine, job: jobs.Claim, lease: int) -> None:
        self._engine, self._job, self._lease = engine, job, lease
        self._stop = threading.Event()
        self.lost = False
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def _beat(self) -> None:
        while not self._stop.wait(self._lease / 3):
            try:
                if not jobs.renew(self._engine, self._job, self._lease):
                    self.lost = True
                    return
            except sa.exc.SQLAlchemyError:
                continue  # The next beat tries again before the lease expires.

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

    def close(self) -> None:
        self._engine.dispose()

    def run_once(self) -> bool:
        """Handle one job if one is due. Return False when the queue had nothing to do."""
        job = jobs.claim(self._engine, self.owner, self._lease, list(self._by_key))
        if job is None:
            return False
        self._report(job, "started")
        with _Heartbeat(self._engine, job, self._lease) as beat:
            try:
                outcome = self._dispatch(job, beat)
            except jobs.StaleJob:
                outcome = "stale"
            except Exception as error:  # Only a short code is kept, never the message.
                outcome = self._failed(job, error)
        self._report(job, outcome)
        return True

    def run_forever(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                busy = self.run_once()
            except (DatabaseProblem, sa.exc.SQLAlchemyError, psycopg.Error):
                self._report(None, "database_unavailable_retrying")
                stop.wait(RETRY)
                continue
            if not busy:
                stop.wait(self._poll)

    def _report(self, job: jobs.Claim | None, outcome: str) -> None:
        name = f"{job.kind} {job.id[:8]}" if job else "worker"
        print(f"{name}: {outcome}", file=sys.stderr, flush=True)

    def _failed(self, job: jobs.Claim, error: Exception) -> str:
        code = next((c for kind, c in FAILURE_CODES.items() if isinstance(error, kind)), None)
        code = code or "internal_error"
        try:
            return jobs.retry_or_fail(self._engine, job, code, RETRY)
        except jobs.StaleJob:
            return "stale"
        except sa.exc.SQLAlchemyError:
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
        return None

    def _scan(self, job: jobs.Claim, beat: _Heartbeat, project: Project) -> str:
        if (outcome := self._begin(job, beat)) is not None:
            return outcome
        report, binding = scan_for_review(project.path)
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
        model = self._model()
        if (reason := model.capacity()) is not None:
            # Memory and the model are checked before an attempt is counted, so waiting is free.
            code = reason if reason in WAIT_CODES else "model_server_unavailable"
            return self._wait(job, code, WAIT_MODEL)
        if (outcome := self._begin(job, beat)) is not None:
            return outcome
        repository = RepositoryEvidence(project.path)
        try:
            with open_database_review(
                repository, database=self.database, project=project.database_key,
                model=model, catch_up=False,
            ) as workflow:  # fmt: skip
                if workflow.has_case(job.investigation_id):
                    workflow.resume(job.investigation_id)
                else:
                    workflow.start(
                        finding,
                        scan_binding=binding,
                        scan_id=str(finding_row["scan_id"]),
                        investigation_id=job.investigation_id,
                    )
        except ReviewConflict as error:
            if "running" not in str(error):
                raise
            return self._wait(job, "another_investigation_running", WAIT_BUSY, refund=True)
        self._checked(job, beat)
        return "done" if jobs.finish(self._engine, job) else "stale"

    def _load(self, finding_id: str):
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


def digest(payload_bytes: bytes) -> str:
    return hashlib.sha256(payload_bytes).hexdigest()
