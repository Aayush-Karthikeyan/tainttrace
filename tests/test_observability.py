"""The optional metrics: what is counted, what is never shown, and what happens when they fail."""

import configparser
import json
import re
import socket
import sys
import threading
from dataclasses import replace
from http.client import HTTPConnection
from ipaddress import ip_address, ip_network
from pathlib import Path
from time import monotonic, sleep, time
from types import SimpleNamespace

import pytest
import yaml
from app_support import API, HOST, TOKEN, WRITE, config_for, login, project_with_alert
from fastapi.testclient import TestClient
from prometheus_client import generate_latest
from prometheus_client.parser import text_string_to_metric_families

from tainttrace.app import cli, jobs
from tainttrace.app import metrics as telemetry
from tainttrace.app import worker as worker_module
from tainttrace.app.api import create_app
from tainttrace.app.cluster import ADMIN, APP
from tainttrace.app.event_log import EventFormatter
from tainttrace.app.metrics import (
    KINDS,
    REASONS,
    ROUTES,
    RUN_OUTCOMES,
    STATES,
    STATUS,
    Metrics,
    MetricsServer,
    QueueSampler,
    RequestMetrics,
    Snapshot,
)
from tainttrace.app.presence import register_worker
from tainttrace.app.schema import engine_for
from tainttrace.runtime import SETTING

ROOT = Path(__file__).resolve().parents[1]
PROVISIONING = ROOT / "containers/observability"


def settings(path):
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


ALERTS = settings("containers/observability/alerts.yml")["groups"][0]["rules"]
DASHBOARD = json.loads((PROVISIONING / "dashboard.json").read_text(encoding="utf-8"))


def samples(metrics):
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(generate_latest(metrics.registry).decode())
        for sample in family.samples
    }


def point(metrics, name, **labels):
    return samples(metrics)[("tainttrace_" + name, tuple(sorted(labels.items())))]


def both_services():
    """The metrics of the API and the worker right after a start, with one complete queue sample."""
    sampler = QueueSampler(None)
    queue = {(kind, state): 0 for kind in KINDS for state in STATES}
    waiting = {(kind, reason): 0 for kind in KINDS for reason in REASONS}
    sampler.snapshot = Snapshot(monotonic(), time(), True, queue, waiting, 0, 0)
    sampler.last_success = time()
    return Metrics(sampler), Metrics()


@pytest.fixture
def listener(tmp_path, monkeypatch):
    """The address and the secret file that the overlay gives to one service."""
    secret = tmp_path / "metrics_token"
    secret.write_text("ab12" * 16 + "\n", encoding="ascii")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(telemetry, "SECRET", secret)
    monkeypatch.setattr(telemetry, "METRICS_PORT", port)
    monkeypatch.setenv("TAINTTRACE_METRICS_BIND", "127.0.0.1")

    def scrape():
        client = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            token = secret.read_text(encoding="ascii").strip()
            client.request("GET", "/metrics", headers={"Authorization": f"Bearer {token}"})
            response = client.getresponse()
            assert response.status == 200
            return response.read().decode()
        finally:
            client.close()

    return SimpleNamespace(secret=secret, scrape=scrape)


@pytest.fixture
def container_service(monkeypatch, listener):
    """Settings of a container service. The database and the project list come from the test."""
    monkeypatch.setenv(SETTING, "container")
    monkeypatch.delenv("TAINTTRACE_MANAGED", raising=False)
    monkeypatch.setattr(cli, "_load", lambda path: config_for())
    monkeypatch.setattr(cli, "_check_database", lambda database: None)
    monkeypatch.setattr(cli, "_write_token", lambda token: None)
    return listener


# What is counted and shown


