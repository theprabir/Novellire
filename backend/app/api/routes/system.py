"""Basic application endpoints: health and API information."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter

from app import __version__
from app.api.dependencies import RuntimeDep, SettingsDep, get_api_version
from app.api.schemas import ApiInfo, ComponentHealth, HealthResponse

router = APIRouter(tags=["system"])

#: Features that are not yet implemented are reported honestly so the
#: interface never presents missing functionality as available. This mapping
#: is updated by the phase that actually delivers each feature.
_IMPLEMENTATION_STATUS: dict[str, Literal["available", "under_development"]] = {
    "health": "available",
    "application_info": "available",
    "projects": "under_development",
    "conversations": "under_development",
    "providers": "under_development",
    "workflows": "under_development",
    "manuscript_export": "under_development",
}


def _data_directory_component(data_dir: Path) -> ComponentHealth:
    """Check that the application data directory is usable."""

    name = "data_directory"
    if not data_dir.exists():
        # Not an error: the directory is created on first real use.
        return ComponentHealth(name=name, state="ok", detail="not created yet")
    try:
        probe = data_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError:
        return ComponentHealth(name=name, state="degraded", detail="not writable")
    return ComponentHealth(name=name, state="ok")


@router.api_route(
    "/health",
    methods=["GET", "HEAD"],
    response_model=HealthResponse,
    summary="Application health",
    include_in_schema=False,
)
@router.get("/health", response_model=HealthResponse, summary="Application health")
def health(settings: SettingsDep, runtime: RuntimeDep) -> HealthResponse:
    """Report whether the backend and its essential components are working."""

    components = [_data_directory_component(settings.data_dir)]
    overall = "ok" if all(component.state == "ok" for component in components) else "degraded"
    return HealthResponse(
        status=overall,
        app_version=__version__,
        api_version=get_api_version(),
        environment=settings.environment,
        uptime_seconds=round(max(0.0, time.monotonic() - runtime.booted_at), 3),
        server_time=datetime.now(UTC),
        components=components,
    )


@router.get("/info", response_model=ApiInfo, summary="Application information")
def info() -> ApiInfo:
    """Return safe, non-secret application information."""

    return ApiInfo(
        name="Novellire",
        version=__version__,
        api_version=get_api_version(),
        implementation_status=dict(_IMPLEMENTATION_STATUS),
    )
