"""Pure ASGI middleware for structured request logging."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("filling.api")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


class RequestContextMiddleware:
    """Attach X-Request-ID, Cache-Control for API routes, and emit one JSON log line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Stamp X-Request-ID and Cache-Control, and write one JSON log line even when the route raises."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _extract_request_id(scope)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        log_extra: dict[str, object] = {}
        state["log_extra"] = log_extra
        path = str(scope.get("path", ""))
        started = time.perf_counter()
        status_code = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                if path.startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            log_line: dict[str, object] = {
                "event": "http_request",
                "request_id": request_id,
                "method": scope.get("method", ""),
                "path": path,
                "status": status_code,
                "duration_ms": duration_ms,
                **log_extra,
            }
            logger.info(json.dumps(log_line, separators=(",", ":")))


def _extract_request_id(scope: Scope) -> str:
    """The client X-Request-ID when it is a short token.

    Anything else is replaced so the log cannot carry an arbitrary header.
    """
    for header_name, header_value in scope.get("headers", ()):
        if header_name == b"x-request-id" and isinstance(header_value, bytes):
            supplied_id = header_value.decode("latin-1").strip()
            if _REQUEST_ID_RE.match(supplied_id):
                return supplied_id
            break
    return uuid.uuid4().hex[:16]
