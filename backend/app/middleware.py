"""HTTP middleware implementing the local-first trust policy.

The backend is a local service that exposes the author's unpublished novel.
It only answers requests whose ``Origin`` (when present) points at this
computer, so another website cannot drive the local API through the browser.

A pure ASGI middleware is used (instead of ``BaseHTTPMiddleware``) so that
CORS headers added by the outer CORS middleware still reach preflight
responses.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import get_logger
from app.core.security import origin_is_trusted

logger = get_logger("middleware")

_FORBIDDEN_TEXT = (
    "Novellire only accepts connections from this computer. Open the address shown in the terminal."
)


class LocalOnlyMiddleware:
    """Reject HTTP requests whose browser origin is not this machine."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        origin = Headers(scope=scope).get("origin")
        if origin_is_trusted(origin):
            await self.app(scope, receive, send)
            return

        logger.warning("Blocked cross-origin request to %s from %r", scope.get("path"), origin)
        response: Response = PlainTextResponse(_FORBIDDEN_TEXT, status_code=403)
        await response(scope, receive, send)


__all__ = ["LocalOnlyMiddleware", "Message"]
