"""The job queue in PostgreSQL. Claims use leases, and every change checks the fence number.

A claim raises the fence. A worker whose lease expired, or who was replaced, holds an old fence,
so its updates match no row and it stops. Waiting for memory or for the model does not use up an
attempt, and each job may run at most MAX_ATTEMPTS times.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from tainttrace.app.tables import jobs

ACTIVE = ("queued", "running", "waiting")
MAX_ATTEMPTS = 2
LEASE_SECONDS = 60


class StaleJob(Exception):
    """Another worker owns the job now, so this worker must not write its state."""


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


def _enqueue(engine: sa.Engine, match: sa.ColumnElement, values: dict) -> tuple[Mapping, bool]:
    """Return the active job that matches, or add one. A repeated request gets the same job."""
    with engine.begin() as connection:
        found = connection.execute(sa.select(jobs).where(match, jobs.c.state.in_(ACTIVE)))
        if row := found.mappings().first():
            return dict(row), False
        added = connection.execute(
            insert(jobs).values(**values).on_conflict_do_nothing().returning(jobs)
        ).mappings()
        if row := added.first():
            return dict(row), True
        # Another request added the same job while this one waited.
        existing = connection.execute(sa.select(jobs).where(match, jobs.c.state.in_(ACTIVE)))
        return dict(existing.mappings().one()), False


def enqueue_investigation(engine: sa.Engine, project: str, finding_id: str) -> tuple[Mapping, bool]:
    """The investigation identifier is chosen now, so a crash cannot make a second one."""
    values = {
        "id": uuid4(),
        "kind": "investigation",
        "project_key": project,
        "finding_id": finding_id,
        "investigation_id": uuid4(),
        "state": "queued",
    }
    return _enqueue(engine, jobs.c.finding_id == finding_id, values)


def enqueue_project_job(
    engine: sa.Engine, project: str, kind: str, payload: dict | None
) -> tuple[Mapping, bool]:
    values = {"id": uuid4(), "kind": kind, "project_key": project, "state": "queued"}
    values["payload"] = payload
    match = (jobs.c.project_key == project) & (jobs.c.kind != "investigation")
    return _enqueue(engine, match, values)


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
        if row["state"] == "running" and row["attempts"] >= MAX_ATTEMPTS:
            connection.execute(
                sa.update(jobs)
                .where(jobs.c.id == row["id"])
                .values(state="failed", last_error="lease_expired", lease_owner=None,
                        lease_expires_at=None, updated_at=now)
            )  # fmt: skip
            return None
        taken = (
            connection.execute(
                sa.update(jobs)
                .where(jobs.c.id == row["id"])
                .values(
                    state="running",
                    lease_owner=owner,
                    lease_expires_at=now + timedelta(seconds=lease),
                    fence=jobs.c.fence + 1,
                    wait_reason=None,
                    updated_at=now,
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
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


def retry_or_fail(engine: sa.Engine, job: Claim, reason: str, seconds: int) -> str:
    """After a failure, queue another attempt if one is left, otherwise keep the job as failed."""
    if _write(
        engine, job, jobs.c.attempts < MAX_ATTEMPTS, state="queued", last_error=reason,
        not_before=sa.func.now() + timedelta(seconds=seconds), lease_owner=None,
        lease_expires_at=None, wait_reason=None,
    ):  # fmt: skip
        return "queued"
    if _write(engine, job, state="failed", last_error=reason, lease_owner=None,
              lease_expires_at=None):  # fmt: skip
        return "failed"
    raise StaleJob(job.id)


def finish(engine: sa.Engine, job: Claim, scan_id: str | None = None) -> bool:
    return _write(engine, job, state="done", scan_id=scan_id, last_error=None,
                  lease_owner=None, lease_expires_at=None)  # fmt: skip


def fail(engine: sa.Engine, job: Claim, reason: str) -> bool:
    return _write(engine, job, state="failed", last_error=reason, lease_owner=None,
                  lease_expires_at=None)  # fmt: skip
