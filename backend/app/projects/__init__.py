"""Novel project management: discovery, initialisation, validation, locking.

A *project* is an ordinary folder that contains a Novellire marker
(``.novellire/project.json``). Every novel-specific file lives inside that
folder; the application itself never does.
"""

from __future__ import annotations

from app.projects.errors import (
    NoActiveProjectError,
    ProjectAlreadyInitialisedError,
    ProjectError,
    ProjectLockedError,
    ProjectMarkerInvalidError,
    ProjectNotFoundError,
    ProjectPathInvalidError,
    ProjectVersionError,
)
from app.projects.layout import MARKER_FILE_NAME, PROJECT_DIR_NAME, ProjectLayout
from app.projects.locking import ProjectLock, ProjectLockInfo
from app.projects.manager import ProjectManager
from app.projects.marker import (
    PROJECT_FORMAT_VERSION,
    SUPPORTED_FORMAT_VERSIONS,
    ProjectMarker,
)

__all__ = [
    "MARKER_FILE_NAME",
    "PROJECT_DIR_NAME",
    "PROJECT_FORMAT_VERSION",
    "SUPPORTED_FORMAT_VERSIONS",
    "NoActiveProjectError",
    "ProjectAlreadyInitialisedError",
    "ProjectError",
    "ProjectLayout",
    "ProjectLock",
    "ProjectLockInfo",
    "ProjectLockedError",
    "ProjectManager",
    "ProjectMarker",
    "ProjectMarkerInvalidError",
    "ProjectNotFoundError",
    "ProjectPathInvalidError",
    "ProjectVersionError",
]
