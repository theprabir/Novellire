"""Cross-process project locking.

Two Novellire windows must never work on the same novel at the same time; it
would be a reliable way to corrupt the author's work.

The lock is a small JSON file inside ``.novellire/`` that records which
process owns the project, on which port and since when. Staleness is decided
by *the operating system* (does that process still exist and is that port
still ours), not by a timeout - a long writing session must never have its lock
stolen while it is still running.
"""

from __future__ import annotations

import os
import socket
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.app_files import InvalidDataFileError, read_json, write_json_atomic
from app.core.logging import get_logger

logger = get_logger("projects.lock")

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class ProjectLockInfo:
    """Contents of the project lock file."""

    project_id: str
    pid: int
    host: str
    port: int
    token: str
    started_at: datetime
    application_version: str | None = None

    @property
    def url(self) -> str:
        host = self.host if self.host not in {"0.0.0.0", "::", ""} else "127.0.0.1"
        return f"http://{host}:{self.port}"

    @classmethod
    def from_document(cls, document: Any) -> ProjectLockInfo:
        if not isinstance(document, dict):
            raise ValueError("lock document must be an object")
        started = document.get("started_at")
        parsed = datetime.fromisoformat(str(started)) if started else datetime.now(UTC)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return cls(
            project_id=str(document.get("project_id", "")),
            pid=int(document.get("pid", 0)),
            host=str(document.get("host", "127.0.0.1")),
            port=int(document.get("port", 0)),
            token=str(document.get("token", "")),
            started_at=parsed,
            application_version=(
                str(document["application_version"])
                if document.get("application_version")
                else None
            ),
        )

    def to_document(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "pid": self.pid,
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "started_at": self.started_at.isoformat(),
            "application_version": self.application_version,
        }


def process_exists(pid: int) -> bool:
    """Return ``True`` when a process with *pid* is currently running.

    Windows and POSIX are handled explicitly; anything unexpected is treated as
    "exists" so a lock is never stolen because of a probing failure.
    """

    if pid <= 0:
        return False
    if os.name == "nt":  # pragma: no cover - exercised on Windows only
        import ctypes

        process_query_limited_information = 0x1000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        # 87 = ERROR_INVALID_PARAMETER -> no such process.
        return bool(ctypes.get_last_error() != 87)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, but owned by another user
        return True
    except OSError:  # pragma: no cover - defensive
        return True
    return True


def port_is_accepting(host: str, port: int, timeout: float = 0.35) -> bool:
    """Return ``True`` when something is listening on *host*:*port*."""

    if port <= 0:
        return False
    candidate = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    try:
        with socket.create_connection((candidate, port), timeout=timeout):
            return True
    except OSError:
        return False


class ProjectLock:
    """An acquired lock on one novel folder."""

    def __init__(self, path: Path, info: ProjectLockInfo) -> None:
        self.path = path
        self.info = info
        self._released = False

    @property
    def url(self) -> str:
        return self.info.url

    def release(self) -> None:
        """Remove the lock file if we still own it."""

        if self._released:
            return
        self._released = True
        try:
            current = read_json(self.path)
            if ProjectLockInfo.from_document(current).token != self.info.token:
                return  # somebody else owns it now; leave it alone
        except (OSError, InvalidDataFileError, ValueError):
            pass
        with suppress(OSError):
            self.path.unlink(missing_ok=True)

    def __enter__(self) -> ProjectLock:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.release()


def read_lock(path: Path) -> ProjectLockInfo | None:
    """Return the recorded lock, or ``None`` when absent/unreadable."""

    if not path.is_file():
        return None
    try:
        return ProjectLockInfo.from_document(read_json(path))
    except (InvalidDataFileError, ValueError):
        logger.warning("Ignoring an unreadable project lock file at %s", path)
        return None


def lock_is_active(info: ProjectLockInfo) -> bool:
    """Return ``True`` when *info* still describes a live Novellire instance.

    An instance is considered live when its process exists **and** its server is
    still listening. Either signal missing means the lock is stale (for example
    after a crash or a forced shutdown).

    The *same* process is always considered live: two ``ProjectManager``
    instances inside one Novellire (the API and an inspection helper, say) must
    not steal each other's project.
    """

    if info.pid == os.getpid():
        return True
    if not process_exists(info.pid):
        return False
    return port_is_accepting(info.host, info.port)


def acquire_lock(
    path: Path,
    *,
    project_id: str,
    port: int,
    token: str,
    host: str = "127.0.0.1",
    application_version: str | None = None,
) -> tuple[ProjectLock | None, ProjectLockInfo | None]:
    """Try to take the lock for a project.

    Returns ``(lock, holder)``:

    * ``(ProjectLock, None)`` - we own the project. Re-opening the same novel
      from the same process (for example one backend serving several requests)
      refreshes its own lock instead of colliding with it.
    * ``(None, holder)`` - another live Novellire instance owns it.

    A stale lock (dead process or closed port) is replaced, which is what
    allows reopening a novel after Novellire was closed unexpectedly.
    """

    existing = read_lock(path)
    if existing is not None and existing.token != token and lock_is_active(existing):
        return None, existing

    info = ProjectLockInfo(
        project_id=project_id,
        pid=os.getpid(),
        host=host,
        port=port,
        token=token,
        started_at=datetime.now(UTC),
        application_version=application_version,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, info.to_document(), overwrite=True)

    # Another process may have written in the same instant; the last writer
    # wins, and only the owner sees its own token.
    written = read_lock(path)
    if written is None or written.token != token:
        return None, written
    return ProjectLock(path, info), None


__all__ = [
    "ProjectLock",
    "ProjectLockInfo",
    "acquire_lock",
    "lock_is_active",
    "port_is_accepting",
    "process_exists",
    "read_lock",
]
