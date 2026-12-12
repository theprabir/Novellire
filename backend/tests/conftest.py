"""Shared pytest fixtures for the Novellire backend test suite."""

from __future__ import annotations

import socket
import sys
from collections.abc import Iterator
from pathlib import Path

import app.core.config as config_module
import pytest
from app.core.config import AppSettings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def tmp_data_dir(tmp_path: Path) -> Path:
    """An isolated application data directory for a single test."""

    directory = tmp_path / "appdata"
    directory.mkdir()
    return directory


@pytest.fixture()
def settings(tmp_data_dir: Path) -> AppSettings:
    """Deterministic test settings (never touch user directories)."""

    return AppSettings(
        environment="test",
        host="127.0.0.1",
        port=8000,
        log_level="DEBUG",
        data_dir=tmp_data_dir,
        frontend_dir=None,
        cors_origins=("http://localhost:5173",),
    )


@pytest.fixture()
def client(settings: AppSettings) -> Iterator[TestClient]:
    """A test client bound to a freshly created application."""

    application = create_app(settings)
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _isolate_settings_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure each test sees a clean, isolated settings cache."""

    monkeypatch.delenv("NOVELLIRE_HOST", raising=False)
    monkeypatch.delenv("NOVELLIRE_ENVIRONMENT", raising=False)
    config_module.reset_settings_cache()
    yield
    config_module.reset_settings_cache()


@pytest.fixture()
def free_port() -> int:
    """Return a port that is currently free on localhost."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def python_executable() -> str:
    """The interpreter running the tests (used for subprocess tests)."""

    return sys.executable