def test_authenticated_scrape_rejects_unknown_paths_and_never_echoes_credentials():
    metrics = Metrics()
    token = b"privateTokenMarker01234567890123456789"
    with MetricsServer(("127.0.0.1", 0), token, metrics.registry) as server:
        runner = threading.Thread(target=server.serve_forever, daemon=True)
        runner.start()
        try:
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            for path, headers, status in (
                ("/metrics", {}, 401),
                ("/metrics", {"Authorization": "Bearer foreignTokenMarker"}, 401),
                ("/other", {"Authorization": f"Bearer {token.decode()}"}, 404),
                ("/metrics", {"Authorization": f"Bearer {token.decode()}"}, 200),
            ):
                client.request("GET", path, headers=headers)
                response = client.getresponse()
                body = response.read()
                assert response.status == status
                assert token not in body and b"foreignTokenMarker" not in body
                assert (b"tainttrace_job_attempts_total" in body) == (status == 200)
            client.close()
        finally:
            server.shutdown()
            runner.join(5)
    assert not runner.is_alive()


def test_metric_names_and_labels_use_only_the_fixed_allowlists():
    api, worker = both_services()
    worker.observe_job("outcome", "private-project-path", "done", 0)
    worker.observe_job("outcome", "investigation", "private-reason", 0)
    worker.observe_job("private-metric", "scan", "done", 0)
    api.observe_request({"route": "private-raw-path"}, "4xx", 0.1)
    api.observe_request({"route": SimpleNamespace(name="private-new-route")}, "2xx", 0.1)
    names = {
        "http_requests", "http_request_duration_seconds", "job_attempts", "job_outcomes",
        "job_retries", "job_run_duration_seconds", "database_ready", "worker_present",
        "queue_sample_timestamp_seconds", "queue_jobs", "waiting_jobs",
        "oldest_waiting_job_age_seconds", "oldest_due_job_age_seconds",
    }  # fmt: skip
    allowed = {
        "kind": KINDS, "state": STATES, "reason": REASONS, "route": ROUTES, "status_class": STATUS,
        "cause": ("error", "lease_expired"), "outcome": RUN_OUTCOMES,
    }  # fmt: skip
    limits = settings("containers/observability/prometheus.yml")["scrape_configs"]
    seen, total = set(), 0
    for metrics, limit in zip((api, worker), limits, strict=True):
        payload = generate_latest(metrics.registry).decode()
        assert "private-" not in payload
        assert limit["body_size_limit"] == "1MB" and len(payload) < 1_000_000
        series = 0
        for metric in text_string_to_metric_families(payload):
            seen.add(metric.name.removeprefix("tainttrace_"))
            for sample in metric.samples:
                series += 1
                for key, value in sample.labels.items():
                    assert key == "le" or value in allowed[key]
        assert 0 < series <= limit["sample_limit"]
        total += series
    assert seen == names and total <= 1000


def test_a_new_process_shows_every_counter_at_zero():
    """Prometheus then sees a first event as an increase, and a restart as a counter reset."""
    for metrics in both_services():
        events = [value for (name, _), value in samples(metrics).items()
                  if name.endswith(("_total", "_count", "_bucket"))]  # fmt: skip
        assert events and set(events) == {0}


def test_an_old_queue_sample_is_never_shown_as_current():
    api, _ = both_services()
    sampler = next(iter(api.registry._collector_to_names))
    sampler.snapshot = replace(sampler.snapshot, checked=monotonic() - 46)
    assert point(api, "database_ready") == 0
    assert point(api, "queue_sample_timestamp_seconds") == sampler.last_success
    assert not {"tainttrace_queue_jobs", "tainttrace_worker_present"} & {k for k, _ in samples(api)}


