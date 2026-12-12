"""Project management: discovery, initialisation, opening and restoration.

This module is the single entry point used by both the CLI launcher and the
HTTP API, so the rules for "what is a valid novel folder" exist exactly once.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app import get_version
from app.core.logging import get_logger
from app.projects.errors import (
    ProjectAlreadyInitialisedError,
    ProjectError,
    ProjectLockedError,
    ProjectNotFoundError,
    ProjectPathInvalidError,
)
from app.projects.layout import LayoutInspection, ProjectLayout
from app.projects.locking import ProjectLock, ProjectLockInfo, acquire_lock, read_lock
from app.projects.marker import ProjectMarker, ProjectSettingsDocument

logger = get_logger("projects")

#: Folder names Novellire uses internally and refuses to nest inside.
_RESERVED_INTERNAL = {".novellire"}


@dataclass(frozen=True)
class ProjectFolderState:
    """What Novellire found in a folder (used by the welcome screen)."""

    path: Path
    is_project: bool
    exists: bool
    is_empty: bool
    marker: ProjectMarker | None = None
    marker_error: str | None = None
    lock: ProjectLockInfo | None = None

    @property
    def name_hint(self) -> str:
        return self.path.name


@dataclass(frozen=True)
class OpenProject:
    """A project that this instance has opened."""

    layout: ProjectLayout
    marker: ProjectMarker
    lock: ProjectLock | None = None
    opened_read_only: bool = False


def resolve_folder(folder: str | os.PathLike[str] | None) -> Path:
    """Expand and validate a folder path supplied by the user or the CLI."""

    raw = Path(folder).expanduser() if folder is not None else Path.cwd()
    try:
        resolved = raw.resolve(strict=False)
    except OSError as exc:
        raise ProjectPathInvalidError(
            "That folder cannot be opened.", details={"reason": "unresolvable"}
        ) from exc
    if not resolved.is_absolute():
        resolved = (Path.cwd() / resolved).resolve(strict=False)
    if _RESERVED_INTERNAL & set(resolved.parts):
        raise ProjectPathInvalidError(
            "Novellire internal folders cannot be used as a novel folder.",
            details={"reason": "internal_folder"},
        )
    return resolved


def _get_session_factory(project_root: Path):
    """Get the session factory for a project (lazy import to avoid circular deps)."""
    from app.database.session import get_engine, project_id_from_root, get_session_factory as _get_sess

    project_id = project_id_from_root(project_root)
    if project_id not in _get_sess.__dict__.get("_engines", {}):  # type: ignore
        pass  # placeholder - real init happens in ensure_open etc.
    # Actually just delegate to the session module functions that are safe to call
    from app.database.session import get_engine as _get_engine, get_session_factory as _get_factory  # type: ignore
    return _get_engine(project_root), _get_factory(project_root)


def ensure_session(project_root: Path):
    """Ensure a session factory is available for the project root."""
    from app.database.session import get_engine, get_session_factory

    get_engine(project_root)
    from app.database.session import project_id_from_root
    pid = project_id_from_root(project_root)
    # The actual factory is cached by project_id in the session module


@dataclass(frozen=True)
class OpenProject:
    """A project that this instance has opened."""

    layout: ProjectLayout
    marker: ProjectMarker
    lock: ProjectLock | None = None
    opened_read_only: bool = False


def resolve_folder(folder: str | os.PathLike[str] | None) -> Path:
    """Expand and validate a folder path supplied by the user or the CLI."""

    raw = Path(folder).expanduser() if folder is not None else Path.cwd()
    try:
        resolved = raw.resolve(strict=False)
    except OSError as exc:
        raise ProjectPathInvalidError(
            "That folder cannot be opened.", details={"reason": "unresolvable"}
        ) from exc
    if not resolved.is_absolute():
        resolved = (Path.cwd() / resolved).resolve(strict=False)
    if _RESERVED_INTERNAL & set(resolved.parts):
        raise ProjectPathInvalidError(
            "Novellire internal folders cannot be used as a novel folder.",
            details={"reason": "internal_folder"},
        )
    return resolved


class ProjectManager:
    """Opens, creates and inspects novel folders for this process."""

    def __init__(
        self,
        *,
        port: int,
        token: str,
        host: str = "127.0.0.1",
        application_version: str | None = None,
    ) -> None:
        self.port = port
        self.host = host
        self.token = token
        self.application_version = application_version or get_version()
        self._open: OpenProject | None = None
        #: Called with the active project (or ``None``) whenever it changes.
        self.on_change: Callable[[OpenProject | None], None] | None = None

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change(self._open)

    def activate(self, project: OpenProject) -> None:
        """Make *project* the active project without reopening it."""

        self._open = project
        self._notify()

    # -- state -------------------------------------------------------------

    @property
    def current(self) -> OpenProject | None:
        return self._open

    # -- discovery ----------------------------------------------------------

    def inspect(self, folder: str | os.PathLike[str] | None) -> ProjectFolderState:
        """Describe *folder* without changing anything on disk."""

        root = resolve_folder(folder)
        layout = ProjectLayout(root=root)
        exists = root.is_dir()
        marker: ProjectMarker | None = None
        marker_error: str | None = None

        if exists:
            try:
                inspection: LayoutInspection = layout.inspect()
                marker = inspection.marker
            except ProjectError as exc:
                marker_error = exc.message

        lock = read_lock(layout.lock_path) if exists else None
        is_empty = exists and not any(root.iterdir()) if exists else False

        return ProjectFolderState(
            path=root,
            is_project=marker is not None,
            exists=exists,
            is_empty=is_empty,
            marker=marker,
            marker_error=marker_error,
            lock=lock,
        )

    # -- initialisation -----------------------------------------------------

    def initialise(
        self,
        folder: str | os.PathLike[str] | None,
        name: str | None = None,
    ) -> OpenProject:
        """Create a new novel project in *folder*.

        The folder is created when missing, but never replaces one that already
        holds a Novellire project, and never overwrites existing files.
        """

        root = resolve_folder(folder)
        if root.exists() and not root.is_dir():
            raise ProjectPathInvalidError(
                "That location is a file, not a folder.", details={"reason": "not_a_directory"}
            )
        root.mkdir(parents=True, exist_ok=True)

        layout = ProjectLayout(root=root)
        if layout.marker_path.exists():
            raise ProjectAlreadyInitialisedError()

        project_name = (name or "").strip() or _default_name(root)
        marker = ProjectMarker.create(project_name, application_version=self.application_version)
        settings_document = ProjectSettingsDocument()

        created = layout.create(marker, settings_document)
        logger.info(
            "Initialised project %s (%s) with %d entries",
            marker.name,
            marker.project_id,
            len(created),
        )

        # Initialise the project database (creates .novellire/project.db with all 22 tables)
        from app.database.session import init_database

        init_database(root)

        return self.open(root, activate=True)

    # -- opening ------------------------------------------------------------

    def open(
        self,
        folder: str | os.PathLike[str] | None,
        *,
        activate: bool = True,
        read_only: bool = False,
    ) -> OpenProject:
        """Open an existing project and restore its recorded state."""

        root = resolve_folder(folder)
        layout = ProjectLayout(root=root)
        if not root.is_dir():
            raise ProjectNotFoundError(
                "That folder does not exist. Create a new novel there instead."
            )

        marker = layout.require_marker()
        layout = layout.with_marker(marker)

        lock: ProjectLock | None = None
        if not read_only:
            lock, holder = acquire_lock(
                layout.lock_path,
                project_id=marker.project_id,
                port=self.port,
                token=self.token,
                host=self.host,
                application_version=self.application_version,
            )
            if lock is None:
                raise ProjectLockedError(
                    details={
                        "url": holder.url if holder else None,
                        "pid": holder.pid if holder else None,
                    }
                )

        # Restoring the project records the visit. ``last_opened_at`` changes
        # on every open, ``last_modified_at`` only when content changes.
        updated = marker.opened(application_version=self.application_version)
        try:
            layout.save_marker(updated)
        except OSError:  # pragma: no cover - read-only folders
            logger.warning("Could not update last_opened_at for %s", root)

        project = OpenProject(
            layout=layout, marker=updated, lock=lock, opened_read_only=read_only
        )
        if activate:
            self._open = project
            self._notify()
        logger.info("Opened project %s at %s", updated.name, root)
        return project

    def close(self) -> None:
        """Release the current project (used on shutdown)."""

        # Close the project database to release file locks (Windows)
        from app.database.session import close_project_database
        if self._open is not None:
            close_project_database(self._open.layout.root)
        if self._open and self._open.lock is not None:
            self._open.lock.release()
        self._open = None
        self._notify()

    # -- helpers ------------------------------------------------------------

    def ensure_open(self, folder: str | os.PathLike[str] | None) -> OpenProject:
        """Return the active project, opening *folder* when it differs."""

        root = resolve_folder(folder)
        if self._open is not None and self._open.layout.root == root:
            return self._open
        return self.open(root)


def _default_name(root: Path) -> str:
    """Derive a reasonable novel name from the folder name."""

    name = root.name.strip()
    if not name or name in {"/", "\\"}:
        name = "Untitled Novel"
    cleaned = "".join(" " if ch in '<>:/\\|?*' else ch for ch in name)
    return " ".join(cleaned.split()) or "Untitled Novel"


__all__ = [
    "OpenProject",
    "ProjectFolderState",
    "ProjectManager",
    "resolve_folder",
]