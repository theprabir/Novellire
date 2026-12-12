"""The folder layout of a novel project.

The layout is created once (:meth:`ProjectLayout.create`) and can then be
validated (:meth:`ProjectLayout.inspect`). Creating a layout never overwrites an
existing file: anything the author already placed in the folder is theirs.

Everything a novel needs lives inside the novel folder. The application
installation directory is never used for project data.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from app.core.app_files import InvalidDataFileError, read_json, write_json_atomic
from app.projects.errors import (
    ProjectAlreadyInitialisedError,
    ProjectMarkerInvalidError,
    ProjectNotFoundError,
    ProjectPathInvalidError,
    ProjectVersionError,
)
from app.projects.marker import (
    DEFAULT_DATABASE_PATH,
    DEFAULT_SETTINGS_PATH,
    ProjectMarker,
    ProjectSettingsDocument,
)

PROJECT_DIR_NAME = ".novellire"
MARKER_FILE_NAME = "project.json"

#: Directories kept inside ``.novellire`` (internal state).
_INTERNAL_DIRECTORIES: tuple[str, ...] = (
    f"{PROJECT_DIR_NAME}/memory/permanent",
    f"{PROJECT_DIR_NAME}/memory/historical",
    f"{PROJECT_DIR_NAME}/memory/working",
    f"{PROJECT_DIR_NAME}/memory/rejected",
    f"{PROJECT_DIR_NAME}/workflow/checkpoints",
    f"{PROJECT_DIR_NAME}/workflow/execution_logs",
    f"{PROJECT_DIR_NAME}/cache",
    f"{PROJECT_DIR_NAME}/backups",
)

#: Directories that hold the author's readable novel artefacts.
_DOCUMENT_DIRECTORIES: tuple[str, ...] = (
    "StoryBible",
    "StoryBible/characters",
    "StoryBible/world",
    "StoryBible/relationships",
    "StoryBible/research",
    "Plot",
    "Plot/acts",
    "Plot/sequences",
    "Plot/chapter_outlines",
    "Chapters",
    "Manuscript",
    "Manuscript/exports",
    "Research",
    "Reports",
    "Attachments",
)

#: Files created on initialisation. Existing files are never touched.
_TEMPLATE_FILES: dict[str, str] = {
    "StoryBible/premise.md": "# Premise\n\n",
    "StoryBible/timeline.md": "# Timeline\n\n",
    "StoryBible/style_guide.md": "# Writing style guide\n\n",
    "Plot/master_plot.md": "# Master plot\n\n",
    "Plot/mystery_architecture.md": "# Mystery architecture\n\n",
    "Plot/clue_ledger.md": "# Clue ledger\n\n",
    "README.md": (
        "# {name}\n\n"
        "This folder is a Novellire novel. Open a terminal in it and run `novellire`\n"
        "to continue writing.\n\n"
        "All story material lives in this folder; Novellire never stores it elsewhere.\n"
    ),
}


@dataclass(frozen=True)
class LayoutInspection:
    """Result of inspecting a folder for a Novellire project."""

    root: Path
    marker_path: Path
    is_project: bool
    marker: ProjectMarker | None = None
    reason: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.is_project and self.marker is not None


@dataclass(frozen=True)
class ProjectLayout:
    """Paths belonging to one novel folder."""

    root: Path
    #: Resolved from the marker once the project has been inspected/created.
    marker: ProjectMarker | None = field(default=None, repr=False)

    @property
    def internal_dir(self) -> Path:
        return self.root / PROJECT_DIR_NAME

    @property
    def marker_path(self) -> Path:
        return self.internal_dir / MARKER_FILE_NAME

    @property
    def settings_path(self) -> Path:
        relative = self.marker.settings_path if self.marker else DEFAULT_SETTINGS_PATH
        return self.root / relative

    @property
    def database_path(self) -> Path:
        relative = self.marker.database_path if self.marker else DEFAULT_DATABASE_PATH
        return self.root / relative

    @property
    def lock_path(self) -> Path:
        return self.internal_dir / "instance.lock"

    def relative(self, path: Path) -> str:
        """POSIX-style path relative to the project root (for the API)."""

        try:
            return path.relative_to(self.root).as_posix()
        except ValueError as exc:  # pragma: no cover - callers validate first
            raise ProjectPathInvalidError(
                "Novellire only works inside the selected novel folder.",
                details={"reason": "path_traversal"},
            ) from exc

    def with_marker(self, marker: ProjectMarker) -> ProjectLayout:
        return ProjectLayout(root=self.root, marker=marker)

    # -- creation ---------------------------------------------------------

    def create(self, marker: ProjectMarker, settings: ProjectSettingsDocument) -> list[str]:
        """Create the full layout for *marker*.

        Returns the paths that were newly created. Existing files are never
        overwritten, and a folder that already contains a marker is refused.
        """

        if self.marker_path.exists():
            raise ProjectAlreadyInitialisedError(
                f"This folder already contains the novel “{_existing_name(self.marker_path)}”.",
                details={"folder": "Project folder"},
            )

        created: list[str] = []
        for relative in (PROJECT_DIR_NAME, *_INTERNAL_DIRECTORIES, *_DOCUMENT_DIRECTORIES):
            directory = self.root / relative
            if not directory.exists():
                directory.mkdir(parents=True, exist_ok=True)
                created.append(relative)

        for relative, template in _TEMPLATE_FILES.items():
            path = self.root / relative
            if path.exists():
                continue
            with path.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(template.format(name=marker.name))
                handle.flush()
                os.fsync(handle.fileno())
            created.append(relative)

        settings_file = self.root / marker.settings_path
        if not settings_file.exists():
            write_json_atomic(settings_file, settings.model_dump(mode="json"))
            created.append(Path(marker.settings_path).as_posix())

        # The marker is written last: its presence means "this is a project".
        write_json_atomic(self.marker_path, marker.to_document())
        created.append(Path(MARKER_FILE_NAME).as_posix())
        return created

    # -- validation -------------------------------------------------------

    def inspect(self) -> LayoutInspection:
        """Determine whether this folder is a usable Novellire project."""

        if not self.marker_path.is_file():
            return LayoutInspection(
                root=self.root,
                marker_path=self.marker_path,
                is_project=False,
                marker=None,
                reason="no_marker",
            )

        try:
            document = read_json(self.marker_path)
        except InvalidDataFileError:
            raise
        except Exception as exc:
            raise ProjectMarkerInvalidError(
                "The project file cannot be read.", details={"file": MARKER_FILE_NAME}
            ) from exc

        try:
            marker = ProjectMarker.from_document(document)
        except Exception as exc:
            raise ProjectMarkerInvalidError(
                "The project file does not describe a valid novel.",
                details={"file": MARKER_FILE_NAME},
            ) from exc

        if not marker.is_supported:
            raise ProjectVersionError(
                f"This novel uses project format {marker.format_version}, "
                "which this Novellire version does not support.",
                details={"format_version": marker.format_version},
            )

        return LayoutInspection(
            root=self.root,
            marker_path=self.marker_path,
            is_project=True,
            marker=marker,
        )

    def require_marker(self) -> ProjectMarker:
        """Return the marker or raise when this folder is not a project."""

        inspection = self.inspect()
        if inspection.marker is None:
            raise ProjectNotFoundError()
        return inspection.marker

    def save_marker(self, marker: ProjectMarker) -> None:
        """Persist *marker*, replacing the previous version atomically."""

        write_json_atomic(self.marker_path, marker.to_document(), overwrite=True)


def _existing_name(marker_path: Path) -> str:
    """Best-effort novel name for a friendly 'already initialised' message."""

    try:
        return ProjectMarker.from_document(read_json(marker_path)).name
    except Exception:  # pragma: no cover - message only
        return "this folder"