def test_dashboard_and_alerts_use_every_metric_and_no_unknown_name():
    exposed = [key for metrics in both_services() for key in samples(metrics)]
    targets = [target for panel in DASHBOARD["panels"] for target in panel["targets"]]
    used = set()
    for query in [target["expr"] for target in targets] + [rule["expr"] for rule in ALERTS]:
        found = set(re.findall(r"tainttrace_\w+", query))
        assert found <= {name for name, _ in exposed}, query
        used |= found
        labels = {pair for name, pairs in exposed if name in found for pair in pairs}
        labels |= {("job", "api"), ("job", "worker")}
        assert set(re.findall(r'(\w+)="([^"]*)"', query)) <= labels, query
        groups = {
            name for part in re.findall(r"by \(([\w,]+)\)", query) for name in part.split(",")
        }
        assert groups <= {name for name, _ in labels}, query

    def families(names):
        return {re.sub(r"_(bucket|count|sum|total)$", "", name) for name in names}

    assert families(used) == families(name for name, _ in exposed)
    # A legend can show label values only. All of them are fixed words, as tested above.
    shown = {
        name for target in targets for name in re.findall(r"{{(\w+)}}", target["legendFormat"])
    }
    known = {name for _, pairs in exposed for name, _ in pairs}
    assert shown <= known | {"job", "alertname", "alertstate"}


def test_every_alert_has_a_rule_test_for_firing_and_for_silence():
    """promtool runs these tests. Here only their completeness is checked."""
    tests = settings("containers/observability/alerts.test.yml")
    assert tests["rule_files"] == ["alerts.yml"]
    texts = {rule["alert"]: rule["annotations"] for rule in ALERTS}
    assert not any("{{" in text for annotations in texts.values() for text in annotations.values())
    cases = [case for group in tests["tests"] for case in group["alert_rule_test"]]
    assert {(case["alertname"], bool(case["exp_alerts"])) for case in cases} == {
        (name, firing) for name in texts for firing in (True, False)
    }
    for case in cases:
        assert all(a["exp_annotations"] == texts[case["alertname"]] for a in case["exp_alerts"])


def test_api_metrics_count_template_names_and_leave_the_openapi_contract_intact(migrated_database):
    metrics = Metrics(QueueSampler(migrated_database))
    app = create_app(config_for(), migrated_database, token=TOKEN)
    before = app.openapi()
    # A new route needs an entry in the list. Until then it is counted as "unmatched".
    assert {route.name for route in app.routes} | {"unmatched"} == set(ROUTES)
    app.add_middleware(RequestMetrics, metrics=metrics)
    with TestClient(app, base_url=HOST) as client:
        assert (
            client.post(f"{API}/session", json={"token": TOKEN}, headers=WRITE).status_code == 200
        )
        assert client.get(f"{API}/projects/secret-project/jobs?private=SQL").status_code == 404
        assert point(metrics, "http_requests_total", route="list_jobs", status_class="4xx") == 1
        assert client.get("/miss/private-path").status_code == 404
        assert point(metrics, "http_requests_total", route="unmatched", status_class="4xx") == 1
    assert app.openapi() == before
    assert b"secret-project" not in generate_latest(metrics.registry)
    app.state.engine.dispose()


def test_answers_are_equal_without_metrics_with_them_and_when_they_fail(
    migrated_database, tmp_path
):
    project, *_ = project_with_alert(tmp_path)

    class Broken(Metrics):
        def observe_request(self, *_):
            raise RuntimeError("private-metrics-failure")

    answers = []
    for kind in (None, Metrics, Broken):
        app = create_app(config_for(project), migrated_database, token=TOKEN)
        if kind is not None:
            app.add_middleware(RequestMetrics, metrics=kind(QueueSampler(migrated_database)))
        try:
            with TestClient(app, base_url=HOST) as client:
                jobs_path = f"{API}/projects/{project.key}/jobs"
                found = [client.get(jobs_path), client.get(jobs_path, headers={"host": "other"})]
                login(client)
                found += [client.get(path) for path in (f"{API}/projects", jobs_path, "/missing")]
                found.append(client.post(f"{API}/projects/{project.key}/scans"))
                answers.append([
                    (r.status_code, [h for h in r.headers.items() if h[0] != "set-cookie"], r.content)
                    for r in found
                ])  # fmt: skip
        finally:
            app.state.engine.dispose()
    assert answers[0] == answers[1] == answers[2]
    assert {200, 401, 404} < {status for status, *_ in answers[0]}


