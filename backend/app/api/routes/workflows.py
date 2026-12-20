"""Creative development workflow endpoints.

Starting or continuing a run returns at once; the model steps run in the
background and every step result is stored in the novel database. The interface
polls the run, so a closed window never loses work.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.dependencies import OpenProjectDep, SettingsDep
from app.api.schemas import (
    AddResearchNoteRequest,
    AddResearchSourceRequest,
    ApproveConceptRequest,
    BibleWorkflowOverview,
    ChapterWorkflowOverview,
    ChooseDirectionRequest,
    ContinueBibleRequest,
    CreativeWorkflowOverview,
    EditorialWorkflowOverview,
    ImpactRequest,
    ImpactResponse,
    MemoryOverview,
    PlotWorkflowOverview,
    PublishingWorkflowOverview,
    ResearchNoteSummary,
    ResearchOverview,
    ResearchSourceSummary,
    ReviseConceptRequest,
    StartChapterRequest,
    StartEditorialRequest,
    StartPhaseRequest,
    StartWorkflowRequest,
    WorkflowRunSummary,
)
from app.projects import manuscript as manuscript_module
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


@router.get("/bible", response_model=BibleWorkflowOverview, summary="Read the bible run")
def bible_overview(project: OpenProjectDep) -> BibleWorkflowOverview:
    """Return the latest research run, the approved concept and the bible, if any."""

    root = project.layout.root
    bible = engine.latest_bible(root)
    concept = engine.approved_concept(root)
    return BibleWorkflowOverview(
        run=engine.latest_typed(root, engine.BIBLE_WORKFLOW_TYPE),
        concept=concept,
        bible=engine.bible_dict(bible) if bible else None,
        concept_changed=bool(
            concept
            and bible
            and (bible.concept_id or "") != concept["concept_id"]
        ),
    )


@router.get("/plot", response_model=PlotWorkflowOverview, summary="Read the plot run")
def plot_overview(project: OpenProjectDep) -> PlotWorkflowOverview:
    """Return the latest plot run, the approved bible and the plan, if any."""

    root = project.layout.root
    bible = engine.latest_bible(root)
    plan = engine.latest_plan(root)
    return PlotWorkflowOverview(
        run=engine.latest_typed(root, engine.PLOT_WORKFLOW_TYPE),
        bible=engine.bible_dict(bible) if bible else None,
        plot=engine.plot_dict(plan) if plan else None,
        bible_changed=bool(
            bible
            and plan
            and (plan.bible_id or "") != bible.bible_id
        ),
    )


@router.post(
    "/plot/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start plot architecture",
)
async def start_plot(
    project: OpenProjectDep,
    settings: SettingsDep,
    payload: StartPhaseRequest | None = None,
) -> WorkflowRunSummary:
    """Start or rerun the plot from the newest approved Story Bible."""

    note = payload.note if payload else ""
    return WorkflowRunSummary(
        **engine.start_plot(project.layout.root, settings.data_dir, note=note)
    )


@router.get("/memory", response_model=MemoryOverview, summary="Read story memory")
def memory_overview(project: OpenProjectDep) -> MemoryOverview:
    """Return the stored memory: summaries, facts, knowledge, events and threads."""

    return MemoryOverview(**engine.memory_overview(project.layout.root))


@router.post(
    "/memory/impact", response_model=ImpactResponse, summary="Check a change"
)
def memory_impact(
    project: OpenProjectDep, body: ImpactRequest
) -> ImpactResponse:
    """List stored memory that mentions a fact, a name or a question."""

    return ImpactResponse(**engine.story_impact(project.layout.root, body.query))


@router.get("/chapter", response_model=ChapterWorkflowOverview, summary="Read the chapter run")
def chapter_overview(project: OpenProjectDep) -> ChapterWorkflowOverview:
    """Return the latest chapter run, the approved bible and plan, and chapters."""

    root = project.layout.root
    bible = engine.latest_bible(root)
    plan = engine.latest_plan(root)
    return ChapterWorkflowOverview(
        run=engine.latest_typed(root, engine.CHAPTER_WORKFLOW_TYPE),
        plot=engine.plot_dict(plan) if plan else None,
        bible=engine.bible_dict(bible) if bible else None,
        chapters=engine.approved_chapters(root),
    )


@router.post(
    "/chapter/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start chapter production",
)
async def start_chapter_run(
    project: OpenProjectDep, settings: SettingsDep, payload: StartChapterRequest
) -> WorkflowRunSummary:
    """Create a run for one chapter and build its story context."""

    return WorkflowRunSummary(
        **engine.start_chapter(
            project.layout.root,
            settings.data_dir,
            chapter_number=payload.chapter_number,
            word_count_target=payload.word_count_target,
        )
    )


@router.post(
    "/runs/{run_id}/approve-outline",
    response_model=WorkflowRunSummary,
    summary="Approve the detailed outline",
)
async def approve_outline_run(
    project: OpenProjectDep, settings: SettingsDep, run_id: str
) -> WorkflowRunSummary:
    """Save the approved outline and write the chapter draft."""

    return WorkflowRunSummary(
        **engine.approve_outline(project.layout.root, settings.data_dir, run_id)
    )


@router.get(
    "/editorial", response_model=EditorialWorkflowOverview, summary="Read the editorial run"
)
def editorial_overview(project: OpenProjectDep) -> EditorialWorkflowOverview:
    """Return the latest editorial run, bible, plan, chapters and audits."""

    root = project.layout.root
    bible = engine.latest_bible(root)
    plan = engine.latest_plan(root)
    return EditorialWorkflowOverview(
        run=engine.latest_typed(root, engine.EDITORIAL_WORKFLOW_TYPE),
        plot=engine.plot_dict(plan) if plan else None,
        bible=engine.bible_dict(bible) if bible else None,
        chapters=engine.approved_chapters(root),
        audits=engine.editorial_audits(root),
    )


@router.post(
    "/editorial/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start editorial review",
)
async def start_editorial_run(
    project: OpenProjectDep, settings: SettingsDep, payload: StartEditorialRequest
) -> WorkflowRunSummary:
    """Create an editorial run for one approved chapter."""

    return WorkflowRunSummary(
        **engine.start_editorial(
            project.layout.root,
            settings.data_dir,
            chapter_number=payload.chapter_number,
        )
    )


@router.get(
    "/publishing", response_model=PublishingWorkflowOverview, summary="Read the publishing review"
)
def publishing_overview(project: OpenProjectDep) -> PublishingWorkflowOverview:
    """Return the latest publishing run and the approved chapters it covers."""

    root = project.layout.root
    return PublishingWorkflowOverview(
        run=engine.latest_typed(root, engine.PUBLISHING_WORKFLOW_TYPE),
        **manuscript_module.manuscript_overview(root),
    )


@router.post(
    "/publishing/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start whole-novel review",
)
async def start_publishing_run(
    project: OpenProjectDep, settings: SettingsDep
) -> WorkflowRunSummary:
    """Create a run that reviews the whole approved novel."""

    return WorkflowRunSummary(
        **engine.start_publishing(project.layout.root, settings.data_dir)
    )


@router.get("/research", response_model=ResearchOverview, summary="Read the research")
def research_overview(project: OpenProjectDep) -> ResearchOverview:
    """Return the author's recorded sources and notes, with concept and bible."""

    root = project.layout.root
    data = engine.get_research(root)
    return ResearchOverview(
        sources=[ResearchSourceSummary(**item) for item in data["sources"]],
        notes=[ResearchNoteSummary(**item) for item in data["notes"]],
        concept=data["concept"],
        bible=data["bible"],
    )


