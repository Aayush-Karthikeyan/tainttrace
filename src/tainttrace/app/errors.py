"""One error shape for every failure: a code and a short message, never a trace or a path."""

import sys

import psycopg
import sqlalchemy as sa
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from tainttrace.app.cluster import DatabaseProblem
from tainttrace.app.diagnostics import describe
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


def log(error: Exception) -> None:
    """Name the kind and the place of a failure. Its message can hold source text and paths."""
    print(f"api: {describe(error)}", file=sys.stderr, flush=True)


def unexpected(error: Exception) -> JSONResponse:
    log(error)
    return body(500, "internal_error", "Something went wrong. Try again.")


def install(app: FastAPI) -> None:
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
        return body(503, "database_unavailable", str(error))

    @app.exception_handler(sa.exc.SQLAlchemyError)
    @app.exception_handler(psycopg.Error)
    async def query(request: Request, error: Exception):
        log(error)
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