def test_api_fault_and_recovery_count_responses_without_exception_text(
    migrated_database, tmp_path, monkeypatch
):
    project, *_ = project_with_alert(tmp_path)
    metrics = Metrics(QueueSampler(migrated_database))
    app = create_app(config_for(project), migrated_database, token=TOKEN)
    app.add_middleware(RequestMetrics, metrics=metrics)

    def broken(*args, **kwargs):
        raise RuntimeError("private-injected-failure")

    try:
        with TestClient(app, base_url=HOST, raise_server_exceptions=False) as client:
            login(client)
            path = f"{API}/projects/{project.key}/scans"
            with monkeypatch.context() as fixture:
                fixture.setattr(jobs, "enqueue_project_job", broken)
                for _ in range(3):
                    assert client.post(path, headers=WRITE).status_code == 500
            assert client.post(path, headers=WRITE).status_code == 202
        assert point(metrics, "http_requests_total", route="queue_scan", status_class="5xx") == 3
        assert point(metrics, "http_requests_total", route="queue_scan", status_class="2xx") == 1
        assert b"private-injected-failure" not in generate_latest(metrics.registry)
    finally:
        app.state.engine.dispose()


def test_worker_counters_distinguish_wait_retry_commit_and_expired_lease(migrated_database):
    worker = Metrics()
    engine = engine_for(migrated_database, APP)
    token = jobs.observer.set(worker.observe_job)
    try:
        jobs.enqueue_project_job(engine, "fixture", "scan", None)
        first = jobs.claim(engine, "synthetic-worker", lease=-1)
        assert first is not None
        assert jobs.wait(engine, first, "insufficient_memory", 0)
        second = jobs.claim(engine, "synthetic-worker", lease=-1)
        assert second is not None
        assert point(worker, "job_retries_total", kind="scan", cause="lease_expired") == 0
        assert jobs.begin_attempt(engine, second) == "ok"
        assert jobs.retry_or_fail(engine, second, "scan_failed", 0) == "queued"
        third = jobs.claim(engine, "synthetic-worker")
        assert third is not None
        assert jobs.begin_attempt(engine, third) == "ok"
        assert jobs.finish(engine, third)
        jobs.enqueue_project_job(engine, "fixture", "scan", None)
        expired = jobs.claim(engine, "synthetic-worker", lease=-1)
        assert expired is not None
        resumed = jobs.claim(engine, "synthetic-successor")
        assert resumed is not None
        assert not jobs.finish(engine, expired)

        # An observer failure after commit leaves the durable terminal state intact.
        def broken(*args):
            raise RuntimeError("private-error-marker")

        failure = jobs.observer.set(broken)
        try:
            assert jobs.finish(engine, resumed)
        finally:
            jobs.observer.reset(failure)
        jobs.enqueue_project_job(engine, "fixture", "scan", None)
        final = jobs.claim(engine, "synthetic-worker")
        assert final is not None and jobs.fail(engine, final, "scan_failed")
        assert point(worker, "job_attempts_total", kind="scan") == 2
        assert point(worker, "job_retries_total", kind="scan", cause="error") == 1
        assert point(worker, "job_retries_total", kind="scan", cause="lease_expired") == 1
        assert point(worker, "job_outcomes_total", kind="scan", outcome="failed") == 1
        assert point(worker, "job_outcomes_total", kind="scan", outcome="done") == 1
        assert b"private-error-marker" not in generate_latest(worker.registry)
    finally:
        jobs.observer.reset(token)
        engine.dispose()


