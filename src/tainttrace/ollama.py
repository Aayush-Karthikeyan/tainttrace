"""The client of the local Ollama server. It speaks only to this computer, and never in a container."""

import http.client
import json
from typing import Literal, Protocol

from pydantic import BaseModel

from tainttrace.runtime import in_container

# The fixed seed and temperature of every evaluated request. A model can have larger budgets.
OPTIONS = {"num_ctx": 4096, "num_predict": 180, "seed": 42, "temperature": 0}


class LocalResponseError(Exception):
    pass


class LocalRequest(Protocol):
    def __call__(
        self, endpoint: str, payload: dict[str, object] | None, *, timeout: int
    ) -> dict: ...


def local_request(
    endpoint: str,
    payload: dict[str, object] | None = None,
    *,
    timeout: int = 10,
) -> dict[str, object]:
    if in_container():
        raise LocalResponseError("The real model is switched off in containers.")
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        connection.request(
            "GET" if payload is None else "POST",
            endpoint,
            body=None if payload is None else json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise LocalResponseError(f"Local Ollama returned HTTP {response.status}.")
        data = response.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise LocalResponseError("Local Ollama response exceeded its byte limit.")
        value = json.loads(data)
        if not isinstance(value, dict):
            raise LocalResponseError("Expected a JSON object from local Ollama.")
        return value
    finally:
        connection.close()


class _Message(BaseModel):
    content: str


class OllamaResult(BaseModel):
    message: _Message
    done: Literal[True]
    done_reason: str | None = None
    total_duration: int | None = None
    load_duration: int | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
