"""Project backups, restore and portable export/import.

A backup is a single zip file inside ``.novellire/backups`` that holds the
project database, the marker and settings, and the author's document folders.
An export is the same archive, written to a folder you choose inside the
novel. An import turns such an archive back into a working novel folder.

Rules this module keeps:

* Nothing outside the novel folder is written.
* A restore is always preceded by a fresh backup of the current state.
* Archive members are validated before extraction (no absolute paths, no
  ``..`` escapes).
* Every backup and export is recorded in the project database.
"""

from __future__ import annotations

import os
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import status
from sqlmodel import col, select

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import BackupRecord, ExportJob, Project
from app.database.session import (
    close_project_database,
    get_engine,
    init_database,
    session_scope,
)
from app.projects.errors import (
    ProjectAlreadyInitialisedError,
    ProjectPathInvalidError,
)
from app.projects.layout import ProjectLayout
from app.projects.marker import ProjectMarker

logger = get_logger("projects.backup")

BACKUP_DIR = ".novellire/backups"
EXPORT_DIR = ".novellire/exports"
DEFAULT_RETENTION = 5
MAX_RETENTION = 50

#: Author-facing folders that belong in a backup and an export.
_DOCUMENT_DIRS: tuple[str, ...] = (
    "StoryBible",
    "Plot",
    "Chapters",
    "Manuscript",
    "Research",
    "Reports",
    "Attachments",
)

#: Files that always travel with the novel.
_META_FILES: tuple[str, ...] = (
    ".novellire/project.json",
    ".novellire/settings.json",
    ".novellire/project.db",
    "README.md",
)


class BackupError(NovellireError):
    """A backup could not be created or read."""

    code = "backup_failed"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "Novellire could not create the backup. Nothing was changed."


class RestoreError(NovellireError):
    """A backup could not be restored."""

    code = "backup_restore_failed"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = (
        "Novellire could not restore that backup. Your current novel is unchanged."
    )


class ExportError(NovellireError):
    """A portable export could not be written."""

    code = "project_export_failed"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "Novellire could not write the export file. Nothing was changed."


class ProjectImportError(NovellireError):
    """An archive could not be imported as a novel."""

    code = "project_import_failed"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = (
        "Novellire could not import that file. Choose a Novellire export archive."
    )


# -- helpers -----------------------------------------------------------------


