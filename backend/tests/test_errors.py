"""Tests for API error handling."""

from __future__ import annotations

from app.core.exceptions import NotFoundError, register_exception_handlers
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _app_with_raising_routes() -> FastAPI:
    application = FastAPI()

    @application.get("/known")
    def _known() -> dict[str, str]:
        raise NotFoundError("The character 'Ada' does not exist.")

    @application.get("/boom")
    def _boom() -> dict[str, str]:
        raise RuntimeError("internal detail that must not leak to the browser")

    @application.get("/needs-number")
    def _needs_number(count: int) -> dict[str, int]:
        return {"count": count}

    register_exception_handlers(application)
    return application


def test_known_error_uses_user_facing_payload() -> None:
    with TestClient(_app_with_raising_routes(), raise_server_exceptions=False) as client:
        response = client.get("/known")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"] == "The character 'Ada' does not exist."


def test_unexpected_errors_are_sanitised() -> None:
    with TestClient(_app_with_raising_routes(), raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert "internal detail" not in response.text
    assert body["error"]["details"]["type"] == "RuntimeError"
    assert "safe" in body["error"]["message"].lower()


def test_validation_errors_are_explained_plainly() -> None:
    with TestClient(_app_with_raising_routes()) as client:
        response = client.get("/needs-number", params={"count": "many"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "invalid_request"
    problems = body["error"]["details"]["problems"]
    assert problems and problems[0]["field"] == "count"
