"""Optional, aggregate-only telemetry for the scripted demonstration."""

import hmac
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from socketserver import TCPServer
from time import monotonic, time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    disable_created_metrics,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tainttrace.app.cluster import APP, Database
from tainttrace.app.event_log import event
from tainttrace.app.presence import WORKER_PRESENT

KINDS = ("scan", "import", "investigation")
STATES = ("queued", "running", "waiting")
REASONS = ("model_unavailable", "model_capacity", "investigation_busy", "other")
RUN_OUTCOMES = ("done", "failed", "queued", "waiting", "stale", "unrecorded")
ROUTES = (
    "start_session", "list_projects", "queue_scan", "queue_import", "list_jobs", "list_findings",
    "queue_investigation", "read_investigation", "submit_review", "read_job", "health", "unmatched",
)  # fmt: skip
STATUS = ("2xx", "3xx", "4xx", "5xx")
METRICS_PORT = 9100
SECRET = Path("/run/secrets/metrics_token")

# No evidence, identifiers or error values leave PostgreSQL. Group only the active queue.
QUEUE = """
WITH active AS (
    SELECT kind, state,
        CASE WHEN state <> 'waiting' THEN NULL
             WHEN wait_reason IN ('insufficient_memory','memory_unknown') THEN 'model_capacity'
             WHEN wait_reason = 'another_investigation_running' THEN 'investigation_busy'
             WHEN wait_reason IN ('model_server_unavailable','model_missing','model_changed',
                 'real_model_disabled','scripted_model_unavailable') THEN 'model_unavailable'
             ELSE 'other' END AS reason,
        EXTRACT(epoch FROM now() - created_at) AS age,
        EXTRACT(epoch FROM now() - not_before) AS overdue
    FROM tainttrace.jobs WHERE state IN ('queued','running','waiting')
)
SELECT kind, state, reason, count(*), max(age) FILTER (WHERE state = 'waiting'),
       max(overdue) FILTER (WHERE state IN ('queued','waiting') AND overdue >= 0)
FROM active GROUP BY kind, state, reason
"""


@dataclass(frozen=True)
class Snapshot:
    checked: float
    sampled_at: float
    registered: bool
    queue: dict[tuple[str, str], int]
    waiting: dict[tuple[str, str], int]
    oldest_waiting: float
    oldest_due: float


def read_queue(database: Database) -> Snapshot:
    with database.connect(APP) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '1s'")
        presence = connection.execute(WORKER_PRESENT).fetchone()
        rows = connection.execute(QUEUE).fetchall()
    queue = {(kind, state): 0 for kind in KINDS for state in STATES}
    waiting = {(kind, reason): 0 for kind in KINDS for reason in REASONS}
    oldest_waiting = oldest_due = 0.0
    for kind, state, reason, count, age, due in rows:
        if (kind, state) in queue:
            queue[kind, state] += count
        if (kind, reason) in waiting:
            waiting[kind, reason] += count
        oldest_waiting = max(oldest_waiting, float(age or 0))
        oldest_due = max(oldest_due, float(due or 0))
    return Snapshot(monotonic(), time(), bool(presence and presence[0]), queue, waiting,
                    oldest_waiting, oldest_due)  # fmt: skip


class QueueSampler:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.snapshot: Snapshot | None = None
        self.last_success: float | None = None
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                measured = read_queue(self.database)
            except Exception:
                self.snapshot = None
            else:
                self.last_success = measured.sampled_at
                self.snapshot = measured
            self.stop.wait(15)

    def collect(self) -> Iterator[GaugeMetricFamily]:
        current = self.snapshot
        fresh = current is not None and monotonic() - current.checked <= 45
        yield GaugeMetricFamily(
            "tainttrace_database_ready", "Recent successful database sample", value=int(fresh)
        )
        if self.last_success is not None:
            yield GaugeMetricFamily("tainttrace_queue_sample_timestamp_seconds", "Last successful DB sample",
                                    value=self.last_success)  # fmt: skip
        if not fresh or current is None:
            return
        yield GaugeMetricFamily("tainttrace_worker_present", "Worker registered with PostgreSQL",
                                value=int(current.registered))  # fmt: skip
        yield GaugeMetricFamily("tainttrace_oldest_waiting_job_age_seconds", "Age of oldest waiting job",
                                value=current.oldest_waiting)  # fmt: skip
        yield GaugeMetricFamily("tainttrace_oldest_due_job_age_seconds", "Time oldest unclaimed job has been due",
                                value=current.oldest_due)  # fmt: skip
        queue = GaugeMetricFamily("tainttrace_queue_jobs", "Active jobs", labels=["kind", "state"])
        for labels, value in current.queue.items():
            queue.add_metric(list(labels), value)
        yield queue
        waiting = GaugeMetricFamily(
            "tainttrace_waiting_jobs", "Waiting jobs", labels=["kind", "reason"]
        )
        for labels, value in current.waiting.items():
            waiting.add_metric(list(labels), value)
        yield waiting


