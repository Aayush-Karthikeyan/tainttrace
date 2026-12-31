"""The local model behind recommendations: identity, memory checks and one bounded request."""

import ctypes
import hashlib
import sys
from time import monotonic, sleep

from tainttrace.investigation import ModelEvent
from tainttrace.investigation_model import VerdictProposal
from tainttrace.method_evidence import MODEL_ERRORS, SYSTEM_PROMPT, MethodContext, ask, failure_code
from tainttrace.ollama import OPTIONS, LocalRequest, local_request
from tainttrace.runtime import in_container

# The evaluated model and settings. The measured results do not describe any other model.
NAME = "gpt-oss:20b"
DIGEST = "f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe"
SETTINGS = {**OPTIONS, "num_ctx": 8192, "num_predict": 2048}
EFFORT = "medium"
PROMPT_SHA256 = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
FREE_MEMORY_NEEDED = 16 * 1024**3
_REPLY_SECONDS = 180
_LOAD_SECONDS = 300


class ModelUnavailable(Exception):
    """The model must not be asked. The message is a short code for the record."""


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("load", ctypes.c_ulong),
        *((name, ctypes.c_ulonglong) for name in ("total", "free", "a", "b", "c", "d", "e")),
    ]


def free_memory() -> int | None:
    """Free physical memory of Windows in bytes, or None where it cannot be read.

    A container sees the memory of Docker's virtual machine. That says nothing about the memory of the
    computer, where the model would run, so the answer there is "unknown".
    """
    if sys.platform != "win32":
        return None
    status = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.free


def unload_models(transport: LocalRequest) -> None:
    """Free every loaded model, so that two large models never share memory."""
    for _ in range(20):
        loaded = transport("/api/ps", None, timeout=5)["models"]
        if not loaded:
            return
        for item in loaded:
            transport("/api/generate", {"model": item["name"], "keep_alive": 0}, timeout=60)
        sleep(0.5)
    raise ValueError("A loaded model could not be freed. Check the local server.")


class LocalModel:
    """Ask the evaluated model once. Nothing here can change an alert or a decision."""

    def __init__(self, request: LocalRequest = local_request, memory=free_memory) -> None:
        self._request = request
        self._memory = memory

    def problem(self) -> str | None:
        """Why the installed model cannot be used, without loading anything."""
        if in_container():
            return "real_model_disabled"
        try:
            installed = self._request("/api/tags", None, timeout=5)["models"]
        except (*MODEL_ERRORS, KeyError):
            return "model_server_unavailable"
        digest = next((item["digest"] for item in installed if item["name"] == NAME), None)
        if digest is None:
            return "model_missing"
        return None if digest == DIGEST else "model_changed"

    def capacity(self) -> str | None:
        """Why the model cannot run now, or None. A model that is already loaded needs no room.

        Unknown memory is never enough, not even for a loaded model.
        """
        problem = self.problem()
        if problem:
            return problem
        free = self._memory()
        if free is None:
            return "memory_unknown"
        try:
            loaded = self._request("/api/ps", None, timeout=5)["models"]
            if any(item["name"] == NAME for item in loaded):
                return None
            if free < FREE_MEMORY_NEEDED:
                unload_models(self._request)
                free = self._memory()
        except (*MODEL_ERRORS, KeyError):
            return "model_server_unavailable"
        if free is None:
            return "memory_unknown"
        return None if free >= FREE_MEMORY_NEEDED else "insufficient_memory"

    def prepare(self) -> None:
        """Load the model if there is room for it. Other models are freed only when needed."""
        problem = self.capacity()
        if problem:
            raise ModelUnavailable(problem)
        if any(
            item["name"] == NAME for item in self._request("/api/ps", None, timeout=5)["models"]
        ):
            return
        # Loading first keeps slow disk reads out of the time allowed for the reply.
        self._request("/api/generate", {"model": NAME, "options": SETTINGS}, timeout=_LOAD_SECONDS)

    def recommend(self, context: MethodContext) -> tuple[VerdictProposal | None, ModelEvent]:
        """Return a proposal, or None with the failure named in the event."""
        event = ModelEvent(
            outcome="ok",
            context_bytes=len(context.model_dump_json().encode()),
            model=NAME,
            prompt_sha256=PROMPT_SHA256,
        )
        reply: dict = {}

        def measured(endpoint, payload, *, timeout):
            reply.update(self._request(endpoint, payload, timeout=timeout))
            return reply

        proposal, started = None, monotonic()
        try:
            self.prepare()
            event.digest = DIGEST
            started = monotonic()
            proposal = ask(
                context, measured, _REPLY_SECONDS, model=NAME, options=SETTINGS, think=EFFORT
            )
        except ModelUnavailable as error:
            event.outcome = str(error)
        except (*MODEL_ERRORS, KeyError) as error:
            event.outcome = failure_code(error)
        event.seconds = round(monotonic() - started, 1)
        event.input_tokens = reply.get("prompt_eval_count")
        event.output_tokens = reply.get("eval_count")
        return proposal, event
