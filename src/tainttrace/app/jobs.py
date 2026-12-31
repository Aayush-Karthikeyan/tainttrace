"""The job queue in PostgreSQL. Claims use leases, and every change checks the fence number.

A claim raises the fence. A worker whose lease expired, or who was replaced, holds an old fence,
so its updates match no row and it stops. Waiting for memory or for the model does not use up an
attempt, and each job may run at most MAX_ATTEMPTS times. A failure or a crash before the work starts
also uses up an attempt, so no job can fail for ever.
"""

from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from tainttrace.app.cluster import DatabaseProblem
from tainttrace.app.tables import investigations, jobs

ACTIVE = ("queued", "running", "waiting")
MAX_ATTEMPTS = 2
LEASE_SECONDS = 60
observer: ContextVar[Callable[[str, str, str, float], None] | None] = ContextVar(
    "observer", default=None
)


def observe(metric: str, kind: str, value: str = "", duration: float = 0) -> None:
    if (publish := observer.get()) is not None:
        try:
            publish(metric, kind, value, duration)
        except Exception:
            # Observability must never change the result of an operation that already committed.
            pass


class StaleJob(Exception):
    """Another worker owns the job now, so this worker must not write its state."""


class ProjectBusy(Exception):
    """A different scan or import of the project is active, so this one was not queued."""


@dataclass(frozen=True)
class Claim:
    id: str
    kind: str
    project: str
    finding_id: str | None
    investigation_id: str | None
    fence: int
    owner: str
    payload: dict | None


def _claim(row: Mapping) -> Claim:
    return Claim(
        id=str(row["id"]),
        kind=row["kind"],
        project=row["project_key"],
        finding_id=str(row["finding_id"]) if row["finding_id"] else None,
        investigation_id=str(row["investigation_id"]) if row["investigation_id"] else None,
        fence=row["fence"],
        owner=row["lease_owner"],
        payload=row["payload"],
    )


def _newest(connection: sa.Connection, *conditions) -> dict | None:
    query = sa.select(jobs).where(*conditions).order_by(jobs.c.created_at.desc()).limit(1)
    row = connection.execute(query).mappings().first()
    return dict(row) if row else None


def _enqueue(engine: sa.Engine, prepare: Callable) -> tuple[dict, bool]:
    """Return the job that `prepare` finds, or add the one that it describes."""
    for _ in range(5):
        with engine.begin() as connection:
            existing, values = prepare(connection)
            if existing is not None:
                return existing, False
            added = connection.execute(
                insert(jobs)
                .values(id=uuid4(), state="queued", **values)
                .on_conflict_do_nothing()
                .returning(jobs)
            )
            if row := added.mappings().first():
                return dict(row), True
        # Another request added an active job first. Look again, because it may have ended already.
    raise DatabaseProblem("The queue is busy. Nothing was queued. Repeat the request.")


