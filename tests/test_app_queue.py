"""Job queue rules on a real PostgreSQL test database: claims, leases, fences and attempt limits."""

import dataclasses
import threading
import time
from uuid import uuid4

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

import sqlalchemy as sa

from tainttrace.app import jobs
from tainttrace.app.cluster import ADMIN
from tainttrace.app.schema import engine_for, upgrade
from tainttrace.app.tables import findings, scans
from tainttrace.app.tables import jobs as job_table


@pytest.fixture
def queue(migrated_database, cluster):
    engine = engine_for(migrated_database, "tainttrace_app")
    yield engine
    engine.dispose()


def add_finding(engine, project="one"):
    """A scan with one alert, so that a job can refer to it."""
    scan, finding = uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            sa.insert(scans).values(
                id=scan, project_key=project, snapshot_sha256="a" * 64, source="local",
                finding_hashes=[],
            )
        )  # fmt: skip
        connection.execute(
            sa.insert(findings).values(
                id=finding, scan_id=scan, project_key=project, engine_finding_id=str(uuid4()),
                rule_id="r", path="A.java", start_line=1, end_line=1, severity="WARNING",
                message="m", finding={},
            )
        )  # fmt: skip
    return str(finding)


def expire(database, job_id):
    with database.connect(ADMIN) as admin:
        admin.execute(
            "UPDATE tainttrace.jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s",
            (job_id,),
        )


def make_due(database, job_id):
    with database.connect(ADMIN) as admin:
        admin.execute("UPDATE tainttrace.jobs SET not_before = now() WHERE id = %s", (job_id,))


def state(engine, job_id):
    with engine.connect() as connection:
        row = connection.execute(sa.select(job_table).where(job_table.c.id == job_id))
        return row.mappings().one()


def test_repeated_requests_return_the_same_active_job(queue):
    finding = add_finding(queue)
    first, created = jobs.enqueue_investigation(queue, "one", finding)
    again, created_again = jobs.enqueue_investigation(queue, "one", finding)
    assert created and not created_again and first["id"] == again["id"]
    assert first["investigation_id"] is not None  # The identity exists before any execution.
    scan_job, scan_created = jobs.enqueue_project_job(queue, "one", "scan", None)
    scan_again, scan_again_created = jobs.enqueue_project_job(queue, "one", "scan", None)
    assert scan_created and not scan_again_created and scan_job["id"] == scan_again["id"]


