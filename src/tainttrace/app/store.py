"""The review workflow on PostgreSQL, for one project at a time."""

import hashlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from importlib.metadata import version
from time import monotonic, sleep

import psycopg
import sqlalchemy as sa
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row

from tainttrace.app.cluster import APP, HOME, Database, DatabaseProblem
from tainttrace.app.records import (
    RecordConflict,
    RecordCopier,
    finding_row,
    project_key,
    save_once,
    scan_id,
)
from tainttrace.app.schema import check_versions, engine_for
from tainttrace.app.tables import CHECKPOINTS, findings, investigations, scans
from tainttrace.evidence import RepositoryEvidence
from tainttrace.method_review import MethodReviewWorkflow, Recommender
from tainttrace.review import ReviewConflict, ReviewRecord, ReviewSubmission, _thread_config
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, _finding_hash

_RUN = "investigation"
_WAIT_SECONDS = 15


class _Checkpoints(PostgresSaver):
    """LangGraph's saver, which also holds the locks and starts the copy after each step.

    Locks belong to the connection that writes the checkpoints. If the connection is lost, its
    locks are released and it can no longer write, so a process without the lock cannot continue.
    """

    copier: RecordCopier | None = None

    def put(self, config, checkpoint, metadata, new_versions):
        saved = super().put(config, checkpoint, metadata, new_versions)
        # A failed copy does not stop the review. The rows are behind until the next copy.
        with suppress(sa.exc.SQLAlchemyError, DatabaseProblem):
            self.copier.copy(config["configurable"]["thread_id"])
        return saved

    def try_lock(self, name: str) -> bool:
        with self._cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s) AS held", (_lock_key(name),))
            return cursor.fetchone()["held"]

    def unlock(self, name: str) -> None:
        # A lost connection has already released its locks.
        with suppress(psycopg.Error), self._cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", (_lock_key(name),))


def _lock_key(name: str) -> int:
    digest = hashlib.sha256(f"tainttrace:{name}".encode()).digest()
    return int.from_bytes(digest[:8], signed=True)


