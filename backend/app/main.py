"""FastAPI application factory.

This module is the single place where the application object is assembled,
so the development server, the packaged application and the tests all use an
identical configuration.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.routes import api_router
from app.context import AppRuntime
from app.core.config import APP_NAME, AppSettings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger
from app.core.security import new_launch_token
from app.middleware import LocalOnlyMiddleware
from app.projects.manager import ProjectManager

logger = get_logger("app")

#: Settings pinned by the most recently created application. Routes resolve
#: configuration through the ``SettingsDep`` dependency (:func:`get_settings`);
#: pinning keeps test and packaged applications deterministic.
_pinned_settings: list[AppSettings] = []


def _pinned_settings_provider() -> AppSettings:
    return _pinned_settings[-1] if _pinned_settings else get_settings()


def _pin_settings(settings: AppSettings) -> AppSettings:
    """Install *settings* as the active process settings."""

    _pinned_settings.clear()
    _pinned_settings.append(settings)
    return settings


@asynccontextmanager
async def _application_lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: AppSettings = app.state.settings
    runtime: AppRuntime = app.state.runtime
    logger.info(
        "%s %s starting (environment=%s, bind=%s)",
        APP_NAME,
        __version__,
        settings.environment,
        app.state.endpoint,
    )
    project = runtime.current_project
    if project is not None:
        logger.info("Active novel: %s (%s)", project.marker.name, project.layout.root)
    try:
        yield
    finally:
        # Releasing the lock on shutdown is what lets the novel be reopened
        # (and restores it) the next time Novellire starts.
        if runtime.project_manager is not None:
            runtime.project_manager.close()
        logger.info("%s stopped. Your novels are safe.", APP_NAME)


def _add_cors(app: FastAPI, settings: AppSettings) -> None:
    """Allow the development frontend (a separate Vite server) to call the API.

    Packaged builds are served by this backend itself, so no CORS is needed.
    ``LocalOnlyMiddleware`` still rejects any non-local browser origin.
    """

    if not settings.is_development or not settings.cors_origins:
        return
    logger.info("CORS enabled for origins: %s", ", ".join(settings.cors_origins))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )


def _mount_frontend(app: FastAPI, settings: AppSettings) -> None:
    """Serve the built single-page application from inside the backend.

    Development runs use the Vite dev server instead; this mount activates for
    packaged runs where ``frontend_dir`` points at the compiled frontend build.
    """

    frontend_dir: Path | None = settings.frontend_dir
    if frontend_dir is None:
        return
    index_html = frontend_dir / "index.html"
    if not index_html.is_file():
        logger.warning("frontend_dir %s has no index.html yet; the UI is not served", frontend_dir)
        return

    assets_dir = frontend_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    frontend_root = frontend_dir.resolve()

    def _serve(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")
        candidate = (frontend_root / path).resolve() if path else frontend_root
        try:
            candidate.relative_to(frontend_root)
        except ValueError:
            return FileResponse(index_html)
        if path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_html)

    @app.get("/", include_in_schema=False)
    def _frontend_index() -> FileResponse:
        return _serve("")

    @app.get("/{full_path:path}", include_in_schema=False)
    def _frontend(full_path: str) -> FileResponse:
        return _serve(full_path)

    logger.info("Serving built frontend from %s", frontend_dir)


def create_app(
    settings: AppSettings | None = None,
    *,
    runtime: AppRuntime | None = None,
    launch_token: str | None = None,
    serve_frontend: bool = True,
) -> FastAPI:
    """Build a fully configured FastAPI application.

    *runtime* carries the open novel and the stoppable server; it is created
    on demand for simple uses (tests, tooling). *launch_token* enables the
    extra protection for endpoints that can browse folders or stop the
    server.
    """

    resolved = _pin_settings(settings if settings is not None else get_settings())

    app = FastAPI(
        title=f"{APP_NAME} API",
        version=__version__,
        description="Local-first AI novel-writing studio.",
        lifespan=_application_lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    if runtime is None:
        runtime = AppRuntime(booted_at=time.monotonic())
    if runtime.project_manager is None:
        # Any instance that can open novels needs a manager; the launcher passes
        # its own so the port and launch token match the real server.
        runtime.attach_project_manager(
            ProjectManager(port=resolved.port, token=new_launch_token(), host=resolved.host)
        )

    # The launcher chooses the real port; settings keep the configured one.
    manager = runtime.project_manager
    configured = f"{resolved.host}:{resolved.port}"
    actual_endpoint = f"{resolved.host}:{manager.port}" if manager is not None else configured

    app.state.settings = resolved
    app.state.runtime = runtime
    app.state.endpoint = actual_endpoint

    register_exception_handlers(app)
    # Starlette runs the middleware added *last* first, so the local-only
    # guard is added after CORS to reject foreign origins before CORS
    # short-circuits preflight requests.
    _add_cors(app, resolved)
    app.add_middleware(LocalOnlyMiddleware, token=launch_token)

    app.include_router(api_router, prefix="/api")

    # Routes resolve configuration through ``SettingsDep``; pin it to the
    # settings this application was created with.
    app.dependency_overrides[get_settings] = _pinned_settings_provider

    if serve_frontend:
        _mount_frontend(app, resolved)

    return app
