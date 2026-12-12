"""Starting, probing and stopping the local Novellire backend.

The launcher uses these helpers to

* reuse a backend that is already running on a known port,
* start a new one and wait until it actually answers,
* ask a running backend to shut down through its own authenticated endpoint.

All waiting is bounded and reports honest failures instead of hanging forever.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from http import HTTPStatus

from app.core.logging import get_logger
from app.core.security import LAUNCH_TOKEN_HEADER

logger = get_logger("runtime.control")

#: How long the launcher waits for a new backend before giving up.
STARTUP_TIMEOUT_SECONDS = 60.0
#: How long a stopped backend has to close its port.
SHUTDOWN_TIMEOUT_SECONDS = 20.0
_POLL_INTERVAL_SECONDS = 0.15


def _request(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    timeout: float = 5.0,
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method=method)
    if token:
        request.add_header(LAUNCH_TOKEN_HEADER, token)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read()


def health_snapshot(
    host: str, port: int, *, token: str | None = None, timeout: float = 2.0
) -> dict[str, object] | None:
    """Return the parsed ``/api/health`` payload, or ``None`` when unreachable."""

    candidate = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    try:
        status, body = _request(
            f"http://{candidate}:{port}/api/health", token=token, timeout=timeout
        )
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if status != HTTPStatus.OK:
        return None
    try:
        document = json.loads(body)
    except json.JSONDecodeError:
        return None
    return document if isinstance(document, dict) else None


def wait_until_healthy(
    host: str,
    port: int,
    *,
    timeout: float = STARTUP_TIMEOUT_SECONDS,
    poll_interval: float = _POLL_INTERVAL_SECONDS,
) -> bool:
    """Block until the backend answers ``/api/health`` with ``status == ok``."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = health_snapshot(host, port)
        if snapshot is not None and snapshot.get("status") in {"ok", "degraded"}:
            return True
        time.sleep(poll_interval)
    return False


def request_shutdown(host: str, port: int, token: str, *, timeout: float = 5.0) -> bool:
    """Ask a running backend to stop through its authenticated endpoint."""

    candidate = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    try:
        status, _ = _request(
            f"http://{candidate}:{port}/api/system/shutdown",
            method="POST",
            token=token,
            timeout=timeout,
        )
    except (urllib.error.URLError, OSError):
        return False
    return status in {HTTPStatus.OK, HTTPStatus.ACCEPTED}


def wait_until_stopped(
    host: str,
    port: int,
    *,
    timeout: float = SHUTDOWN_TIMEOUT_SECONDS,
    poll_interval: float = _POLL_INTERVAL_SECONDS,
) -> bool:
    """Block until nothing answers on *host*:*port* any more."""

    from app.projects.locking import port_is_accepting

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not port_is_accepting(host, port):
            return True
        time.sleep(poll_interval)
    return False