def test_real_database_outage_omits_queue_gauges_and_recovers(migrated_database):
    from tainttrace.app.metrics import read_queue

    sampler = QueueSampler(migrated_database)
    metrics = Metrics(sampler)
    with migrated_database.connect(APP, autocommit=True) as connection:
        register_worker(connection)
        sampler.snapshot = read_queue(migrated_database)
        assert point(metrics, "database_ready") == 1
        assert point(metrics, "worker_present") == 1
        assert point(metrics, "queue_jobs", kind="scan", state="queued") == 0
    with migrated_database.connect(ADMIN, autocommit=True) as connection:
        name = migrated_database.name
        connection.execute(f'ALTER DATABASE "{name}" CONNECTION LIMIT 0')
        try:
            # The API role is denied new connections. Run one sampling cycle to the failed state.
            class OneCycle:
                stopped = False

                def is_set(self):
                    return self.stopped

                def wait(self, seconds):
                    self.stopped = True

            sampler.stop = OneCycle()
            sampler.run()
            assert point(metrics, "database_ready") == 0
            assert b"tainttrace_queue_jobs" not in generate_latest(metrics.registry)
        finally:
            connection.execute(f'ALTER DATABASE "{name}" CONNECTION LIMIT -1')
    sampler.snapshot = read_queue(migrated_database)
    assert point(metrics, "database_ready") == 1
    assert point(metrics, "worker_present") == 0


# How the services start their metrics


def test_a_listener_ends_with_its_service_and_looks_up_no_name(listener, monkeypatch):
    def lookup(*_):
        raise AssertionError("A name was looked up, which can delay the start of a service.")

    monkeypatch.setattr(socket, "getfqdn", lookup)
    with telemetry.start_metrics() as metrics:
        assert metrics is not None
        assert "tainttrace_job_attempts_total" in listener.scrape()
    with pytest.raises(OSError):
        listener.scrape()


@pytest.mark.parametrize(
    ("bind", "secret"),
    [
        ("0.0.0.0", "kept"),
        ("8.8.8.8", "kept"),
        ("not-an-address", "kept"),
        ("10.255.255.254", "kept"),  # A private address that this computer does not have.
        ("127.0.0.1", None),
        ("127.0.0.1", ""),
        ("127.0.0.1", "tooShort123"),
        ("127.0.0.1", "secret-with-other-characters-0123456789"),
    ],
)
def test_a_failed_start_of_the_metrics_never_stops_the_service(
    listener, monkeypatch, caplog, bind, secret
):
    monkeypatch.setenv("TAINTTRACE_METRICS_BIND", bind)
    if secret is None:
        listener.secret.unlink()
    elif secret != "kept":
        listener.secret.write_text(secret, encoding="ascii")
    with caplog.at_level("WARNING", logger="tainttrace.events"):
        with telemetry.start_metrics() as metrics:
            assert metrics is None  # The body of the service runs all the same.
    (record,) = caplog.records
    line = EventFormatter("api", json_lines=True).format(record)
    assert json.loads(line)["event"] == "metrics_unavailable"
    assert not secret or secret == "kept" or secret not in line


def test_a_missing_metrics_package_never_stops_the_service(container_service, monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "tainttrace.app.metrics", None)
    with caplog.at_level("WARNING", logger="tainttrace.events"):
        with cli._service_metrics() as metrics:
            assert metrics is None
    assert [record.event_fields["event"] for record in caplog.records] == ["metrics_unavailable"]


@pytest.mark.parametrize(("runtime", "overlay"), [("native", True), ("container", False)])
def test_without_the_overlay_no_service_opens_a_listener(
    container_service, monkeypatch, runtime, overlay
):
    def forbidden(*_):
        raise AssertionError("The metrics were started.")

    monkeypatch.setattr(telemetry, "start_metrics", forbidden)
    monkeypatch.setenv(SETTING, runtime)
    if not overlay:
        monkeypatch.delenv("TAINTTRACE_METRICS_BIND")
    with cli._service_metrics() as metrics:
        assert metrics is None