class DatabaseReviewWorkflow(MethodReviewWorkflow):
    """The same review steps, with shared locks, a project boundary and a checked copy in tables."""

    def __init__(
        self,
        repository: RepositoryEvidence,
        *,
        project: str,
        engine: sa.Engine,
        checkpoints: _Checkpoints,
        model: Recommender | None = None,
    ) -> None:
        self.project = project
        self._engine, self._checkpoints = engine, checkpoints
        self._copier = checkpoints.copier = RecordCopier(engine, checkpoints)
        # Database locks belong to a connection, so threads that share it need their own.
        self._threads = {"run": threading.Lock(), "case": threading.Lock()}
        super().__init__(repository, model=model, checkpointer=checkpoints, run_lock=self._running)

    @contextmanager
    def _running(self) -> Iterator[None]:
        busy = ReviewConflict("Another investigation is running.")
        if not self._threads["run"].acquire(blocking=False):
            raise busy
        try:
            if not self._checkpoints.try_lock(_RUN):
                raise busy
            try:
                yield
            finally:
                self._checkpoints.unlock(_RUN)
        finally:
            self._threads["run"].release()

    @contextmanager
    def _case(self, key: str) -> Iterator[None]:
        """Let one process at a time change a case."""
        end = monotonic() + _WAIT_SECONDS
        with self._threads["case"]:
            while not self._checkpoints.try_lock(key):
                if monotonic() > end:
                    raise ReviewConflict("Another process is changing this case.")
                sleep(0.05)
            try:
                yield
            finally:
                self._checkpoints.unlock(key)

    def record_scan(self, report: ScanReport, binding: ScanBinding) -> None:
        """Save every alert of a scan. The same scan of unchanged source is saved once."""
        snapshot, hashes = binding.snapshot_sha256, list(binding.finding_hashes)
        scan = scan_id(self.project, snapshot, "local", hashes)
        with self._engine.begin() as connection:
            save_once(
                connection,
                scans,
                {
                    "id": scan,
                    "project_key": self.project,
                    "snapshot_sha256": snapshot,
                    "source": "local",
                    "scanner_version": report.scanner_version,
                    "finding_hashes": hashes,
                },
            )
            for finding in report.findings:
                row = finding_row(scan, self.project, finding.model_dump(mode="json"))
                save_once(connection, findings, row)

    def _origin(self, record: ReviewRecord) -> dict:
        """Facts that a checkpoint needs so that its rows can be built again from it alone."""
        binding = record.scan_binding
        source = "local" if binding else "imported"
        finding = record.investigation.finding
        hashes = list(binding.finding_hashes) if binding else [_finding_hash(finding)]
        scan = scan_id(self.project, record.snapshot_sha256, source, hashes)
        with self._engine.connect() as connection:
            query = sa.select(scans.c.scanner_version).where(scans.c.id == scan)
            scanner = connection.execute(query).scalar()
        return {
            "project": self.project,
            "scan_id": scan,
            "scanner_version": scanner,
            "engine_version": version("tainttrace"),
            "created_at": datetime.now(UTC).isoformat(),
        }

    def get(self, investigation_id: str) -> ReviewRecord:
        """Return a case of this project. A case of another project does not exist here."""
        try:
            values = self._graph.get_state(_thread_config(investigation_id)).values
            origin = values.get("origin") or {}
            record = ReviewRecord.model_validate(values["record"]) if "record" in values else None
        except psycopg.Error:
            raise
        except Exception as error:
            raise RecordConflict(
                f"Case {investigation_id[:8]} is blocked. Its checkpoint cannot be read."
            ) from error
        if record is None and investigation_id in self.case_ids():
            raise RecordConflict(
                f"Case {investigation_id[:8]} is blocked. Its rows exist, but its checkpoint is "
                "missing."
            )
        if record is None or origin.get("project") != self.project:
            raise KeyError(investigation_id)
        return record

    def next_step(self, investigation_id: str) -> str | None:
        self.get(investigation_id)
        return super().next_step(investigation_id)

    def problem(self, investigation_id: str) -> str | None:
        try:
            self.get(investigation_id)
            self._copier.copy(investigation_id)
        except RecordConflict as error:
            return str(error)
        return None

    def case_ids(self) -> list[str]:
        query = (
            sa.select(investigations.c.id)
            .where(investigations.c.project_key == self.project)
            .order_by(investigations.c.created_at.desc())
        )
        with self._engine.connect() as connection:
            return [str(key) for key in connection.execute(query).scalars()]

    def records(self) -> list[ReviewRecord]:
        """Every readable case of this project, newest first."""
        found = []
        for key in self.case_ids():
            with suppress(RecordConflict, KeyError):
                found.append(self.get(key))
        return found

    def start(self, finding, **options) -> ReviewRecord:
        record = super().start(finding, **options)
        self._finish_copy(record.investigation.investigation_id)
        return record

    def resume(self, investigation_id: str, **options) -> ReviewRecord:
        self.get(investigation_id)
        with self._case(investigation_id):
            self._copier.copy(investigation_id)
            record = super().resume(investigation_id, **options)
            self._finish_copy(investigation_id)
            return record

    def submit(self, investigation_id: str, submission: ReviewSubmission) -> ReviewRecord:
        """Record one decision, after checking that the rows and the checkpoint agree."""
        if "\0" in submission.rationale + (submission.reviewer or ""):
            raise ReviewConflict("A decision cannot contain a null character.")
        self.get(investigation_id)
        with self._case(investigation_id):
            self._copier.copy(investigation_id)
            record = super().submit(investigation_id, submission)
            self._finish_copy(investigation_id)
            return record

    def _finish_copy(self, key: str) -> None:
        try:
            self._copier.copy(key)
        except (sa.exc.SQLAlchemyError, DatabaseProblem) as error:
            raise DatabaseProblem(
                "The review step is saved, but its rows are behind. They are copied the next time "
                "the project is opened. Repeating the same request is safe."
            ) from error


@contextmanager
def open_checkpoints(database: Database) -> Iterator[_Checkpoints]:
    with database.connect(
        APP, autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as connection:
        connection.execute(f"SET search_path = {CHECKPOINTS}")
        yield _Checkpoints(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))


@contextmanager
def open_database_review(
    repository: RepositoryEvidence,
    *,
    database: Database | None = None,
    project: str | None = None,
    model: Recommender | None = None,
) -> Iterator[DatabaseReviewWorkflow]:
    """Connect with the restricted role, check the schema and copy cases that are behind."""
    database = database or Database(HOME)
    engine = engine_for(database, APP)
    try:
        with engine.connect() as connection:
            check_versions(connection)
        with open_checkpoints(database) as checkpoints:
            workflow = DatabaseReviewWorkflow(
                repository,
                project=project or project_key(repository._root),
                engine=engine,
                checkpoints=checkpoints,
                model=model,
            )
            workflow._copier.catch_up()
            yield workflow
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        raise DatabaseProblem(
            f"The database stopped the operation ({type(error).__name__}). Saved steps are kept."
        ) from error
    finally:
        engine.dispose()
