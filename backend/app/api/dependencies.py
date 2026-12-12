"""FastAPI dependencies shared by API routes."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request

from app.context import AppRuntime
from app.core.config import AppSettings, get_settings
from app.projects.errors import NoActiveProjectError
from app.projects.manager import OpenProject, ProjectManager


def get_runtime(request: Request) -> AppRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if not isinstance(runtime, AppRuntime):
        raise RuntimeError("Application runtime was not initialised on app.state.runtime")
    return runtime


def get_project_manager(runtime: RuntimeDep) -> ProjectManager:
    """Return the process project manager (created even without a launch folder)."""

    if runtime.project_manager is None:
        raise RuntimeError("Application runtime has no project manager")
    return runtime.project_manager


def get_open_project(manager: ProjectManagerDep) -> OpenProject:
    """Return the project currently open in *this* instance.

    Raises a readable 404 when nothing is open yet, which is exactly what the
    welcome screen needs to present its choices.
    """

    project = manager.current
    if project is None:
        raise NoActiveProjectError()
    return project


SettingsDep = Annotated[AppSettings, Depends(get_settings)]
RuntimeDep = Annotated[AppRuntime, Depends(get_runtime)]
ProjectManagerDep = Annotated[ProjectManager, Depends(get_project_manager)]
OpenProjectDep = Annotated[OpenProject, Depends(get_open_project)]


@lru_cache(maxsize=1)
def get_api_version() -> str:
    """Version of the HTTP API contract, independent of the app version."""

    return "1"


__all__ = [
    "AppRuntime",
    "OpenProjectDep",
    "ProjectManagerDep",
    "RuntimeDep",
    "SettingsDep",
    "get_api_version",
    "get_open_project",
    "get_project_manager",
    "get_runtime",
]
