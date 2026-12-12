"""Real integration tests: the backend must start and answer over TCP.

These tests run the actual ASGI server in a thread on a real port, which is
closer to how the desktop application behaves than the in-process test client.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterator

import httpx
import pytest
import uvicorn
from app.core.config import AppSettings
from app.main import create_app


def _wait_until(predicate: Callable[[], bool], timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def _port_is_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture()
def running_server(settings: AppSettings, free_port: int) -> Iterator[str]:
    application_settings = settings.model_copy(update={"environment": "development"})
    config = uvicorn.Config(
        create_app(application_settings),
        host="127.0.0.1",
        port=free_port,
        log_level="warning",
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="novellire-test-server", daemon=True)
    thread.start()
    if not _wait_until(lambda: _port_is_open(free_port)):
        server.should_exit = True
        pytest.fail("The backend did not start listening within the timeout.")
    yield f"http://127.0.0.1:{free_port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.mark.integration
def test_backend_serves_health_over_http(running_server: str) -> None:
    response = httpx.get(f"{running_server}/api/health", timeout=5)
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.integration
def test_backend_sends_cors_headers_for_development_frontend(running_server: str) -> None:
    response = httpx.get(
        f"{running_server}/api/health", headers={"Origin": "http://localhost:5173"}, timeout=5
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


@pytest.mark.integration
def test_foreign_origins_are_refused_over_http(running_server: str) -> None:
    response = httpx.get(
        f"{running_server}/api/health", headers={"Origin": "https://evil.example.com"}, timeout=5
    )
    assert response.status_code == 403