class Metrics:
    def __init__(self, sampler: QueueSampler | None = None) -> None:
        disable_created_metrics()
        registry = self.registry = CollectorRegistry()
        if sampler is not None:
            registry.register(sampler)
            self.requests = Counter(
                "tainttrace_http_requests",
                "HTTP responses",
                ("route", "status_class"),
                registry=registry,
            )
            self.response_time = Histogram("tainttrace_http_request_duration_seconds", "HTTP response duration",
                                           ("route", "status_class"), buckets=(.005, .025, .1, .5, 2, 10), registry=registry)  # fmt: skip
            for route in ROUTES:
                for status in STATUS:
                    self.requests.labels(route, status)
                    self.response_time.labels(route, status)
        else:
            self.attempts = Counter(
                "tainttrace_job_attempts", "Committed attempt starts", ("kind",), registry=registry
            )
            self.retries = Counter(
                "tainttrace_job_retries", "Committed retries", ("kind", "cause"), registry=registry
            )
            self.outcomes = Counter(
                "tainttrace_job_outcomes",
                "Committed terminal outcomes",
                ("kind", "outcome"),
                registry=registry,
            )
            self.run_time = Histogram("tainttrace_job_run_duration_seconds", "Worker dispatch duration", ("kind", "outcome"),
                                      buckets=(.1, .5, 1, 5, 15, 30, 60, 180, 600), registry=registry)  # fmt: skip
            for kind in KINDS:
                self.attempts.labels(kind)
                for cause in ("error", "lease_expired"):
                    self.retries.labels(kind, cause)
                for outcome in ("done", "failed"):
                    self.outcomes.labels(kind, outcome)
                for outcome in RUN_OUTCOMES:
                    self.run_time.labels(kind, outcome)

    def observe_job(self, metric: str, kind: str, value: str, duration: float) -> None:
        if kind not in KINDS:
            return
        if metric == "attempt":
            self.attempts.labels(kind).inc()
        elif metric == "retry" and value in ("error", "lease_expired"):
            self.retries.labels(kind, value).inc()
        elif metric == "outcome" and value in ("done", "failed"):
            self.outcomes.labels(kind, value).inc()
        elif metric == "run" and value in RUN_OUTCOMES:
            self.run_time.labels(kind, value).observe(duration)

    def observe_request(self, scope: Scope, status: str, duration: float) -> None:
        route = getattr(scope.get("route"), "name", "unmatched")
        label = route if route in ROUTES else "unmatched"
        if status in STATUS:
            self.requests.labels(label, status).inc()
            self.response_time.labels(label, status).observe(duration)


class RequestMetrics:
    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self.app, self.metrics = app, metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started, status = monotonic(), ""

        async def observed(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = f"{message['status'] // 100}xx"
            await send(message)

        try:
            await self.app(scope, receive, observed)
        except Exception:
            status = status or "5xx"
            raise
        finally:
            try:
                self.metrics.observe_request(scope, status, monotonic() - started)
            except Exception:
                pass  # Metrics cannot change the HTTP response or exception behavior.


class MetricsServer(HTTPServer):
    def __init__(self, address: tuple[str, int], token: bytes, registry: CollectorRegistry) -> None:
        self.auth = b"Bearer " + token
        self.registry = registry
        super().__init__(address, MetricsHandler)

    def server_bind(self) -> None:
        # HTTPServer also looks up the name of this address, which could delay the service.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = str(self.server_address[0]), self.server_address[1]

    def handle_error(self, request, client_address) -> None:
        # A client disconnect or malformed request must never echo request data into service logs.
        pass


class MetricsHandler(BaseHTTPRequestHandler):
    timeout = 2
    server: MetricsServer

    def log_message(self, *_: object) -> None:
        pass

    def do_GET(self) -> None:
        supplied = self.headers.get("Authorization", "").encode("latin-1")
        if self.path != "/metrics":
            self.send_error(404)
        elif not hmac.compare_digest(supplied, self.server.auth):
            self.send_error(401)
        else:
            payload = generate_latest(self.server.registry)
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)


@contextmanager
def start_metrics(database: Database | None = None) -> Iterator[Metrics | None]:
    sampler = QueueSampler(database) if database is not None else None
    try:
        ip = IPv4Address(os.environ["TAINTTRACE_METRICS_BIND"])
        if ip.is_unspecified or ip.is_multicast or not ip.is_private:
            raise ValueError("Metrics require a specific private IPv4 binding")
        address = str(ip)
        token = SECRET.read_bytes().strip()
        if len(token) < 32 or not token.isascii() or not token.isalnum():
            raise ValueError("Invalid scrape secret")
        metrics = Metrics(sampler)
        server = MetricsServer((address, METRICS_PORT), token, metrics.registry)
    except Exception as error:
        event("metrics_unavailable", level=logging.WARNING, error=error)
        yield None
        return
    with server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if sampler is not None:
            threading.Thread(target=sampler.run, daemon=True).start()
        try:
            yield metrics
        finally:
            if sampler is not None:
                sampler.stop.set()
            server.shutdown()
