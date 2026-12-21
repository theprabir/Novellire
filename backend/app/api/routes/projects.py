"""Novel project endpoints: inspect, create, open and read the active project.

These routes are what the welcome screen and the project workspace talk to.
They are the only way the interface learns which novel folder is open, and they
never return an absolute user path to the browser within a project response.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response, status

from app.api.dependencies import OpenProjectDep, ProjectManagerDep, RuntimeDep, SettingsDep
from app.api.schemas import (
    InitialiseProjectRequest,
    OpenProjectRequest,
    ProjectFolderInspection,
    ProjectLayoutSummary,
    ProjectResponse,
    ProjectSettingsSummary,
    ProjectSummary,
    UpdateProjectSettingsRequest,
)
from app.core.app_files import InvalidDataFileError, read_json, write_json_atomic
from app.projects.errors import (
    ProjectMarkerInvalidError,
    ProjectPathInvalidError,
    ProjectSettingsInvalidError,
)
from app.projects.layout import PROJECT_DIR_NAME, ProjectLayout
from app.projects.locking import lock_is_active
from app.projects.manager import OpenProject, resolve_folder
from app.projects.marker import ProjectSettingsDocument

router = APIRouter(prefix="/project", tags=["project"])

#: Author-facing folders that the interface lists as the novel's structure.
_DOCUMENT_FOLDERS: tuple[str, ...] = (
    "StoryBible",
    "Plot",
    "Chapters",
    "Manuscript",
    "Research",
    "Reports",
    "Attachments",
)


def _summary(project: OpenProject) -> ProjectSummary:
    marker = project.marker
    return ProjectSummary(
        id=marker.project_id,
        name=marker.name,
        folder=project.layout.root.name,
        created_at=marker.created_at,
        last_opened_at=marker.last_opened_at,
        last_modified_at=marker.last_modified_at,
        format_version=marker.format_version,
        opened_at=datetime.now(UTC),
    )


def _layout_summary(layout: ProjectLayout) -> ProjectLayoutSummary:
    return ProjectLayoutSummary(
        internal=PROJECT_DIR_NAME,
        database=layout.relative(layout.database_path),
        settings=layout.relative(layout.settings_path),
        documents=list(_DOCUMENT_FOLDERS),
    )


def _read_project_settings(layout: ProjectLayout) -> ProjectSettingsDocument:
    """Return the project settings, creating them when missing."""

    path = layout.settings_path
    if not path.is_file():
        document = ProjectSettingsDocument()
        write_json_atomic(path, document.model_dump(mode="json"))
        return document
    try:
        return ProjectSettingsDocument.model_validate(read_json(path))
    except InvalidDataFileError:
        raise
    except Exception as exc:
        raise ProjectMarkerInvalidError(
            "The project settings file is not valid.",
            details={"file": path.name},
        ) from exc


def _settings_problem(exc: Exception) -> str:
    """The first plain-language problem from a settings validation error."""

    errors: list[dict[str, Any]] = getattr(exc, "errors", lambda: [])()
    for error in errors:
        message = str(error.get("msg") or "")
        if message.startswith("Value error, "):
            message = message.removeprefix("Value error, ")
        if message:
            return message
    return ProjectSettingsInvalidError.default_message


def project_response(project: OpenProject) -> ProjectResponse:
    layout = project.layout
    settings_document = _read_project_settings(layout)
    return ProjectResponse(
        project=_summary(project),
        layout=_layout_summary(layout),
        settings=ProjectSettingsSummary(
            settings_version=settings_document.settings_version,
            editor_notes=settings_document.editor_notes,
            author_name=settings_document.author_name,
            min_word_count=settings_document.min_word_count,
            max_word_count=settings_document.max_word_count,
            min_chapter_count=settings_document.min_chapter_count,
            max_chapter_count=settings_document.max_chapter_count,
        ),
    )


@router.get(
    "",
    response_model=ProjectResponse,
    summary="Current novel project",
    responses={404: {"description": "No novel is open in this instance yet."}},
)
def current_project(project: OpenProjectDep) -> ProjectResponse:
    """Return the novel that is open in this Novellire window."""

    return project_response(project)


@router.get(
    "/inspect",
    response_model=ProjectFolderInspection,
    summary="Inspect a folder",
)
def inspect_folder(
    settings: SettingsDep,
    runtime: RuntimeDep,
    manager: ProjectManagerDep,
    folder: str | None = None,
) -> ProjectFolderInspection:
    """Report whether a folder is (or can become) a novel.

    Used by the welcome screen, and by the launcher to decide whether to show
    it. Omitting ``folder`` inspects the folder Novellire was started from.
    """

    target = folder if folder is not None else runtime.launch_folder
    if target is None and not settings.is_development:
        raise ProjectPathInvalidError(
            "No folder was chosen. Start Novellire from inside a novel folder, or choose "
            "one in the welcome screen.",
            details={"reason": "no_folder"},
        )

    try:
        state = manager.inspect(target)
    except (InvalidDataFileError, ProjectMarkerInvalidError) as exc:
        # A damaged marker must be *reported* to the welcome screen, never a
        # crash: the author still needs to see which folder is broken and why.
        root = resolve_folder(target)
        return ProjectFolderInspection(
            path=str(root),
            folder=root.name,
            exists=root.is_dir(),
            is_empty=root.is_dir() and not any(root.iterdir()),
            is_project=False,
            name=None,
            problem=getattr(exc, "message", str(exc)),
            locked=False,
            locked_by=None,
        )

    locked_by: str | None = None
    if state.lock is not None and lock_is_active(state.lock):
        locked_by = state.lock.url

    return ProjectFolderInspection(
        path=str(state.path),
        folder=state.path.name,
        exists=state.exists,
        is_empty=state.is_empty,
        is_project=state.is_project,
        name=state.marker.name if state.marker else None,
        problem=state.marker_error,
        locked=locked_by is not None,
        locked_by=locked_by,
    )


@router.post(
    "/initialise",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a novel",
)
def initialise_project(
    runtime: RuntimeDep,
    manager: ProjectManagerDep,
    payload: InitialiseProjectRequest | None = None,
    folder: str | None = None,
) -> ProjectResponse:
    """Create a new novel in a folder and open it.

    Nothing is overwritten: a folder that already holds a novel is reported
    instead of being touched.
    """

    requested = (payload.folder if payload and payload.folder else folder) or runtime.launch_folder
    if requested is None:
        raise ProjectPathInvalidError(
            "No folder was chosen for the new novel.", details={"reason": "no_folder"}
        )
    name = payload.name if payload else None
    try:
        settings_document = ProjectSettingsDocument(
            min_word_count=payload.min_word_count if payload else None,
            max_word_count=payload.max_word_count if payload else None,
            min_chapter_count=payload.min_chapter_count if payload else None,
            max_chapter_count=payload.max_chapter_count if payload else None,
        )
    except Exception as exc:
        raise ProjectSettingsInvalidError(_settings_problem(exc)) from exc

    project = manager.initialise(requested, name, settings=settings_document)
    runtime.register_project(project)
    return project_response(project)


@router.post("/open", response_model=ProjectResponse, summary="Open a novel")
def open_project(
    runtime: RuntimeDep,
    manager: ProjectManagerDep,
    payload: OpenProjectRequest | None = None,
    folder: str | None = None,
) -> ProjectResponse:
    """Open an existing novel folder and restore its recorded state."""

    requested = (payload.folder if payload and payload.folder else folder) or runtime.launch_folder
    if requested is None:
        raise ProjectPathInvalidError("No folder was chosen.", details={"reason": "no_folder"})
    project = manager.open(requested)
    runtime.register_project(project)
    return project_response(project)


@router.put("/settings", response_model=ProjectResponse, summary="Update project settings")
def update_settings(
    project: OpenProjectDep,
    payload: UpdateProjectSettingsRequest,
) -> ProjectResponse:
    """Update the novel's own settings file (not the application settings)."""

    layout = project.layout
    current = _read_project_settings(layout)
    try:
        updated = ProjectSettingsDocument.model_validate({
            **current.model_dump(),
            "editor_notes": payload.editor_notes,
            "author_name": payload.author_name,
            "min_word_count": payload.min_word_count,
            "max_word_count": payload.max_word_count,
            "min_chapter_count": payload.min_chapter_count,
            "max_chapter_count": payload.max_chapter_count,
        })
    except Exception as exc:
        raise ProjectSettingsInvalidError(_settings_problem(exc)) from exc
    write_json_atomic(layout.settings_path, updated.model_dump(mode="json"), overwrite=True)
    return project_response(project)


@router.post(
    "/close",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Close the current novel",
)
def close_project(runtime: RuntimeDep, manager: ProjectManagerDep) -> Response:
    """Release the novel (and its lock) without stopping Novellire."""

    manager.close()
    runtime.clear_project()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
