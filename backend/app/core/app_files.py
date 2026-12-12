"""Safe, atomic access to small JSON files owned by Novellire.

Project markers, runtime payloads and (later) instance registries are small
JSON documents whose integrity matters: a half-written file must never be
observed, and two Novellire processes must never corrupt each other's files.

Rules enforced here:

* Writes are atomic (temporary file in the same directory + ``os.replace``).
* Writes never silently overwrite somebody else's file; callers opt in
  explicitly when replacement is intended.
* Files are created with owner-only permissions where the platform supports it.
* Corrupt files raise a readable :class:`InvalidDataFileError` instead of a
  traceback, and the broken file is preserved for inspection.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import status

from app.core.exceptions import NovellireError


class InvalidDataFileError(NovellireError):
    """A Novellire JSON file exists but cannot be read."""

    code = "invalid_data_file"
    http_status = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_message = (
        "Novellire found a damaged project file and did not change it. "
        "Restore it from a backup or contact support before continuing."
    )


def read_json(path: Path) -> Any:
    """Read and parse the JSON document stored at *path*.

    Raises :class:`InvalidDataFileError` when the file is unreadable or is not
    valid JSON, so the caller can surface a friendly message instead of a
    traceback.
    """

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InvalidDataFileError(
            f"Novellire could not read {path.name}. Check that the file is accessible.",
            details={"file": path.name, "reason": "unreadable"},
        ) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidDataFileError(
            f"{path.name} is damaged and cannot be read.",
            details={"file": path.name, "reason": "invalid_json", "line": exc.lineno},
        ) from exc


def _restrict_permissions(path: Path) -> None:
    """Make *path* readable only by the current user where supported."""

    if os.name != "posix":
        return
    with contextlib.suppress(OSError):  # permissions are best effort on POSIX
        path.chmod(0o600)


def write_json_atomic(path: Path, payload: Any, *, overwrite: bool = False) -> None:
    """Write *payload* to *path* atomically.

    The document is written to a temporary file in the same directory and then
    moved into place, so readers either see the previous complete file or the
    new complete file - never a partial one.

    With ``overwrite=False`` (the default) an existing file raises
    :class:`FileExistsError`; this keeps "never overwrite the user's work"
    an explicit decision rather than an accident.
    """

    if not overwrite and path.exists():
        raise FileExistsError(f"{path} already exists; refusing to overwrite it.")

    path.parent.mkdir(parents=True, exist_ok=True)
    serialised = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False) + "\n"

    handle_fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}-", suffix=".tmp", dir=path.parent
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialised)
            handle.flush()
            os.fsync(handle.fileno())
        _restrict_permissions(temporary_path)
        if not overwrite and path.exists():
            raise FileExistsError(f"{path} already exists; refusing to overwrite it.")
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
