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
from app.api.dependencies import AppRuntime
from app.api.routes import api_router
from app.core.config import APP_NAME, AppSettings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger
from app.middleware import LocalOnlyMiddleware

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
    logger.info(
        "%s %s starting (environment=%s, bind=%s)",
        APP_NAME,
        __version__,
        settings.environment,
        f"{settings.host}:{settings.port}",
    )
    try:
        yield
    finally:
        logger.info("%s stopped.", APP_NAME)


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


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Build a fully configured FastAPI application."""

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

    app.state.settings = resolved
    app.state.runtime = AppRuntime(booted_at=time.monotonic())

    register_exception_handlers(app)
    # Starlette runs the middleware added *last* first, so the local-only
    # guard is added after CORS to reject foreign origins before CORS
    # short-circuits preflight requests.
    _add_cors(app, resolved)
    app.add_middleware(LocalOnlyMiddleware)

    app.include_router(api_router, prefix="/api")

    # Routes resolve configuration through ``SettingsDep``; pin it to the
    # settings this application was created with.
    app.dependency_overrides[get_settings] = _pinned_settings_provider

    _mount_frontend(app, resolved)

    return app