def test_the_api_answers_only_on_its_named_addresses_and_counts_requests(
    container_service, migrated_database, monkeypatch
):
    import uvicorn

    monkeypatch.setenv("TAINTTRACE_HTTP_BINDS", "127.0.0.7,127.0.0.8")
    monkeypatch.setattr(cli, "current_database", lambda: migrated_database)
    run, seen = uvicorn.Server.run, []

    def ask(address):
        client = HTTPConnection(address, 8000, timeout=5)
        try:
            client.request("GET", f"{API}/health", headers={"Host": "127.0.0.1:8000"})
            return client.getresponse().status
        finally:
            client.close()

    def visited(server, sockets=None):
        runner = threading.Thread(target=run, args=(server, sockets))
        runner.start()
        try:
            until = monotonic() + 20
            while not server.started and monotonic() < until:
                sleep(0.05)
            seen.extend([ask("127.0.0.7"), ask("127.0.0.8")])
            with pytest.raises(OSError):
                ask("127.0.0.9")
            seen.append(container_service.scrape())
        finally:
            server.should_exit = True
            runner.join(20)

    monkeypatch.setattr(uvicorn.Server, "run", visited)
    assert cli.serve(Path("unused")) == 0
    assert seen[:2] == [401, 401]
    assert 'tainttrace_http_requests_total{route="health",status_class="4xx"} 2.0' in seen[2]


def test_the_worker_counts_its_jobs_only_while_it_runs(container_service, monkeypatch):
    seen = []

    class OneJob:
        def __init__(self, *_, **__):
            pass

        def run_forever(self, stop):
            jobs.observe("attempt", "scan")
            seen.append(container_service.scrape())

        def close(self):
            seen.append("closed")

    monkeypatch.setattr(worker_module, "Worker", OneJob)
    monkeypatch.setattr(cli, "current_database", lambda: None)
    assert cli.work(Path("unused")) == 0
    assert 'tainttrace_job_attempts_total{kind="scan"} 1.0' in seen[0] and seen[1:] == ["closed"]
    assert jobs.observer.get() is None


# The optional Compose file


def test_the_overlay_changes_only_the_api_and_the_worker_of_the_demonstration():
    base, overlay = settings("compose.yaml"), settings("compose.observability.yaml")
    services = overlay["services"]
    assert set(services) - set(base["services"]) == {"prometheus", "grafana", "grafana-door"}
    for name in set(services) & set(base["services"]):
        assert name in ("api", "worker")
        assert set(services[name]) == {"environment", "networks", "secrets"}
    for service in base["services"].values():
        assert not any(name.startswith("TAINTTRACE_") for name in service.get("environment", {}))

    # On the scrape network only the metrics listener answers. The API stays where it was.
    api = services["api"]
    addresses = {name: value["ipv4_address"] for name, value in api["networks"].items()}
    scrape = addresses.pop("metrics-scrape")
    assert set(addresses) == set(base["services"]["api"]["networks"])
    binds = api["environment"]["TAINTTRACE_HTTP_BINDS"].split(",")
    assert binds == ["127.0.0.1", *addresses.values()]
    assert api["environment"]["TAINTTRACE_METRICS_BIND"] == scrape
    worker = services["worker"]
    assert worker["environment"] == {
        "TAINTTRACE_METRICS_BIND": worker["networks"]["metrics-scrape"]["ipv4_address"]
    }

    # Docker gives its own addresses from the second half of each network, so none is used twice.
    fixed = [(network, value["ipv4_address"]) for service in services.values()
             if isinstance(service["networks"], dict)
             for network, value in service["networks"].items()]  # fmt: skip
    assert len({address for _, address in fixed}) == len(fixed)
    for network, address in fixed:
        (pool,) = overlay["networks"][network]["ipam"]["config"]
        assert ip_address(address) in ip_network(pool["subnet"])
        assert ip_address(address) not in ip_network(pool["ip_range"])


