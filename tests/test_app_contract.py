"""The published API contract and the access checks. No database is needed.

The route list comes from the OpenAPI description, so a new route is covered without a new test.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("alembic", reason="The database packages are not installed.")

from app_support import API, HOST, JSON, TOKEN, WRITE, ContractClient, assert_error, login

from tainttrace.app import security
from tainttrace.app.api import MAX_IMPORT_BYTES, create_app
from tainttrace.app.cli import openapi_text
from tainttrace.app.cluster import Database
from tainttrace.app.config import AppConfig, Project

SPEC = json.loads(openapi_text())
PUBLISHED = Path(__file__).parents[1] / "docs/api/openapi.json"
IDENTIFIER = "00000000-0000-0000-0000-000000000000"
BODIES = {
    f"{API}/session": {"token": TOKEN},
    f"{API}/projects/{{key}}/imports": {"results": [], "errors": []},
    f"{API}/investigations/{{investigation_id}}/reviews": {
        "request_id": "one", "revision": 0, "action": "defer", "rationale": "Checked.",
    },
}  # fmt: skip
OPERATIONS = [
    (method, path, operation)
    for path, operations in SPEC["paths"].items()
    for method, operation in operations.items()
]
PROTECTED = [item for item in OPERATIONS if not item[1].endswith("/session")]
WRITES = [item for item in OPERATIONS if item[0] != "get"]


def named(items):
    return pytest.mark.parametrize(
        "method, path, operation", items, ids=[f"{method} {path}" for method, path, _ in items]
    )


@pytest.fixture
def api(tmp_path):
    """The API without a database. The access checks must answer before one is needed."""
    root = tmp_path / "repo"
    root.mkdir()
    project = Project("orders", "Orders", root, "orders-key")
    app = create_app(AppConfig({"orders": project}), Database(tmp_path / "none", 1), token=TOKEN)
    client = ContractClient(app, base_url=HOST)
    yield SimpleNamespace(client=client, app=app)
    client.close()
    app.state.engine.dispose()


def call(client, method, path, headers=WRITE):
    url = path.replace("{key}", "orders")
    for name in ("finding_id", "investigation_id", "job_id"):
        url = url.replace(f"{{{name}}}", IDENTIFIER)
    params = {"project": "orders"} if url.endswith("/findings") else {}
    body = {"json": BODIES[path]} if path in BODIES else {}
    return client.request(method, url, params=params, headers=headers, **body)


# Access


def test_every_operation_is_covered_here():
    assert len(OPERATIONS) == 11 and len(PROTECTED) == 10 and len(WRITES) == 5
    assert {method for method, _, _ in OPERATIONS} == {"get", "post"}


@named(PROTECTED)
def test_every_route_needs_a_session(api, method, path, operation):
    assert_error(call(api.client, method, path), 401, "session_required")


@named(PROTECTED)
def test_every_route_refuses_a_forged_session(api, method, path, operation):
    login(api.client)  # A real session exists, but this request does not carry it.
    real = api.client.cookies.get(security.SESSION_COOKIE)
    api.client.cookies.clear()
    for value in ("A" * len(real), real[:-1], real + "A", real.swapcase()):
        cookie = {"cookie": f"{security.SESSION_COOKIE}={value}"}
        assert_error(call(api.client, method, path, {**WRITE, **cookie}), 401, "session_required")


@named(PROTECTED)
def test_every_route_refuses_an_expired_session(api, monkeypatch, method, path, operation):
    login(api.client)
    assert call(api.client, method, path).status_code != 401
    now = security.monotonic()
    monkeypatch.setattr(security, "monotonic", lambda: now + security.SESSION_SECONDS + 1)
    assert_error(call(api.client, method, path), 401, "session_required")


@named(WRITES)
def test_every_write_needs_the_custom_header(api, method, path, operation):
    """A page of another website cannot send this header without a preflight, which is refused."""
    login(api.client)
    for headers in ({}, {"X-TaintTrace-Request": "0"}, {"X-TaintTrace-Request": ""}):
        assert_error(call(api.client, method, path, headers), 403, "request_header_missing")


@named(OPERATIONS)
def test_every_route_refuses_other_hosts_and_websites(api, method, path, operation):
    login(api.client)
    for name, value, code in (
        ("host", "evil.example", "host_not_allowed"),
        ("origin", "https://evil.example", "origin_not_allowed"),
        ("origin", "null", "origin_not_allowed"),
    ):
        assert_error(call(api.client, method, path, {**WRITE, name: value}), 403, code)


def test_a_preflight_request_is_never_approved(api):
    response = api.client.options(
        f"{API}/projects/orders/scans",
        headers={"origin": "http://localhost:3000", "access-control-request-method": "POST"},
    )
    assert response.status_code == 405
    assert not [name for name in response.headers if name.startswith("access-control-")]


@pytest.mark.parametrize("claimed", [None, "10"])
def test_an_import_is_cut_off_while_it_streams(api, claimed):
    """The size is counted while the report arrives, because its header may be absent or wrong."""
    login(api.client)
    sent = []

    def chunks():
        for _ in range(MAX_IMPORT_BYTES // 65536 + 2):
            sent.append(65536)
            yield b" " * 65536

    headers = {**JSON, **({"content-length": claimed} if claimed else {})}
    response = api.client.post(f"{API}/projects/orders/imports", content=chunks(), headers=headers)
    assert_error(response, 413, "import_too_large")
    assert sum(sent) > MAX_IMPORT_BYTES


def test_a_declared_size_over_the_limit_is_refused_at_once(api):
    login(api.client)
    headers = {**JSON, "content-length": str(MAX_IMPORT_BYTES + 1)}
    response = api.client.post(f"{API}/projects/orders/imports", content=b"{}", headers=headers)
    assert_error(response, 413, "import_too_large")


# The description


def test_the_published_description_matches_the_code():
    assert json.loads(PUBLISHED.read_text(encoding="utf-8")) == SPEC, (
        "Run: python -m tainttrace app openapi --out docs/api/openapi.json"
    )


@named(OPERATIONS)
def test_every_operation_describes_its_answers(method, path, operation):
    responses = operation["responses"]
    expected = {"401", "403", "422", "500", "503"}
    if path.endswith("/projects") or path.endswith("/health"):
        expected -= {"422", "503"}
    if path.endswith("/session"):
        expected -= {"503"}
    if "{" in path or path.endswith("/findings"):
        expected |= {"404"}
    if path.endswith(("/session", "/reviews")):
        expected.add("413")
    if path.endswith("/imports"):
        expected |= {"409", "413", "415"}
    if path.endswith(("/scans", "/reviews", "/{investigation_id}")):
        expected |= {"409"}
    assert {code for code in responses if int(code) >= 400} == expected
    for code, response in responses.items():
        schema = response["content"]["application/json"]["schema"]
        assert response["description"] and schema
        if int(code) >= 400:
            assert schema == {"$ref": "#/components/schemas/ErrorOut"}


def test_queueing_describes_both_success_answers():
    """202 means that a job was added. 200 returns the job that already existed."""
    for path in ("/projects/{key}/scans", "/projects/{key}/imports",
                 "/findings/{finding_id}/investigations"):  # fmt: skip
        responses = SPEC["paths"][API + path]["post"]["responses"]
        good = {code: responses[code] for code in responses if int(code) < 400}
        assert set(good) == {"200", "202"}
        for response in good.values():
            schema = response["content"]["application/json"]["schema"]
            assert schema == {"$ref": "#/components/schemas/JobAccepted"}
    for method, path, operation in OPERATIONS:
        if "202" not in operation["responses"]:
            assert "200" in operation["responses"], path


def test_the_session_cookie_and_the_write_header_are_described():
    schemes = SPEC["components"]["securitySchemes"]
    ((name, scheme),) = schemes.items()
    assert (scheme["type"], scheme["in"], scheme["name"]) == (
        "apiKey", "cookie", security.SESSION_COOKIE,
    )  # fmt: skip
    for method, path, operation in OPERATIONS:
        assert operation.get("security", []) == (
            [] if path.endswith("/session") else [{name: []}]
        ), path
        headers = [p for p in operation.get("parameters", []) if p["in"] == "header"]
        assert [(p["name"], p["required"]) for p in headers] == (
            [] if method == "get" else [("X-TaintTrace-Request", True)]
        ), path


def test_the_import_body_is_described():
    body = SPEC["paths"][f"{API}/projects/{{key}}/imports"]["post"]["requestBody"]
    assert body["required"] is True and set(body["content"]) == {"application/json"}


def test_the_types_suit_a_generated_client():
    schemas = SPEC["components"]["schemas"]
    assert not {"HTTPValidationError", "ValidationError"} & set(schemas)
    error = schemas["ErrorOut"]["properties"]["error"]
    assert error == {"$ref": "#/components/schemas/ErrorBody"}
    states = schemas["InvestigationOut"]["properties"]["state"]["enum"]
    assert {"queued", "running", "waiting", "failed", "blocked", "in_progress",
            "awaiting_review", "closed"} == set(states)  # fmt: skip
    names = [operation["operationId"] for _, _, operation in OPERATIONS]
    assert len(set(names)) == len(names) and all(name.isidentifier() for name in names)
    text = json.dumps(SPEC)
    for private in ("password", "pgpass", "database_url", "lease_owner", "payload", "fence"):
        assert private not in text
