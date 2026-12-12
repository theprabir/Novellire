"""Application-level exception hierarchy and API error handling.

Errors are always converted into a *user-facing* message that a
non-technical author can understand, while a stable machine-readable ``code``
supports the interface (e.g. showing recovery actions). Internal details are
logged but not exposed to the browser.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger("errors")


class NovellireError(Exception):
    """Base class for expected, user-presentable application errors."""

    code: str = "novellire_error"
    http_status: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_message: str = (
        "Something went wrong inside Novellire. Your project data is safe. "
        "Please try again, and check the log if the problem continues."
    )

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None):
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class ConfigurationError(NovellireError):
    """The application is misconfigured in a way the user can fix."""

    code = "configuration_error"
    default_message = (
        "Novellire is not configured correctly. Check the application settings and try again."
    )


class NotFoundError(NovellireError):
    code = "not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "The requested item could not be found."


_GENERIC_VALIDATION_MESSAGE = "Some of the information sent is not valid. Please check your input."


def _validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Describe validation problems in plain field names (no request internals)."""

    details: list[dict[str, Any]] = []
    for error in exc.errors():
        parts = [
            str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path"}
        ]
        details.append(
            {"field": ".".join(parts) or "request", "reason": str(error.get("msg", "invalid"))}
        )
    return details


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent, user-friendly error responses to *app*."""

    @app.exception_handler(NovellireError)
    async def _handle_novellire_error(_: Request, exc: NovellireError) -> JSONResponse:
        logger.warning("Application error [%s]: %s", exc.code, exc.message)
        return JSONResponse(status_code=exc.http_status, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_request",
                    "message": _GENERIC_VALIDATION_MESSAGE,
                    "details": {"problems": _validation_details(exc)},
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) and exc.detail else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": "http_error", "message": message, "details": {}}},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error while handling a request")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_error",
                    "message": (
                        "Novellire hit an unexpected problem. Your project data is safe. "
                        "Please try again, and check the log if this keeps happening."
                    ),
                    "details": {"type": type(exc).__name__},
                }
            },
        )