def test_the_monitoring_services_are_limited_pinned_and_closed():
    overlay = settings("compose.observability.yaml")
    services = overlay["services"]
    ports = {name: service["ports"] for name, service in services.items() if "ports" in service}
    assert ports == {"grafana-door": ["127.0.0.1:3001:3000"]}
    assert {name: sorted(services[name]["networks"]) for name in services} == {
        "api": ["app", "data", "metrics-scrape", "model"],
        "worker": ["metrics-scrape"],
        "prometheus": ["metrics-query", "metrics-scrape"],
        "grafana": ["metrics-query", "metrics-ui"],
        "grafana-door": ["metrics-edge", "metrics-ui"],
    }
    isolated = {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
    for name in ("metrics-scrape", "metrics-query", "metrics-ui"):
        network = overlay["networks"][name]
        assert network["internal"] is True and network["driver_opts"] == isolated
    # Each image owns its data folder as this user. Another user could not write there.
    users = {"prometheus": "65532:65532", "grafana": "472:472", "grafana-door": "10001:10001"}
    for name, user in users.items():
        service = services[name]
        assert service["user"] == user and service["profiles"] == ["observability"]
        assert service["pull_policy"] == "never" and service["pids_limit"] <= 128
        assert service["read_only"] and service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert re.fullmatch(r"\d+m", service["mem_limit"]) and service["cpus"] <= 0.5
        assert name == "grafana-door" or re.search(r"@sha256:[0-9a-f]{64}$", service["image"])
    received = {name: [s if isinstance(s, str) else s["source"] for s in service.get("secrets", [])]
                for name, service in services.items()}  # fmt: skip
    assert received == {
        "api": ["api_metrics_token"],
        "worker": ["worker_metrics_token"],
        "prometheus": ["api_metrics_token", "worker_metrics_token"],
        "grafana": ["grafana_admin_password"],
        "grafana-door": [],
    }


def test_prometheus_and_grafana_use_only_local_sources_and_no_unneeded_function():
    prometheus = settings("containers/observability/prometheus.yml")
    assert prometheus["storage"]["tsdb"]["retention"] == {"time": "7d", "size": "256MB"}
    for target in prometheus["scrape_configs"]:
        assert target["authorization"]["credentials_file"].startswith("/run/secrets/")
        assert target["static_configs"] == [{"targets": [f"{target['job_name']}-metrics:9100"]}]
    command = settings("compose.observability.yaml")["services"]["prometheus"]["command"]
    assert not any(word.startswith("--web.enable") for word in command)

    grafana = configparser.ConfigParser(interpolation=None)
    grafana.read(PROVISIONING / "grafana.ini", encoding="utf-8")
    password = grafana["security"]["admin_password"]
    assert password == "$__file{/run/secrets/grafana_admin_password}"
    for section in ("auth.anonymous", "snapshots", "public_dashboards", "expressions", "metrics",
                    "unified_alerting"):  # fmt: skip
        assert grafana[section]["enabled"] == "false", section
    assert grafana["feature_toggles"]["sqlExpressions"] == "false"
    assert (
        grafana["users"]["allow_sign_up"] == grafana["plugins"]["plugin_admin_enabled"] == "false"
    )
    assert grafana["plugins"]["preinstall_disabled"] == "true"
    assert set(grafana["analytics"].values()) == {"false"}
    (source,) = settings("containers/observability/datasource.yml")["datasources"]
    assert (source["type"], source["url"]) == ("prometheus", "http://prometheus:9090")

    assert len(DASHBOARD["panels"]) == 10 and not DASHBOARD["editable"]
    for panel in DASHBOARD["panels"]:
        assert panel["fieldConfig"]["defaults"]["noValue"] == "Unavailable"
        assert panel["datasource"] == {"type": "prometheus", "uid": source["uid"]}
    assert {rule["alert"] for rule in ALERTS} == {
        "ApiScrapeDown", "WorkerUnavailable", "DatabaseUnavailable", "QueueStalled",
        "ApiServerErrors",
    }  # fmt: skip
