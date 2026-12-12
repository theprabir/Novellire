"""Instance discovery for one Novellire server on this computer.

A single backend serves all novel folders; each folder chooses which project is
active. To reuse a running backend (and to refuse two backends on the same
port), every server publishes a small *runtime payload* file next to the
instance registry in the application data directory:

``<data dir>/runtime/instances/<pid>-<port>.json``

The payload contains everything a second invocation of ``novellire`` needs:
address, launch token, PID, start time and the version, so ``novellire stop``
and "Novellire is already running" messages never need to guess.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.app_files import InvalidDataFileError, read_json, write_json_atomic
from app.core.logging import get_logger

logger = get_logger("runtime.registry")

RUNTIME_DIR_NAME = "runtime"
INSTANCES_DIR_NAME = "instances"


@dataclass(frozen=True)
class RuntimePayload:
    """Everything another Novellire process needs to know about this server."""

    pid: int
    host: str
    port: int
    token: str
    version: str
    started_at: datetime
    project_root: str | None = None
    project_name: str | None = None
    project_id: str | None = None
    ui_url: str | None = None

    @property
    def base_url(self) -> str:
        host = self.host if self.host not in {"0.0.0.0", "::", ""} else "127.0.0.1"
        return f"http://{host}:{self.port}"

    @classmethod
    def from_document(cls, document: Any) -> RuntimePayload:
        if not isinstance(document, dict):
            raise ValueError("runtime payload must be an object")
        started = document.get("started_at") or datetime.now(UTC).isoformat()
        parsed = datetime.fromisoformat(str(started))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return cls(
            pid=int(document["pid"]),
            host=str(document.get("host", "127.0.0.1")),
            port=int(document["port"]),
            token=str(document.get("token", "")),
            version=str(document.get("version", "")),
            started_at=parsed,
            project_root=document.get("project_root"),
            project_name=document.get("project_name"),
            project_id=document.get("project_id"),
            ui_url=document.get("ui_url"),
        )

    def to_document(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "version": self.version,
            "started_at": self.started_at.isoformat(),
            "project_root": self.project_root,
            "project_name": self.project_name,
            "project_id": self.project_id,
            "ui_url": self.ui_url,
        }

    def with_project(self, *, root: Path, name: str, project_id: str) -> RuntimePayload:
        """Return a copy describing the currently active project."""

        from dataclasses import replace

        return replace(
            self,
            project_root=str(root),
            project_name=name,
            project_id=project_id,
        )


class InstanceRegistry:
    """Publishes this server's runtime payload for other processes."""

    def __init__(self, data_dir: Path, payload: RuntimePayload) -> None:
        self.directory = data_dir / RUNTIME_DIR_NAME / INSTANCES_DIR_NAME
        self.payload = payload
        self.path = self.directory / f"{payload.pid}-{payload.port}.json"

    def publish(self) -> None:
        """Create or refresh the payload file."""

        write_json_atomic(self.path, self.payload.to_document(), overwrite=True)
        logger.debug("Published runtime payload at %s", self.path)

    def update_project(self, *, root: Path, name: str, project_id: str) -> None:
        self.payload = self.payload.with_project(root=root, name=name, project_id=project_id)
        self.publish()

    def remove(self) -> None:
        """Delete the payload file (called on shutdown)."""

        try:
            self.path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best effort cleanup
            logger.warning("Could not remove the runtime payload %s", self.path)


def list_instance_payloads(data_dir: Path) -> list[RuntimePayload]:
    """Read every published payload; unreadable files are ignored."""

    directory = data_dir / RUNTIME_DIR_NAME / INSTANCES_DIR_NAME
    if not directory.is_dir():
        return []
    payloads: list[RuntimePayload] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payloads.append(RuntimePayload.from_document(read_json(path)))
        except (InvalidDataFileError, ValueError, KeyError):
            logger.debug("Skipping unreadable runtime payload %s", path)
    return payloads


def remove_payload_file(data_dir: Path, payload: RuntimePayload) -> None:
    """Delete the payload file belonging to *payload*."""

    path = data_dir / RUNTIME_DIR_NAME / INSTANCES_DIR_NAME / f"{payload.pid}-{payload.port}.json"
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def payload_path(data_dir: Path, pid: int, port: int) -> Path:
    return data_dir / RUNTIME_DIR_NAME / INSTANCES_DIR_NAME / f"{pid}-{port}.json"


def process_started_at(pid: int) -> datetime | None:  # pragma: no cover - OS specific
    """Start time of *pid* when the platform exposes it (Windows)."""

    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            creation = wintypes.FILETIME()
            exit_time = wintypes.FILETIME()
            kernel = wintypes.FILETIME()
            user = wintypes.FILETIME()
            if not kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel),
                ctypes.byref(user),
            ):
                return None
            ticks = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
            unix_seconds = ticks / 10_000_000 - 11_644_473_600
            return datetime.fromtimestamp(unix_seconds, tz=UTC)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # pragma: no cover - purely informational
        return None
