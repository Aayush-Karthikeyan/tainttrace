"""Checks of compose.yaml and of its Windows commands. They need no Docker."""

import importlib.util
import json
import re
from dataclasses import replace
from ipaddress import ip_address, ip_network
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "compose.yaml").read_text(encoding="utf-8")
FILE = yaml.safe_load(TEXT)
SERVICES = FILE["services"]
spec = importlib.util.spec_from_file_location("compose", ROOT / "scripts/compose.py")
compose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compose)


def names(value):
    return sorted(value)


# compose.yaml


def test_only_the_door_publishes_a_port_and_only_on_this_computer():
    ports = {name: service.get("ports") for name, service in SERVICES.items()}
    assert ports.pop("door") == ["127.0.0.1:3000:3000"]
    assert set(ports.values()) == {None}


def test_the_networks_allow_only_the_needed_connections():
    networks = FILE["networks"]
    assert {name for name, value in networks.items() if not value.get("internal")} == {"edge"}
    (edge,) = networks["edge"]["ipam"]["config"]
    # On native Linux the host would own an address on an internal network and could be reached there.
    isolated = {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
    closed = [value for name, value in networks.items() if name != "edge"]
    assert closed == [{"internal": True, "driver_opts": isolated}] * 4
    # The door gets a default route to an address that no machine has.
    dead_end = ip_address(edge["aux_addresses"]["DefaultGatewayIPv4"])
    assert dead_end in ip_network(edge["subnet"]) and str(dead_end) != edge["gateway"]
    assert SERVICES["door"]["dns"] == ["127.0.0.1"]
    assert {name: names(service["networks"]) for name, service in SERVICES.items()} == {
        "db": ["data"],
        "migrate": ["data"],
        "scripted-model": ["model"],
        "api": ["app", "data", "model"],
        "worker": ["data", "model"],
        "web": ["app", "front"],
        "door": ["edge", "front"],
    }


def test_the_door_runs_only_the_relay_and_receives_nothing_else():
    service = SERVICES["door"]
    assert service["entrypoint"] == ["python", "-I", "/etc/tainttrace/door.py"]
    assert service["configs"] == [{"source": "door", "target": "/etc/tainttrace/door.py"}]
    assert FILE["configs"]["door"] == {"file": "./containers/door.py"}
    assert not {"command", "environment", "secrets", "volumes", "build"} & service.keys()


def test_every_service_is_limited_and_never_downloads():
    for name, service in SERVICES.items():
        assert service["read_only"] is True and service["cap_drop"] == ["ALL"], name
        assert service["security_opt"] == ["no-new-privileges:true"], name
        assert service["pull_policy"] == "never" and service["pids_limit"] <= 128, name
        assert re.fullmatch(r"\d+m", service["mem_limit"]) and service["cpus"] <= 2, name
        assert service["user"] == ("postgres" if name == "db" else "10001:10001")
        assert service["restart"] == ("no" if name == "migrate" else "on-failure:5")
        assert name == "db" or service["init"] is True
        assert all("size=" in entry for entry in service["tmpfs"])
        unsafe = {"privileged", "cap_add", "devices", "network_mode", "pid", "ipc", "extra_hosts"}
        assert not unsafe & service.keys(), name


def test_each_service_receives_only_its_own_passwords_and_only_as_files():
    everything = ["db_admin_password", "db_app_password", "db_owner_password"]
    assert {name: names(service.get("secrets", [])) for name, service in SERVICES.items()} == {
        "db": ["db_admin_password"],
        "migrate": everything,
        "scripted-model": [],
        "api": ["db_app_password"],
        "worker": ["db_app_password"],
        "web": [],
        "door": [],
    }
    assert names(FILE["secrets"]) == everything
    for secret in FILE["secrets"].values():
        assert names(secret) == ["file"] and secret["file"].startswith("${TAINTTRACE_COMPOSE_HOME")
    for service in SERVICES.values():
        for name, value in service.get("environment", {}).items():
            assert "PASSWORD" not in name or (name, value) == (
                "POSTGRES_PASSWORD_FILE",
                "/run/secrets/db_admin_password",
            )


def test_only_authorized_fixtures_are_mounted_and_only_for_reading():
    projects = json.loads((ROOT / "containers/projects.json").read_text(encoding="utf-8"))
    for name, service in SERVICES.items():
        volumes = service.get("volumes", [])
        if name == "db":
            assert volumes == ["database:/var/lib/postgresql/data"]
            continue
        assert bool(volumes) == (name in ("api", "worker"))
        assert all(item["read_only"] is True for item in volumes)
        assert all(item["bind"] == {"create_host_path": False} for item in volumes)
        mounted = {item["target"]: item["source"] for item in volumes}
        # Every project is one mount, and every file that is not Java is covered by the project list.
        covers = {target for target, source in mounted.items() if source.endswith("/projects.json")}
        folders = mounted.keys() - covers
        assert not volumes or folders == {item["path"] for item in projects["projects"].values()}
        others = set()
        for target in folders:
            assert mounted[target].startswith("./tests/fixtures/")
            folder = ROOT / mounted[target]
            files = [file for file in folder.rglob("*") if file.is_file()]
            assert any(file.suffix == ".java" for file in files)
            names_inside = (file.relative_to(folder) for file in files if file.suffix != ".java")
            others |= {f"{target}/{name.as_posix()}" for name in names_inside}
        assert others == covers
    assert list(FILE["volumes"]) == ["database"]


def test_the_services_start_in_a_fixed_order():
    order = {
        name: {other: how["condition"] for other, how in service.get("depends_on", {}).items()}
        for name, service in SERVICES.items()
    }
    healthy = "service_healthy"
    assert order == {
        "db": {},
        "migrate": {"db": healthy},
        "scripted-model": {},
        "api": {"db": healthy, "migrate": "service_completed_successfully"},
        "worker": {"api": healthy, "scripted-model": healthy},
        "web": {"api": healthy},
        "door": {"web": healthy},
    }
    assert {name for name in SERVICES if "healthcheck" not in SERVICES[name]} == {"migrate"}


def test_the_programs_report_readiness_and_only_an_ended_program_is_started_again():
    """The checks exist, and an answer "not ready" cannot restart a service that works."""
    pytest.importorskip("psycopg", reason="The database packages are not installed.")
    from tainttrace.app import health

    asked = {name: service["healthcheck"]["test"] for name, service in SERVICES.items()
             if "tainttrace.app.health" in service.get("healthcheck", {}).get("test", [])}  # fmt: skip
    program = ["CMD", "python", "-m", "tainttrace.app.health", "ready"]
    assert asked == {
        "api": [*program, "api"], "worker": [*program, "worker"], "scripted-model": [*program, "model"],
    }  # fmt: skip
    assert {tuple(test[4:]) for test in asked.values()} < set(health.CHECKS)
    assert {service["restart"] for service in SERVICES.values()} == {"on-failure:5", "no"}


def test_the_database_uses_the_checked_image_and_the_real_model_is_not_named():
    base = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert f"FROM {SERVICES['db']['image']} AS postgres" in base
    assert not re.search(r"ollama|11434|host\.docker\.internal|gpt-oss", TEXT, re.I)


# scripts/compose.py


class Docker:
    """Records every command and answers the questions of the script."""

    def __init__(self, **state):
        self.calls, self.environments = [], []
        self.running = state.get("running", "")
        self.volumes = state.get("volumes", "")
        self.missing = state.get("missing", ())
        self.version = state.get("version", "29.10.2")
        self.images = state.get("images", "tainttrace-api:local\ntainttrace-web:local\n")
        self.ids = state.get("ids", {})
        self.token = state.get("token", "t" * 43)
        self.networks = state.get("networks", "{}")

    def __call__(self, *words, env=None, **_):
        self.calls.append(words)
        self.environments.append(env)
        if words[:2] == ("compose", "version"):
            return "v5.8.1\n"
        if words[0] == "version":
            return f"linux {self.version}\n"
        if words[:2] == ("volume", "ls"):
            return self.volumes
        if words[:2] == ("image", "inspect"):
            if words[-1] in self.missing:
                raise compose.ComposeProblem("No such image")
            return self.ids.get(words[-1], "sha256:present")
        if "--images" in words:
            return self.images
        if words[0] == "inspect":
            return self.networks
        if "exec" in words:
            return self.token
        if "json" in words:
            return ""
        return self.running if "ps" in words else ""

    def actions(self):
        """The Compose commands without the fixed options."""
        calls = [words for words in self.calls if words[0] == "compose" and "--file" in words]
        return [words[words.index("--project-name") + 2 :] for words in calls]


@pytest.fixture
def use(monkeypatch, tmp_path):
    monkeypatch.setattr(compose, "port_is_free", lambda port: True)

    def make(**state):
        docker = Docker(**state)
        monkeypatch.setattr(compose, "docker", docker)
        return docker, compose.Demonstration("tainttrace-test", tmp_path / "home")

    return make


def passwords(demonstration):
    return {file.name: file.read_text() for file in (demonstration.home / "secrets").iterdir()}


def test_random_passwords_are_created_once(use):
    _, demonstration = use()
    demonstration.prepare_secrets()
    first = passwords(demonstration)
    assert names(first) == names(compose.SECRETS) and len(set(first.values())) == 3
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{43}", value) for value in first.values())
    demonstration.prepare_secrets()
    assert passwords(demonstration) == first


def test_logs_render_app_events_and_keep_other_service_formats(monkeypatch, capsys):
    demonstration = compose.Demonstration("tainttrace-check")
    row = dict(time="2026-12-30T12:00:00.000+00:00", level="INFO", service="api",
               event="api_configured", outcome="scripted")  # fmt: skip
    output = f"api-1 | {json.dumps(row)}\ndb-1 | ready\nworker-1 | PRIVATE_LEGACY_LINE\n"
    monkeypatch.setattr(compose, "docker", lambda *words, **options: output)
    demonstration.logs(None)
    assert capsys.readouterr().out.splitlines() == [
        "2026-12-30T12:00:00.000+00:00 INFO api api_configured outcome=scripted",
        "db-1 | ready",
        "worker: unrecognized application log record",
    ]


@pytest.mark.parametrize("lost", ["one", "all"])
def test_lost_passwords_are_never_replaced_while_the_database_exists(use, lost):
    _, demonstration = use(volumes="tainttrace-test_database\n")
    folder = demonstration.home / "secrets"
    if lost == "one":
        folder.mkdir(parents=True)
        for name in compose.SECRETS[1:]:
            (folder / name).write_text("kept")
    with pytest.raises(compose.ComposeProblem, match="Nothing was changed"):
        demonstration.prepare_secrets()
    assert not folder.exists() or set(passwords(demonstration).values()) == {"kept"}


def test_another_program_on_the_port_stops_the_start_before_anything_happens(use, monkeypatch):
    docker, demonstration = use()
    monkeypatch.setattr(compose, "port_is_free", lambda port: False)
    with pytest.raises(compose.ComposeProblem, match="in use, probably by the native"):
        demonstration.start()
    assert not demonstration.home.exists()
    assert not any({"up", "down", "kill", "stop"} & set(words) for words in docker.calls)


def test_a_running_demonstration_is_not_a_port_conflict(use, monkeypatch):
    _, demonstration = use(running="api\nweb\ndoor\n")
    monkeypatch.setattr(compose, "port_is_free", lambda port: False)
    demonstration.check()


def test_a_start_builds_nothing_and_never_prints_the_token(use, capsys):
    docker, demonstration = use(running="api\n")
    demonstration.start()
    (up,) = [words for words in docker.actions() if words[0] == "up"]
    assert "--no-build" in up and "--wait" in up and up[-2:] == ("--pull", "never")
    assert not any(words[0] in ("build", "pull") for words in docker.actions())
    assert demonstration.token_file.read_text() == docker.token
    printed = capsys.readouterr()
    assert docker.token not in printed.out + printed.err
    assert "scripted demonstration" in printed.out


def test_missing_images_are_named_and_not_built(use):
    docker, demonstration = use(missing=("tainttrace-web:local",))
    with pytest.raises(compose.ComposeProblem, match="Missing images: tainttrace-web:local"):
        demonstration.start()
    assert not any(words[0] in ("build", "up", "pull") for words in docker.actions())


@pytest.mark.parametrize(
    ("state", "message"),
    [
        ("missing tag", "Missing tag"),
        ("wrong tag", "Tag points to a different image"),
        ("missing digest", "Missing pinned image"),
    ],
)
def test_pinned_postgres_recovery_is_read_only(use, state, message):
    image = SERVICES["db"]["image"]
    tag, digest = image.split("@")
    pinned = f"postgres@{digest}"
    missing = {"missing tag": (tag, image), "missing digest": (pinned,)}.get(state, ())
    ids = {tag: "sha256:different"} if state == "wrong tag" else {}
    docker, demonstration = use(images=image, missing=missing, ids=ids)
    with pytest.raises(compose.ComposeProblem, match=message) as error:
        demonstration.check()
    assert f"docker tag {pinned} {tag}" in str(error.value)
    assert (f"docker pull {pinned}" in str(error.value)) == (state == "missing digest")
    assert docker.actions() == [("config", "--images")]
    assert all(
        words[0] in {"version", "compose"} or words[:2] == ("image", "inspect")
        for words in docker.calls
    )
    assert not demonstration.home.exists()


def test_a_digest_resolved_by_the_engine_does_not_need_an_extra_tag(use, capsys):
    image = SERVICES["db"]["image"]
    tag, _ = image.split("@")
    docker, demonstration = use(images=image, missing=(tag,))
    demonstration.check()
    assert ("image", "inspect", "--format", "{{.Id}}", image) in docker.calls
    assert "All images are present" in capsys.readouterr().out
    assert not demonstration.home.exists()


def test_a_docker_version_without_isolated_networks_is_refused(use):
    docker, demonstration = use(version="27.5.1")
    with pytest.raises(compose.ComposeProblem, match="Docker 28 or later"):
        demonstration.start()
    assert docker.actions() == [] and not demonstration.home.exists()
    use(version="28.0.4")[1].check()


def test_image_lookup_propagates_engine_errors(monkeypatch):
    def unavailable(*words):
        raise compose.ComposeProblem("Cannot connect to the Docker daemon")

    monkeypatch.setattr(compose, "docker", unavailable)
    with pytest.raises(compose.ComposeProblem, match="Cannot connect"):
        compose.local_image("postgres:17.12-trixie")


def test_a_stop_keeps_the_volume_and_removes_the_token_copy(use):
    docker, demonstration = use(running="api\n")
    demonstration.token()
    demonstration.stop()
    assert docker.actions()[-1] == ("down",)
    assert not demonstration.token_file.exists()


def test_the_images_are_built_one_after_the_other(use):
    docker, demonstration = use()
    demonstration.build()
    built = [words for words in docker.actions() if words[0] == "build"]
    assert built == [("build", "api"), ("build", "worker"), ("build", "web")]


def test_terminal_settings_cannot_change_the_project(use, monkeypatch):
    monkeypatch.setenv("COMPOSE_FILE", "other.yaml")
    monkeypatch.setenv("COMPOSE_PROFILES", "*")
    docker, demonstration = use()
    demonstration.status()
    settings = [env for env in docker.environments if env]
    assert settings
    for env in settings:
        assert {name for name in env if name.startswith("COMPOSE_")} == {"COMPOSE_DISABLE_ENV_FILE"}
        assert env["TAINTTRACE_COMPOSE_HOME"] == demonstration.home.resolve().as_posix()


def test_the_script_has_no_destructive_docker_command():
    source = (ROOT / "scripts/compose.py").read_text(encoding="utf-8")
    assert not re.search(r"prune|--volumes|--rmi|\"(rm|rmi|kill)\"|volume\", \"rm", source)


# The optional metrics overlay. docs/setup.md describes the order of its commands.

SCRAPE_NETWORK = '{"tainttrace-test_metrics-scrape": {}}'
PINNED = "prom:1@sha256:aa\ngrafana:2@sha256:bb\n"
BOTH = frozenset({"sha256:aa", "sha256:bb"})


@pytest.fixture
def observed(use):
    def make(**state):
        docker, demonstration = use(**state)
        return docker, replace(demonstration, observability=True)

    return make


def test_the_overlay_gets_its_own_secrets_once_and_never_prints_them(observed, capsys):
    docker, demonstration = observed(running="api\n")
    folder = demonstration.home / "metrics-secrets"

    def values():
        return {file.name: file.read_text() for file in folder.iterdir()}

    demonstration.observe_enable()
    first = values()
    assert names(first) == ["api", "grafana", "worker"] and len(set(first.values())) == 3
    assert all(re.fullmatch(r"[0-9a-f]{64}\n", value) for value in first.values())
    demonstration.observe_enable()
    assert values() == first
    printed = capsys.readouterr()
    assert not any(value.strip() in printed.out + printed.err for value in first.values())
    # The application starts without the monitoring services.
    assert not any({"--profile", *compose.MONITORS} & set(words) for words in docker.actions())
    (folder / "worker").unlink()
    with pytest.raises(compose.ComposeProblem, match="Restore the missing"):
        demonstration.observe_enable()
    assert names(values()) == ["api", "grafana"]


@pytest.mark.parametrize(
    ("approved", "images"),
    [
        (None, PINNED),  # The committed state: these images are not approved.
        ({"sha256:aa"}, PINNED),
        (BOTH, "prom:1@sha256:aa\ngrafana:2\n"),  # A tag alone can point to another image.
        (BOTH, ""),
    ],
)
def test_monitoring_images_need_an_approval_by_digest(observed, monkeypatch, approved, images):
    if approved:
        monkeypatch.setattr(compose, "APPROVED_MONITORS", approved)
    docker, demonstration = observed(
        running="api\nworker\n", networks=SCRAPE_NETWORK, images=images
    )
    with pytest.raises(compose.ComposeProblem, match="not approved yet"):
        demonstration.observe_start()
    assert not any("up" in words for words in docker.actions())


def test_monitoring_starts_and_stops_without_the_application(observed, monkeypatch):
    monkeypatch.setattr(compose, "APPROVED_MONITORS", BOTH)
    docker, demonstration = observed(
        running="api\nworker\n", networks=SCRAPE_NETWORK, images=PINNED
    )
    demonstration.observe_start()
    demonstration.observe_stop()
    images, start, stop = (words for words in docker.actions() if words[0] == "--profile")
    assert images[-4:] == ("config", "--images", "prometheus", "grafana")
    assert start[:3] == ("--profile", "observability", "up")
    assert {"--no-deps", "--no-build"} < set(start)
    assert start[-5:] == ("--pull", "never", *compose.MONITORS)
    assert stop == ("--profile", "observability", "stop", *compose.MONITORS)


@pytest.mark.parametrize(
    ("networks", "free", "message"),
    [("{}", True, "observe-enable first"), (SCRAPE_NETWORK, False, "3001 is already in use")],
)
def test_monitoring_needs_the_overlay_and_its_port(observed, monkeypatch, networks, free, message):
    docker, demonstration = observed(running="api\nworker\n", networks=networks, images=PINNED)
    monkeypatch.setattr(compose, "APPROVED_MONITORS", BOTH)
    monkeypatch.setattr(compose, "port_is_free", lambda port: free)
    with pytest.raises(compose.ComposeProblem, match=message):
        demonstration.observe_start()
    assert not any("up" in words for words in docker.actions())


def test_disabling_also_removes_the_monitoring_services(use, monkeypatch, tmp_path):
    """Compose ignores the services of an unnamed profile, leaves them running and reports success."""
    docker, _ = use()
    monkeypatch.setenv("TAINTTRACE_OBSERVABILITY_HOME", str(tmp_path))
    assert compose.main(["observe-disable"]) == 0
    assert docker.actions() == [("--profile", "observability", "down")]
    assert "tainttrace-observe" in docker.calls[0]


@pytest.mark.parametrize("folder", [None, "relative", str(ROOT / "inside")])
def test_the_overlay_needs_a_private_folder_outside_the_checkout(use, monkeypatch, capsys, folder):
    docker, _ = use()
    monkeypatch.delenv("TAINTTRACE_OBSERVABILITY_HOME", raising=False)
    if folder:
        monkeypatch.setenv("TAINTTRACE_OBSERVABILITY_HOME", folder)
    assert compose.main(["observe-enable"]) == 1
    assert "outside this checkout" in capsys.readouterr().err
    assert docker.calls == [] and not (ROOT / "inside").exists()