@router.post(
    "/research/sources",
    response_model=ResearchSourceSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Record a research source",
)
def add_source(
    project: OpenProjectDep, payload: AddResearchSourceRequest
) -> ResearchSourceSummary:
    """Save a source the author found."""

    result = engine.add_research_source(
        project.layout.root,
        title=payload.title,
        url=payload.url or "",
        authors=payload.authors or "",
        source_type=payload.source_type,
        reliability=payload.reliability or "",
        notes=payload.notes or "",
    )
    return ResearchSourceSummary(**result)


@router.post(
    "/research/notes",
    response_model=ResearchNoteSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Record a research note",
)
def add_note(
    project: OpenProjectDep, payload: AddResearchNoteRequest
) -> ResearchNoteSummary:
    """Save a note the author wrote."""

    result = engine.add_research_note(
        project.layout.root,
        run_id=payload.run_id,
        source_id=payload.source_id,
        topic=payload.topic,
        content=payload.content,
    )
    return ResearchNoteSummary(**result)


@router.post(
    "/bible/start",
    response_model=WorkflowRunSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start research and Story Bible",
)
async def start_bible(
    project: OpenProjectDep,
    settings: SettingsDep,
    payload: StartPhaseRequest | None = None,
) -> WorkflowRunSummary:
    """Start or rerun the research from the newest approved concept."""

    note = payload.note if payload else ""
    return WorkflowRunSummary(
        **engine.start_bible(project.layout.root, settings.data_dir, note=note)
    )


@router.post(
    "/runs/{run_id}/continue-bible",
    response_model=WorkflowRunSummary,
    summary="Continue after adding research",
)
async def continue_bible_run(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
    payload: ContinueBibleRequest,
) -> WorkflowRunSummary:
    """Save the author's research pause and write the dossier."""

    return WorkflowRunSummary(
        **engine.continue_bible(
            project.layout.root, settings.data_dir, run_id, note=payload.note
        )
    )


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
async def approve_concept(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
    payload: ApproveConceptRequest,
) -> WorkflowRunSummary:
    """Store the approved concept. This is the only way a concept becomes canon."""

    return WorkflowRunSummary(
        **engine.approve(
            project.layout.root, settings.data_dir, run_id,
            title=payload.title, logline=payload.logline,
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
    "/runs/{run_id}/steps/{step_key}/regenerate",
    response_model=WorkflowRunSummary,
    summary="Write one step again",
)
async def regenerate_step(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
    step_key: str,
) -> WorkflowRunSummary:
    """Write one stored step again without rerunning the other steps."""

    return WorkflowRunSummary(
        **engine.regenerate_step(
            project.layout.root, settings.data_dir, run_id, step_key
        )
    )


@router.post(
    "/runs/{run_id}/restore",
    response_model=WorkflowRunSummary,
    summary="Restore the previous version",
)
async def restore_run(
    project: OpenProjectDep,
    settings: SettingsDep,
    run_id: str,
) -> WorkflowRunSummary:
    """Put back the step results saved before the last change request."""

    return WorkflowRunSummary(
        **engine.restore_previous(project.layout.root, settings.data_dir, run_id)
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
