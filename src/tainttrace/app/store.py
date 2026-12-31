"""The review workflow on PostgreSQL, for one project at a time."""

import hashlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from importlib.metadata import version
from time import monotonic, sleep
from typing import cast

import psycopg
import sqlalchemy as sa
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import DictRow, dict_row

from tainttrace import review_store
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
from tainttrace.method_review import BUSY, MethodReviewWorkflow, Recommender
from tainttrace.review import ReviewConflict, ReviewRecord, ReviewSubmission, thread_config
from tainttrace.semgrep import ScanReport
from tainttrace.verdict import ScanBinding, _finding_hash, snapshot_digest

_RUN = "investigation"
_WAIT_SECONDS = 15


class SourceChanged(ReviewConflict):
    """The project is not the one that was scanned, so the alert may name other code."""


class _Checkpoints(PostgresSaver):
    """LangGraph's saver, which also holds the locks and starts the copy after each step.

    Locks belong to the connection that writes the checkpoints. If the connection is lost, its
    locks are released and it can no longer write, so a process without the lock cannot continue.
    """

    copier: RecordCopier | None = None

    def put(self, config, checkpoint, metadata, new_versions):
        assert self.copier is not None  # The workflow sets it before the first step.
        saved = super().put(config, checkpoint, metadata, new_versions)
        # A failed copy does not stop the review. The rows are behind until the next copy.
        with suppress(sa.exc.SQLAlchemyError, DatabaseProblem):
            self.copier.copy(config["configurable"]["thread_id"])
        return saved

    def try_lock(self, name: str) -> bool:
        with self._cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s) AS held", (_lock_key(name),))
            row = cursor.fetchone()
            return row is not None and row["held"]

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
        repository: RepositoryEvidence | None,
        *,
        project: str,
        engine: sa.Engine,
        checkpoints: _Checkpoints,
        model: Recommender | None = None,
    ) -> None:
        self.project = project
        self._scan_for: str | None = None
        self._engine, self._checkpoints = engine, checkpoints
        self._copier = checkpoints.copier = RecordCopier(engine, checkpoints)
        # Database locks belong to a connection, so threads that share it need their own.
        self._threads = {"run": threading.Lock(), "case": threading.Lock()}
        # Without a repository, saved cases can be read, and no step that needs the source runs.
        source = cast(RepositoryEvidence, repository)
        super().__init__(source, model=model, checkpointer=checkpoints, run_lock=self._running)

    @contextmanager
    def _running(self) -> Iterator[None]:
        """One model investigation at a time, across processes and across both stores."""
        if not self._threads["run"].acquire(blocking=False):
            raise ReviewConflict(BUSY)
        try:
            if not self._checkpoints.try_lock(_RUN):
                raise ReviewConflict(BUSY)
            try:
                shared = review_store.file_lock(review_store.HEAVY_LOCK, wait=0, busy=BUSY)
                with shared():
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

    def model_problem(self) -> str | None:
        """Why the model cannot run now. The check may free memory, so no review may be using it."""
        with self._running():
            return self._model.capacity()

    def record_scan(self, report: ScanReport, binding: ScanBinding) -> str:
        """Save every alert of a local scan. The same scan of unchanged source is saved once."""
        return self._save(report, binding.snapshot_sha256, "local", list(binding.finding_hashes))

    def record_import(self, report: ScanReport, digest: str) -> str:
        """Save an imported report, identified by the digest of the report and not of an alert.

        Its hashes therefore never match an alert, and it never becomes a local binding.
        """
        snapshot = snapshot_digest(self._repository)
        return self._save(report, snapshot, "imported", [digest])

    def _save(self, report: ScanReport, snapshot: str, source: str, hashes: list[str]) -> str:
        scan = scan_id(self.project, snapshot, source, hashes)
        with self._engine.begin() as connection:
            save_once(
                connection,
                scans,
                {
                    "id": scan,
                    "project_key": self.project,
                    "snapshot_sha256": snapshot,
                    "source": source,
                    "scanner_version": report.scanner_version,
                    "finding_hashes": hashes,
                },
            )
            for finding in report.findings:
                row = finding_row(scan, self.project, finding.model_dump(mode="json"))
                save_once(connection, findings, row)
        return scan

    def has_case(self, investigation_id: str) -> bool:
        """A row without its checkpoint also counts, so that its identifier is never used again."""
        if super().has_case(investigation_id):
            return True
        query = sa.select(investigations.c.id).where(investigations.c.id == investigation_id)
        with self._engine.connect() as connection:
            return connection.execute(query).first() is not None

    def _origin(self, record: ReviewRecord) -> dict:
        """Facts that a checkpoint needs so that its rows can be built again from it alone."""
        scan, facts = self._scan_facts(record)
        return {
            "project": self.project,
            "scan_id": scan,
            "scan": facts,
            "scanner_version": facts["scanner_version"],
            "engine_version": version("tainttrace"),
            "created_at": datetime.now(UTC).isoformat(),
        }

    def _scan_facts(self, record: ReviewRecord) -> tuple[str, dict]:
        """Return the scan of an alert as it was saved. A case cannot claim anything else."""
        binding, scan = record.scan_binding, self._scan_for
        derived = None
        if scan is None:  # The command line names no scan. Its scan is found by its contents.
            snapshot = record.snapshot_sha256
            assert snapshot is not None  # `start` saves one with every case.
            source = "local" if binding else "imported"
            finding = record.investigation.finding
            hashes = list(binding.finding_hashes) if binding else [_finding_hash(finding)]
            derived = {"snapshot_sha256": snapshot, "source": source, "finding_hashes": hashes}
            scan = scan_id(self.project, snapshot, source, hashes)
        with self._engine.connect() as connection:
            query = sa.select(scans).where(scans.c.id == scan)
            row = connection.execute(query).mappings().one_or_none()
        if derived is not None:
            return scan, {**derived, "scanner_version": row["scanner_version"] if row else None}
        if row is None or row["project_key"] != self.project:
            raise RecordConflict("The scan of this alert is not saved in this project.")
        if row["snapshot_sha256"] != record.snapshot_sha256:
            raise SourceChanged("The project changed after this scan. Scan it again.")
        trusted = None
        if row["source"] == "local":
            trusted = ScanBinding(
                snapshot_sha256=row["snapshot_sha256"], finding_hashes=tuple(row["finding_hashes"])
            )
        if binding != trusted:
            raise RecordConflict("The binding of this alert differs from its saved scan.")
        names = ("snapshot_sha256", "source", "scanner_version", "finding_hashes")
        return scan, {name: row[name] for name in names}

    def get(self, investigation_id: str) -> ReviewRecord:
        """Return a case of this project. A case of another project does not exist here."""
        try:
            values = self._graph.get_state(thread_config(investigation_id)).values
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

    def start(self, finding, *, scan_id: str | None = None, **options) -> ReviewRecord:
        """Open a case for a finding that a saved scan holds. The scan is recorded in the case."""
        self._scan_for = scan_id
        try:
            record = super().start(finding, **options)
        finally:
            self._scan_for = None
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
        rows = cast(psycopg.Connection[DictRow], connection)
        yield _Checkpoints(rows, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))


@contextmanager
def open_database_review(
    repository: RepositoryEvidence | None,
    *,
    database: Database | None = None,
    project: str | None = None,
    model: Recommender | None = None,
    catch_up: bool = True,
) -> Iterator[DatabaseReviewWorkflow]:
    """Connect with the restricted role, check the schema and copy cases that are behind.

    Without a repository, saved cases of the named project can be read and nothing can be run.
    """
    database = database or Database(HOME)
    engine = engine_for(database, APP)
    try:
        with engine.connect() as connection:
            check_versions(connection)
        with open_checkpoints(database) as checkpoints:
            if not project:
                assert repository is not None  # The caller names one of the two.
                project = project_key(repository._root)
            workflow = DatabaseReviewWorkflow(
                repository,
                project=project,
                engine=engine,
                checkpoints=checkpoints,
                model=model,
            )
            if catch_up:
                workflow._copier.catch_up()
            yield workflow
    except (psycopg.Error, sa.exc.SQLAlchemyError) as error:
        raise DatabaseProblem(
            f"The database stopped the operation ({type(error).__name__}). Saved steps are kept."
        ) from error
    finally:
        engine.dispose()
