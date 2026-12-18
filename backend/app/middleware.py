"""HTTP middleware implementing the local-first trust policy.

The backend is a local service that exposes the author's unpublished novel.
It only answers requests whose ``Origin`` (when present) points at this
computer, so another website cannot drive the local API through the browser.

A pure ASGI middleware is used (instead of ``BaseHTTPMiddleware``) so that
CORS headers added by the outer CORS middleware still reach preflight
responses.
"""

from __future__ import annotations

import secrets

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import get_logger
from app.core.security import LAUNCH_TOKEN_HEADER, origin_is_trusted

logger = get_logger("middleware")

_FORBIDDEN_TEXT = (
    "Novellire only accepts connections from this computer. Open the address shown in the terminal."
)

#: Paths that change or reveal where novels live on disk. They additionally
#: require the launch token when this server was started with one, so that a
#: page from another local application cannot browse the author's folders.
_PROTECTED_PREFIXES: tuple[str, ...] = ("/api/project/inspect", "/api/project/initialise")
_PROTECTED_PATHS: tuple[str, ...] = ("/api/project/open", "/api/system/shutdown")

#: Requests without an ``Origin`` header (the CLI, tests) are local tools.
#: Browsers always send ``Origin`` for cross-origin requests, and same-origin
#: POSTs from the Novellire page carry it too.
_MISSING_TOKEN_TEXT = (
    "Novellire could not verify that this request came from its own window. "
    "Open Novellire again from the terminal."
)


def requires_launch_token(path: str) -> bool:
    """Return ``True`` when *path* must carry the launcher's token."""

    return path in _PROTECTED_PATHS or path.startswith(_PROTECTED_PREFIXES)


class LocalOnlyMiddleware:
    """Reject HTTP requests whose browser origin is not this machine."""

    def __init__(self, app: ASGIApp, token: str | None = None) -> None:
        self.app = app
        self.token = token

    def _check_launch_token(self, scope: Scope) -> bool:
        if not self.token:
            return True
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is None:
            return True
        supplied = headers.get(LAUNCH_TOKEN_HEADER)
        if supplied and secrets.compare_digest(supplied, self.token):
            return True
        # The interface served by this server is the author's own page. A
        # same-origin request carries this server's host and port in Origin.
        host = (headers.get("host") or "").strip().lower()
        authority = origin.split("://", 1)[-1].split("/", 1)[0].lower()
        return bool(host) and authority == host

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        origin = Headers(scope=scope).get("origin")
        if not origin_is_trusted(origin):
            logger.warning("Blocked cross-origin request to %s from %r", scope.get("path"), origin)
            response: Response = PlainTextResponse(_FORBIDDEN_TEXT, status_code=403)
            await response(scope, receive, send)
            return

        path = str(scope.get("path") or "")
        if requires_launch_token(path) and not self._check_launch_token(scope):
            logger.warning("Blocked unverified browser request to %s", path)
            response = PlainTextResponse(_MISSING_TOKEN_TEXT, status_code=403)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


__all__ = ["LocalOnlyMiddleware", "Message", "requires_launch_token"]
