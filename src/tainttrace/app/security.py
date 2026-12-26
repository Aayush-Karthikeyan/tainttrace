"""Local access control: a startup token, a session cookie, and checks of Host and Origin.

Everything listens on 127.0.0.1. The cookie is HttpOnly and SameSite=Strict, and it is not marked
Secure, because browsers would not send it over plain HTTP on loopback. There is no CORS.
"""

import hashlib
import hmac
import secrets
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie
from starlette.types import ASGIApp, Receive, Scope, Send

from tainttrace.app.errors import SECURITY_HEADERS, ApiError, body, unexpected

SESSION_COOKIE = "tainttrace_session"
SESSION_SECONDS = 8 * 3600
MAX_JSON_BYTES = 32 * 1024
REQUEST_HEADER = "X-TaintTrace-Request"  # A browser must send this; it forces a preflight check.
# These describe the two checks in the OpenAPI schema. The functions below enforce them.
_cookie = APIKeyCookie(
    name=SESSION_COOKIE,
    scheme_name="SessionCookie",
    description="Set by POST /api/v1/session. It ends after 8 hours or when the API restarts.",
    auto_error=False,
)
HEADER_PARAMETER = {
    "name": REQUEST_HEADER,
    "in": "header",
    "required": True,
    "description": "Always 1. Every request that changes something needs it.",
    "schema": {"type": "string", "enum": ["1"]},
}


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


class LimitReviewJson:
    """Bound the small JSON bodies before FastAPI parses them."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope.get("method") != "POST" or not (
            path.rstrip("/") == "/api/v1/session"
            or (
                path.startswith("/api/v1/investigations/") and path.rstrip("/").endswith("/reviews")
            )
        ):
            await self.app(scope, receive, send)
            return

        data = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(data) + len(chunk) > MAX_JSON_BYTES:
                response = body(413, "request_too_large", "The request is larger than 32 KiB.")
                await response(scope, receive, send)
                return
            data.extend(chunk)
            if not message.get("more_body"):
                break

        replayed = False

        async def replay():
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(data), "more_body": False}

        await self.app(scope, replay, send)


async def check_host_and_origin(request: Request, call_next):
    """Refuse other hostnames and other websites, then add the same headers to every response."""
    config = request.app.state.config
    if request.headers.get("host", "") not in config.hosts:
        return body(403, "host_not_allowed", "This address is not served.")
    origin = request.headers.get("origin")
    if origin is not None and origin not in config.origins:
        return body(403, "origin_not_allowed", "This website may not use the local API.")
    try:
        response = await call_next(request)
    except Exception as error:  # Handled here, so that no server log repeats private details.
        response = unexpected(error)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def require_session(request: Request, value: Annotated[str | None, Depends(_cookie)]) -> None:
    if not request.app.state.sessions.valid(value):
        raise ApiError(401, "session_required", "Start a session with the startup token first.")


def require_request_header(request: Request) -> None:
    if request.headers.get(REQUEST_HEADER) != "1":
        raise ApiError(403, "request_header_missing", f"Send the {REQUEST_HEADER} header.")


def require_write(request: Request, session: Annotated[None, Depends(require_session)]) -> None:
    """Every state-changing request needs a session and the custom header."""
    require_request_header(request)
