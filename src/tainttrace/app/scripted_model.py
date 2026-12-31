"""A scripted stand-in for the model, used only by the container demonstration.

It is not an AI model. One fixed rule quotes the reported line. Its name is saved in every case, so a
scripted answer can never be taken for one of GPT-OSS. The address is fixed, and the client checks
that a scripted server answers, so this code cannot reach a real model.
"""

import http.client
import json
import logging
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep

from tainttrace.app.event_log import event
from tainttrace.investigation import ModelEvent
from tainttrace.investigation_model import VerdictProposal
from tainttrace.method_evidence import MODEL_ERRORS, MethodContext, failure_code
from tainttrace.ollama import LocalResponseError

NAME = "scripted-demonstration"
NO_DIGEST = "not-a-model"  # Shown where the digest of a real model would be.
HOST, PORT = "model", 8090
ANSWER_SECONDS = 3  # Long enough to see the running state in the browser.
_IDENTITY = {"name": NAME, "kind": "scripted"}
_LIMIT = 1024 * 1024
UNAVAILABLE = "scripted_model_unavailable"


def answer(context: MethodContext) -> VerdictProposal:
    """The fixed rule. It reads no meaning into the code."""
    lines = {number: text for number, text in context.scanner_location.lines.items() if text}
    if context.incomplete_evidence or not lines:
        verdict, quotes = "NEEDS_REVIEW", []
        reason = "The rule asks for a review because evidence is missing."
    else:
        line = min(lines)
        verdict = "TRUE_POSITIVE"
        quotes = [{"evidence_id": "E1", "line": line, "quote": lines[line].strip()}]
        reason = "The rule always quotes the line that the scanner reported."
    value = {
        "kind": "propose_verdict",
        "verdict": verdict,
        "explanation": f"Scripted demonstration answer. No AI model read this code. {reason}",
        "citations": quotes,
    }
    return VerdictProposal.model_validate_json(json.dumps(value))


class ScriptedModel:
    """The client. It offers the same functions to the workflow as `LocalModel`."""

    def __init__(self, host: str = HOST, port: int = PORT) -> None:
        self._address = (host, port)

    def _request(self, method: str, path: str, body: str | None = None) -> bytes:
        connection = http.client.HTTPConnection(*self._address, timeout=ANSWER_SECONDS + 7)
        try:
            connection.request(method, path, body, {"Content-Type": "application/json"})
            response = connection.getresponse()
            data = response.read(_LIMIT + 1)
            if response.status != 200 or len(data) > _LIMIT:
                raise LocalResponseError("The scripted server did not answer as expected.")
            return data
        finally:
            connection.close()

    def problem(self) -> str | None:
        try:
            known = json.loads(self._request("GET", "/identity")) == _IDENTITY
        except MODEL_ERRORS:
            known = False
        return None if known else UNAVAILABLE

    capacity = problem  # It loads nothing, so it needs no free memory.

    def recommend(self, context: MethodContext) -> tuple[VerdictProposal | None, ModelEvent]:
        text = context.model_dump_json()
        event = ModelEvent(outcome="ok", context_bytes=len(text.encode()), model=NAME)
        if problem := self.problem():
            event.outcome = problem
            return None, event
        event.digest = NO_DIGEST
        proposal, started = None, monotonic()
        try:
            reply = self._request("POST", "/recommend", text)
            proposal = VerdictProposal.model_validate_json(reply)
        except MODEL_ERRORS as error:
            event.outcome = failure_code(error)
        event.seconds = round(monotonic() - started, 1)
        return proposal, event


class _Handler(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self) -> None:
        self._reply(200 if self.path == "/identity" else 404, _IDENTITY)

    def do_POST(self) -> None:
        size = self.headers.get("Content-Length", "")
        if self.path != "/recommend" or not size.isdigit() or int(size) > _LIMIT:
            return self._reply(404, {})
        try:
            context = MethodContext.model_validate_json(self.rfile.read(int(size)))
        except ValueError:
            return self._reply(422, {})
        sleep(ANSWER_SECONDS)
        return self._reply(200, answer(context).model_dump(mode="json"))

    def _reply(self, status: int, value: dict) -> None:
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_) -> None:
        """Requests hold source code, so nothing about them is logged."""


class _Server(ThreadingHTTPServer):
    def handle_error(self, request: object, client_address: tuple[str, int]) -> None:
        event("scripted_request_failed", level=logging.WARNING, error=sys.exception())


def server(host: str = "0.0.0.0", port: int = PORT) -> ThreadingHTTPServer:
    """Listen for the worker and the API. In Compose, only they share a network with it."""
    return _Server((host, port), _Handler)
