"""Backup, restore and export/import endpoints for the open novel.

These routes only touch the novel folder. A backup stays inside the novel;
an export is written to a folder inside the novel that you choose; an import
creates a new novel folder from an exported archive.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.dependencies import OpenProjectDep, ProjectManagerDep, RuntimeDep
from app.api.routes.projects import project_response
from app.api.schemas import (
    BackupCreatedResponse,
    BackupCreateRequest,
    BackupListResponse,
    BackupSummary,
    ExportRequest,
    ExportResponse,
    ProjectImportRequest,
    ProjectResponse,
    RestoreResponse,
)
from app.projects import backup

router = APIRouter(prefix="/project", tags=["backup"])


@router.get("/backups", response_model=BackupListResponse, summary="List backups")
def list_backups(project: OpenProjectDep) -> BackupListResponse:
    """Return every backup recorded for this novel, newest first."""

    items = backup.list_backups(project.layout.root)
    return BackupListResponse(backups=[BackupSummary(**item) for item in items])


@router.post(
    "/backups",
    response_model=BackupCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a backup",
)
def create_backup(
    project: OpenProjectDep, payload: BackupCreateRequest | None = None
) -> BackupCreatedResponse:
    """Copy the database and documents into ``.novellire/backups``."""

    request = payload or BackupCreateRequest()
    result = backup.create_backup(
        project.layout.root,
        backup_type=request.backup_type,
        retention=request.retention,
    )
    return BackupCreatedResponse(**result)


@router.post(
    "/backups/{backup_id}/restore",
    response_model=RestoreResponse,
    summary="Restore a backup",
)
def restore_backup(
    project: OpenProjectDep, manager: ProjectManagerDep, backup_id: str
) -> RestoreResponse:
    """Restore the novel from a backup. The current state is saved first."""

    result = backup.restore_backup(project.layout.root, backup_id)
    # The marker and the database were replaced by the archived copies, so the
    # open project is reopened and this window shows the restored novel.
    manager.open(project.layout.root)
    return RestoreResponse(**result)


@router.post(
    "/export",
    response_model=ExportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Export the novel",
)
def export_project(
    project: OpenProjectDep, payload: ExportRequest | None = None
) -> ExportResponse:
    """Write a portable archive inside the novel folder."""

    destination = payload.destination if payload else None
    result = backup.export_project(project.layout.root, destination)
    return ExportResponse(**result)


@router.post(
    "/import",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a novel",
)
def import_project(
    runtime: RuntimeDep,
    manager: ProjectManagerDep,
    payload: ProjectImportRequest,
) -> ProjectResponse:
    """Create a new novel folder from an exported archive and open it."""

    # Release the novel that is open now, so its lock does not block the import.
    manager.close()

    root = backup.import_project(payload.archive, payload.folder)
    project = manager.open(root)
    runtime.register_project(project)
    return project_response(project)
