"""Local access control: a startup token, a session cookie, and checks of Host and Origin.

Everything listens on 127.0.0.1. The cookie is HttpOnly and SameSite=Strict, and it is not marked
Secure, because browsers would not send it over plain HTTP on loopback. There is no CORS.
"""

import hashlib
import hmac
import secrets
from threading import Lock
from time import monotonic

from fastapi import Request
from starlette.responses import JSONResponse

from tainttrace.app.errors import SECURITY_HEADERS, ApiError

SESSION_COOKIE = "tainttrace_session"
SESSION_SECONDS = 8 * 3600
REQUEST_HEADER = "x-tainttrace-request"  # A browser must send this; it forces a preflight check.


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def same_token(given: str, expected: str) -> bool:
    return hmac.compare_digest(_digest(given), _digest(expected))


class Sessions:
    """Random session values kept in memory. A restart ends every session."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._until: dict[bytes, float] = {}

    def issue(self) -> str:
        value = new_token()
        with self._lock:
            self._prune()
            self._until[_digest(value)] = monotonic() + SESSION_SECONDS
        return value

    def valid(self, value: str | None) -> bool:
        if not value:
            return False
        with self._lock:
            until = self._until.get(_digest(value))
            return until is not None and until > monotonic()

    def _prune(self) -> None:
        now = monotonic()
        self._until = {key: until for key, until in self._until.items() if until > now}


def reject(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=SECURITY_HEADERS
    )


async def check_host_and_origin(request: Request, call_next):
    """Refuse other hostnames and other websites, then add the same headers to every response."""
    config = request.app.state.config
    if request.headers.get("host", "") not in config.hosts:
        return reject(403, "host_not_allowed", "This address is not served.")
    origin = request.headers.get("origin")
    if origin is not None and origin not in config.origins:
        return reject(403, "origin_not_allowed", "This website may not use the local API.")
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def require_session(request: Request) -> None:
    if not request.app.state.sessions.valid(request.cookies.get(SESSION_COOKIE)):
        raise ApiError(401, "session_required", "Start a session with the startup token first.")


def require_write(request: Request) -> None:
    """Every state-changing request needs a session and the custom header."""
    require_session(request)
    require_request_header(request)


def require_request_header(request: Request) -> None:
    if request.headers.get(REQUEST_HEADER) != "1":
        raise ApiError(403, "request_header_missing", "Send the X-TaintTrace-Request header.")