def enqueue_investigation(engine: sa.Engine, project: str, finding_id: str) -> tuple[dict, bool]:
    """Queue one investigation of an alert, or continue the one that is still open.

    The investigation identifier is chosen now, so a crash cannot make a second one. A new job never
    starts a second case while a person has not closed the first. It keeps the open case's identifier,
    and so its saved steps and its saved model reply.
    """

    def prepare(connection: sa.Connection) -> tuple[dict | None, dict]:
        newest = _newest(connection, jobs.c.finding_id == finding_id)
        if newest and newest["state"] in ACTIVE:
            return newest, {}
        case = (
            connection.execute(
                sa.select(investigations.c.id, investigations.c.status)
                .where(
                    investigations.c.finding_id == finding_id,
                    investigations.c.disposition == "PENDING",
                )
                .order_by(investigations.c.created_at.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        key = case["id"] if case else None
        if case and case["status"] == "await_review":
            if done := _newest(connection, jobs.c.investigation_id == key):
                return done, {}
        elif newest and newest["state"] == "failed" and newest["last_error"] != "case_blocked":
            saved = sa.select(investigations.c.id).where(
                investigations.c.id == newest["investigation_id"]
            )
            if connection.execute(saved).first() is None:  # It failed before its first step.
                key = newest["investigation_id"]
        return None, {
            "kind": "investigation",
            "project_key": project,
            "finding_id": finding_id,
            "investigation_id": key or uuid4(),
        }

    return _enqueue(engine, prepare)


def enqueue_project_job(
    engine: sa.Engine, project: str, kind: str, payload: dict | None
) -> tuple[dict, bool]:
    """Queue a scan or an import. The same request again returns the active job."""

    def prepare(connection: sa.Connection) -> tuple[dict | None, dict]:
        active = _newest(
            connection,
            jobs.c.project_key == project,
            jobs.c.kind != "investigation",
            jobs.c.state.in_(ACTIVE),
        )
        if active:
            wanted, found = (payload or {}).get("digest"), (active["payload"] or {}).get("digest")
            if (active["kind"], found) != (kind, wanted):
                raise ProjectBusy(active["kind"])
        return active, {"kind": kind, "project_key": project, "payload": payload}

    return _enqueue(engine, prepare)


def _is_counted(row: Mapping) -> bool:
    """Whether the run that held this lease had already counted its attempt.

    An error is kept only when an earlier run used up an attempt, so that attempt is not this run's.
    """
    return row["attempts"] > (1 if row["last_error"] else 0)


def _is_complete(connection: sa.Connection, row: Mapping) -> bool:
    """Whether the investigation already waits for a person, or was closed by one."""
    query = sa.select(investigations.c.id).where(
        investigations.c.id == row["investigation_id"],
        sa.or_(
            investigations.c.status == "await_review", investigations.c.disposition != "PENDING"
        ),
    )
    return row["kind"] == "investigation" and connection.execute(query).first() is not None


def claim(
    engine: sa.Engine, owner: str, lease: int = LEASE_SECONDS, projects: Sequence[str] | None = None
) -> Claim | None:
    """Take the oldest due job, or one whose lease has expired. Nothing waits for a locked row.

    A worker names the projects it serves, so it never takes work that it cannot run.
    """
    with engine.begin() as connection:
        now = sa.func.now()
        due = sa.or_(
            sa.and_(jobs.c.state.in_(("queued", "waiting")), jobs.c.not_before <= now),
            sa.and_(jobs.c.state == "running", jobs.c.lease_expires_at < now),
        )
        if projects is not None:
            due = sa.and_(due, jobs.c.project_key.in_(list(projects)))
        row = (
            connection.execute(
                sa.select(jobs)
                .where(due)
                .order_by(jobs.c.not_before, jobs.c.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        lost = row["state"] == "running"  # Its lease ended, so the worker that held it is gone.
        attempts = row["attempts"] + (1 if lost and not _is_counted(row) else 0)
        done = False
        if lost and attempts >= MAX_ATTEMPTS:
            # The process may have died after the case was complete and before the job was.
            done = _is_complete(connection, row)
            connection.execute(
                sa.update(jobs)
                .where(jobs.c.id == row["id"])
                .values(state="done" if done else "failed", attempts=attempts,
                        last_error=None if done else "lease_expired", lease_owner=None,
                        lease_expires_at=None, updated_at=now)
            )  # fmt: skip
            taken = None
        else:
            taken = (
                connection.execute(
                    sa.update(jobs)
                    .where(jobs.c.id == row["id"])
                    .values(
                        state="running",
                        lease_owner=owner,
                        lease_expires_at=now + timedelta(seconds=lease),
                        fence=jobs.c.fence + 1,
                        attempts=attempts,
                        last_error="lease_expired" if lost else row["last_error"],
                        wait_reason=None,
                        updated_at=now,
                    )
                    .returning(jobs)
                )
                .mappings()
                .one()
            )
    if taken is None:
        observe("outcome", row["kind"], "done" if done else "failed")
        return None
    if lost:
        observe("retry", row["kind"], "lease_expired")
    return _claim(taken)


def _owned(job: Claim) -> list:
    return [jobs.c.id == job.id, jobs.c.fence == job.fence,
            jobs.c.lease_owner == job.owner, jobs.c.state == "running"]  # fmt: skip


def _write(engine: sa.Engine, job: Claim, *extra, **values) -> bool:
    with engine.begin() as connection:
        result = connection.execute(
            sa.update(jobs).where(*_owned(job), *extra).values(**values, updated_at=sa.func.now())
        )
        return result.rowcount == 1


def renew(engine: sa.Engine, job: Claim, lease: int = LEASE_SECONDS) -> bool:
    return _write(engine, job, lease_expires_at=sa.func.now() + timedelta(seconds=lease))


def begin_attempt(engine: sa.Engine, job: Claim) -> str:
    """Count one real execution. Returns 'ok', 'exhausted' or 'stale'."""
    if _write(engine, job, jobs.c.attempts < MAX_ATTEMPTS, attempts=jobs.c.attempts + 1):
        observe("attempt", job.kind)
        return "ok"
    with engine.connect() as connection:
        owned = connection.execute(sa.select(jobs.c.id).where(*_owned(job))).first()
    return "exhausted" if owned else "stale"


def wait(engine: sa.Engine, job: Claim, reason: str, seconds: int, *, refund: bool = False) -> bool:
    """Wait for a condition outside the job's control. Refund removes the attempt just counted."""
    return _write(
        engine,
        job,
        state="waiting",
        wait_reason=reason,
        not_before=sa.func.now() + timedelta(seconds=seconds),
        lease_owner=None,
        lease_expires_at=None,
        attempts=jobs.c.attempts - (1 if refund else 0),
    )


def retry_or_fail(
    engine: sa.Engine, job: Claim, reason: str, seconds: int, *, counted: bool = True
) -> str:
    """After a failure, queue another attempt if one is left, otherwise keep the job as failed.

    A failure during the first checks was not counted yet. It is counted here, so it cannot repeat
    without a limit.
    """
    used = jobs.c.attempts + (0 if counted else 1)
    if _write(
        engine, job, used < MAX_ATTEMPTS, state="queued", attempts=used, last_error=reason,
        not_before=sa.func.now() + timedelta(seconds=seconds), lease_owner=None,
        lease_expires_at=None, wait_reason=None,
    ):  # fmt: skip
        observe("retry", job.kind, "error")
        return "queued"
    if _write(engine, job, state="failed", attempts=sa.func.least(used, MAX_ATTEMPTS),
              last_error=reason, lease_owner=None, lease_expires_at=None):  # fmt: skip
        observe("outcome", job.kind, "failed")
        return "failed"
    raise StaleJob(job.id)


def finish(engine: sa.Engine, job: Claim, scan_id: str | None = None) -> bool:
    written = _write(engine, job, state="done", scan_id=scan_id, last_error=None,
                     lease_owner=None, lease_expires_at=None)  # fmt: skip
    if written:
        observe("outcome", job.kind, "done")
    return written


def fail(engine: sa.Engine, job: Claim, reason: str) -> bool:
    written = _write(engine, job, state="failed", last_error=reason, lease_owner=None,
                     lease_expires_at=None)  # fmt: skip
    if written:
        observe("outcome", job.kind, "failed")
    return written
