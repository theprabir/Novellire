"""Creative development workflow endpoints.

Starting or continuing a run returns at once; the model steps run in the
background and every step result is stored in the novel database. The interface
polls the run, so a closed window never loses work.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.dependencies import OpenProjectDep, SettingsDep
from app.api.schemas import (
    ApproveConceptRequest,
    ChooseDirectionRequest,
    CreativeWorkflowOverview,
    ReviseConceptRequest,
    StartWorkflowRequest,
    WorkflowRunSummary,
)
from app.workflows import engine

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.get("/creative", response_model=CreativeWorkflowOverview, summary="Read the run")
def creative_overview(project: OpenProjectDep) -> CreativeWorkflowOverview:
    """Return the latest development run and the approved concept, if any."""

    root = project.layout.root
    return CreativeWorkflowOverview(
        run=engine.latest_run(root),
        concept=engine.approved_concept(root),
    )


@router.get(
    "/runs/{run_id}", response_model=WorkflowRunSummary, summary="Read one workflow run"
)
def read_run(project: OpenProjectDep, run_id: str) -> WorkflowRunSummary:
    """Return one run with every stored step result."""

    return WorkflowRunSummary(**engine.get_run(project.layout.root, run_id))


@router.post(
    "/creative/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start creative development",
)
async def start_creative(
    project: OpenProjectDep, settings: SettingsDep, payload: StartWorkflowRequest
) -> WorkflowRunSummary:
    """Create a run and begin the brainstorming step."""

    return WorkflowRunSummary(
        **engine.start(
            project.layout.root,
            settings.data_dir,
            idea=payload.idea,
            genre=payload.genre,
            tone=payload.tone,
            notes=payload.notes,
        )
    )


@router.post(
    "/runs/{run_id}/choose",
    response_model=WorkflowRunSummary,
    summary="Choose a direction",
)
async def choose_direction(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
    payload: ChooseDirectionRequest,
) -> WorkflowRunSummary:
    """Save the author's chosen direction and write the concept."""

    return WorkflowRunSummary(
        **engine.choose(
            project.layout.root,
            settings.data_dir,
            run_id,
            direction=payload.direction,
            note=payload.note,
        )
    )


@router.post(
    "/runs/{run_id}/approve",
    response_model=WorkflowRunSummary,
    summary="Approve the concept",
)
def approve_concept(
    project: OpenProjectDep, run_id: str, payload: ApproveConceptRequest
) -> WorkflowRunSummary:
    """Store the approved concept. This is the only way a concept becomes canon."""

    return WorkflowRunSummary(
        **engine.approve(
            project.layout.root, run_id, title=payload.title, logline=payload.logline
        )
    )


@router.post(
    "/runs/{run_id}/revise",
    response_model=WorkflowRunSummary,
    summary="Ask for changes to the concept",
)
async def revise_concept(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
    payload: ReviseConceptRequest,
) -> WorkflowRunSummary:
    """Write the concept, critique and validation again with the author's note."""

    return WorkflowRunSummary(
        **engine.revise(
            project.layout.root, settings.data_dir, run_id, note=payload.note
        )
    )


@router.post(
    "/runs/{run_id}/retry",
    response_model=WorkflowRunSummary,
    summary="Continue an unfinished run",
)
async def retry_run(
    project: OpenProjectDep, settings: SettingsDep, run_id: str
) -> WorkflowRunSummary:
    """Run again from the first unfinished step."""

    return WorkflowRunSummary(
        **engine.retry(project.layout.root, settings.data_dir, run_id)
    )


@router.post(
    "/runs/{run_id}/cancel",
    response_model=WorkflowRunSummary,
    summary="Stop a run",
)
async def cancel_run(project: OpenProjectDep, run_id: str) -> WorkflowRunSummary:
    """Stop the run and keep the steps that are already stored."""

    return WorkflowRunSummary(**engine.cancel(project.layout.root, run_id))


__all__ = ["router"]
