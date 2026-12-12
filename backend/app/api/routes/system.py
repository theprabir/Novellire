"""Basic application endpoints: health, API information, status and shutdown."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter

from app import __version__
from app.api.dependencies import RuntimeDep, SettingsDep, get_api_version
from app.api.schemas import (
    ApiInfo,
    ApplicationSystemStatus,
    ComponentHealth,
    HealthResponse,
    ShutdownResponse,
)
from app.core.exceptions import ConfigurationError
from app.core.logging import get_logger

router = APIRouter(tags=["system"])
logger = get_logger("api.system")

#: Features that are not yet implemented are reported honestly so the
#: interface never presents missing functionality as available. This mapping
#: is updated by the phase that actually delivers each feature.
_IMPLEMENTATION_STATUS: dict[str, Literal["available", "under_development"]] = {
    "health": "available",
    "application_info": "available",
    "projects": "available",
    "project_restoration": "available",
    "conversations": "under_development",
    "providers": "under_development",
    "workflows": "under_development",
    "manuscript_export": "under_development",
}

#: How long the server waits before stopping, so the response can be sent.
_SHUTDOWN_GRACE_SECONDS = 0.4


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


@router.get("/system/status", response_model=ApplicationSystemStatus, summary="Server status")
def system_status(settings: SettingsDep, runtime: RuntimeDep) -> ApplicationSystemStatus:
    """Describe this running instance and what it has open."""

    project = runtime.project_manager.current if runtime.project_manager else None
    return ApplicationSystemStatus(
        app_version=__version__,
        api_version=get_api_version(),
        environment=settings.environment,
        host=settings.host,
        port=settings.port,
        launch_folder=runtime.launch_folder,
        project_open=project is not None,
        project_name=project.marker.name if project else None,
        project_id=project.marker.project_id if project else None,
    )


@router.post(
    "/system/shutdown",
    response_model=ShutdownResponse,
    summary="Stop Novellire",
    description=(
        "Asks this Novellire instance to stop. The request must come from the "
        "Novellire window itself (launch token) or from a local tool such as the "
        "novellire command."
    ),
)
def shutdown(runtime: RuntimeDep) -> ShutdownResponse:
    """Stop the backend and release the open novel's lock."""

    server = getattr(runtime, "server", None)
    if server is None:
        # Running under a server that cannot be stopped programmatically
        # (for example an embedded test client): refuse instead of pretending.
        raise ConfigurationError(
            "Novellire cannot stop itself in this mode. Please close the terminal running "
            "Novellire instead."
        )

    logger.info("Shutdown requested through the API; stopping the local server.")

    def _stop() -> None:
        # Uvicorn checks this flag between requests and runs its shutdown
        # sequence, which closes the database session and releases the lock.
        server.should_exit = True

    timer = threading.Timer(_SHUTDOWN_GRACE_SECONDS, _stop)
    timer.daemon = True
    timer.start()
    return ShutdownResponse(stopping=True)
