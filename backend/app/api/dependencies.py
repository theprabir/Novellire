"""FastAPI dependencies shared by API routes."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import AppSettings, get_settings


class AppRuntime:
    """Process-wide runtime information shared by API routes.

    The start time is required for uptime reporting and is intentionally
    independent from the settings object so that tests can construct a
    runtime without touching environment variables.
    """

    def __init__(self, booted_at: float) -> None:
        self.booted_at = booted_at


def get_runtime(request: Request) -> AppRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if not isinstance(runtime, AppRuntime):
        raise RuntimeError("Application runtime was not initialised on app.state.runtime")
    return runtime


SettingsDep = Annotated[AppSettings, Depends(get_settings)]
RuntimeDep = Annotated[AppRuntime, Depends(get_runtime)]


@lru_cache(maxsize=1)
def get_api_version() -> str:
    """Version of the HTTP API contract, independent of the app version."""

    return "1"
