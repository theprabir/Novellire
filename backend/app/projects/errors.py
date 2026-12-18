"""Project-related errors, all presented in plain language to the author."""

from __future__ import annotations

from typing import Any

from fastapi import status

from app.core.exceptions import NovellireError


class ProjectError(NovellireError):
    """Base class for novel project problems."""

    code = "project_error"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "Novellire could not open this novel folder."

class ProjectNotFoundError(ProjectError):
    """The folder is not a Novellire project (no marker file)."""

    code = "project_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = (
        "This folder is not a Novellire novel yet. Create a new novel here or choose "
        "another folder."
    )


class NoActiveProjectError(ProjectError):
    """No novel is open in this instance yet (the welcome screen state)."""

    code = "no_active_project"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = (
        "No novel is open yet. Choose a folder to create a new novel or open an existing one."
    )


class ProjectAlreadyInitialisedError(ProjectError):
    """A project already exists in the folder; refusing to create a second one."""

    code = "project_already_initialised"
    http_status = status.HTTP_409_CONFLICT
    default_message = "This folder already contains a Novellire novel."


class ProjectMarkerInvalidError(ProjectError):
    """The marker exists but does not describe a valid project."""

    code = "project_marker_invalid"
    default_message = (
        "This folder looks like a Novellire novel, but its project file is not valid. "
        "Novellire has not changed anything."
    )


class ProjectVersionError(ProjectError):
    """The project was created by an incompatible Novellire format version."""

    code = "project_version_unsupported"
    default_message = (
        "This novel was created with a version of Novellire that this version cannot open. "
        "Upgrade Novellire or restore the project from a backup."
    )


class ProjectPathInvalidError(ProjectError):
    """The requested location cannot be used as a novel folder."""

    code = "project_path_invalid"
    default_message = "That location cannot be used as a novel folder."


class ProjectSettingsInvalidError(ProjectError):
    """The settings sent for a novel cannot be used."""

    code = "project_settings_invalid"
    default_message = (
        "Those limits cannot be used. Check that the minimum is not higher than the maximum."
    )


class ProjectLockedError(ProjectError):
    """Another Novellire instance already has this project open."""

    code = "project_locked"
    http_status = status.HTTP_409_CONFLICT
    default_message = (
        "This novel is already open in another Novellire window. Use that window, or "
        "close it and try again."
    )

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)
