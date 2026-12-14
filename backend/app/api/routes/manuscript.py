"""Manuscript export endpoints for the open novel.

A build reads only approved chapters and writes one file under
``Manuscript/exports`` inside the novel. The same file can be downloaded
again by its job id. Nothing outside the novel folder is ever written.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import FileResponse

from app.api.dependencies import OpenProjectDep
from app.api.schemas import (
    ManuscriptBuildRequest,
    ManuscriptExportSummary,
    ManuscriptOverviewResponse,
)
from app.projects import manuscript

router = APIRouter(prefix="/manuscript", tags=["manuscript"])


@router.get("", response_model=ManuscriptOverviewResponse, summary="Read the manuscript")
def manuscript_overview(project: OpenProjectDep) -> ManuscriptOverviewResponse:
    """Return the approved chapters for the manuscript and every past export."""

    data = manuscript.manuscript_overview(project.layout.root)
    return ManuscriptOverviewResponse(**data)


@router.post(
    "",
    response_model=ManuscriptExportSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Build the manuscript",
)
def build_manuscript(
    project: OpenProjectDep, payload: ManuscriptBuildRequest | None = None
) -> ManuscriptExportSummary:
    """Build the manuscript from every approved chapter, in order."""

    fmt = payload.format if payload else "docx"
    result = manuscript.build_manuscript(project.layout.root, fmt)
    return ManuscriptExportSummary(**result)


@router.get(
    "/exports/{job_id}/download",
    summary="Download a manuscript export",
)
def download_manuscript(project: OpenProjectDep, job_id: str) -> FileResponse:
    """Return the stored manuscript file for one export job."""

    path, filename = manuscript.manuscript_path(project.layout.root, job_id)
    return FileResponse(path, filename=filename)


__all__ = ["router"]
