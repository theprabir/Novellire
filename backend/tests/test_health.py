"""Tests for the engineering health endpoint (used by the UI and the CLI)."""

from __future__ import annotations

from pathlib import Path

from app.core.config import AppSettings
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_version"]
    assert payload["api_version"] == "1"
    assert payload["environment"] == "test"
    assert payload["uptime_seconds"] >= 0
    assert payload["server_time"]
    components = {component["name"]: component for component in payload["components"]}
    assert components["data_directory"]["state"] == "ok"


def test_health_reports_missing_data_directory_as_ok(tmp_path: Path, settings: AppSettings) -> None:
    missing = settings.model_copy(update={"data_dir": tmp_path / "not-yet"})
    with TestClient(create_app(missing)) as client:
        payload = client.get("/api/health").json()
    component = next(c for c in payload["components"] if c["name"] == "data_directory")
    assert component["state"] == "ok"
    assert component["detail"] == "not created yet"


def test_health_reports_unwritable_data_directory(tmp_path: Path, settings: AppSettings) -> None:
    directory = tmp_path / "readonly"
    directory.mkdir()
    # A directory where the probe file is expected makes the write fail on
    # every platform, avoiding chmod differences between Windows and POSIX.
    (directory / ".write_probe").mkdir()

    blocked = settings.model_copy(update={"data_dir": directory})
    with TestClient(create_app(blocked)) as client:
        payload = client.get("/api/health").json()

    component = next(c for c in payload["components"] if c["name"] == "data_directory")
    assert payload["status"] == "degraded"
    assert component["state"] == "degraded"
    assert component["detail"] == "not writable"


def test_health_contains_no_secrets_or_paths(client: TestClient) -> None:
    body = client.get("/api/health").text
    assert "api_key" not in body.lower()
    assert "sk-" not in body


def test_info_reports_implementation_status_honestly(client: TestClient) -> None:
    payload = client.get("/api/info").json()
    assert payload["name"] == "Novellire"
    assert payload["implementation_status"]["health"] == "available"
    assert payload["implementation_status"]["projects"] == "available"
    assert payload["implementation_status"]["conversations"] == "available"
    # Delivered by later phases and therefore still marked as unavailable.
    assert payload["implementation_status"]["providers"] == "under_development"
    assert payload["implementation_status"]["workflows"] == "under_development"


def test_unknown_api_route_returns_structured_error(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert isinstance(body["error"]["message"], str)


def test_openapi_schema_lists_api_routes(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    assert {"/api/health", "/api/info", "/api/project"} <= set(schema["paths"])


def test_head_request_on_health(client: TestClient) -> None:
    response = client.head("/api/health")
    assert response.status_code == 200