def test_two_claims_at_the_same_time_take_different_jobs(queue):
    first = jobs.enqueue_investigation(queue, "one", add_finding(queue))[0]
    second = jobs.enqueue_investigation(queue, "two", add_finding(queue, "two"))[0]
    results = []
    barrier = threading.Barrier(2)

    def take(owner):
        barrier.wait()
        results.append(jobs.claim(queue, owner))

    threads = [threading.Thread(target=take, args=(f"w{i}",)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    claimed = {str(item.id) for item in results if item is not None}
    assert claimed == {str(first["id"]), str(second["id"])}


def test_a_worker_only_takes_the_projects_it_serves(queue):
    jobs.enqueue_investigation(queue, "elsewhere", add_finding(queue, "elsewhere"))
    assert jobs.claim(queue, "w", projects=["one"]) is None
    assert jobs.claim(queue, "w", projects=["elsewhere"]) is not None


def test_an_expired_lease_moves_to_a_new_worker_and_the_old_one_cannot_write(queue, cluster):
    database = cluster.create_database("tainttrace_fences")
    upgrade(database)
    engine = engine_for(database, "tainttrace_app")
    job_row, _ = jobs.enqueue_investigation(engine, "one", add_finding(engine))
    old = jobs.claim(engine, "old", lease=60)
    expire(database, job_row["id"])
    new = jobs.claim(engine, "new", lease=60)
    assert new.id == old.id and new.fence == old.fence + 1
    assert not jobs.renew(engine, old) and not jobs.finish(engine, old)
    assert jobs.begin_attempt(engine, old) == "stale"
    assert jobs.finish(engine, new)
    assert state(engine, job_row["id"])["state"] == "done"
    engine.dispose()


def test_a_job_runs_at_most_twice_even_after_crashes(queue, cluster):
    database = cluster.create_database("tainttrace_attempts")
    upgrade(database)
    engine = engine_for(database, "tainttrace_app")
    job_row, _ = jobs.enqueue_investigation(engine, "one", add_finding(engine))
    for _ in range(2):  # Each claim is followed by a counted attempt and then a crash.
        claim = jobs.claim(engine, "w", lease=60)
        assert jobs.begin_attempt(engine, claim) == "ok"
        expire(database, job_row["id"])
    assert jobs.claim(engine, "w", lease=60) is None  # Too many crashes: the job fails.
    row = state(engine, job_row["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("failed", 2, "lease_expired")
    engine.dispose()


def test_waiting_does_not_use_up_attempts(queue):
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    claim = jobs.claim(queue, "w")
    assert jobs.wait(queue, claim, "insufficient_memory", 0)
    row = state(queue, job_row["id"])
    assert (row["state"], row["attempts"], row["wait_reason"]) == (
        "waiting",
        0,
        "insufficient_memory",
    )
    claim = jobs.claim(queue, "w")
    assert jobs.begin_attempt(queue, claim) == "ok"
    assert jobs.wait(queue, claim, "another_investigation_running", 0, refund=True)
    assert state(queue, job_row["id"])["attempts"] == 0  # A refunded attempt is not counted.


def test_failures_queue_one_retry_and_then_stay_visible(queue):
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    claim = jobs.claim(queue, "w")
    assert jobs.begin_attempt(queue, claim) == "ok"
    assert jobs.retry_or_fail(queue, claim, "internal_error", 0) == "queued"
    claim = jobs.claim(queue, "w")
    assert jobs.begin_attempt(queue, claim) == "ok"
    assert jobs.retry_or_fail(queue, claim, "internal_error", 0) == "failed"
    row = state(queue, job_row["id"])
    assert (row["state"], row["last_error"], row["lease_owner"]) == (
        "failed",
        "internal_error",
        None,
    )


def test_a_finished_job_cannot_be_written_again(queue):
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    claim = jobs.claim(queue, "w")
    assert jobs.finish(queue, claim)
    assert not jobs.fail(queue, claim, "late") and not jobs.renew(queue, claim)
    assert state(queue, job_row["id"])["state"] == "done"


def test_scan_jobs_have_no_alert_and_imports_carry_a_payload(queue):
    jobs.enqueue_project_job(queue, "one", "scan", None)
    with pytest.raises(sa.exc.IntegrityError):
        with queue.begin() as connection:  # A scan may not name an alert.
            connection.execute(
                sa.insert(job_table).values(
                    id=uuid4(), kind="scan", project_key="two", finding_id=uuid4(), state="queued"
                )
            )
    with pytest.raises(sa.exc.IntegrityError):
        with queue.begin() as connection:  # An import must carry its report.
            connection.execute(
                sa.insert(job_table).values(
                    id=uuid4(), kind="import", project_key="x", state="queued"
                )
            )


def test_a_job_that_another_worker_is_claiming_is_skipped_and_not_waited_for(queue):
    first, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    second, _ = jobs.enqueue_investigation(queue, "two", add_finding(queue, "two"))
    with queue.begin() as other:  # Another worker's claim, which has not finished yet.
        other.execute(sa.select(job_table).where(job_table.c.id == first["id"]).with_for_update())
        started = time.monotonic()
        claim = jobs.claim(queue, "w")
        assert claim is not None and claim.id == str(second["id"])
        assert time.monotonic() - started < 5
    assert jobs.claim(queue, "w").id == str(first["id"])


def test_many_workers_never_take_the_same_job(queue):
    expected = {str(jobs.enqueue_investigation(queue, "one", add_finding(queue))[0]["id"])
                for _ in range(6)}  # fmt: skip
    taken, lock = [], threading.Lock()

    def drain(owner):
        for _ in range(12):
            if claim := jobs.claim(queue, owner):
                with lock:
                    taken.append(claim.id)

    threads = [threading.Thread(target=drain, args=(f"w{i}",)) for i in range(2)]
    [thread.start() for thread in threads]
    [thread.join(timeout=60) for thread in threads]
    assert len(taken) == 6 and set(taken) == expected


@pytest.mark.parametrize("change", ["fence", "owner"])
def test_the_fence_and_the_owner_each_stop_a_stale_worker(queue, change):
    """Both are checked on every write. A worker that lost and took its own job again has the same
    owner name, so only the fence tells the two runs apart."""
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    claim = jobs.claim(queue, "w")
    old = {"fence": claim.fence - 1} if change == "fence" else {"owner": "other"}
    stale = dataclasses.replace(claim, **old)
    assert not jobs.renew(queue, stale) and not jobs.finish(queue, stale)
    assert not jobs.fail(queue, stale, "late") and not jobs.wait(queue, stale, "late", 0)
    assert jobs.begin_attempt(queue, stale) == "stale"
    with pytest.raises(jobs.StaleJob):
        jobs.retry_or_fail(queue, stale, "late", 0)
    row = state(queue, job_row["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("running", 0, None)


def test_a_worker_that_dies_before_its_attempt_is_counted_cannot_loop(queue, migrated_database):
    """Every lost lease uses up one of the two attempts, whether or not the work had started."""
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    for _ in range(2):
        assert jobs.claim(queue, "w") is not None  # It dies during its first checks.
        expire(migrated_database, job_row["id"])
    assert jobs.claim(queue, "w") is None
    row = state(queue, job_row["id"])
    assert (row["state"], row["attempts"], row["last_error"]) == ("failed", 2, "lease_expired")


def test_a_failure_before_the_attempt_is_counted_cannot_loop(queue):
    job_row, _ = jobs.enqueue_investigation(queue, "one", add_finding(queue))
    outcomes = []
    while (claim := jobs.claim(queue, "w")) and len(outcomes) < 5:
        outcomes.append(jobs.retry_or_fail(queue, claim, "internal_error", 0, counted=False))
    assert outcomes == ["queued", "failed"]
    assert state(queue, job_row["id"])["attempts"] == 2
