"""API-facing data contracts (Pydantic schemas).

These models describe the public HTTP surface. Internal domain models stay
separate so the public API can evolve independently of storage details.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ServiceState = Literal["ok", "degraded"]


class ComponentHealth(BaseModel):
    """Health of one internal component."""

    name: str
    state: ServiceState
    detail: str | None = None


class HealthResponse(BaseModel):
    """Response of ``GET /api/health``.

    Used by the frontend (accurate connection indicator) and by the CLI and
    installer (verify a running backend before opening a browser).
    """

    status: ServiceState = Field(description="Overall application health.")
    app_version: str
    api_version: str
    environment: str
    uptime_seconds: float = Field(ge=0)
    server_time: datetime
    components: list[ComponentHealth] = Field(default_factory=list)


class ApiInfo(BaseModel):
    """Response of ``GET /api/info`` - safe, non-secret application information."""

    name: str
    version: str
    api_version: str
    implementation_status: dict[str, Literal["available", "under_development"]] = Field(
        default_factory=dict,
        description="Per-feature availability, so the UI never pretends a feature exists.",
    )


# -- projects ---------------------------------------------------------------


class ProjectSummary(BaseModel):
    """A novel as displayed by the interface."""

    id: str = Field(description="Stable identity that survives folder moves.")
    name: str
    folder: str = Field(description="Folder name only - never an absolute user path.")
    created_at: datetime
    last_opened_at: datetime | None = None
    last_modified_at: datetime | None = None
    format_version: int
    opened_at: datetime | None = Field(
        default=None, description="When this Novellire instance opened the project."
    )


class ProjectSettingsSummary(BaseModel):
    """Project-level settings (``.novellire/settings.json``)."""

    settings_version: int
    editor_notes: str | None = None


class ProjectLayoutSummary(BaseModel):
    """The novel folder layout, as relative paths (never absolute)."""

    internal: str
    database: str
    settings: str
    documents: list[str] = Field(
        default_factory=list, description="Author-facing folders inside the novel folder."
    )


class ProjectResponse(BaseModel):
    """Response of ``GET /api/project`` - the full project context."""

    project: ProjectSummary
    layout: ProjectLayoutSummary
    settings: ProjectSettingsSummary


class ProjectFolderInspection(BaseModel):
    """Response of ``GET /api/project/inspect`` - what Novellire sees in a folder."""

    path: str = Field(description="Absolute path, shown only to the person at this computer.")
    folder: str
    exists: bool
    is_empty: bool
    is_project: bool
    name: str | None = None
    problem: str | None = Field(
        default=None, description="Plain-language reason the folder cannot be opened."
    )
    locked: bool = Field(default=False, description="Another Novellire instance owns it.")
    locked_by: str | None = Field(default=None, description="URL of the owning instance.")


class OpenProjectRequest(BaseModel):
    """Body of ``POST /api/project/open``."""

    folder: str | None = Field(
        default=None, description="Folder to open. Omit to open the launch folder again."
    )


class InitialiseProjectRequest(BaseModel):
    """Body of ``POST /api/project/initialise``."""

    folder: str | None = Field(default=None, description="Folder to initialise.")
    name: str | None = Field(
        default=None,
        max_length=120,
        description="Novel title. Defaults to the folder name when omitted.",
    )


class UpdateProjectSettingsRequest(BaseModel):
    """Body of ``PUT /api/project/settings``."""

    editor_notes: str | None = Field(default=None, max_length=4000)


class ShutdownResponse(BaseModel):
    """Response of ``POST /api/system/shutdown``."""

    stopping: bool = True


# -- backups, export and import ---------------------------------------------


class BackupSummary(BaseModel):
    """One backup file in the novel's history."""

    backup_id: str
    backup_type: str
    file: str = Field(description="Path inside the novel folder.")
    size_bytes: int
    status: str
    created_at: datetime
    exists: bool = Field(description="The file is still on disk.")


class BackupListResponse(BaseModel):
    """Response of ``GET /api/project/backups``."""

    backups: list[BackupSummary] = Field(default_factory=list)


class BackupCreateRequest(BaseModel):
    """Body of ``POST /api/project/backups``."""

    backup_type: Literal["manual", "automatic"] = "manual"
    retention: int = Field(
        default=5, ge=1, le=50, description="How many backups to keep inside the novel."
    )


class BackupCreatedResponse(BaseModel):
    """Response of ``POST /api/project/backups``."""

    backup_type: str
    file: str
    size_bytes: int
    files: int = Field(description="Number of files stored in the archive.")
    status: str
    created_at: datetime


class RestoreResponse(BaseModel):
    """Response of ``POST /api/project/backups/{backup_id}/restore``."""

    backup_id: str
    restored_files: int
    database_restored: bool
    pre_restore_backup: str = Field(
        description="Backup taken from the previous state before restoring."
    )


class ExportRequest(BaseModel):
    """Body of ``POST /api/project/export``."""

    destination: str | None = Field(
        default=None,
        description="Folder inside the novel. Defaults to .novellire/exports.",
    )


class ExportResponse(BaseModel):
    """Response of ``POST /api/project/export``."""

    job_id: str
    output_path: str
    size_bytes: int
    files: int
    format: str


class ProjectImportRequest(BaseModel):
    """Body of ``POST /api/project/import``."""

    archive: str = Field(description="Archive file created by an export.")
    folder: str = Field(description="Empty folder to create the novel in.")


class ApplicationSystemStatus(BaseModel):
    """Response of ``GET /api/system/status`` - what this server is doing."""

    app_version: str
    api_version: str
    environment: str
    host: str = Field(description="Bind address as configured.")
    port: int
    launch_folder: str | None = Field(
        default=None, description="Folder Novellire was started from, when known."
    )
    project_open: bool = False
    project_name: str | None = None
    project_id: str | None = None
