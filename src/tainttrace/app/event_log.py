"""Operational events for application services. Only explicitly supplied fields are rendered."""

import json
import logging
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from tainttrace.app.diagnostics import describe

Service = Literal["api", "worker", "migrate", "scripted-model"]
SERVICES = ("api", "worker", "migrate", "scripted-model")
LOGGER = logging.getLogger("tainttrace.events")


def readable(fields: Mapping[str, object]) -> str:
    heading = f"{fields['time']} {fields['level']} {fields['service']} {fields['event']}"
    return heading + "".join(
        f" {key}={value}" for key, value in fields.items()
        if key not in ("time", "level", "service", "event")
    )  # fmt: skip


class EventFormatter(logging.Formatter):
    def __init__(self, service: Service, *, json_lines: bool) -> None:
        super().__init__()
        self.service, self.json_lines = service, json_lines

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service,
        }
        if record.name == LOGGER.name:
            fields.update(record.__dict__["event_fields"])
        else:
            # Uvicorn and dependencies sometimes include payloads in both the message and trace.
            fields["event"] = (
                "dependency_warning" if record.levelno < logging.ERROR else "dependency_error"
            )
        return json.dumps(fields, separators=(",", ":")) if self.json_lines else readable(fields)


class _Handler(logging.StreamHandler):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.name == LOGGER.name or record.levelno >= logging.WARNING

    def handleError(self, record: logging.LogRecord) -> None:
        # logging's default error handler dumps the original message and arguments to stderr.
        pass


@contextmanager
def service_logging(service: Service, *, json_lines: bool) -> Iterator[None]:
    handler = _Handler(sys.stderr)
    handler.setFormatter(EventFormatter(service, json_lines=json_lines))
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    uvicorn = [logging.getLogger(name) for name in ("uvicorn", "uvicorn.error", "uvicorn.access")]
    routes = [(logger, logger.handlers[:], logger.propagate) for logger in uvicorn]
    for logger, _, _ in routes:
        logger.handlers.clear()
        logger.propagate = True
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    logging.captureWarnings(True)
    try:
        yield
    finally:
        logging.captureWarnings(False)
        for logger, previous_handlers, propagate in routes:
            logger.handlers[:] = previous_handlers
            logger.propagate = propagate
        root.handlers[:] = handlers
        root.setLevel(level)
        handler.close()


def event(
    name: str,
    *,
    level: int = logging.INFO,
    outcome: str | None = None,
    job: str | None = None,
    kind: str | None = None,
    duration_ms: int | None = None,
    action: str | None = None,
    error: BaseException | None = None,
) -> None:
    """Call with constant event names and operational codes. A job is an app-generated UUID."""
    fields: dict[str, object] = {"event": name}
    if outcome is not None:
        fields["outcome"] = outcome
    if job is not None:
        try:
            fields["job"] = UUID(job).hex[:8]
        except ValueError:
            pass  # An invalid identifier is omitted without interrupting the worker.
    if kind is not None:
        fields["kind"] = kind
    if duration_ms is not None:
        fields["duration_ms"] = duration_ms
    if action in ("db init", "db start", "db migrate"):
        fields["action"] = action
    if error is not None:
        fields["error"] = describe(error)
    LOGGER.log(level, name, extra={"event_fields": fields})