def _utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _rel(project_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError as exc:
        raise ProjectPathInvalidError(
            "Novellire only writes inside the novel folder.",
            details={"reason": "path_traversal"},
        ) from exc


def _checkpoint(project_root: Path) -> None:
    """Flush the write-ahead log so the database file is complete."""

    try:
        engine = get_engine(project_root)
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:  # pragma: no cover - a missing database is not fatal
        logger.warning("Could not checkpoint the database for %s", project_root)


def _write_archive(project_root: Path, destination: Path) -> int:
    """Write the project archive to *destination*; return the file count."""

    project_root = project_root.resolve()
    ProjectLayout(root=project_root).require_marker()
    _checkpoint(project_root)

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    count = 0
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for relative in _META_FILES:
                path = project_root / relative
                if path.is_file():
                    archive.write(path, relative)
                    count += 1
            for folder in _DOCUMENT_DIRS:
                base = project_root / folder
                if not base.is_dir():
                    continue
                for path in sorted(base.rglob("*")):
                    if not path.is_file():
                        continue
                    relative = path.relative_to(project_root).as_posix()
                    archive.write(path, relative)
                    count += 1
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return count


def _archive_has_project(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return ".novellire/project.json" in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def _safe_extract(archive: zipfile.ZipFile, destination: Path) -> None:
    """Extract *archive* into *destination*, refusing unsafe members."""

    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or ":" in parts[0] or ".." in parts:
            raise ProjectImportError(
                "That archive contains an unsafe file path and was not imported."
            )
    archive.extractall(destination)


def prune_backups(project_root: Path, keep: int = DEFAULT_RETENTION) -> int:
    """Delete the oldest backups so at most *keep* remain. Returns the count."""

    keep = max(1, min(int(keep), MAX_RETENTION))
    directory = project_root / BACKUP_DIR
    if not directory.is_dir():
        return 0

    files = sorted(directory.glob("backup_*.zip"), reverse=True)
    removed = 0
    for stale in files[keep:]:
        relative = _rel(project_root, stale)
        stale.unlink(missing_ok=True)
        removed += 1
        with session_scope(project_root) as session:
            records = session.scalars(
                select(BackupRecord).where(BackupRecord.storage_path == relative)
            ).all()
            for record in records:
                session.delete(record)
    return removed


def _record_backup_file(project_root: Path, relative: str, backup_type: str) -> None:
    """Record a backup file that already exists on disk.

    A restore replaces the database with the archived copy, so the row of the
    safety backup taken just before the restore is gone. Recording the file
    again keeps it visible in the backup history.
    """

    path = project_root / relative
    if not path.is_file():
        return
    marker = ProjectLayout(root=project_root).require_marker()
    with session_scope(project_root) as session:
        existing = session.scalars(
            select(BackupRecord).where(BackupRecord.storage_path == relative)
        ).first()
        if existing is not None:
            return
        session.add(
            BackupRecord(
                project_id=marker.project_id,
                backup_type=backup_type,
                storage_path=relative,
                size_bytes=path.stat().st_size,
                includes_database=True,
                includes_documents=True,
                status="verified",
                verified_at=datetime.now(UTC),
            )
        )


def ensure_project_record(project_root: Path) -> None:
    """Keep the ``projects`` table in step with ``project.json``."""

    marker = ProjectLayout(root=project_root).require_marker()
    with session_scope(project_root) as session:
        record = session.get(Project, marker.project_id)
        if record is None:
            session.add(
                Project(
                    project_id=marker.project_id,
                    name=marker.name,
                    format_version=marker.format_version,
                    created_at=marker.created_at,
                    last_modified_at=marker.last_modified_at,
                    last_opened_at=marker.last_opened_at,
                )
            )
        else:
            record.name = marker.name
            record.last_opened_at = marker.last_opened_at


# -- backups -----------------------------------------------------------------


def create_backup(
    project_root: Path,
    *,
    backup_type: str = "manual",
    retention: int = DEFAULT_RETENTION,
) -> dict[str, Any]:
    """Create a backup of the project and record it."""

    root = project_root.resolve()
    layout = ProjectLayout(root=root)
    marker = layout.require_marker()
    if not layout.database_path.is_file():
        raise BackupError(
            "This novel has no database yet, so there is nothing to back up.",
            details={"reason": "no_database"},
        )

    init_database(root)
    ensure_project_record(root)

    filename = f"backup_{_utc_stamp()}_{backup_type}.zip"
    path = root / BACKUP_DIR / filename
    if path.exists():
        path = path.with_name(path.stem + f"_{uuid.uuid4().hex[:6]}.zip")

    try:
        count = _write_archive(root, path)
    except NovellireError:
        raise
    except OSError as exc:
        raise BackupError(
            "Novellire could not write the backup file. Check free disk space.",
            details={"reason": "write_failed"},
        ) from exc

    status_value = "verified" if _archive_has_project(path) else "failed"
    relative = _rel(root, path)
    with session_scope(root) as session:
        session.add(
            BackupRecord(
                project_id=marker.project_id,
                backup_type=backup_type,
                storage_path=relative,
                size_bytes=path.stat().st_size,
                includes_database=True,
                includes_documents=count > 0,
                status=status_value,
                verified_at=datetime.now(UTC) if status_value == "verified" else None,
            )
        )

    prune_backups(root, retention)
    logger.info("Created %s backup %s (%d files)", backup_type, relative, count)
    return {
        "backup_type": backup_type,
        "file": relative,
        "size_bytes": path.stat().st_size,
        "files": count,
        "status": status_value,
        "created_at": datetime.now(UTC).isoformat(),
    }


def list_backups(project_root: Path) -> list[dict[str, Any]]:
    """Return the backup history, newest first, with file existence."""

    root = project_root.resolve()
    ProjectLayout(root=root).require_marker()
    with session_scope(root) as session:
        records = session.scalars(
            select(BackupRecord).order_by(col(BackupRecord.created_at).desc())
        ).all()
        return [
            {
                "backup_id": record.backup_id,
                "backup_type": record.backup_type,
                "file": record.storage_path,
                "size_bytes": record.size_bytes,
                "status": record.status,
                "created_at": record.created_at.isoformat(),
                "exists": (root / record.storage_path).is_file(),
            }
            for record in records
        ]


def restore_backup(project_root: Path, backup_id: str) -> dict[str, Any]:
    """Restore the project from *backup_id*, keeping a copy of current state."""

    root = project_root.resolve()
    ProjectLayout(root=root).require_marker()

    with session_scope(root) as session:
        record = session.get(BackupRecord, backup_id)
    if record is None:
        raise RestoreError("That backup is not in this novel's history.")

    archive_path = (root / record.storage_path).resolve()
    if not archive_path.is_file():
        raise RestoreError("That backup file is missing from the novel folder.")
    if not _archive_has_project(archive_path):
        raise RestoreError("That file is not a valid Novellire backup.")

    safety = create_backup(root, backup_type="pre_restore")

    close_project_database(root)

    staging = root / ".novellire" / f".restore-{uuid.uuid4().hex[:8]}"
    restored = 0
    try:
        with zipfile.ZipFile(archive_path) as archive:
            _safe_extract(archive, staging)
        ProjectLayout(root=staging).require_marker()

        for path in sorted(staging.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(staging)
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            restored += 1
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    init_database(root)
    ensure_project_record(root)
    _record_backup_file(root, safety["file"], "pre_restore")
    logger.info("Restored backup %s (%d files)", backup_id, restored)
    return {
        "backup_id": backup_id,
        "restored_files": restored,
        "database_restored": True,
        "pre_restore_backup": safety["file"],
    }


# -- export and import --------------------------------------------------------


def export_project(project_root: Path, destination: str | None = None) -> dict[str, Any]:
    """Write a portable copy of the novel inside its own folder."""

    root = project_root.resolve()
    marker = ProjectLayout(root=root).require_marker()

    if destination is None:
        target_dir = root / EXPORT_DIR
    else:
        candidate = Path(destination).expanduser()
        target_dir = candidate if candidate.is_absolute() else root / candidate
        target_dir = target_dir.resolve()
        if target_dir != root and root not in target_dir.parents:
            raise ExportError(
                "Choose a folder inside the novel. Novellire never writes elsewhere."
            )

    relative_dir = _rel(root, target_dir)
    if relative_dir == ".novellire" or relative_dir.startswith(".novellire/backups"):
        raise ExportError("Exports cannot be stored inside the backups folder.")

    init_database(root)
    ensure_project_record(root)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"novel-{marker.project_id[:8]}-{_utc_stamp()}.zip"

    try:
        count = _write_archive(root, path)
    except NovellireError:
        raise
    except OSError as exc:
        raise ExportError(
            "Novellire could not write the export file. Check free disk space.",
            details={"reason": "write_failed"},
        ) from exc

    relative = _rel(root, path)
    with session_scope(root) as session:
        job = ExportJob(
            project_id=marker.project_id,
            format="archive",
            output_path=relative,
            status="completed",
            completed_at=datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        job_id = job.job_id

    logger.info("Exported novel to %s (%d files)", relative, count)
    return {
        "job_id": job_id,
        "output_path": relative,
        "size_bytes": path.stat().st_size,
        "files": count,
        "format": "archive",
    }


def import_project(archive: str | Path, folder: str | Path) -> Path:
    """Create a novel folder from an export archive. Returns the folder."""

    archive_path = Path(archive).expanduser().resolve()
    if not archive_path.is_file():
        raise ProjectImportError("That file does not exist.")
    if not _archive_has_project(archive_path):
        raise ProjectImportError("That file is not a Novellire export archive.")

    root = Path(folder).expanduser().resolve()
    layout = ProjectLayout(root=root)
    if layout.marker_path.exists():
        raise ProjectAlreadyInitialisedError()
    if root.exists() and not root.is_dir():
        raise ProjectPathInvalidError("That location is a file, not a folder.")
    if root.exists() and any(root.iterdir()):
        raise ProjectPathInvalidError(
            "That folder is not empty. Choose an empty folder for the imported novel."
        )

    staging = root.parent / f".novellire-import-{uuid.uuid4().hex[:8]}"
    try:
        with zipfile.ZipFile(archive_path) as zf:
            _safe_extract(zf, staging)
        ProjectLayout(root=staging).require_marker()

        root.mkdir(parents=True, exist_ok=True)
        for entry in staging.iterdir():
            shutil.move(str(entry), str(root / entry.name))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ProjectImportError(
            "Novellire could not read that archive. The folder was not created."
        ) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    init_database(root)
    ensure_project_record(root)
    logger.info("Imported novel into %s", root)
    return root


def read_marker(folder: Path) -> ProjectMarker:
    """Read the marker of a folder (used by the import route)."""

    return ProjectLayout(root=folder).require_marker()


__all__ = [
    "BACKUP_DIR",
    "DEFAULT_RETENTION",
    "EXPORT_DIR",
    "BackupError",
    "ExportError",
    "ProjectImportError",
    "RestoreError",
    "create_backup",
    "ensure_project_record",
    "export_project",
    "import_project",
    "list_backups",
    "prune_backups",
    "read_marker",
    "restore_backup",
]
