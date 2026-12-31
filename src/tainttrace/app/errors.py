"""One error shape for every failure: a code and a short message, never a trace or a path."""

import logging
import threading
from typing import Literal

import psycopg
import sqlalchemy as sa
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from tainttrace.app.cluster import DatabaseProblem
from tainttrace.app.event_log import event
from tainttrace.app.jobs import ProjectBusy
from tainttrace.app.records import RecordConflict
from tainttrace.evidence import EvidenceError
from tainttrace.review import ReviewConflict

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def body(status: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    error: dict = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse({"error": error}, status_code=status, headers=SECURITY_HEADERS)


class DatabaseStatus:
    """Log the first observed outage and recovery without adding database probes."""

    def __init__(self) -> None:
        self._state = "ok"
        self._lock = threading.Lock()

    def observe(
        self, state: Literal["ok", "unavailable", "out_of_date"], error: Exception | None = None
    ) -> None:
        with self._lock:
            if self._state == state:
                return
            self._state = state
            if state == "ok":
                event("database_recovered")
            else:
                event("database_unavailable", level=logging.WARNING, outcome=state, error=error)


def unexpected(error: Exception) -> JSONResponse:
    event("request_failed", level=logging.ERROR, error=error)
    return body(500, "internal_error", "Something went wrong. Try again.")


def install(app: FastAPI, database_status: DatabaseStatus) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        return body(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        # The input is not repeated, because it may hold source text or a rationale.
        details = [
            {"field": ".".join(str(part) for part in item["loc"]), "problem": item["type"]}
            for item in error.errors()
        ]
        return body(422, "validation_error", "The request does not match the API.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        codes = {404: "not_found", 405: "method_not_allowed"}
        return body(error.status_code, codes.get(error.status_code, "http_error"), "Not available.")

    @app.exception_handler(DatabaseProblem)
    async def database(request: Request, error: DatabaseProblem):
        database_status.observe("unavailable", error)
        return body(503, "database_unavailable", str(error))

    @app.exception_handler(sa.exc.SQLAlchemyError)
    @app.exception_handler(psycopg.Error)
    async def query(request: Request, error: Exception):
        database_status.observe("unavailable", error)
        return body(503, "database_unavailable", "The database stopped the request. Try again.")

    @app.exception_handler(EvidenceError)
    async def project(request: Request, error: EvidenceError):
        return body(503, "project_unavailable", "The project folder cannot be read now.")

    @app.exception_handler(ProjectBusy)
    async def busy(request: Request, error: ProjectBusy):
        return body(
            409, "project_busy",
            "Another scan or import of this project is active. Nothing was queued. Try again later.",
        )  # fmt: skip

    @app.exception_handler(RecordConflict)
    async def blocked(request: Request, error: RecordConflict):
        return body(409, "case_blocked", str(error))

    @app.exception_handler(ReviewConflict)
    async def conflict(request: Request, error: ReviewConflict):
        return body(409, "conflict", str(error))
