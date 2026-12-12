"""HTTP routing configuration shared by all API route modules."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.routing import APIRoute


class GETWithHeadRoute(APIRoute):
    """Route class that also answers ``HEAD`` wherever ``GET`` is allowed.

    The CLI and the installer probe endpoints (e.g. ``/api/health``) with
    ``HEAD`` to verify a running backend without downloading a payload.
    """

    def __init__(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        methods = kwargs.get("methods") or ()
        if "GET" in methods and "HEAD" not in methods:
            kwargs["methods"] = sorted({*methods, "HEAD"})
        super().__init__(path, endpoint, **kwargs)
