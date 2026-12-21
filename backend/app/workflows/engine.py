"""The guided workflows.

The creative development workflow takes the author's idea to one approved story
concept. The research workflow builds the approved Story Bible from that concept.
The plot workflow builds the plot plan from the approved bible: master plot,
mystery, story timeline, character arcs, chapter outlines and a validation. Only
the author's approval writes each result to the novel as canon.

Every step is stored in the novel database as a checkpoint. The run pauses where
the author must act, and everything is stored, so a closed window or a restarted
application never loses the work: the author resumes from the saved checkpoint.

The chapter workflow builds one chapter from the approved plot plan: built-in
context, a detailed outline for approval, then the draft. Approval saves a
versioned draft, the approved chapter text, and files under Chapters/.

Explicit approval saves the chapter first. Only then does the memory update
run: one model step that reads the approved text and lists what the chapter
established, such as a summary, story facts, who knows what, events, open
questions and clue changes. The workflow stores that list as narrative memory
after approval, and the next chapter context reads the stored memory.

The publishing workflow reviews the finished novel as a whole: a built-in
context step gathers every approved chapter, the plan, the open threads and
the clue ledger, then a model review writes a whole-novel editorial report.
Only the author's approval stores the report and writes the manuscript files.
The review never rewrites a chapter: the author's own chapter and editorial
approvals stay the only way chapter text changes.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import status
from sqlalchemy.orm import Session
from sqlmodel import col, select

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import (
    AuditReport,
    Chapter,
    ChapterDraft,
    ChapterOutline,
    ChapterSummary,
    Character,
    CharacterKnowledge,
    Clue,
    Location,
    MemoryUpdate,
    PlotPlanRecord,
    PlotPoint,
    Relationship,
    ResearchNote,
    ResearchSource,
    StoryBibleRecord,
    StoryConcept,
    StoryEvent,
    StoryFact,
    TimelineEntry,
    UnresolvedThread,
    WorkflowRun,
    WorkflowStep,
    WorldRule,
)
from app.database.session import session_scope
from app.models import client as model_client
from app.models import selection
from app.models.usage import estimate_tokens, record
from app.projects.layout import ProjectLayout
from app.projects.marker import ProjectSettingsDocument
from app.workflows import checks, prompts

logger = get_logger("workflows")

WORKFLOW_TYPE = "creative_development"
BIBLE_WORKFLOW_TYPE = "research_and_story_bible"
PLOT_WORKFLOW_TYPE = "plot_architecture"
CHAPTER_WORKFLOW_TYPE = "chapter_production"
EDITORIAL_WORKFLOW_TYPE = "editorial_review"
PUBLISHING_WORKFLOW_TYPE = "publishing"

STATUS_RUNNING = "running"
STATUS_WAITING = "waiting_author"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
STEP_SKIPPED = "skipped"

#: (step key, title, model role; no role means a human step)
STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("brainstorm", "Brainstorming", "brainstorming"),
    ("concept", "Concept development", "concept"),
    ("critique", "Creative critique", "critique"),
    ("validation", "Idea validation", "validation"),
    ("approval", "Your approval", None),
)

#: (step key, title, model role; no role means a human step)
PLOT_STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("master_plot", "Master plot", "plot"),
    ("mystery", "Mystery architecture", "plot"),
    ("plot_timeline", "Story timeline", "plot"),
    ("arcs", "Character arcs", "plot"),
    ("chapters", "Chapter outlines", "plot"),
    ("plot_validation", "Plot validation", "plot"),
    ("approval", "Your approval", None),
)

#: (step key, title, model role; no role means a human step)
CHAPTER_STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("context", "Story context", "chapter_planning"),
    ("chapter_outline", "Detailed outline", "chapter_planning"),
    ("outline_approval", "Your outline approval", None),
    ("chapter_draft", "Chapter draft", "writing"),
    ("approval", "Your approval", None),
    ("memory_update", "Story memory update", "memory"),
)

#: (step key, title, model role; no role means a human step)
EDITORIAL_STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("context", "Story context", "continuity"),
    ("audit_plot", "Plot audit", "plot"),
    ("audit_continuity", "Continuity audit", "continuity"),
    ("audit_mystery", "Mystery audit", "plot"),
    ("audit_character", "Character audit", "character"),
    ("audit_style", "Style audit", "style"),
    ("repair", "Repair", "writing"),
    ("recheck", "Recheck", "continuity"),
    ("repair2", "Second repair", "writing"),
    ("recheck2", "Second recheck", "continuity"),
    ("proofreading", "Proofreading", "proofreading"),
    ("approval", "Your approval", None),
    ("memory_update", "Story memory update", "memory"),
)

#: (step key, title, model role; no role means a human step)
PUBLISHING_STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("context", "Finished novel context", "publishing"),
    ("whole_novel_review", "Whole-novel review", "publishing"),
    ("approval", "Your approval", None),
)

#: (step key, title, model role; no role means a human step)
BIBLE_STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("scenario", "Research plan", "research"),
    ("dossier", "Research dossier", "research"),
    ("characters", "Characters", "research"),
    ("world", "World building", "research"),
    ("relationships", "Relationships", "research"),
    ("timeline", "Timeline", "research"),
    ("overview", "Story Bible overview", "research"),
    ("approval", "Your approval", None),
)

STEP_ROLES_BY_WORKFLOW: dict[str, dict[str, str]] = {
    WORKFLOW_TYPE: {key: role for key, _, role in STEP_DEFINITIONS if role},
    BIBLE_WORKFLOW_TYPE: {
        key: role for key, _, role in BIBLE_STEP_DEFINITIONS if role
    },
    PLOT_WORKFLOW_TYPE: {
        key: role for key, _, role in PLOT_STEP_DEFINITIONS if role
    },
    CHAPTER_WORKFLOW_TYPE: {
        key: role for key, _, role in CHAPTER_STEP_DEFINITIONS if role
    },
    EDITORIAL_WORKFLOW_TYPE: {
        key: role for key, _, role in EDITORIAL_STEP_DEFINITIONS if role
    },
    PUBLISHING_WORKFLOW_TYPE: {
        key: role for key, _, role in PUBLISHING_STEP_DEFINITIONS if role
    },
}

#: Steps after which the run pauses for the author, per workflow.
_PAUSE_AFTER: dict[str, dict[str, str]] = {
    WORKFLOW_TYPE: {"brainstorm": "direction"},
    BIBLE_WORKFLOW_TYPE: {"scenario": "research"},
    CHAPTER_WORKFLOW_TYPE: {"outline_approval": "outline"},
}

#: Run tasks in this process, so one run cannot execute twice.
_tasks: dict[str, asyncio.Task[None]] = {}


class WorkflowNotFoundError(NovellireError):
    code = "workflow_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "That workflow run is not in this novel."


class WorkflowStateError(NovellireError):
    """The run is not in a state where that action makes sense."""

    code = "workflow_state_invalid"
    http_status = status.HTTP_409_CONFLICT
    default_message = "That action is not possible now. Reload the screen and try again."


class WorkflowModelError(NovellireError):
    """No model can run the workflow."""

    code = "workflow_no_model"
    http_status = status.HTTP_409_CONFLICT
    default_message = "No AI model is ready. Add one in Settings first."


class WorkflowInputError(NovellireError):
    code = "workflow_input_invalid"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "The idea is too short. Write at least a few sentences."


# -- storage helpers ----------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _load_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _project_id(root: Path) -> str:
    return ProjectLayout(root=root).require_marker().project_id


def _project_settings(root: Path) -> ProjectSettingsDocument:
    """The novel's own limits, or empty limits when the author has not set any."""

    path = ProjectLayout(root=root).settings_path
    if not path.is_file():
        return ProjectSettingsDocument()
    try:
        return ProjectSettingsDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return ProjectSettingsDocument()


def _chapter_minimum_words(root: Path, data: dict[str, Any]) -> int | None:
    """The minimum word count for one chapter, when one is set."""

    target = data.get("word_count_target")
    if isinstance(target, int) and target > 0:
        return target
    minimum = _project_settings(root).min_word_count
    if isinstance(minimum, int) and minimum > 0:
        return minimum
    return None


def _chapter_maximum_words(root: Path, data: dict[str, Any]) -> int | None:
    """The maximum word count for one chapter, when one is set."""

    maximum = _project_settings(root).max_word_count
    if isinstance(maximum, int) and maximum > 0:
        return maximum
    return None


def _chapter_goal_words(root: Path, data: dict[str, Any]) -> int | None:
    """A sensible working target for one chapter, inside the author's range."""

    plan = checks.chapter_length_plan(
        _chapter_minimum_words(root, data),
        _chapter_maximum_words(root, data),
    )
    goal = plan.get("goal")
    return goal if isinstance(goal, int) else None


def _chapter_count_problem(
    settings: ProjectSettingsDocument, chapters: list[dict[str, Any]]
) -> str | None:
    """Plain-language reason the plot's chapter list breaks the author's limit."""

    minimum = settings.min_chapter_count
    maximum = settings.max_chapter_count
    if minimum is None and maximum is None:
        return None
    numbers = {
        int(item.get("chapter_number") or 0)
        for item in chapters
        if int(item.get("chapter_number") or 0) > 0
    }
    count = len(numbers)
    if minimum is not None and maximum is not None and minimum == maximum:
        if count != minimum:
            return (
                f"The plot plan has {count} chapter outline(s), but this novel must have "
                f"exactly {minimum} chapters. Ask for changes so the chapter outlines "
                "match, then approve the plan."
            )
        return None
    low = minimum if minimum is not None else 1
    high = maximum if maximum is not None else count
    if count < low or count > high:
        if minimum is not None and maximum is not None:
            expected = f"between {minimum} and {maximum} chapters"
        elif minimum is not None:
            expected = f"at least {minimum} chapters"
        else:
            expected = f"at most {maximum} chapters"
        return (
            f"The plot plan has {count} chapter outline(s), but this novel must have "
            f"{expected}. Ask for changes so the chapter outlines match, then approve "
            "the plan."
        )
    return None


def _get_run(root: Path, run_id: str) -> WorkflowRun | None:
    with session_scope(root) as session:
        run = session.get(WorkflowRun, run_id)
        if run is None or run.project_id != _project_id(root):
            return None
        session.expunge(run)
        return run


def _require_run(root: Path, run_id: str) -> WorkflowRun:
    run = _get_run(root, run_id)
    if run is None:
        raise WorkflowNotFoundError()
    return run


def _steps(root: Path, run_id: str) -> list[WorkflowStep]:
    with session_scope(root) as session:
        rows = session.scalars(
            select(WorkflowStep)
            .where(WorkflowStep.run_id == run_id)
            .order_by(col(WorkflowStep.created_at))
        ).all()
        for row in rows:
            session.expunge(row)
        return list(rows)


def _next_open_step(steps: list[WorkflowStep]) -> WorkflowStep | None:
    return next(
        (step for step in steps if step.status not in ("done", STEP_SKIPPED)), None
    )


def _text(steps: list[WorkflowStep], step_key: str) -> str:
    return next((step.output or "" for step in steps if step.step_key == step_key), "")


def _set_run(root: Path, run_id: str, **fields: Any) -> None:
    with session_scope(root) as session:
        run = session.get(WorkflowRun, run_id)
        if run is None:
            return
        for key, value in fields.items():
            setattr(run, key, value)
        session.add(run)


def _set_step(root: Path, step_id: str, **fields: Any) -> None:
    with session_scope(root) as session:
        step = session.get(WorkflowStep, step_id)
        if step is None:
            return
        for key, value in fields.items():
            setattr(step, key, value)
        session.add(step)


def _reset_steps(root: Path, step_ids: list[str], *, clear_output: bool = False) -> None:
    with session_scope(root) as session:
        for step_id in step_ids:
            step = session.get(WorkflowStep, step_id)
            if step is None:
                continue
            step.status = "pending"
            step.error = None
            step.started_at = None
            step.finished_at = None
            if clear_output:
                step.output = None
            session.add(step)


def _pause(root: Path, run_id: str) -> None:
    """Stop driving steps until the author acts."""

    _set_run(root, run_id, status=STATUS_WAITING, error=None)


def _stop_running_steps(root: Path, run_id: str) -> None:
    """Mark a step that was running as stopped, so it does not look active."""

    with session_scope(root) as session:
        rows = session.scalars(
            select(WorkflowStep).where(
                WorkflowStep.run_id == run_id, WorkflowStep.status == "running"
            )
        ).all()
        for row in rows:
            row.status = "stopped"
            row.finished_at = _now()
            session.add(row)


def _resume(root: Path, data_dir: Path, run_id: str, **fields: Any) -> dict[str, Any]:
    """Make the run active again and continue from the first open step."""

    _set_run(root, run_id, status=STATUS_RUNNING, error=None, **fields)
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def run_dict(root: Path, run: WorkflowRun) -> dict[str, Any]:
    """Describe one run for the interface (no secrets, no paths)."""

    steps = _steps(root, run.run_id)
    data = _load_json(run.input_data)
    output = _load_json(run.output_data)
    problem = next(
        (step.error for step in steps if step.status == "failed" and step.error), None
    ) or run.error
    return {
        "run_id": run.run_id,
        "workflow_type": run.workflow_type,
        "status": run.status,
        "current_step": run.current_step,
        "active": is_active(run.run_id),
        "steps": [
            {
                "step_key": step.step_key,
                "title": step.title,
                "status": step.status,
                "output": step.output,
                "error": step.error,
                "attempts": step.attempts,
            }
            for step in steps
        ],
        "idea": str(data.get("idea") or ""),
        "genre": data.get("genre"),
        "tone": data.get("tone"),
        "notes": data.get("notes"),
        "direction": data.get("direction"),
        "revisions": [
            *[str(item) for item in data.get("revisions") or []],
            *[str(item) for item in data.get("outline_revisions") or []],
        ],
        "concept_id": output.get("concept_id") or data.get("concept_id"),
        "bible_id": output.get("bible_id"),
        "plot_id": output.get("plot_id"),
        "chapter_id": data.get("chapter_id") or output.get("chapter_id"),
        "chapter_number": data.get("chapter_number"),
        "memory_counts": output.get("memory_counts"),
        "publishing_counts": output.get("publishing_counts"),
        "waiting_for": (
            _PAUSE_AFTER.get(run.workflow_type, {}).get(run.current_step or "")
            if run.status == STATUS_WAITING
            else None
        ),
        "research_sources": _research_sources(root),
        "research_notes": _research_notes(root),
        "problem": problem,
        "warning": _run_warning(root, run, steps),
        "local_checks": [
            {
                "severity": str(item.get("severity") or ""),
                "check": str(item.get("check") or ""),
                "message": str(item.get("message") or ""),
            }
            for item in data.get("local_checks") or []
            if isinstance(item, dict)
        ],
        "has_previous": bool(data.get("previous_outputs"))
        and run.status != STATUS_COMPLETED,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


def _run_warning(
    root: Path, run: WorkflowRun, steps: list[WorkflowStep]
) -> str | None:
    """A plain caution about the stored result, such as a short chapter draft."""

    if run.workflow_type != CHAPTER_WORKFLOW_TYPE:
        return None
    if run.status != STATUS_WAITING or run.current_step != "approval":
        return None
    draft = _text(steps, "chapter_draft")
    if not draft:
        return None
    data = _load_json(run.input_data)
    minimum = _chapter_minimum_words(root, data)
    maximum = _chapter_maximum_words(root, data)
    words = checks.prose_word_count(draft)
    if isinstance(minimum, int) and minimum > 0 and words < minimum:
        return (
            f"This draft is {words:,} words, below the required minimum of {minimum:,} "
            "words for this chapter. Approval will not update story memory. Ask for "
            "changes, or write the chapter draft again, before you approve."
        )
    if isinstance(maximum, int) and maximum > 0 and words > maximum:
        return (
            f"This draft is {words:,} words, above the set maximum of {maximum:,} "
            "words for this chapter. Ask for changes, or write the chapter draft again, "
            "before you approve."
        )
    return None


def concept_dict(concept: StoryConcept) -> dict[str, Any]:
    return {
        "concept_id": concept.concept_id,
        "title": concept.title,
        "logline": concept.logline,
        "summary": concept.summary,
        "genre": concept.genre,
        "status": concept.status,
        "version": concept.version,
        "created_at": concept.created_at,
    }


def bible_dict(bible: StoryBibleRecord) -> dict[str, Any]:
    return {
        "bible_id": bible.bible_id,
        "title": bible.title,
        "overview": bible.overview,
        "research_dossier": bible.research_dossier,
        "characters": json.loads(bible.characters_data or "[]"),
        "world": json.loads(bible.world_data or "{}"),
        "relationships": json.loads(bible.relationships_data or "[]"),
        "timeline": json.loads(bible.timeline_data or "[]"),
        "concept_id": bible.concept_id,
        "status": bible.status,
        "version": bible.version,
        "created_at": bible.created_at,
    }


def plot_dict(plan: PlotPlanRecord) -> dict[str, Any]:
    return {
        "plan_id": plan.plan_id,
        "title": plan.title,
        "master_plot": plan.master_plot,
        "mystery": plan.mystery,
        "timeline": json.loads(plan.timeline_data or "[]"),
        "arcs": json.loads(plan.arcs_data or "[]"),
        "chapters": json.loads(plan.chapter_outlines_data or "[]"),
        "clues": json.loads(plan.clues_data or "[]"),
        "validation": plan.validation,
        "bible_id": plan.bible_id,
        "status": plan.status,
        "version": plan.version,
        "created_at": plan.created_at,
    }


def _source_dict(source: ResearchSource) -> dict[str, Any]:
    return {
        "source_id": source.source_id,
        "title": source.title,
        "url": source.url,
        "authors": source.authors,
        "publication_date": source.publication_date,
        "source_type": source.source_type,
        "reliability": source.reliability,
        "notes": source.notes,
        "created_at": source.created_at.isoformat() if source.created_at else None,
    }


def _note_dict(note: ResearchNote) -> dict[str, Any]:
    return {
        "note_id": note.note_id,
        "source_id": note.source_id,
        "topic": note.topic,
        "content": note.content,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


def _research_sources(root: Path) -> list[dict[str, Any]]:
    with session_scope(root) as session:
        rows = session.scalars(
            select(ResearchSource)
            .where(ResearchSource.project_id == _project_id(root))
            .order_by(col(ResearchSource.created_at))
        ).all()
        return [_source_dict(row) for row in rows]


def _research_notes(root: Path) -> list[dict[str, Any]]:
    with session_scope(root) as session:
        rows = session.scalars(
            select(ResearchNote)
            .where(ResearchNote.project_id == _project_id(root))
            .order_by(col(ResearchNote.created_at))
        ).all()
        return [_note_dict(row) for row in rows]


def latest_run(root: Path) -> dict[str, Any] | None:
    return latest_typed(root, WORKFLOW_TYPE)


def latest_typed(root: Path, workflow_type: str) -> dict[str, Any] | None:
    """The newest run of the given workflow type, if there is one."""

    with session_scope(root) as session:
        run = session.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.project_id == _project_id(root))
            .where(WorkflowRun.workflow_type == workflow_type)
            .order_by(col(WorkflowRun.started_at).desc())
        ).first()
        if run is None:
            return None
        session.expunge(run)
    return run_dict(root, run)


def get_run(root: Path, run_id: str) -> dict[str, Any]:
    return run_dict(root, _require_run(root, run_id))


def approved_concept(root: Path) -> dict[str, Any] | None:
    concept = _latest_concept_row(root)
    return concept_dict(concept) if concept else None


def _latest_row(root: Path, model: Any) -> Any | None:
    """The newest approved record of a type, or None."""
    with session_scope(root) as session:
        row = session.scalars(
            select(model)
            .where(model.project_id == _project_id(root))
            .order_by(model.created_at.desc())
        ).first()
        if row is None:
            return None
        session.expunge(row)
    return row


def _latest_concept_row(root: Path) -> StoryConcept | None:
    return _latest_row(root, StoryConcept)


def _row_by_id(root: Path, model: Any, row_id: str) -> Any | None:
    """One stored record from this novel, or None if the id is missing."""

    if not row_id:
        return None
    with session_scope(root) as session:
        row = session.get(model, row_id)
        if row is None or row.project_id != _project_id(root):
            return None
        session.expunge(row)
        return row


def latest_bible(root: Path) -> StoryBibleRecord | None:
    return _latest_row(root, StoryBibleRecord)


def latest_plan(root: Path) -> PlotPlanRecord | None:
    return _latest_row(root, PlotPlanRecord)


def _prompt_data(root: Path, run: WorkflowRun) -> dict[str, Any]:
    data = _load_json(run.input_data)
    settings = _project_settings(root)
    data["min_word_count"] = settings.min_word_count
    data["max_word_count"] = settings.max_word_count
    data["min_chapter_count"] = settings.min_chapter_count
    data["max_chapter_count"] = settings.max_chapter_count
    steps = _steps(root, run.run_id)
    for key in (
        "brainstorm", "concept", "critique", "validation",
        "scenario", "dossier", "characters", "world", "relationships",
        "timeline", "overview",
        "master_plot", "mystery", "plot_timeline", "arcs", "chapters",
        "plot_validation",
    ):
        data[key] = _text(steps, key)
    if run.workflow_type == BIBLE_WORKFLOW_TYPE:
        # Each run keeps the concept it started from, so a rerun uses the newest
        # approved concept from Creative development without changing an older run.
        stored_concept = str(data.get("concept_summary") or "").strip()
        if stored_concept:
            data["concept"] = stored_concept
            data["concept_title"] = str(data.get("concept_title") or "")
            data["concept_logline"] = str(data.get("concept_logline") or "")
            data["concept_id"] = str(data.get("concept_id") or "")
        else:
            concept = _row_by_id(
                root, StoryConcept, str(data.get("concept_id") or "")
            ) or _latest_concept_row(root)
            if concept:
                data["concept"] = concept.summary
                data["concept_title"] = concept.title
                data["concept_logline"] = concept.logline
                data["concept_id"] = concept.concept_id
        data["research_sources"] = _research_sources(root)
        data["research_notes"] = _research_notes(root)
    if run.workflow_type == PLOT_WORKFLOW_TYPE:
        bible = _row_by_id(
            root, StoryBibleRecord, str(data.get("bible_id") or "")
        ) or latest_bible(root)
        if bible:
            data["bible_title"] = bible.title
            data["bible_overview"] = bible.overview
            data["bible_dossier"] = bible.research_dossier
            data["bible_characters"] = _format_sections(
                json.loads(bible.characters_data or "[]"), "Character", "name"
            )
            world = json.loads(bible.world_data or "{}")
            data["bible_world"] = _format_sections(
                world.get("locations") or [], "Location", "name"
            ) + _format_sections(world.get("rules") or [], "Rule", "name")
            data["bible_relationships"] = _format_sections(
                json.loads(bible.relationships_data or "[]"), "Relationship", "name"
            )
            data["bible_timeline"] = _format_sections(
                json.loads(bible.timeline_data or "[]"), "Timeline", "title"
            )
        concept = (
            _row_by_id(root, StoryConcept, str(bible.concept_id or ""))
            if bible and bible.concept_id else None
        ) or _latest_concept_row(root)
        if concept:
            data["concept"] = concept.summary
    if run.workflow_type in (CHAPTER_WORKFLOW_TYPE, EDITORIAL_WORKFLOW_TYPE):
        data["chapter_context"] = _text(steps, "context")
        data["previous_chapter_text"] = _previous_approved_chapter_text(
            root, int(data.get("chapter_number") or 1)
        )
        if run.workflow_type == CHAPTER_WORKFLOW_TYPE and data.get("approved_outline"):
            # After outline approval the detailed outline is the plan. Build the
            # draft context without the competing plot-plan outline, and rebuild
            # it so outline changes are reflected.
            try:
                number = int(data.get("chapter_number") or 1)
                data["chapter_context"] = _chapter_context(
                    root, number, include_plan_outline=False
                )
            except Exception:
                logger.exception("Could not rebuild the chapter context")
        text = _text(steps, "chapter_outline")
        if text:
            data["chapter_outline"] = text
    if run.workflow_type == EDITORIAL_WORKFLOW_TYPE:
        data["chapter_text"] = str(data.get("chapter_text") or "")
        for key in (
            "audit_plot", "audit_continuity", "audit_mystery",
            "audit_character", "audit_style", "repair", "repair2",
            "recheck", "recheck2", "proofreading",
        ):
            data[key] = _text(steps, key)
        data["final_text"] = (
            _text(steps, "proofreading") or _text(steps, "repair2")
            or _text(steps, "repair")
        )
        check_text = data["final_text"] or data["chapter_text"]
        data["local_findings"] = checks.check_chapter(
            str(check_text),
            previous_text=str(data.get("previous_chapter_text") or ""),
        )
    if run.workflow_type == CHAPTER_WORKFLOW_TYPE:
        data["final_text"] = _text(steps, "chapter_draft")
        data["chapter_min_words"] = _chapter_minimum_words(root, data)
        data["chapter_max_words"] = _chapter_maximum_words(root, data)
        data["chapter_goal_words"] = _chapter_goal_words(root, data)
    if run.workflow_type == PUBLISHING_WORKFLOW_TYPE:
        data["novel_context"] = _text(steps, "context")
        data["chapter_count"] = int(data.get("chapter_count") or 0)
    return data


def _format_sections(
    items: list[dict[str, Any]], prefix: str, name_key: str
) -> str:
    """Turn stored bible JSON items back into plain text for a prompt."""

    blocks: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get(name_key) or "").strip()
        if not name:
            continue
        lines = [f"## {prefix}: {name}"]
        for key, value in item.items():
            if key == name_key or value in (None, ""):
                continue
            lines.append(f"{key.replace('_', ' ').title()}: {value}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _chapter_number(value: str) -> int | None:
    digits = "".join(char for char in value if char.isdigit())
    if not digits:
        return None
    number = int(digits)
    return number if number > 0 else None


def _parse_plot_sections(
    steps: list[WorkflowStep],
) -> tuple[
    list[dict[str, str]], list[dict[str, str]], list[dict[str, Any]],
    list[dict[str, Any]], list[dict[str, Any]],
]:
    """Parse the plot step texts into plot points, clues, arcs and chapters."""

    points: list[dict[str, str]] = []
    for name, fields in _split_sections(_text(steps, "master_plot"), "Plot point"):
        title = name.strip()[:200]
        if not title:
            continue
        points.append({
            "title": title,
            "act": fields.get("act", "")[:50],
            "sequence": fields.get("sequence", "")[:50],
            "chapter": fields.get("chapter", "")[:50],
            "type": (fields.get("type", "") or "turning_point")[:50],
            "characters": fields.get("characters", "")[:500],
            "description": fields.get("description") or fields.get("_body", ""),
        })

    clues: list[dict[str, Any]] = []
    for name, fields in _split_sections(_text(steps, "mystery"), "Clue"):
        if not name.strip():
            continue
        clues.append({
            "label": name.strip()[:200],
            "description": fields.get("description") or fields.get("_body", ""),
            "introduced_chapter": fields.get("introduced chapter", "")[:50],
            "introduced_scene": fields.get("introduced scene", "")[:100],
            "noticed_by": fields.get("noticed by", "")[:500],
            "understood_by": fields.get("understood by", "")[:500],
            "actual_significance": fields.get("actual significance", ""),
            "initial_interpretation": fields.get("initial interpretation", ""),
            "alternative_interpretation": fields.get("alternative interpretation", ""),
            "is_red_herring": fields.get("red herring", "").strip().lower()
            in ("yes", "true", "y"),
            "resolved_chapter": fields.get("resolved chapter", "")[:50],
        })

    timeline: list[dict[str, Any]] = []
    for name, fields in _split_sections(_text(steps, "plot_timeline"), "Timeline"):
        if not name.strip():
            continue
        timeline.append({
            "title": name.strip()[:200],
            "date": fields.get("date", "")[:100],
            "duration": fields.get("duration", "")[:50],
            "location": fields.get("location", "")[:200],
            "chapter": fields.get("chapter", "")[:50],
            "characters": fields.get("characters", "")[:500],
            "description": fields.get("description") or fields.get("_body", ""),
        })

    arcs: list[dict[str, Any]] = []
    for name, fields in _split_sections(_text(steps, "arcs"), "Arc"):
        if not name.strip():
            continue
        arcs.append({
            "name": name.strip()[:100],
            "start": fields.get("start", ""),
            "turns": fields.get("turns", ""),
            "end": fields.get("end", ""),
        })

    chapters: list[dict[str, Any]] = []
    for name, fields in _split_sections(_text(steps, "chapters"), "Chapter"):
        number = _chapter_number(name) or _chapter_number(fields.get("title", ""))
        if number is None:
            continue
        chapters.append({
            "chapter_number": number,
            "title": fields.get("title", "")[:200],
            "purpose": fields.get("purpose", ""),
            "opening": fields.get("opening", ""),
            "conflict": fields.get("conflict", ""),
            "scenes": fields.get("scenes", ""),
            "characters": fields.get("characters", "")[:500],
            "objectives": fields.get("objectives", ""),
            "clues_introduced": fields.get("clues introduced", ""),
            "clues_reinforced": fields.get("clues reinforced", ""),
            "emotion": fields.get("emotion", ""),
            "hook": fields.get("hook", ""),
            "transition": fields.get("transition", ""),
        })
    chapters.sort(key=lambda item: int(item["chapter_number"]))
    return points, clues, timeline, arcs, chapters


def _split_sections(markdown: str, prefix: str) -> list[tuple[str, dict[str, str]]]:
    """Split formatted sections like ``## Character: Elin`` into name and fields.

    A section ends at the next heading of any kind, so a field line of the next
    section (for example a Rule's ``Description:``) never leaks into this one.
    """

    sections: list[tuple[str, dict[str, str]]] = []
    heading_key = f"{prefix}:".lower()
    current: tuple[str, dict[str, str]] | None = None
    for raw in markdown.splitlines():
        line = raw.strip()
        header = line.lstrip("#").strip()
        is_heading = line.startswith("#")
        if header.lower().startswith(heading_key):
            name = header.split(":", 1)[1].strip()
            fields: dict[str, str] = {"_body": ""}
            current = (name, fields)
            sections.append(current)
            continue
        if current is None or is_heading:
            current = None if is_heading else current
            continue
        _, fields = current
        if line and ":" in line:
            key, _, value = line.partition(":")
            key_clean = key.strip().strip("*")
            key_norm = key_clean.lower()
            multi_word = {
                "speech patterns", "physical appearance", "location type",
                "relationship type", "character arc",
                "actual significance", "initial interpretation",
                "alternative interpretation", "red herring",
                "introduced chapter", "introduced scene", "noticed by",
                "understood by", "resolved chapter",
                "clues introduced", "clues reinforced",
            }
            if key_clean and len(key_norm) <= 30 and (
                " " not in key_clean or key_norm in multi_word
            ):
                fields[key_norm] = value.strip().strip("*")
                continue
        fields["_body"] = (fields["_body"] + raw + "\n").strip()
    return sections


def _slug(text: str) -> str:
    slug = "".join(char if char.isalnum() else "-" for char in text.lower())
    return slug.strip("-")[:60].strip("-")


# -- running ------------------------------------------------------------------


def is_active(run_id: str) -> bool:
    task = _tasks.get(run_id)
    return task is not None and not task.done()


def _launch(root: Path, data_dir: Path, run_id: str) -> None:
    if is_active(run_id):
        return
    task = asyncio.create_task(_drive(root, data_dir, run_id))
    _tasks[run_id] = task
    task.add_done_callback(lambda _: _tasks.pop(run_id, None))


async def _ask_step(
    data_dir: Path, step_key: str, prompt_data: dict[str, Any], role: str
) -> str:
    """Ask the model for one step and count the request in the usage totals."""

    chosen = selection.select_for_role(data_dir, role)
    profile = chosen.profile
    if profile is None:
        raise NovellireError(chosen.reason or WorkflowModelError.default_message)

    messages = prompts.messages_for_step(step_key, prompt_data)
    max_attempts = 2
    for attempt in range(1, max_attempts + 1):
        reported = model_client.StreamUsage()
        parts: list[str] = []
        try:
            async for delta in model_client.stream_completion(profile, messages, reported):
                parts.append(delta)
        except model_client.ProviderError as exc:
            partial = "".join(parts).strip()
            prompt_tokens = reported.prompt_tokens
            if prompt_tokens is None:
                prompt_tokens = sum(
                    estimate_tokens(message["content"]) for message in messages
                )
            completion_tokens = reported.completion_tokens
            if completion_tokens is None:
                completion_tokens = estimate_tokens(partial)
            record(
                data_dir,
                role=role,
                provider_id=profile.provider_id,
                model=profile.model,
                outcome="error",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated=not reported.reported,
            )
            retryable = bool(
                exc.details.get("retryable")
                or exc.details.get("reason") in ("stream_incomplete", "unreachable")
            )
            if attempt < max_attempts and retryable:
                await asyncio.sleep(min(2.0 * attempt, 5.0))
                continue
            raise

        text = "".join(parts).strip()
        prompt_tokens = reported.prompt_tokens
        if prompt_tokens is None:
            prompt_tokens = sum(estimate_tokens(message["content"]) for message in messages)
        completion_tokens = reported.completion_tokens
        if completion_tokens is None:
            completion_tokens = estimate_tokens(text)
        record(
            data_dir,
            role=role,
            provider_id=profile.provider_id,
            model=profile.model,
            outcome="done",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated=not reported.reported,
        )

        if not text:
            raise NovellireError(
                "The model returned no text for this step. Try again, or choose another "
                "model in Settings."
            )
        return text
    raise NovellireError(
        "The model could not finish this step. Try again, or choose another model in Settings."
    )


def _recheck_is_ready(text: str) -> bool:
    """True when a recheck says Ready and does not say Needs work."""
    lowered = text.lower()
    return "ready" in lowered and "needs work" not in lowered


def _skip_editorial_second_repair(root: Path, run_id: str) -> None:
    """Skip a second repair when the finished recheck says Ready."""
    steps = _steps(root, run_id)
    recheck = next((s for s in steps if s.step_key == "recheck"), None)
    if recheck is None or recheck.status != "done":
        return
    if not _recheck_is_ready(recheck.output or ""):
        return
    for key in ("repair2", "recheck2"):
        step = next((s for s in steps if s.step_key == key), None)
        if step is not None and step.status == "pending":
            _set_step(
                root, step.step_id, status=STEP_SKIPPED,
                output=None, finished_at=_now(),
            )


def _failure_message(exc: Exception) -> str:
    if isinstance(exc, NovellireError):
        return exc.message
    return "The extra writing call could not finish."


async def _extend_draft_part(
    data_dir: Path,
    prompt_data: dict[str, Any],
    role: str,
    text: str,
    *,
    floor: int | None,
    extra_findings: list[dict[str, str]],
) -> str:
    """One extension call for a short part; returns the longer text.

    The model is asked for more words than the gap so its normal under-shoot
    still reaches the part floor.
    """

    words = checks.prose_word_count(text)
    deficit = (floor or 0) - words
    if deficit <= 0:
        return text
    ask_words = max(round(deficit * 1.35) + 80, 200)
    try:
        raw = await _ask_step(
            data_dir,
            "chapter_draft_extension",
            {
                **prompt_data,
                "previous_draft": text,
                "length_needed": ask_words,
                "part_floor": floor,
            },
            role,
        )
        extension = checks.strip_model_artifacts(raw)
    except Exception as exc:
        extra_findings.append({
            "severity": "high",
            "check": "extension",
            "message": (
                "The extra writing call to lengthen a short part failed: "
                + _failure_message(exc)
            ),
        })
        return text
    if not extension:
        return text
    candidate = checks.strip_model_artifacts(text + "\n\n" + extension)
    if checks.prose_word_count(candidate) > words:
        return candidate
    return text


async def _run_chapter_draft(
    root: Path,
    data_dir: Path,
    run: WorkflowRun,
    prompt_data: dict[str, Any],
    role: str,
) -> str:
    """Write one chapter in two parts and hold it inside the author's range.

    The user's minimum and maximum drive every target and check. Part 1 is
    saved in the run data as a checkpoint. Each part is checked against its
    own floor as soon as it is written, and a short part gets one extension
    before the next part starts. A final guard uses the remaining extra call,
    and a long chapter gets one trim call.
    """

    data = _load_json(run.input_data)
    outline = str(prompt_data.get("approved_outline") or "")
    minimum = prompt_data.get("chapter_min_words")
    maximum = prompt_data.get("chapter_max_words")
    plan = checks.chapter_length_plan(minimum, maximum, parts=2)
    parts_plan = plan["parts"]
    assert isinstance(parts_plan, list)
    part1_plan = parts_plan[0]
    part2_plan = parts_plan[1]
    scene_count = checks.outline_scene_count(outline)
    if scene_count >= 2:
        first_half = (scene_count + 1) // 2
        part1_scenes = (
            f"scenes 1 to {first_half} of the approved outline (the first half)"
        )
        part2_scenes = (
            f"scenes {first_half + 1} to {scene_count} of the approved outline "
            "(the rest of the chapter)"
        )
    else:
        part1_scenes = "the opening half of the chapter, following the approved outline"
        part2_scenes = (
            "the rest of the chapter from where part 1 stops through the final beat "
            "and ending"
        )
    extra_findings: list[dict[str, str]] = []
    extra_used = 0
    max_extra_calls = 3
    part1 = str(data.get("draft_part_1") or "").strip()
    if not part1:
        p1_data = {
            **prompt_data,
            "part_scenes": part1_scenes,
            "part_target_words": part1_plan["target"],
            "part_min_words": part1_plan["floor"],
        }
        raw1 = await _ask_step(data_dir, "chapter_draft_part1", p1_data, role)
        part1 = checks.strip_model_artifacts(raw1)
        if not part1:
            raise NovellireError(
                "The model returned no chapter text for part 1. Try again, or choose "
                "another model in Settings."
            )
        floor1 = part1_plan["floor"]
        if (
            isinstance(floor1, int)
            and floor1 > 0
            and checks.prose_word_count(part1) < floor1
            and extra_used < max_extra_calls
        ):
            part1 = await _extend_draft_part(
                data_dir, prompt_data, role, part1,
                floor=floor1, extra_findings=extra_findings,
            )
            extra_used += 1
        stored = _load_json((_get_run(root, run.run_id) or run).input_data)
        stored["draft_part_1"] = part1
        stored["draft_part_1_words"] = checks.prose_word_count(part1)
        _set_run(root, run.run_id, input_data=_json(stored))
    p2_data = {
        **prompt_data,
        "part_scenes": part2_scenes,
        "part_target_words": part2_plan["target"],
        "part_min_words": part2_plan["floor"],
        "previous_part_text": checks.tail_words(part1, 250),
    }
    raw2 = await _ask_step(data_dir, "chapter_draft_part2", p2_data, role)
    part2 = checks.strip_model_artifacts(raw2)
    floor2 = part2_plan["floor"]
    if (
        isinstance(floor2, int)
        and floor2 > 0
        and checks.prose_word_count(part2) < floor2
        and extra_used < max_extra_calls
    ):
        part2 = await _extend_draft_part(
            data_dir, prompt_data, role, part2,
            floor=floor2, extra_findings=extra_findings,
        )
        extra_used += 1
    previous_text = str(prompt_data.get("previous_chapter_text") or "")
    duplicate_words_removed = 0
    if previous_text:
        before_parts = checks.prose_word_count(part1) + checks.prose_word_count(part2)
        cleaned_part1 = checks.strip_previous_chapter_repeats(part1, previous_text)
        cleaned_part2 = checks.strip_previous_chapter_repeats(part2, previous_text)
        if checks.prose_word_count(cleaned_part1) > 0:
            part1 = cleaned_part1
        if checks.prose_word_count(cleaned_part2) > 0:
            part2 = cleaned_part2
        after_parts = checks.prose_word_count(part1) + checks.prose_word_count(part2)
        duplicate_words_removed = max(0, before_parts - after_parts)
    draft = checks.strip_model_artifacts(
        "\n\n".join(part for part in (part1, part2) if part).strip()
    )
    words = checks.prose_word_count(draft)

    # Final length guard: if the chapter is still below the author's minimum,
    # extend the part with the biggest gap, using the remaining extra call.
    if (
        isinstance(minimum, int)
        and minimum > 0
        and words < minimum
        and extra_used < max_extra_calls
    ):
        weight1 = checks.prose_word_count(part1)
        weight2 = checks.prose_word_count(part2)
        gap1 = (part1_plan["floor"] or 0) - weight1
        gap2 = (part2_plan["floor"] or 0) - weight2
        if gap1 > gap2 or (gap1 == gap2 and weight1 <= weight2):
            part1 = await _extend_draft_part(
                data_dir, prompt_data, role, part1,
                floor=part1_plan["floor"] or (minimum - weight2),
                extra_findings=extra_findings,
            )
        else:
            part2 = await _extend_draft_part(
                data_dir, prompt_data, role, part2,
                floor=part2_plan["floor"] or (minimum - weight1),
                extra_findings=extra_findings,
            )
        extra_used += 1
        draft = checks.strip_model_artifacts(
            "\n\n".join(part for part in (part1, part2) if part).strip()
        )
        words = checks.prose_word_count(draft)

    if isinstance(maximum, int) and maximum > 0 and words > maximum:
        try:
            trim_raw = await _ask_step(
                data_dir,
                "chapter_draft_trim",
                {**prompt_data, "previous_draft": draft},
                role,
            )
            trimmed = checks.strip_model_artifacts(trim_raw)
        except Exception as exc:
            trimmed = ""
            extra_findings.append({
                "severity": "high",
                "check": "trim",
                "message": (
                    "The extra writing call to tighten the long draft failed: "
                    + _failure_message(exc)
                ),
            })
        if trimmed and trimmed.lower() != draft.lower():
            trimmed_words = checks.prose_word_count(trimmed)
            floor = minimum if isinstance(minimum, int) and minimum > 0 else 0
            if (
                trimmed_words > 0
                and trimmed_words >= floor
                and abs(trimmed_words - maximum) < abs(words - maximum)
            ):
                draft, words = trimmed, trimmed_words

    if previous_text:
        before_cleanup = words
        cleaned_draft = checks.strip_previous_chapter_repeats(draft, previous_text)
        if cleaned_draft and cleaned_draft.lower() != draft.lower():
            draft = cleaned_draft
            words = checks.prose_word_count(draft)
            duplicate_words_removed += max(0, before_cleanup - words)

    findings = checks.check_chapter(
        draft, minimum=minimum, maximum=maximum, outline=outline,
        previous_text=previous_text,
    )
    serious_checks = {
        "meta_text", "heading", "previous_chapter_copy",
        "repeated_paragraph", "repeated_phrase", "point_of_view",
    }

    def serious_count(items: list[dict[str, str]]) -> int:
        return sum(
            1 for item in items
            if item.get("severity") in ("high", "medium")
            and item.get("check") in serious_checks
        )

    quality_repair_calls = 0
    if serious_count(findings):
        quality_repair_calls += 1
        try:
            repair_raw = await _ask_step(
                data_dir,
                "chapter_draft_repair",
                {
                    **prompt_data,
                    "previous_draft": draft,
                    "local_findings": findings,
                },
                role,
            )
            repaired = checks.strip_model_artifacts(repair_raw)
        except Exception as exc:
            repaired = ""
            extra_findings.append({
                "severity": "high",
                "check": "quality_repair",
                "message": (
                    "The automatic quality repair call failed: "
                    + _failure_message(exc)
                ),
            })
        if repaired and repaired.lower() != draft.lower():
            repaired_words = checks.prose_word_count(repaired)
            repair_floor = minimum if isinstance(minimum, int) and minimum > 0 else None
            repair_ceiling = maximum if isinstance(maximum, int) and maximum > 0 else None
            repaired_in_range = (
                (repair_floor is None or repaired_words >= repair_floor)
                and (repair_ceiling is None or repaired_words <= repair_ceiling)
            )
            acceptable = False
            if repaired_words > 0:
                if repair_floor is not None and words < repair_floor:
                    # Do not let a repair call shorten a short draft.
                    acceptable = repaired_words >= words
                elif repair_ceiling is not None and words > repair_ceiling:
                    acceptable = (
                        repaired_words >= (repair_floor or 0) and repaired_words <= words
                    )
                else:
                    acceptable = repaired_in_range
            if acceptable:
                repaired_findings = checks.check_chapter(
                    repaired, minimum=minimum, maximum=maximum, outline=outline,
                    previous_text=previous_text,
                )
                if serious_count(repaired_findings) < serious_count(findings):
                    draft, words, findings = repaired, repaired_words, repaired_findings

    stored = _load_json((_get_run(root, run.run_id) or run).input_data)
    stored.pop("draft_part_1", None)
    stored.pop("draft_part_1_words", None)
    stored["draft_words"] = words
    stored["length_extra_calls"] = extra_used
    stored["duplicate_words_removed"] = duplicate_words_removed
    stored["quality_repair_calls"] = quality_repair_calls
    stored["length_plan"] = {
        "minimum": minimum,
        "maximum": maximum,
        "goal": plan.get("goal"),
        "parts": parts_plan,
    }
    stored["part_words"] = {
        "part_1": checks.prose_word_count(part1),
        "part_2": checks.prose_word_count(part2),
    }
    stored["local_checks"] = [*findings, *extra_findings]
    _set_run(root, run.run_id, input_data=_json(stored))
    return draft


async def _run_model_step(
    root: Path, data_dir: Path, run: WorkflowRun, step: WorkflowStep
) -> bool:
    _set_step(
        root,
        step.step_id,
        status="running",
        attempts=step.attempts + 1,
        error=None,
        started_at=_now(),
        finished_at=None,
    )
    roles = STEP_ROLES_BY_WORKFLOW.get(run.workflow_type, {})
    prompt_data = _prompt_data(root, run)
    try:
        if (
            run.workflow_type == CHAPTER_WORKFLOW_TYPE
            and step.step_key == "chapter_draft"
        ):
            text = await _run_chapter_draft(
                root, data_dir, run, prompt_data, roles[step.step_key]
            )
        else:
            text = await _ask_step(
                data_dir, step.step_key, prompt_data, roles[step.step_key]
            )
            if step.step_key in {
                "chapter_outline", "master_plot", "mystery", "plot_timeline",
                "arcs", "chapters",
            }:
                text = checks.clean_outline_fields(text)
            if (
                run.workflow_type == EDITORIAL_WORKFLOW_TYPE
                and step.step_key in {"repair", "repair2", "proofreading"}
            ):
                previous_text = str(prompt_data.get("previous_chapter_text") or "")
                if previous_text:
                    cleaned = checks.strip_previous_chapter_repeats(
                        text, previous_text
                    )
                    if checks.prose_word_count(cleaned) > 0:
                        text = cleaned
    except Exception as exc:
        if isinstance(exc, NovellireError):
            message = exc.message
        else:
            logger.exception("Workflow step %s failed", step.step_key)
            message = (
                "Novellire hit an unexpected problem in this step. The work done so far is "
                "saved. Try the step again."
            )
        _set_step(root, step.step_id, status="failed", error=message, finished_at=_now())
        _set_run(root, run.run_id, status=STATUS_FAILED, error=message)
        return False
    _set_step(root, step.step_id, status="done", output=text, finished_at=_now())
    return True


async def _drive(root: Path, data_dir: Path, run_id: str) -> None:
    """Run stored steps until the workflow pauses, finishes or fails."""

    try:
        while True:
            run = _get_run(root, run_id)
            if run is None or run.status != STATUS_RUNNING:
                return
            step = _next_open_step(_steps(root, run_id))
            if step is None:
                _set_run(root, run_id, status=STATUS_COMPLETED, completed_at=_now())
                return
            _set_run(root, run_id, current_step=step.step_key)

            roles = STEP_ROLES_BY_WORKFLOW.get(run.workflow_type, {})
            if step.step_key not in roles:  # the author's approval
                _pause(root, run_id)
                return

            if (
                run.workflow_type == CHAPTER_WORKFLOW_TYPE
                and step.step_key == "memory_update"
            ):
                chapter_data = _load_json(run.input_data)
                minimum = _chapter_minimum_words(root, chapter_data)
                draft = _text(_steps(root, run_id), "chapter_draft")
                if (
                    isinstance(minimum, int)
                    and minimum > 0
                    and checks.prose_word_count(draft) < minimum
                ):
                    _set_step(
                        root,
                        step.step_id,
                        status=STEP_SKIPPED,
                        output=None,
                        error=None,
                        finished_at=_now(),
                    )
                    continue

            if step.step_key == "context" and run.workflow_type in (
                CHAPTER_WORKFLOW_TYPE, EDITORIAL_WORKFLOW_TYPE,
                PUBLISHING_WORKFLOW_TYPE,
            ):
                _set_step(
                    root,
                    step.step_id,
                    status="running",
                    attempts=step.attempts + 1,
                    error=None,
                    started_at=_now(),
                    finished_at=None,
                )
                number = int(_load_json(run.input_data).get("chapter_number") or 1)
                try:
                    if run.workflow_type == PUBLISHING_WORKFLOW_TYPE:
                        text = _novel_context(root)
                    else:
                        text = _chapter_context(root, number)
                except Exception:
                    logger.exception("The chapter context step failed")
                    text = ""
                if not text:
                    message = (
                        "Novellire could not build the story context. "
                        "The saved steps are safe. Try the step again."
                    )
                    _set_step(
                        root, step.step_id,
                        status="failed", error=message, finished_at=_now(),
                    )
                    _set_run(root, run_id, status=STATUS_FAILED, error=message)
                    return
                _set_step(
                    root, step.step_id,
                    status="done", output=text, finished_at=_now(),
                )
                continue

            if not await _run_model_step(root, data_dir, run, step):
                return
            if (
                run.workflow_type in (CHAPTER_WORKFLOW_TYPE, EDITORIAL_WORKFLOW_TYPE)
                and step.step_key == "memory_update"
            ):
                if _store_approved_memory(root, run_id) is None:
                    message = (
                        "Novellire could not store the story memory because this "
                        "chapter is not approved."
                    )
                    _set_step(
                        root, step.step_id, status="failed", error=message,
                        finished_at=_now(),
                    )
                    _set_run(root, run_id, status=STATUS_FAILED, error=message)
                    return
                continue
            if run.workflow_type == EDITORIAL_WORKFLOW_TYPE and step.step_key == "recheck":
                _skip_editorial_second_repair(root, run_id)

            if step.step_key in _PAUSE_AFTER.get(run.workflow_type, {}):
                _pause(root, run_id)
                return
    except asyncio.CancelledError:
        # Only mark steps stopped if nobody already restarted the run.
        current = _get_run(root, run_id)
        if current is not None and current.status == STATUS_CANCELLED:
            _stop_running_steps(root, run_id)
        _set_run(root, run_id, status=STATUS_CANCELLED, error=None)
        raise
    except Exception:
        logger.exception("The workflow run %s stopped unexpectedly", run_id)
        _set_run(
            root,
            run_id,
            status=STATUS_FAILED,
            error="Novellire could not continue this run. The saved steps are safe. Try again.",
        )


# -- author actions -----------------------------------------------------------


def start(
    root: Path, data_dir: Path, *, idea: str, genre: str, tone: str, notes: str
) -> dict[str, Any]:
    """Create a run and start the first step."""

    idea = " ".join(idea.split())
    if len(idea) < 20:
        raise WorkflowInputError()

    chosen = selection.select_for_role(data_dir, "brainstorming")
    if chosen.profile is None:
        raise WorkflowModelError(chosen.reason)

    current = latest_run(root)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "A development run is already open. Finish it, resume it, or cancel it first."
        )

    with session_scope(root) as session:
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="brainstorm",
            input_data=_json(
                {
                    "idea": idea,
                    "genre": genre.strip(),
                    "tone": tone.strip(),
                    "notes": notes.strip(),
                    "revisions": [],
                }
            ),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def _require_waiting(root: Path, run: WorkflowRun, step_key: str) -> None:
    if run.status != STATUS_WAITING or run.current_step != step_key:
        raise WorkflowStateError(
            "That choice does not apply to this run now. Reload the screen and try again."
        )


def choose(root: Path, data_dir: Path, run_id: str, *, direction: str, note: str) -> dict[str, Any]:
    """The author picks a brainstormed direction; concept work begins."""

    run = _require_run(root, run_id)
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    _require_waiting(root, run, "brainstorm")

    clean = " ".join(direction.split())
    if not clean:
        raise WorkflowInputError("Choose a direction first.")
    data = _load_json(run.input_data)
    data["direction"] = clean[:2000]
    data.pop("direction_pause", None)
    if note.strip():
        data["revisions"] = [*data.get("revisions", []), note.strip()]
    return _resume(root, data_dir, run_id, input_data=_json(data), current_step="concept")


def continue_bible(
    root: Path, data_dir: Path, run_id: str, *, note: str = ""
) -> dict[str, Any]:
    """The author adds their own research and starts the dossier."""

    run = _require_run(root, run_id)
    if run.workflow_type != BIBLE_WORKFLOW_TYPE:
        raise WorkflowStateError("This run is not a research and Story Bible run.")
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    _require_waiting(root, run, "scenario")

    chosen = selection.select_for_role(data_dir, "research")
    if chosen.profile is None:
        raise WorkflowModelError(chosen.reason)

    data = _load_json(run.input_data)
    data.pop("research", None)
    if note.strip():
        data["revisions"] = [*data.get("revisions", []), note.strip()]
    return _resume(root, data_dir, run_id, input_data=_json(data), current_step="dossier")


def _parse_bible_sections(
    steps: list[WorkflowStep],
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    characters: list[dict[str, Any]] = []
    for name, fields in _split_sections(_text(steps, "characters"), "Character"):
        characters.append({
            "name": name[:100],
            "role": fields.get("role", "")[:100],
            "age": fields.get("age", "")[:50] or None,
            "appearance": fields.get("appearance") or fields.get("physical appearance") or "",
            "personality": fields.get("personality", ""),
            "background": fields.get("background") or fields.get("_body", ""),
            "motivations": fields.get("motivations", ""),
            "goals": fields.get("goals", ""),
            "fears": fields.get("fears", ""),
            "secrets": fields.get("secrets", ""),
            "speech_patterns": fields.get("speech patterns", ""),
            "behaviour": fields.get("behaviour") or fields.get("behavior") or "",
            "arc": fields.get("arc") or fields.get("character arc") or "",
        })

    locations: list[dict[str, str]] = []
    rules: list[dict[str, str]] = []
    for name, fields in _split_sections(_text(steps, "world"), "Location"):
        locations.append({
            "name": name[:100],
            "description": fields.get("description") or fields.get("_body", ""),
            "type": fields.get("type") or fields.get("location type") or "",
        })
    for name, fields in _split_sections(_text(steps, "world"), "Rule"):
        rules.append({
            "name": name[:100],
            "category": fields.get("category", "")[:50],
            "description": fields.get("description") or fields.get("_body", ""),
        })

    relationships: list[dict[str, str]] = []
    for name, fields in _split_sections(_text(steps, "relationships"), "Relationship"):
        relationships.append({
            "name": name[:200],
            "type": fields.get("type") or fields.get("relationship type") or "",
            "status": fields.get("status", "")[:50],
            "description": fields.get("description") or fields.get("_body", ""),
        })

    timeline: list[dict[str, str]] = []
    for name, fields in _split_sections(_text(steps, "timeline"), "Timeline"):
        timeline.append({
            "title": name[:200],
            "date": fields.get("date", "")[:100],
            "description": fields.get("description") or fields.get("_body", ""),
        })
    return characters, {"locations": locations, "rules": rules}, relationships, timeline


def _write_markdown(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def _write_bible_files(
    root: Path, title: str, *, overview: str, dossier: str,
    characters: list[dict[str, str]], world: dict[str, Any],
    relationships: list[dict[str, str]], timeline: list[dict[str, str]],
) -> None:
    base = root / "StoryBible"
    for directory in ("characters", "world", "relationships", "research"):
        (base / directory).mkdir(parents=True, exist_ok=True)

    write = _write_markdown
    write(base / "research" / "dossier.md", f"# Research dossier\n\n{dossier}")
    write(base / "premise.md", f"# {title}\n\n{overview}")
    for character in characters:
        lines = [f"# Character: {character['name']}"]
        for label, key in (
            ("Role", "role"), ("Age", "age"), ("Appearance", "appearance"),
            ("Personality", "personality"), ("Background", "background"),
            ("Motivations", "motivations"), ("Goals", "goals"), ("Fears", "fears"),
            ("Secrets", "secrets"), ("Speech patterns", "speech_patterns"),
            ("Behaviour", "behaviour"), ("Arc", "arc"),
        ):
            value = character.get(key)
            if value:
                lines.append(f"{label}: {value}")
        write(
            base / "characters" / f"{_slug(character['name']) or 'character'}.md",
            "\n".join(lines),
        )
    for location in world.get("locations", []):
        write(
            base / "world" / f"{_slug(location['name']) or 'location'}.md",
            f"# Location: {location['name']}\n\n{location.get('description', '')}",
        )
    lines = ["# World rules"]
    for rule in world.get("rules", []):
        lines.append(f"\n## Rule: {rule['name']}\n{rule.get('description', '')}")
    write(base / "world" / "rules.md", "\n".join(lines))
    lines = ["# Relationships"]
    for relationship in relationships:
        lines.append(
            f"\n## Relationship: {relationship['name']}\n"
            f"{relationship.get('description', '')}"
        )
    write(base / "relationships" / "relationships.md", "\n".join(lines))
    lines = ["# Timeline"]
    for entry in timeline:
        lines.append(
            f"\n## {entry['title']}\n"
            f"{entry.get('date', '')}: {entry.get('description', '')}"
        )
    write(base / "timeline.md", "\n".join(lines))
    write(base / "overview.md", f"# Story Bible overview\n\n{overview}")


def _approve_bible(root: Path, run_id: str) -> dict[str, Any]:
    run = _require_run(root, run_id)
    _require_waiting(root, run, "approval")
    steps = _steps(root, run_id)
    overview = _text(steps, "overview")
    if not overview:
        raise WorkflowStateError("There is no Story Bible to approve. Continue the run first.")

    data = _load_json(run.input_data)
    concept_id = str(data.get("concept_id") or "").strip()
    concept = _row_by_id(root, StoryConcept, concept_id) if concept_id else None
    if concept is None and not concept_id:
        concept = _latest_concept_row(root)
    title = str(
        data.get("concept_title")
        or (concept.title if concept else "")
        or "Story Bible"
    )[:200]
    dossier = _text(steps, "dossier")
    characters, world, relationships, timeline = _parse_bible_sections(steps)
    approval = next((s for s in steps if s.step_key == "approval"), None)

    with session_scope(root) as session:
        bible = StoryBibleRecord(
            project_id=run.project_id,
            run_id=run_id,
            concept_id=concept_id or (concept.concept_id if concept else None),
            title=title,
            overview=overview,
            research_dossier=dossier,
            characters_data=_json(characters),
            world_data=_json(world),
            relationships_data=_json(relationships),
            timeline_data=_json(timeline),
            status="approved",
        )
        session.add(bible)
        session.flush()
        bible_id = bible.bible_id

        by_name: dict[str, str] = {}
        for character in characters:
            row = Character(
                project_id=run.project_id,
                name=character["name"],
                age=character.get("age"),
                role=character.get("role") or None,
                physical_appearance=character.get("appearance") or None,
                personality=character.get("personality") or None,
                background=character.get("background") or None,
                motivations=character.get("motivations") or None,
                goals=character.get("goals") or None,
                fears=character.get("fears") or None,
                secrets=character.get("secrets") or None,
                speech_patterns=character.get("speech_patterns") or None,
                behavioural_characteristics=character.get("behaviour") or None,
                character_arc=character.get("arc") or None,
                is_approved=True,
            )
            session.add(row)
            session.flush()
            by_name[character["name"].lower()] = row.character_id

        for location in world.get("locations", []):
            session.add(Location(
                project_id=run.project_id,
                name=location["name"][:100],
                description=location.get("description") or None,
                location_type=(location.get("type") or "")[:50] or None,
                is_approved=True,
            ))
        for rule in world.get("rules", []):
            session.add(WorldRule(
                project_id=run.project_id,
                name=rule["name"][:100],
                description=rule.get("description", ""),
                category=(rule.get("category") or "")[:50] or None,
                is_approved=True,
            ))
        for relationship in relationships:
            parts = [p.strip() for p in relationship["name"].split(" and ") if p.strip()]
            if len(parts) != 2:
                continue
            a_id = by_name.get(parts[0].lower())
            b_id = by_name.get(parts[1].lower())
            if not a_id or not b_id:
                continue
            session.add(Relationship(
                project_id=run.project_id,
                character_a_id=a_id,
                character_b_id=b_id,
                relationship_type=(relationship.get("type") or "unspecified")[:50],
                description=relationship.get("description") or None,
                status=(relationship.get("status") or "")[:50] or None,
                is_approved=True,
            ))
        for entry in timeline:
            session.add(TimelineEntry(
                project_id=run.project_id,
                story_date=entry.get("date") or "Not dated",
                title=entry["title"][:200],
                description=entry.get("description") or None,
                is_approved=True,
            ))

        stored = session.get(WorkflowRun, run_id)
        if stored is not None:
            stored.status = STATUS_COMPLETED
            stored.current_step = "approval"
            stored.output_data = _json({"bible_id": bible_id})
            stored.completed_at = _now()
            stored.error = None
            session.add(stored)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)

    _write_bible_files(root, title, overview=overview, dossier=dossier,
                       characters=characters, world=world,
                       relationships=relationships, timeline=timeline)
    refresh = _require_run(root, run_id)
    return run_dict(root, refresh)


def _revise_at_approval(
    root: Path, data_dir: Path, run_id: str, *, note: str,
    keep_steps: set[str],
    wait_step: str = "approval",
    revisions_key: str = "revisions",
) -> dict[str, Any]:
    """Ask for changes at approval: append the note, reset steps, resume.

    Steps in ``keep_steps`` keep their output (the pause step before the work,
    e.g. ``brainstorm`` or ``scenario``). A plot run keeps nothing.
    Callers check the workflow type first, for a type-specific message.
    """
    run = _require_run(root, run_id)
    _require_waiting(root, run, wait_step)
    clean = " ".join(note.split())
    if not clean:
        raise WorkflowInputError("Write what should change first.")
    data = _load_json(run.input_data)
    history = [str(item) for item in data.get(revisions_key) or []]
    note_text = clean[:2000]
    if note_text in history:
        history.remove(note_text)
    history.append(note_text)
    # Keep only the latest few change requests so the prompt does not grow forever.
    data[revisions_key] = history[-5:]
    data.pop("previous_draft", None)
    data.pop("length_retry", None)
    steps = _steps(root, run_id)
    if (
        run.workflow_type == CHAPTER_WORKFLOW_TYPE
        and "chapter_draft" not in keep_steps
    ):
        # A new draft writes both parts again and makes fresh local checks.
        for key in (
            "draft_part_1", "draft_part_1_words", "draft_words", "local_checks",
        ):
            data.pop(key, None)
    previous = dict(data.get("previous_outputs") or {})
    for step in steps:
        if step.step_key not in keep_steps and step.output:
            previous[step.step_key] = step.output
    if previous:
        data["previous_outputs"] = previous
    rerun = [
        step.step_id for step in steps
        if step.step_key not in keep_steps
    ]
    _reset_steps(root, rerun, clear_output=True)
    return _resume(root, data_dir, run_id, input_data=_json(data))


def revise_bible(root: Path, data_dir: Path, run_id: str, *, note: str) -> dict[str, Any]:
    """Ask for changes to the bible: every bible step except the plan runs again."""
    run = _require_run(root, run_id)
    if run.workflow_type != BIBLE_WORKFLOW_TYPE:
        raise WorkflowStateError("This run is not a research and Story Bible run.")
    return _revise_at_approval(root, data_dir, run_id, note=note, keep_steps={"scenario"})


def _write_plot_files(
    root: Path, title: str, *, master_plot: str, mystery: str,
    points: list[dict[str, Any]], clues: list[dict[str, Any]],
    timeline: list[dict[str, Any]], arcs: list[dict[str, Any]],
    chapters: list[dict[str, Any]], validation: str,
) -> None:
    base = root / "Plot"
    base.mkdir(parents=True, exist_ok=True)

    write = _write_markdown
    write(base / "master_plot.md", f"# Master plot: {title}\n\n{master_plot}")
    write(base / "mystery.md", f"# Mystery architecture\n\n{mystery}")
    write(base / "validation.md", f"# Plot validation\n\n{validation}")
    lines = ["# Story timeline"]
    for entry in timeline:
        lines.append(
            f"\n## {entry['title']}\n"
            f"{entry.get('date', '')}: {entry.get('description', '')}"
        )
    write(base / "timeline.md", "\n".join(lines))
    lines = ["# Character arcs"]
    for arc in arcs:
        lines.append(
            f"\n## Arc: {arc['name']}\nStart: {arc.get('start', '')}\n"
            f"Turns: {arc.get('turns', '')}\nEnd: {arc.get('end', '')}"
        )
    write(base / "arcs.md", "\n".join(lines))
    for chapter in chapters:
        number = int(chapter["chapter_number"])
        heading = f"# Chapter {number}"
        if chapter.get("title"):
            heading += ": " + str(chapter["title"])
        lines = [heading]
        for label, key in (
            ("Purpose", "purpose"), ("Opening", "opening"),
            ("Conflict", "conflict"), ("Scenes", "scenes"),
            ("Characters", "characters"), ("Objectives", "objectives"),
            ("Clues introduced", "clues_introduced"),
            ("Clues reinforced", "clues_reinforced"),
            ("Emotion", "emotion"), ("Hook", "hook"),
            ("Transition", "transition"),
        ):
            value = chapter.get(key)
            if value:
                lines.append(f"{label}: {value}")
        write(
            base / "chapters" / f"chapter_{number:02d}.md",
            "\n".join(lines),
        )


def _approve_plot(root: Path, run_id: str) -> dict[str, Any]:
    run = _require_run(root, run_id)
    _require_waiting(root, run, "approval")
    steps = _steps(root, run_id)
    master_plot = _text(steps, "master_plot")
    if not master_plot:
        raise WorkflowStateError(
            "There is no plot to approve. Continue the run first."
        )
    bible_id = str(_load_json(run.input_data).get("bible_id") or "").strip()
    bible = _row_by_id(root, StoryBibleRecord, bible_id) or latest_bible(root)
    title = (bible.title if bible else "Plot plan")[:200]
    mystery = _text(steps, "mystery")
    validation = _text(steps, "plot_validation")
    points, clues, timeline, arcs, chapters = _parse_plot_sections(steps)
    problem = _chapter_count_problem(_project_settings(root), chapters)
    if problem:
        raise WorkflowStateError(problem)
    approval = next((s for s in steps if s.step_key == "approval"), None)

    def names(value: object) -> str:
        raw = str(value or "").replace(";", ",")
        return _json([c.strip() for c in raw.split(",") if c.strip()])

    with session_scope(root) as session:
        plan = PlotPlanRecord(
            project_id=run.project_id,
            run_id=run_id,
            bible_id=bible.bible_id if bible else None,
            title=title,
            master_plot=master_plot,
            mystery=mystery,
            timeline_data=_json(timeline),
            arcs_data=_json(arcs),
            chapter_outlines_data=_json(chapters),
            clues_data=_json(clues),
            validation=validation,
            status="approved",
        )
        session.add(plan)
        session.flush()
        plan_id = plan.plan_id
        for model in (PlotPoint, ChapterOutline, Clue):
            rows = session.scalars(
                select(model).where(model.project_id == run.project_id)
            ).all()
            for row in rows:
                session.delete(row)
        for point in points:
            session.add(PlotPoint(
                project_id=run.project_id,
                act=_chapter_number(str(point.get("act", ""))),
                sequence=_chapter_number(str(point.get("sequence", ""))),
                chapter=_chapter_number(str(point.get("chapter", ""))),
                title=point["title"],
                description=point.get("description") or None,
                event_type=(point.get("type") or "turning_point")[:50],
                characters_involved=names(point.get("characters")),
                is_approved=True,
            ))
        for clue in clues:
            resolved = _chapter_number(str(clue.get("resolved_chapter", "")))
            session.add(Clue(
                project_id=run.project_id,
                description=clue.get("description") or clue.get("label", ""),
                introduced_chapter=_chapter_number(
                    str(clue.get("introduced_chapter", ""))
                ),
                introduced_scene=(clue.get("introduced_scene") or "")[:100]
                or None,
                noticed_by=names(clue.get("noticed_by")),
                understood_by=names(clue.get("understood_by")),
                actual_significance=clue.get("actual_significance") or None,
                initial_interpretation=(
                    clue.get("initial_interpretation") or None
                ),
                alternative_interpretation=(
                    clue.get("alternative_interpretation") or None
                ),
                is_red_herring=bool(clue.get("is_red_herring")),
                resolved_chapter=resolved,
                # A planned resolution is not a written payoff. Clues stay active
                # until an approved chapter records the resolution.
                resolution_status="active",
                is_approved=True,
            ))
        for entry in timeline:
            session.add(TimelineEntry(
                project_id=run.project_id,
                story_date=entry.get("date") or "Not dated",
                duration=(entry.get("duration") or "")[:50] or None,
                title=entry["title"][:200],
                description=entry.get("description") or None,
                related_chapter=_chapter_number(str(entry.get("chapter", ""))),
                is_approved=True,
            ))
        for chapter in chapters:
            session.add(ChapterOutline(
                project_id=run.project_id,
                chapter_number=int(chapter["chapter_number"]),
                title=checks.clean_title(str(chapter.get("title") or "")) or None,
                narrative_purpose=chapter.get("purpose") or None,
                opening_situation=chapter.get("opening") or None,
                main_conflict=chapter.get("conflict") or None,
                scene_breakdown=chapter.get("scenes") or None,
                characters_involved=names(chapter.get("characters")),
                character_objectives=chapter.get("objectives") or None,
                clues_introduced=chapter.get("clues_introduced") or None,
                clues_reinforced=chapter.get("clues_reinforced") or None,
                emotional_development=chapter.get("emotion") or None,
                ending_hook=chapter.get("hook") or None,
                transition_to_next=chapter.get("transition") or None,
                is_approved=True,
            ))
        stored = session.get(WorkflowRun, run_id)
        if stored is not None:
            stored.status = STATUS_COMPLETED
            stored.current_step = "approval"
            stored.output_data = _json({"plot_id": plan_id})
            stored.completed_at = _now()
            stored.error = None
            session.add(stored)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)
    _write_plot_files(
        root, title, master_plot=master_plot, mystery=mystery,
        points=points, clues=clues, timeline=timeline, arcs=arcs,
        chapters=chapters, validation=validation,
    )
    return run_dict(root, _require_run(root, run_id))


def revise_plot(
    root: Path, data_dir: Path, run_id: str, *, note: str
) -> dict[str, Any]:
    """Ask for changes to the plot: every plot step runs again."""
    run = _require_run(root, run_id)
    if run.workflow_type != PLOT_WORKFLOW_TYPE:
        raise WorkflowStateError("This run is not a plot architecture run.")
    return _revise_at_approval(root, data_dir, run_id, note=note, keep_steps=set())


def start_plot(root: Path, data_dir: Path, *, note: str = "") -> dict[str, Any]:
    """Create a plot architecture run from the newest approved Story Bible.

    A rerun uses the latest approved bible, so it takes the new content after a
    Story Bible rerun. The previous approved plot plan stays in the novel until
    the new run is approved.
    """

    bible = latest_bible(root)
    if bible is None:
        raise WorkflowStateError(
            "Approve a Story Bible in Research and Story Bible first. "
            "Then start the plot here."
        )
    chosen = selection.select_for_role(data_dir, "plot")
    if chosen.profile is None:
        raise WorkflowModelError(chosen.reason)
    current = latest_typed(root, PLOT_WORKFLOW_TYPE)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "A plot run is already open. Finish it, resume it, "
            "or cancel it first."
        )
    clean_note = " ".join(note.split())[:2000]
    with session_scope(root) as session:
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=PLOT_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="master_plot",
            input_data=_json({
                "bible_id": bible.bible_id,
                "revisions": [clean_note] if clean_note else [],
            }),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in PLOT_STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def add_research_source(
    root: Path, *, title: str, url: str, authors: str, source_type: str,
    reliability: str, notes: str,
) -> dict[str, Any]:
    clean = " ".join(title.split())
    if not clean:
        raise WorkflowInputError("Give the source a title first.")
    with session_scope(root) as session:
        source = ResearchSource(
            project_id=_project_id(root),
            title=clean[:200],
            url=url.strip()[:500] or None,
            authors=authors.strip() or None,
            publication_date=None,
            source_type=(source_type.strip() or "web")[:30],
            reliability=reliability.strip()[:20] or None,
            notes=notes.strip() or None,
        )
        session.add(source)
        session.flush()
        return _source_dict(source)


def add_research_note(
    root: Path, *, run_id: str | None = None, source_id: str | None = None,
    topic: str, content: str,
) -> dict[str, Any]:
    clean_topic = " ".join(topic.split()).strip()
    if not clean_topic:
        raise WorkflowInputError("Give the note a topic first.")
    if not content.strip():
        raise WorkflowInputError("Write what the note says first.")
    if run_id:
        run = _require_run(root, run_id)
        if run.workflow_type != BIBLE_WORKFLOW_TYPE:
            raise WorkflowStateError("This run is not a research and Story Bible run.")
    with session_scope(root) as session:
        if source_id:
            exists = session.get(ResearchSource, source_id)
            if exists is None or exists.project_id != _project_id(root):
                raise WorkflowNotFoundError("That research source is not in this novel.")
        note = ResearchNote(
            project_id=_project_id(root),
            source_id=source_id,
            topic=clean_topic[:200],
            content=content.strip(),
        )
        session.add(note)
        session.flush()
        return _note_dict(note)


def get_research(root: Path) -> dict[str, Any]:
    return {
        "sources": _research_sources(root),
        "notes": _research_notes(root),
        "concept": approved_concept(root),
        "bible": bible_dict(bible) if (bible := latest_bible(root)) else None,
    }


def start_bible(root: Path, data_dir: Path, *, note: str = "") -> dict[str, Any]:
    """Create a research and Story Bible run from the newest approved concept.

    A rerun always reads the latest concept approved in Creative development.
    The new run keeps a copy of that concept, so the bible it writes belongs to
    the concept it started from. The previous approved bible stays in the novel
    until this run is approved.
    """

    concept = _latest_concept_row(root)
    if concept is None:
        raise WorkflowStateError(
            "Approve a story concept in Creative development first. Then start the bible here."
        )
    chosen = selection.select_for_role(data_dir, "research")
    if chosen.profile is None:
        raise WorkflowModelError(chosen.reason)
    current = latest_typed(root, BIBLE_WORKFLOW_TYPE)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "A research run is already open. Finish it, resume it, or cancel it first."
        )
    clean_note = " ".join(note.split())[:2000]
    with session_scope(root) as session:
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=BIBLE_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="scenario",
            input_data=_json({
                "concept_id": concept.concept_id,
                "concept_title": concept.title,
                "concept_logline": concept.logline,
                "concept_summary": concept.summary,
                "revisions": [clean_note] if clean_note else [],
                "research_sources": _research_sources(root),
                "research_notes": _research_notes(root),
            }),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in BIBLE_STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def _plan_outline_text(entry: dict[str, Any]) -> str:
    lines = [f"Chapter {entry.get('chapter_number')}"]
    if entry.get("title"):
        lines[0] += f": {entry['title']}"
    for label, key in (
        ("Purpose", "purpose"), ("Opening", "opening"), ("Conflict", "conflict"),
        ("Scenes", "scenes"), ("Characters", "characters"),
        ("Objectives", "objectives"), ("Clues introduced", "clues_introduced"),
        ("Clues reinforced", "clues_reinforced"), ("Emotion", "emotion"),
        ("Hook", "hook"), ("Transition", "transition"),
    ):
        if entry.get(key):
            lines.append(f"{label}: {entry[key]}")
    return "\n".join(lines)


def _chapter_dict(row: Chapter, drafts: list[ChapterDraft]) -> dict[str, Any]:
    return {
        "chapter_id": row.chapter_id,
        "chapter_number": row.chapter_number,
        "title": row.title,
        "status": row.status,
        "word_count": row.word_count,
        "draft_content": row.draft_content,
        "approved_content": row.approved_content,
        "current_draft_version": row.current_draft_version,
        "is_approved": row.is_approved,
        "approved_at": row.approved_at,
        "created_at": row.created_at,
        "drafts": [
            {
                "version": draft.version,
                "word_count": draft.word_count,
                "created_at": draft.created_at,
                "is_approved": draft.is_approved,
            }
            for draft in drafts
        ],
    }


def approved_chapters(root: Path) -> list[dict[str, Any]]:
    """Every chapter row in the novel, oldest chapter first."""
    with session_scope(root) as session:
        rows = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .order_by(col(Chapter.chapter_number))
        ).all()
        result: list[dict[str, Any]] = []
        for row in rows:
            session.expunge(row)
            drafts = session.scalars(
                select(ChapterDraft)
                .where(ChapterDraft.chapter_id == row.chapter_id)
                .order_by(col(ChapterDraft.version))
            ).all()
            for draft in drafts:
                session.expunge(draft)
            result.append(_chapter_dict(row, list(drafts)))
        return result


def _previous_chapter_block(row: Chapter, *, latest: bool = False) -> str:
    """One earlier approved chapter for a prompt, labelled honestly when shortened.

    Earlier chapters give their ending (the last 6000 characters), because the
    ending carries the facts and decisions the next chapter must continue. The
    label says plainly when the text is an ending only.
    """

    content = row.approved_content or ""
    if len(content) <= 6000:
        label = (
            f"Previous approved chapter {row.chapter_number}"
            f" ({row.title or 'no title'}), complete"
        )
        body = content
    else:
        label = (
            f"Previous approved chapter {row.chapter_number}"
            f" ({row.title or 'no title'}), ending only: last 6000 of "
            f"{len(content)} characters"
        )
        body = content[-6000:]
    return f"{label}:\n{body}"


def _style_guide_text(root: Path) -> str:
    """The author's writing style guide, without its empty template heading."""

    path = root / "StoryBible" / "style_guide.md"
    if not path.is_file():
        return ""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    lines = raw.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line or line.startswith("#"):
            index += 1
            continue
        break
    return "\n".join(lines[index:]).strip()


def _is_knowledge_fact(row: StoryFact) -> bool:
    """True for the hidden fact row behind a CharacterKnowledge entry."""

    return (
        str(row.category or "").strip().lower() == "knowledge"
        or str(row.predicate or "").strip().lower() == "known by"
    )


def _chapter_context(
    root: Path, chapter_number: int, *, include_plan_outline: bool = True
) -> str:
    """Build the targeted context for one chapter (the Context Builder step)."""

    parts: list[str] = []
    plan = latest_plan(root)
    bible = latest_bible(root)
    outline_entry: dict[str, Any] | None = None
    if plan is not None:
        for entry in json.loads(plan.chapter_outlines_data or "[]"):
            if int(entry.get("chapter_number") or 0) == chapter_number:
                outline_entry = entry
                break
    with session_scope(root) as session:
        previous = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.chapter_number < chapter_number)
            .where(Chapter.is_approved == True)  # noqa: E712
            .order_by(col(Chapter.chapter_number))
        ).all()
        entries = session.scalars(
            select(TimelineEntry)
            .where(TimelineEntry.project_id == _project_id(root))
            .where(TimelineEntry.related_chapter == chapter_number)
        ).all()
        memory = _memory_lines(session, _project_id(root), chapter_number)
    entry_text = _plan_outline_text(outline_entry) if outline_entry is not None else ""
    latest_text = str(previous[-1].approved_content or "") if previous else ""
    if bible is not None:
        lines = [f"Approved Story Bible: {bible.title}", bible.overview]
        characters = json.loads(bible.characters_data or "[]")
        wanted: set[str] = set()
        if outline_entry is not None:
            raw = str(outline_entry.get("characters") or "")
            wanted = {name.strip().lower() for name in raw.split(",") if name.strip()}
        shown = []
        for item in characters:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip().lower()
            if not name:
                continue
            if (
                name in wanted
                or name in entry_text.lower()
                or name in latest_text.lower()
            ):
                shown.append(item)
        if not shown:
            shown = characters
        lines.append(_format_sections(shown, "Character", "name"))
        parts.append("\n".join(line for line in lines if line))
        world = json.loads(bible.world_data or "{}") or {}
        rules = [item for item in (world.get("rules") or []) if isinstance(item, dict)]
        if rules:
            parts.append(
                "World rules (follow them):\n"
                + _format_sections(rules, "Rule", "name")
            )
        locations = [
            item for item in (world.get("locations") or []) if isinstance(item, dict)
        ]
        if locations:
            parts.append(
                "Locations:\n" + _format_sections(locations, "Location", "name")
            )
        relationships = json.loads(bible.relationships_data or "[]")
        if relationships:
            parts.append(
                "Character relationships:\n"
                + _format_sections(relationships, "Relationship", "name")
            )
    style = _style_guide_text(root)
    if style:
        parts.append(
            "Writing style guide (follow it: point of view, tense, voice and "
            "prose rules):\n" + style
        )
    if outline_entry is not None and include_plan_outline:
        parts.append(
            "Approved outline for this chapter from the plot plan:\n" + entry_text
        )
    if plan is not None:
        clues = [
            item for item in json.loads(plan.clues_data or "[]")
            if _chapter_number(str(item.get("introduced_chapter", ""))) == chapter_number
            or _chapter_number(str(item.get("resolved_chapter", ""))) == chapter_number
        ]
        if clues:
            parts.append(
                "Clues placed in this chapter:\n"
                + _format_sections(clues, "Clue", "label")
            )
    for index, row in enumerate(previous):
        parts.append(
            _previous_chapter_block(row, latest=index == len(previous) - 1)
        )
    if entries:
        names = "\n".join(
            f"- {entry.title}: {entry.description or ''}" for entry in entries
        )
        parts.append(f"Timeline entries for this chapter:\n{names}")
    if memory:
        parts.append(memory)
    return "\n\n".join(part for part in parts if part)


def _clue_effective_status(row: Clue, approved_upto: int) -> str:
    """A planned future resolution is not a written payoff."""

    status = row.resolution_status or "active"
    if status == "resolved" and (
        row.resolved_chapter is None or row.resolved_chapter > approved_upto
    ):
        return "active"
    return status


def _memory_lines(session: Session, project_id: str, before: int) -> str:
    """Approved-chapter memory that belongs in a later chapter context."""

    lines: list[str] = []
    summaries = session.scalars(
        select(ChapterSummary)
        .where(ChapterSummary.project_id == project_id)
        .where(ChapterSummary.chapter_number < before)
        .order_by(col(ChapterSummary.chapter_number))
    ).all()
    if summaries:
        lines.append("Chapter summaries:")
        lines += [
            f"- Chapter {row.chapter_number}: {row.summary}" for row in summaries
        ]
    facts = [
        row for row in session.scalars(
            select(StoryFact)
            .where(StoryFact.project_id == project_id)
            .where(StoryFact.is_approved == True)  # noqa: E712
            .where(
                col(StoryFact.source_chapter).is_(None)
                | (col(StoryFact.source_chapter) < before)
            )
            .order_by(col(StoryFact.source_chapter), col(StoryFact.created_at))
        ).all()
        if not _is_knowledge_fact(row)
    ][-60:]
    if facts:
        lines.append("Established story facts from approved chapters:")
        lines += [
            f"- {row.subject} {row.predicate} {row.object}"
            for row in facts
        ]
    joined = session.execute(
        select(CharacterKnowledge, Character, StoryFact)
        .join(Character, col(Character.character_id) == col(CharacterKnowledge.character_id))
        .join(StoryFact, col(StoryFact.fact_id) == col(CharacterKnowledge.fact_id))
        .where(CharacterKnowledge.project_id == project_id)
        .where(
            col(CharacterKnowledge.learned_chapter).is_(None)
            | (col(CharacterKnowledge.learned_chapter) < before)
        )
        .order_by(col(CharacterKnowledge.learned_chapter), col(CharacterKnowledge.created_at))
    ).all()[-60:]
    knowledge_lines = [
        f"- {character.name} ({knowledge.knowledge_type}): {fact.subject}"
        for knowledge, character, fact in joined
        if fact.subject
    ]
    if knowledge_lines:
        lines.append("Who knows what (from approved chapters):")
        lines += knowledge_lines
    events = session.scalars(
        select(StoryEvent)
        .where(StoryEvent.project_id == project_id)
        .where(StoryEvent.is_approved == True)  # noqa: E712
        .where(
            col(StoryEvent.source_chapter).is_(None)
            | (col(StoryEvent.source_chapter) < before)
        )
        .order_by(col(StoryEvent.source_chapter), col(StoryEvent.created_at))
    ).all()[-60:]
    if events:
        lines.append("What has happened so far:")
        lines += [
            f"- Chapter {row.source_chapter}: {row.title}"
            + (f" ({row.story_date})" if row.story_date else "")
            + (f" - {row.description}" if row.description else "")
            for row in events
        ]
    threads = session.scalars(
        select(UnresolvedThread)
        .where(UnresolvedThread.project_id == project_id)
        .where(UnresolvedThread.status == "open")
        .order_by(col(UnresolvedThread.opened_chapter), col(UnresolvedThread.created_at))
    ).all()
    if threads:
        lines.append("Questions the story has opened and not yet answered:")
        lines += [
            f"- {row.title}" + (f": {row.detail}" if row.detail else "")
            for row in threads
        ]
    clues = [
        row for row in session.scalars(
            select(Clue)
            .where(Clue.project_id == project_id)
            .where(
                col(Clue.introduced_chapter).is_(None)
                | (col(Clue.introduced_chapter) < before)
            )
            .order_by(col(Clue.introduced_chapter), col(Clue.created_at))
        ).all()
        if _clue_effective_status(row, before - 1) == "active"
    ]
    if clues:
        lines.append("Clues that are still active:")
        lines += [f"- {row.description}" for row in clues]
    if not lines:
        return ""
    return "Story memory from approved chapters:\n" + "\n".join(lines)


def _parse_memory_sections(text: str) -> dict[str, Any]:
    """Parse the memory update step into summary, facts, knowledge and more."""

    sections: dict[str, Any] = {
        "summary": "", "facts": [], "knowledge": [],
        "events": [], "threads": [], "clues": [],
    }
    prefixes = (
        ("facts", "fact"), ("knowledge", "knowledge"), ("events", "event"),
        ("threads", "thread"), ("clues", "clue"),
    )
    kind: str | None = None
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("##"):
            header = line.lstrip("#").strip()
            lowered = header.lower()
            if lowered.startswith("summary"):
                kind, current = "summary", None
                continue
            kind, current = None, None
            for section_kind, prefix in prefixes:
                if lowered.startswith(prefix):
                    name = header.split(":", 1)[1].strip() if ":" in header else ""
                    fields: dict[str, str] = {"name": name}
                    sections[section_kind].append(fields)
                    kind, current = section_kind, fields
                    break
            continue
        if current is None:
            if kind == "summary" and line:
                sections["summary"] = (sections["summary"] + " " + line).strip()
            continue
        if line and ":" in line:
            key, _, value = line.partition(":")
            key = key.strip().strip("*").lower()
            if key and len(key) <= 30 and " " not in key:
                current[key] = value.strip().strip("*")
                continue
        current["_body"] = (current.get("_body", "") + raw + "\n").strip()
    return sections


def _field(item: dict[str, str], *keys: str) -> str:
    """First non-empty value among the keys of one parsed memory block."""

    for key in keys:
        value = str(item.get(key) or "").strip()
        if value:
            return value
    return ""


def _record_memory(
    session: Session, run: WorkflowRun, number: int,
    parsed: dict[str, Any],
) -> dict[str, int]:
    """Store one approved chapter memory. Runs inside the approval transaction."""

    project_id = run.project_id
    counts = {"facts": 0, "knowledge": 0, "events": 0, "threads": 0, "clues": 0}
    characters = {
        row.name.lower(): row.character_id
        for row in session.scalars(
            select(Character).where(Character.project_id == project_id)
        ).all()
    }

    for old in session.scalars(
        select(ChapterSummary)
        .where(ChapterSummary.project_id == project_id)
        .where(ChapterSummary.chapter_number == number)
    ).all():
        session.delete(old)
    summary = str(parsed.get("summary") or "").strip()
    if summary.lower().rstrip(".") == "none":
        summary = ""
    if summary:
        session.add(ChapterSummary(
            project_id=project_id, chapter_number=number, summary=summary,
        ))

    for item in parsed.get("facts", []):
        subject = str(item.get("name") or "").strip()
        obj = str(item.get("object") or "").strip()
        if not subject or not obj:
            continue
        predicate = (str(item.get("predicate") or "is").strip() or "is")[:100]
        category = (str(item.get("category") or "event").strip() or "event")[:50]
        existing = session.scalars(
            select(StoryFact).where(
                StoryFact.project_id == project_id,
                StoryFact.subject == subject[:200],
                StoryFact.predicate == predicate,
            )
        ).first()
        if existing is not None:
            existing.object = obj[:200]
            existing.category = category
            existing.source_chapter = number
            existing.is_approved = True
            existing.version += 1
            existing.updated_at = _now()
            session.add(existing)
        else:
            session.add(StoryFact(
                project_id=project_id,
                category=category,
                subject=subject[:200],
                predicate=predicate,
                object=obj[:200],
                source_chapter=number,
                is_approved=True,
            ))
        counts["facts"] += 1

    def character_id_for(name: str) -> str:
        """Find or add the character row for a knowledge subject.

        ``Reader`` is kept as a reserved character row (the audience is not part
        of the Story Bible cast), and a new named character from approved prose
        gets a stub row so later chapters can refer to them.
        """
        key = name.lower()
        if key in characters:
            return characters[key]
        role = "Reader (audience)" if key == "reader" else "Minor character"
        row = Character(
            project_id=project_id,
            name=name[:100],
            role=role,
            is_approved=True,
        )
        session.add(row)
        session.flush()
        characters[key] = row.character_id
        return row.character_id

    for item in parsed.get("knowledge", []):
        who = str(item.get("name") or "").strip()
        text = _field(item, "fact", "_body")
        if not who or len(who) > 80 or not text:
            continue
        character_id = character_id_for(who)
        kind = str(item.get("type") or "knows").strip().lower().replace(" ", "_")
        if kind not in ("knows", "believes", "suspects", "false_belief"):
            kind = "knows"
        fact = session.scalars(
            select(StoryFact).where(
                StoryFact.project_id == project_id,
                StoryFact.subject == text[:200],
                StoryFact.predicate == "known by",
            )
        ).first()
        if fact is None:
            fact = StoryFact(
                project_id=project_id,
                category="knowledge",
                subject=text[:200],
                predicate="known by",
                object=who[:200],
                source_chapter=number,
                is_approved=True,
            )
            session.add(fact)
            session.flush()
        exists = session.scalars(
            select(CharacterKnowledge).where(
                CharacterKnowledge.character_id == character_id,
                CharacterKnowledge.fact_id == fact.fact_id,
                CharacterKnowledge.knowledge_type == kind,
            )
        ).first()
        if exists is None:
            session.add(CharacterKnowledge(
                project_id=project_id,
                character_id=character_id,
                fact_id=fact.fact_id,
                knowledge_type=kind,
                learned_chapter=number,
                is_approved=True,
            ))
        counts["knowledge"] += 1

    event_payloads: list[tuple[str, dict[str, Any]]] = []
    for item in parsed.get("events", []):
        title = str(item.get("name") or "").strip()
        if not title:
            continue
        people = checks.split_names(str(item.get("characters") or ""))
        event_payloads.append((
            title[:200],
            {
                "story_date": (str(item.get("date") or "").strip()[:100] or None),
                "duration": (str(item.get("duration") or "").strip()[:50] or None),
                "location": (str(item.get("location") or "").strip()[:200] or None),
                "characters": _json(people),
                "description": _field(item, "description", "_body") or None,
            },
        ))
    # A chapter's events are rewritten as one set on each approval. Reuse
    # existing rows by title first, then by old order, and remove leftovers so
    # re-approval does not keep stale events or create duplicates.
    existing_events = list(session.scalars(
        select(StoryEvent)
        .where(StoryEvent.project_id == project_id)
        .where(StoryEvent.source_chapter == number)
        .order_by(col(StoryEvent.created_at), col(StoryEvent.event_id))
    ).all())
    matched_events: dict[int, StoryEvent] = {}
    used_event_ids: set[str] = set()
    for index, (title, _values) in enumerate(event_payloads):
        for row in existing_events:
            if row.event_id in used_event_ids:
                continue
            if row.title == title:
                matched_events[index] = row
                used_event_ids.add(row.event_id)
                break
    remaining_events = [
        row for row in existing_events if row.event_id not in used_event_ids
    ]
    for index, _payload in enumerate(event_payloads):
        if index in matched_events or not remaining_events:
            continue
        row = remaining_events.pop(0)
        matched_events[index] = row
        used_event_ids.add(row.event_id)
    for index, (title, values) in enumerate(event_payloads):
        event = matched_events.get(index)
        if event is None:
            event = StoryEvent(
                project_id=project_id, title=title,
                source_chapter=number, **values,
            )
        else:
            event.title = title
            for key, value in values.items():
                setattr(event, key, value)
            event.version += 1
            event.updated_at = _now()
        session.add(event)
        counts["events"] += 1
    for row in existing_events:
        if row.event_id not in used_event_ids:
            session.delete(row)

    for item in parsed.get("threads", []):
        title = str(item.get("name") or "").strip()
        if not title:
            continue
        status = str(item.get("status") or "open").strip().lower()
        resolved = status.startswith("resolv")
        detail = _field(item, "detail", "_body")
        existing_thread = session.scalars(
            select(UnresolvedThread).where(
                UnresolvedThread.project_id == project_id,
                UnresolvedThread.title == title[:200],
            )
        ).first()
        if existing_thread is not None:
            if detail:
                existing_thread.detail = detail
            if resolved:
                existing_thread.status = "resolved"
                existing_thread.resolved_chapter = number
            existing_thread.version += 1
            existing_thread.updated_at = _now()
            session.add(existing_thread)
        else:
            session.add(UnresolvedThread(
                project_id=project_id,
                title=title[:200],
                detail=detail or None,
                status="resolved" if resolved else "open",
                opened_chapter=number,
                resolved_chapter=number if resolved else None,
            ))
        counts["threads"] += 1

    plan_labels: dict[str, str] = {}
    plan = session.scalars(
        select(PlotPlanRecord)
        .where(PlotPlanRecord.project_id == project_id)
        .order_by(col(PlotPlanRecord.created_at).desc())
    ).first()
    if plan is not None:
        for entry in json.loads(plan.clues_data or "[]"):
            label = str(entry.get("label") or "").strip().lower()
            description = str(entry.get("description") or "").strip()
            if label and description:
                plan_labels[label] = description
    for item in parsed.get("clues", []):
        label = str(item.get("name") or "").strip()
        if not label:
            continue
        action = str(item.get("action") or "").strip().lower()
        planned_description = plan_labels.get(label.lower())
        clue = None
        if planned_description:
            clue = session.scalars(
                select(Clue).where(
                    Clue.project_id == project_id, Clue.description == planned_description
                )
            ).first()
        if clue is None:
            clue = session.scalars(
                select(Clue).where(
                    Clue.project_id == project_id, Clue.description == label
                )
            ).first()
        if clue is None:
            # A clue the memory found in this chapter that the plan did not list.
            resolved = action == "resolved"
            session.add(Clue(
                project_id=project_id,
                description=label,
                introduced_chapter=None if resolved else number,
                resolved_chapter=number if resolved else None,
                resolution_status="resolved" if resolved else "active",
                is_approved=True,
            ))
            counts["clues"] += 1
            continue
        if action == "resolved":
            clue.resolved_chapter = number
            clue.resolution_status = "resolved"
        elif action in ("introduced", "advanced"):
            if clue.introduced_chapter is None or number < clue.introduced_chapter:
                clue.introduced_chapter = number
            if (
                action == "introduced"
                or clue.resolved_chapter is None
                or clue.resolved_chapter >= number
            ):
                clue.resolution_status = "active"
        clue.version += 1
        clue.updated_at = _now()
        session.add(clue)
        counts["clues"] += 1

    session.add(MemoryUpdate(
        project_id=project_id,
        run_id=run.run_id,
        chapter_number=number,
        counts=_json(counts),
    ))
    return counts


_COUNTDOWN_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+days?\s+"
    r"(remaining|left)\b",
    re.I,
)


def _align_countdown_text(text: str, chapter_text: str) -> str:
    """Replace a conflicting 'N days left/remaining' with the approved count."""

    if not text or not chapter_text:
        return text
    matches = _COUNTDOWN_RE.findall(chapter_text)
    if not matches:
        return text
    raw, _suffix = matches[-1]
    singular = raw.lower() in ("one", "1")

    def replace(match: re.Match[str]) -> str:
        return f"{raw} day{'' if singular else 's'} {match.group(2)}"

    return _COUNTDOWN_RE.sub(replace, text)


def _align_memory_countdown(parsed: dict[str, Any], chapter_text: str) -> None:
    """Align remaining-day wording in parsed memory with approved chapter text."""

    if not chapter_text:
        return
    summary = str(parsed.get("summary") or "")
    if summary:
        parsed["summary"] = _align_countdown_text(summary, chapter_text)
    fields = (
        ("facts", ("object",)),
        ("knowledge", ("fact",)),
        ("events", ("description",)),
        ("threads", ("detail",)),
        ("clues", ("detail",)),
    )
    for section, keys in fields:
        for item in parsed.get(section, []) or []:
            if not isinstance(item, dict):
                continue
            for key in keys:
                value = item.get(key)
                if value:
                    item[key] = _align_countdown_text(str(value), chapter_text)


def _store_approved_memory(root: Path, run_id: str) -> dict[str, int] | None:
    """Store one approved chapter memory, only after explicit approval.

    Returns the stored counts, or None when the author has not approved the
    chapter. The memory update step runs after approval and this guard keeps
    unapproved work out of permanent story memory.
    """

    run = _require_run(root, run_id)
    steps = _steps(root, run_id)
    approval = next((s for s in steps if s.step_key == "approval"), None)
    if approval is None or approval.status != "done":
        return None
    data = _load_json(run.input_data)
    number = int(data.get("chapter_number") or 0)
    parsed = _parse_memory_sections(_text(steps, "memory_update"))
    summary = str(parsed.get("summary") or "").strip()
    with session_scope(root) as session:
        chapter = session.get(Chapter, str(data.get("chapter_id") or ""))
        if chapter is None or chapter.project_id != run.project_id:
            chapter = session.scalars(
                select(Chapter)
                .where(Chapter.project_id == run.project_id)
                .where(Chapter.chapter_number == number)
            ).first()
        if chapter is None or not chapter.is_approved:
            return None
        chapter_text = str(
            chapter.approved_content or chapter.draft_content or ""
        )
        _align_memory_countdown(parsed, chapter_text)
        for thread in session.scalars(
            select(UnresolvedThread)
            .where(UnresolvedThread.project_id == run.project_id)
            .where(UnresolvedThread.status == "open")
        ).all():
            detail = str(thread.detail or "")
            aligned = _align_countdown_text(detail, chapter_text)
            if detail and aligned != detail:
                thread.detail = aligned
                thread.version += 1
                thread.updated_at = _now()
                session.add(thread)
        summary = str(parsed.get("summary") or "").strip()
        counts = _record_memory(session, run, number, parsed)
        stored = session.get(WorkflowRun, run_id)
        if stored is not None:
            stored.status = STATUS_COMPLETED
            stored.output_data = _json({
                "chapter_id": chapter.chapter_id,
                "chapter_number": number,
                "memory_counts": counts,
            })
            stored.completed_at = _now()
            stored.error = None
            session.add(stored)
    if summary and summary.lower().rstrip(".") != "none":
        base = root / "Chapters" / f"Chapter_{number:03d}"
        base.mkdir(parents=True, exist_ok=True)
        _write_markdown(base / "summary.md", f"# Chapter {number} summary\n\n{summary}")
    return counts


def memory_overview(root: Path) -> dict[str, Any]:
    """The stored story memory of the novel, for the Story memory screen."""

    chapters = approved_chapters(root)
    with session_scope(root) as session:
        project_id = _project_id(root)

        def rows(model: Any, *order: Any) -> Sequence[Any]:
            return session.scalars(
                select(model)
                .where(model.project_id == project_id)
                .order_by(*order)
            ).all()

        summaries = [
            {"chapter_number": row.chapter_number, "summary": row.summary,
             "updated_at": row.updated_at}
            for row in rows(ChapterSummary, ChapterSummary.chapter_number)
        ]
        facts = [
            {"fact_id": row.fact_id, "category": row.category,
             "subject": row.subject, "predicate": row.predicate,
             "object": row.object, "source_chapter": row.source_chapter}
            for row in session.scalars(
                select(StoryFact)
                .where(StoryFact.project_id == project_id)
                .where(StoryFact.is_approved == True)  # noqa: E712
                .order_by(col(StoryFact.source_chapter), col(StoryFact.created_at))
            ).all()
            if not _is_knowledge_fact(row)
        ]
        joined = session.execute(
            select(CharacterKnowledge, Character, StoryFact)
            .join(Character, col(Character.character_id) == col(CharacterKnowledge.character_id))
            .join(StoryFact, col(StoryFact.fact_id) == col(CharacterKnowledge.fact_id))
            .where(CharacterKnowledge.project_id == project_id)
            .order_by(col(CharacterKnowledge.learned_chapter))
        ).all()
        knowledge = [
            {"knowledge_id": item.knowledge_id, "character": character.name,
             "fact": fact.subject, "knowledge_type": item.knowledge_type,
             "learned_chapter": item.learned_chapter}
            for item, character, fact in joined
        ]
        events = [
            {"event_id": row.event_id, "title": row.title,
             "story_date": row.story_date, "location": row.location,
             "characters": json.loads(row.characters or "[]"),
             "description": row.description, "source_chapter": row.source_chapter}
            for row in rows(StoryEvent, StoryEvent.source_chapter, StoryEvent.created_at)
        ]
        threads = [
            {"thread_id": row.thread_id, "title": row.title, "detail": row.detail,
             "status": row.status, "opened_chapter": row.opened_chapter,
             "resolved_chapter": row.resolved_chapter}
            for row in rows(
                UnresolvedThread,
                UnresolvedThread.opened_chapter, UnresolvedThread.created_at,
            )
        ]
        latest_started = max(
            (int(item.get("chapter_number") or 0) for item in chapters),
            default=0,
        )
        approved_upto = max(
            (
                int(item.get("chapter_number") or 0)
                for item in chapters if item.get("is_approved")
            ),
            default=0,
        )
        clues = []
        for row in rows(Clue, Clue.introduced_chapter, Clue.created_at):
            if (
                row.introduced_chapter is not None
                and row.introduced_chapter > latest_started
            ):
                continue
            status = _clue_effective_status(row, approved_upto)
            clues.append({
                "clue_id": row.clue_id, "description": row.description,
                "introduced_chapter": row.introduced_chapter,
                "resolved_chapter": row.resolved_chapter if status == "resolved" else None,
                "resolution_status": status,
                "is_red_herring": row.is_red_herring,
            })
        updates = [
            {"chapter_number": row.chapter_number,
             "counts": json.loads(row.counts or "{}"), "created_at": row.created_at}
            for row in rows(MemoryUpdate, col(MemoryUpdate.created_at).desc())
        ]

        def count(model: Any, *conditions: Any) -> int:
            return len(session.scalars(
                select(model).where(model.project_id == project_id, *conditions)
            ).all())

        rejected_chapters = [
            {"chapter_number": row.chapter_number, "title": row.title,
             "status": row.status}
            for row in session.scalars(
                select(Chapter)
                .where(Chapter.project_id == project_id)
                .where(Chapter.is_approved == False)  # noqa: E712
                .order_by(col(Chapter.chapter_number))
            ).all()
            if row.draft_content or row.status in ("drafting", "reviewing")
        ]
        rejected_counts = {
            "rejected_chapters": len(rejected_chapters),
            "dismissed_audits": count(
                AuditReport, AuditReport.status == "dismissed"
            ),
            "cancelled_runs": count(WorkflowRun, WorkflowRun.status == "cancelled"),
        }
    return {
        "chapters": chapters,
        "summaries": summaries,
        "facts": facts,
        "knowledge": knowledge,
        "events": events,
        "threads": threads,
        "clues": clues,
        "updates": updates,
        "rejected_chapters": rejected_chapters,
        "rejected_counts": rejected_counts,
    }


def story_impact(root: Path, query: str) -> dict[str, Any]:
    """Stored memory that mentions a fact, name or question the author gives."""

    clean = " ".join(query.split()).strip()
    if not clean:
        raise WorkflowInputError("Type a fact, a name or a question first.")
    needle = clean.lower()

    def mentions(*values: object) -> bool:
        return any(needle in str(value or "").lower() for value in values)

    def hit(kind: str, title: str, detail: str) -> dict[str, str]:
        return {"kind": kind, "title": title, "detail": detail}

    found: list[dict[str, str]] = []
    with session_scope(root) as session:
        project_id = _project_id(root)

        def rows(model: Any) -> Sequence[Any]:
            return session.scalars(
                select(model).where(model.project_id == project_id)
            ).all()

        for row in rows(Character):
            if mentions(row.name, row.role, row.motivations, row.secrets):
                found.append(hit("Character", row.name, row.role or "Story Bible character"))
        for row in rows(StoryFact):
            if _is_knowledge_fact(row):
                continue
            if mentions(row.subject, row.predicate, row.object):
                found.append(hit(
                    "Fact", f"{row.subject} {row.predicate} {row.object}",
                    f"Established in chapter {row.source_chapter or '?'}",
                ))
        joined = session.execute(
            select(CharacterKnowledge, Character, StoryFact)
            .join(Character, col(Character.character_id) == col(CharacterKnowledge.character_id))
            .join(StoryFact, col(StoryFact.fact_id) == col(CharacterKnowledge.fact_id))
            .where(CharacterKnowledge.project_id == project_id)
        ).all()
        for item, character, fact in joined:
            if mentions(character.name, fact.subject):
                found.append(hit(
                    "Knowledge", f"{character.name} ({item.knowledge_type})", fact.subject,
                ))
        for row in rows(StoryEvent):
            if mentions(row.title, row.description, row.location, row.characters):
                found.append(hit("Event", row.title, f"Chapter {row.source_chapter or '?'}"))
        for row in rows(UnresolvedThread):
            if mentions(row.title, row.detail):
                found.append(hit("Open question", row.title, row.status))
        for row in rows(Clue):
            if mentions(row.description, row.actual_significance):
                found.append(hit("Clue", row.description, row.resolution_status))
        for row in rows(TimelineEntry):
            if mentions(row.title, row.description):
                found.append(hit("Timeline", row.title, f"Chapter {row.related_chapter or '?'}"))
        for row in rows(Chapter):
            if mentions(row.approved_content):
                found.append(hit(
                    "Chapter", f"Chapter {row.chapter_number}: {row.title or 'no title'}",
                    "Approved text mentions this",
                ))
        plan = session.scalars(
            select(PlotPlanRecord)
            .where(PlotPlanRecord.project_id == project_id)
            .order_by(col(PlotPlanRecord.created_at).desc())
        ).first()
        if plan is not None and mentions(plan.master_plot, plan.mystery):
            found.append(hit("Plot plan", plan.title, "The approved plan mentions this"))
        bible = session.scalars(
            select(StoryBibleRecord)
            .where(StoryBibleRecord.project_id == project_id)
            .order_by(col(StoryBibleRecord.created_at).desc())
        ).first()
        if bible is not None and mentions(bible.overview, bible.research_dossier):
            found.append(hit("Story Bible", bible.title, "The approved bible mentions this"))
    return {"query": clean, "found": found, "count": len(found)}


def start_chapter(
    root: Path, data_dir: Path, *, chapter_number: int,
    word_count_target: int | None = None,
) -> dict[str, Any]:
    """Create a chapter production run from the approved plot plan."""
    plan = latest_plan(root)
    if plan is None:
        raise WorkflowStateError(
            "Approve a plot plan in Plot architecture first. "
            "Then write a chapter here."
        )
    settings = _project_settings(root)
    if settings.max_chapter_count is not None and chapter_number > settings.max_chapter_count:
        if settings.min_chapter_count == settings.max_chapter_count:
            raise WorkflowStateError(
                f"This novel is planned for exactly {settings.max_chapter_count} chapters, "
                f"so chapter {chapter_number} is outside the plan."
            )
        raise WorkflowStateError(
            f"This novel is limited to {settings.max_chapter_count} chapters, "
            f"so chapter {chapter_number} is outside the plan."
        )
    entry = next(
        (
            item for item in json.loads(plan.chapter_outlines_data or "[]")
            if int(item.get("chapter_number") or 0) == chapter_number
        ),
        None,
    )
    if entry is None:
        raise WorkflowStateError(
            f"There is no approved outline for chapter {chapter_number} "
            "in the plot plan."
        )
    for role in ("chapter_planning", "writing", "memory"):
        chosen = selection.select_for_role(data_dir, role)
        if chosen.profile is None:
            raise WorkflowModelError(chosen.reason)
    current = latest_typed(root, CHAPTER_WORKFLOW_TYPE)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "A chapter run is already open. Finish it, resume it, "
            "or cancel it first."
        )
    with session_scope(root) as session:
        outline_row = session.scalars(
            select(ChapterOutline)
            .where(ChapterOutline.project_id == _project_id(root))
            .where(ChapterOutline.chapter_number == chapter_number)
        ).first()
        outline_id = outline_row.outline_id if outline_row else None
        chapter = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.chapter_number == chapter_number)
        ).first()
        if chapter is not None:
            chapter.outline_id = outline_id
            if not chapter.is_approved:
                chapter.status = "drafting"
            session.add(chapter)
            chapter_id = chapter.chapter_id
        else:
            chapter = Chapter(
                project_id=_project_id(root),
                chapter_number=chapter_number,
                title=(str(entry.get("title") or "")[:200] or None),
                outline_id=outline_id,
                status="drafting",
            )
            session.add(chapter)
            session.flush()
            chapter_id = chapter.chapter_id
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=CHAPTER_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="context",
            input_data=_json({
                "chapter_id": chapter_id,
                "chapter_number": chapter_number,
                "plan_id": plan.plan_id,
                "plan_outline": _plan_outline_text(entry),
                "word_count_target": word_count_target,
                "revisions": [],
                "outline_revisions": [],
            }),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in CHAPTER_STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def approve_outline(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    """The author approves the detailed outline; the draft step begins."""
    run = _require_run(root, run_id)
    if run.workflow_type != CHAPTER_WORKFLOW_TYPE:
        raise WorkflowStateError("This run is not a chapter production run.")
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    _require_waiting(root, run, "outline_approval")
    steps = _steps(root, run_id)
    outline = _text(steps, "chapter_outline")
    if not outline:
        raise WorkflowStateError(
            "There is no detailed outline to approve. Continue the run first."
        )
    data = _load_json(run.input_data)
    data["approved_outline"] = outline
    approval_step = next(
        (s for s in steps if s.step_key == "outline_approval"), None
    )
    if approval_step is not None:
        _set_step(root, approval_step.step_id, status="done", finished_at=_now())
    return _resume(
        root, data_dir, run_id,
        input_data=_json(data), current_step="chapter_draft",
    )


def _write_chapter_files(
    root: Path, number: int, *, draft: str, version: int,
    outline: str = "", audits: str = "", summary: str = "",
) -> None:
    base = root / "Chapters" / f"Chapter_{number:03d}"
    base.mkdir(parents=True, exist_ok=True)

    write = _write_markdown
    if outline:
        write(base / "outline.md", f"# Chapter {number} outline\n\n{outline}")
    write(
        base / f"draft_{version:03d}.md",
        f"# Chapter {number} draft {version}\n\n{draft}",
    )
    write(base / "approved.md", f"# Chapter {number}\n\n{draft}")
    if audits:
        write(base / "audits.md", f"# Chapter {number} editorial review\n\n{audits}")
    if summary:
        write(base / "summary.md", f"# Chapter {number} summary\n\n{summary}")


def _previous_approved_chapter_text(root: Path, number: int) -> str:
    with session_scope(root) as session:
        row = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.chapter_number < number)
            .where(Chapter.is_approved == True)  # noqa: E712
            .order_by(col(Chapter.chapter_number).desc())
        ).first()
        return str(row.approved_content or "") if row is not None else ""


def _outline_title(outline: str) -> str:
    for line in outline.splitlines()[:5]:
        if line.strip().lower().startswith("title:"):
            return checks.clean_title(line.split(":", 1)[1])
    return ""


def _approve_chapter(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    """Save the approved chapter, then run the story memory update."""

    run = _require_run(root, run_id)
    _require_waiting(root, run, "approval")
    steps = _steps(root, run_id)
    draft = _text(steps, "chapter_draft")
    if not draft:
        raise WorkflowStateError(
            "There is no chapter draft to approve. Continue the run first."
        )
    data = _load_json(run.input_data)
    number = int(data.get("chapter_number") or 0)
    outline = str(data.get("approved_outline") or _text(steps, "chapter_outline"))
    approval = next((s for s in steps if s.step_key == "approval"), None)
    word_count = checks.prose_word_count(draft)
    title = _outline_title(outline)

    with session_scope(root) as session:
        chapter = session.get(Chapter, str(data.get("chapter_id") or ""))
        if chapter is None or chapter.project_id != run.project_id:
            chapter = session.scalars(
                select(Chapter)
                .where(Chapter.project_id == run.project_id)
                .where(Chapter.chapter_number == number)
            ).first()
        if chapter is None:
            raise WorkflowStateError(
                "This chapter is not in the novel. Start the chapter again."
            )
        if title:
            chapter.title = title
        old_drafts = session.scalars(
            select(ChapterDraft)
            .where(ChapterDraft.chapter_id == chapter.chapter_id)
            .order_by(col(ChapterDraft.version).desc())
        ).all()
        for draft_row in old_drafts:
            draft_row.is_approved = False
            session.add(draft_row)
        version = int(old_drafts[0].version) + 1 if old_drafts else 1
        session.add(ChapterDraft(
            chapter_id=chapter.chapter_id,
            version=version,
            content=draft,
            word_count=word_count,
            generated_by="chapter_production",
            is_approved=True,
        ))
        chapter.draft_content = draft
        chapter.approved_content = draft
        chapter.word_count = word_count
        chapter.status = "approved"
        chapter.is_approved = True
        chapter.current_draft_version = version
        chapter.approved_at = _now()
        chapter.updated_at = _now()
        session.add(chapter)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)

    _write_chapter_files(
        root, number, outline=outline, draft=draft, version=version,
    )
    # Only now, after explicit approval, run the memory update step.
    return _resume(root, data_dir, run_id, current_step="memory_update")


_SEVERITIES = ("critical", "high", "medium", "low", "advisory")

_AUDIT_STEPS = (
    ("audit_plot", "plot"),
    ("audit_continuity", "continuity"),
    ("audit_mystery", "mystery"),
    ("audit_character", "character"),
    ("audit_style", "style"),
)


def _parse_audit_findings(text: str) -> list[dict[str, str]]:
    """Parse numbered audit lines into structured findings."""
    findings: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or not line[0].isdigit():
            continue
        head, sep, rest = line.partition(".")
        if not sep or not head.strip().isdigit():
            continue
        rest = rest.strip()
        severity = "medium"
        category = ""
        description = rest
        for known in _SEVERITIES:
            if rest.lower().startswith(known):
                severity = known
                tail = rest[len(known):].strip(" —-:")
                category, _, description = tail.partition(":")
                category = category.strip() or "General"
                description = description.strip() or tail
                break
        if description:
            findings.append({
                "issue_id": f"{len(findings) + 1:03d}",
                "severity": severity,
                "category": category[:50] or "General",
                "description": description[:1000],
            })
    return findings


def _editorial_chapter(root: Path, run: WorkflowRun) -> Chapter | None:
    data = _load_json(run.input_data)
    with session_scope(root) as session:
        chapter = session.get(Chapter, str(data.get("chapter_id") or ""))
        if chapter is not None and chapter.project_id != run.project_id:
            chapter = None
        if chapter is None:
            number = int(data.get("chapter_number") or 0)
            chapter = session.scalars(
                select(Chapter)
                .where(Chapter.project_id == run.project_id)
                .where(Chapter.chapter_number == number)
            ).first()
        if chapter is not None:
            session.expunge(chapter)
        return chapter


def _audit_summary(row: AuditReport) -> dict[str, Any]:
    return {
        "report_id": row.report_id,
        "audit_type": row.audit_type,
        "severity": row.severity,
        "issue_id": row.issue_id,
        "category": row.category,
        "description": row.description,
        "evidence": row.evidence,
        "conflicting_fact": row.conflicting_fact,
        "suggested_correction": row.suggested_correction,
        "confidence": row.confidence,
        "status": row.status,
        "created_at": row.created_at,
    }


def editorial_audits(root: Path) -> list[dict[str, Any]]:
    """Structured audit findings for the novel, oldest first."""
    with session_scope(root) as session:
        rows = session.scalars(
            select(AuditReport)
            .where(AuditReport.project_id == _project_id(root))
            .order_by(col(AuditReport.created_at), col(AuditReport.issue_id))
        ).all()
        for row in rows:
            session.expunge(row)
        return [_audit_summary(row) for row in rows]


def start_editorial(
    root: Path, data_dir: Path, *, chapter_number: int
) -> dict[str, Any]:
    """Create an editorial review run for one approved chapter."""
    with session_scope(root) as session:
        chapter = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.chapter_number == chapter_number)
        ).first()
        if chapter is None or not chapter.is_approved:
            raise WorkflowStateError(
                f"Chapter {chapter_number} is not approved yet. "
                "Approve it in Chapter production first."
            )
        chapter_id = chapter.chapter_id
        chapter_text = chapter.approved_content or chapter.draft_content or ""
    if not chapter_text.strip():
        raise WorkflowStateError(
            f"Chapter {chapter_number} has no text to review."
        )
    for role in (
        "continuity", "plot", "character", "style",
        "writing", "proofreading", "memory",
    ):
        chosen = selection.select_for_role(data_dir, role)
        if chosen.profile is None:
            raise WorkflowModelError(chosen.reason)
    current = latest_typed(root, EDITORIAL_WORKFLOW_TYPE)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "An editorial review is already open. Finish it, resume it, "
            "or cancel it first."
        )
    with session_scope(root) as session:
        chapter_row = session.get(Chapter, chapter_id)
        if chapter_row is not None:
            chapter_row.status = "reviewing"
            session.add(chapter_row)
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=EDITORIAL_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="context",
            input_data=_json({
                "chapter_id": chapter_id,
                "chapter_number": chapter_number,
                "chapter_text": chapter_text,
                "revisions": [],
            }),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in EDITORIAL_STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def _novel_context(root: Path) -> str:
    """Build the whole-novel context for the finishing review (built-in step)."""

    parts: list[str] = []
    bible = latest_bible(root)
    if bible is not None:
        parts.append(f"Approved Story Bible: {bible.title}\n{bible.overview}")
    plan = latest_plan(root)
    if plan is not None:
        parts.append(f"Approved plot plan: {plan.title}")
        if plan.master_plot:
            parts.append(f"Master plot:\n{plan.master_plot}")
        if plan.mystery:
            parts.append(f"Mystery architecture:\n{plan.mystery}")
        outline = _format_sections(
            json.loads(plan.chapter_outlines_data or "[]"), "Chapter", "title"
        )
        if outline:
            parts.append(f"Approved chapter outlines:\n{outline}")
    with session_scope(root) as session:
        project_id = _project_id(root)
        chapters = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == project_id)
            .where(Chapter.is_approved == True)  # noqa: E712
            .order_by(col(Chapter.chapter_number))
        ).all()
        parts.append(
            f"The novel has {len(chapters)} approved chapter(s)."
        )
        for row in chapters:
            content = row.approved_content or ""
            label = (
                f"Approved chapter {row.chapter_number} ({row.title or 'no title'}), complete"
                if len(content) <= 6000
                else (
                    f"Approved chapter {row.chapter_number} ({row.title or 'no title'}), "
                    f"shortened for the prompt: first 6000 of {len(content)} characters"
                )
            )
            parts.append(f"{label}:\n{content[:6000]}")
        summaries = session.scalars(
            select(ChapterSummary)
            .where(ChapterSummary.project_id == project_id)
            .order_by(col(ChapterSummary.chapter_number))
        ).all()
        if summaries:
            parts.append("Chapter summaries:")
            parts += [
                f"- Chapter {row.chapter_number}: {row.summary}" for row in summaries
            ]
        threads = session.scalars(
            select(UnresolvedThread)
            .where(UnresolvedThread.project_id == project_id)
            .order_by(col(UnresolvedThread.opened_chapter), col(UnresolvedThread.created_at))
        ).all()
        if threads:
            parts.append("Open questions and threads:")
            parts += [
                f"- {row.title} ({row.status}"
                + (f", opened in chapter {row.opened_chapter}" if row.opened_chapter else "")
                + (f", answered in chapter {row.resolved_chapter}" if row.resolved_chapter else "")
                + ")"
                + (f": {row.detail}" if row.detail else "")
                for row in threads
            ]
        clues = session.scalars(
            select(Clue)
            .where(Clue.project_id == project_id)
            .order_by(col(Clue.introduced_chapter), col(Clue.created_at))
        ).all()
        if clues:
            parts.append("Clue ledger:")
            parts += [
                f"- {row.description} ({row.resolution_status}"
                + (
                    f", introduced in chapter {row.introduced_chapter}"
                    if row.introduced_chapter else ""
                )
                + (f", resolved in chapter {row.resolved_chapter}" if row.resolved_chapter else "")
                + ")"
                for row in clues
            ]
        entries = session.scalars(
            select(TimelineEntry)
            .where(TimelineEntry.project_id == project_id)
            .where(TimelineEntry.is_approved == True)  # noqa: E712
            .order_by(col(TimelineEntry.related_chapter), col(TimelineEntry.created_at))
        ).all()
        if entries:
            parts.append("Approved story timeline:")
            parts += [
                f"- {row.title} ({row.story_date}"
                + (f", chapter {row.related_chapter}" if row.related_chapter else "")
                + ")"
                + (f": {row.description}" if row.description else "")
                for row in entries
            ]
        audits = session.scalars(
            select(AuditReport)
            .where(AuditReport.project_id == project_id)
            .where(AuditReport.status == "open")
            .order_by(col(AuditReport.created_at))
        ).all()
        if audits:
            parts.append("Still-open editorial findings:")
            parts += [
                f"- Chapter {row.chapter_id or '?'} {row.audit_type} "
                f"({row.severity}): {row.description}"
                for row in audits
            ]
    return "\n\n".join(part for part in parts if part)


def _approved_count(root: Path) -> int:
    with session_scope(root) as session:
        return len(session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.is_approved == True)  # noqa: E712
        ).all())


def start_publishing(root: Path, data_dir: Path) -> dict[str, Any]:
    """Create a finishing run that reviews the whole approved novel."""

    count = _approved_count(root)
    if count == 0:
        raise WorkflowStateError(
            "There is no approved chapter to review. "
            "Approve a chapter in Chapter production first."
        )
    chosen = selection.select_for_role(data_dir, "publishing")
    if chosen.profile is None:
        raise WorkflowModelError(chosen.reason)
    current = latest_typed(root, PUBLISHING_WORKFLOW_TYPE)
    if current and current["status"] in (STATUS_RUNNING, STATUS_WAITING):
        raise WorkflowStateError(
            "A publishing review is already open. Finish it, resume it, "
            "or cancel it first."
        )
    with session_scope(root) as session:
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=PUBLISHING_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="context",
            input_data=_json({"chapter_count": count, "revisions": []}),
        )
        session.add(run)
        session.flush()
        run_id = run.run_id
        for key, title, _role in PUBLISHING_STEP_DEFINITIONS:
            session.add(WorkflowStep(run_id=run_id, step_key=key, title=title))
    _launch(root, data_dir, run_id)
    return run_dict(root, _require_run(root, run_id))


def _approve_publishing(root: Path, run_id: str) -> dict[str, Any]:
    """Store the approved whole-novel report. Chapters themselves never change."""

    run = _require_run(root, run_id)
    _require_waiting(root, run, "approval")
    steps = _steps(root, run_id)
    report = _text(steps, "whole_novel_review")
    if not report:
        raise WorkflowStateError("There is no whole-novel review to approve.")
    data = _load_json(run.input_data)
    count = _approved_count(root)
    approval = next((s for s in steps if s.step_key == "approval"), None)
    counts = {"chapters": count, "findings": len(_parse_audit_findings(report))}
    with session_scope(root) as session:
        stored = session.get(WorkflowRun, run_id)
        if stored is not None:
            stored.status = STATUS_COMPLETED
            stored.current_step = "approval"
            stored.output_data = _json({
                "chapter_count": int(data.get("chapter_count") or count),
                "publishing_counts": counts,
            })
            stored.completed_at = _now()
            stored.error = None
            session.add(stored)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)
    _write_markdown(
        root / "Reports" / "whole_novel_review.md",
        f"# Whole-novel review\n\n{report}",
    )
    return run_dict(root, _require_run(root, run_id))


def _approve_editorial(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    run = _require_run(root, run_id)
    _require_waiting(root, run, "approval")
    steps = _steps(root, run_id)
    final_text = (
        _text(steps, "proofreading") or _text(steps, "repair2")
        or _text(steps, "repair")
    )
    if not final_text:
        raise WorkflowStateError("There is no reviewed chapter text to approve.")
    data = _load_json(run.input_data)
    number = int(data.get("chapter_number") or 0)
    approval = next((s for s in steps if s.step_key == "approval"), None)

    audit_texts = {key: _text(steps, key) for key, _t in _AUDIT_STEPS}
    findings: list[tuple[str, dict[str, str]]] = []
    for key, audit_type in _AUDIT_STEPS:
        for item in _parse_audit_findings(audit_texts[key]):
            findings.append((audit_type, item))
    titles = {key: title for key, title, _role in EDITORIAL_STEP_DEFINITIONS}
    audits_block = "\n\n".join(
        f"## {titles[key]}\n{text}"
        for key, _audit_type in _AUDIT_STEPS
        if (text := audit_texts[key])
    )
    recheck_text = _text(steps, "recheck2") or _text(steps, "recheck")
    proof_text = _text(steps, "proofreading")
    if recheck_text:
        audits_block += f"\n\n## Recheck\n{recheck_text}"
    if proof_text:
        audits_block += f"\n\n## Proofreading notes\n{proof_text}"

    word_count = len(final_text.split())
    with session_scope(root) as session:
        chapter = _editorial_chapter(root, run)
        if chapter is None:
            raise WorkflowStateError("This chapter is not in the novel.")
        chapter = session.get(Chapter, chapter.chapter_id)
        if chapter is None:
            raise WorkflowStateError("This chapter is not in the novel.")
        for old in session.scalars(
            select(AuditReport).where(AuditReport.chapter_id == chapter.chapter_id)
        ).all():
            if old.status == "open":
                old.status = "dismissed"
                session.add(old)
        for audit_type, item in findings:
            session.add(AuditReport(
                project_id=run.project_id,
                chapter_id=chapter.chapter_id,
                audit_type=audit_type,
                severity=item["severity"],
                issue_id=item["issue_id"],
                category=item["category"],
                description=item["description"],
                status="open",
            ))
        old_drafts = session.scalars(
            select(ChapterDraft)
            .where(ChapterDraft.chapter_id == chapter.chapter_id)
            .order_by(col(ChapterDraft.version).desc())
        ).all()
        for draft_row in old_drafts:
            draft_row.is_approved = False
            session.add(draft_row)
        version = int(old_drafts[0].version) + 1 if old_drafts else 1
        session.add(ChapterDraft(
            chapter_id=chapter.chapter_id,
            version=version,
            content=final_text,
            word_count=word_count,
            generated_by="editorial_review",
            audit_reports=_json({
                "audits": audits_block,
                "findings": len(findings),
            }),
            is_approved=True,
        ))
        chapter.draft_content = final_text
        chapter.approved_content = final_text
        chapter.title = checks.clean_title(chapter.title or "") or chapter.title
        chapter.word_count = word_count
        chapter.status = "approved"
        chapter.is_approved = True
        chapter.current_draft_version = version
        chapter.approved_at = _now()
        chapter.updated_at = _now()
        session.add(chapter)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)

    _write_chapter_files(
        root, number, draft=final_text, version=version, audits=audits_block,
    )
    # Only now, after explicit approval, run the memory update step.
    return _resume(root, data_dir, run_id, current_step="memory_update")


def approve(
    root: Path, data_dir: Path, run_id: str, *, title: str | None, logline: str | None
) -> dict[str, Any]:
    """Author approval. Bible runs write a Story Bible; creative runs write a concept."""

    run = _require_run(root, run_id)
    if run.workflow_type == PUBLISHING_WORKFLOW_TYPE:
        return _approve_publishing(root, run_id)
    if run.workflow_type == EDITORIAL_WORKFLOW_TYPE:
        return _approve_editorial(root, data_dir, run_id)
    if run.workflow_type == CHAPTER_WORKFLOW_TYPE:
        return _approve_chapter(root, data_dir, run_id)
    if run.workflow_type == PLOT_WORKFLOW_TYPE:
        return _approve_plot(root, run_id)
    if run.workflow_type == BIBLE_WORKFLOW_TYPE:
        return _approve_bible(root, run_id)
    _require_waiting(root, run, "approval")
    concept_text = _text(_steps(root, run_id), "concept")
    if not concept_text:
        raise WorkflowStateError("There is no concept to approve. Continue the run first.")

    approval = next(
        (step for step in _steps(root, run_id) if step.step_key == "approval"), None
    )
    genre = str(_load_json(run.input_data).get("genre") or "") or None
    with session_scope(root) as session:
        concept = StoryConcept(
            project_id=run.project_id,
            run_id=run_id,
            title=(title or "").strip()[:200] or "Approved concept",
            logline=(logline or "").strip()[:500],
            summary=concept_text,
            genre=genre,
            status="approved",
        )
        session.add(concept)
        session.flush()
        concept_id = concept.concept_id

        stored = session.get(WorkflowRun, run_id)
        if stored is not None:
            stored.status = STATUS_COMPLETED
            stored.current_step = "approval"
            stored.output_data = _json({"concept_id": concept_id})
            stored.completed_at = _now()
            stored.error = None
            session.add(stored)
        if approval is not None:
            step_row = session.get(WorkflowStep, approval.step_id)
            if step_row is not None:
                step_row.status = "done"
                step_row.finished_at = _now()
                session.add(step_row)
    return run_dict(root, _require_run(root, run_id))


def revise(root: Path, data_dir: Path, run_id: str, *, note: str) -> dict[str, Any]:
    """The author asks for changes; the work after the first pause runs again."""

    run = _require_run(root, run_id)
    if run.workflow_type == PUBLISHING_WORKFLOW_TYPE:
        return _revise_at_approval(
            root, data_dir, run_id, note=note, keep_steps={"context"},
        )
    if run.workflow_type == EDITORIAL_WORKFLOW_TYPE:
        return _revise_at_approval(
            root, data_dir, run_id, note=note, keep_steps={"context"},
        )
    if run.workflow_type == CHAPTER_WORKFLOW_TYPE:
        if run.current_step == "outline_approval":
            return _revise_at_approval(
                root, data_dir, run_id, note=note, keep_steps={"context"},
                wait_step="outline_approval",
                revisions_key="outline_revisions",
            )
        if run.current_step == "approval":
            return _revise_at_approval(
                root, data_dir, run_id, note=note,
                keep_steps={"context", "chapter_outline", "outline_approval"},
            )
        raise WorkflowStateError(
            "This run is not waiting for a chapter decision now. "
            "Reload the screen and try again."
        )
    if run.workflow_type == PLOT_WORKFLOW_TYPE:
        return revise_plot(root, data_dir, run_id, note=note)
    if run.workflow_type == BIBLE_WORKFLOW_TYPE:
        return revise_bible(root, data_dir, run_id, note=note)
    return _revise_at_approval(
        root, data_dir, run_id, note=note, keep_steps={"brainstorm"}
    )


def retry(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    """Run again from the first unfinished step, after a failure or a restart."""

    run = _require_run(root, run_id)
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    if run.status == STATUS_COMPLETED:
        raise WorkflowStateError("This run is complete. Start a new development run instead.")
    if run.status == STATUS_WAITING:
        raise WorkflowStateError(
            "This run waits for you. Finish the step on the screen, or cancel the run."
        )

    stuck = [
        step.step_id
        for step in _steps(root, run_id)
        if step.status in ("failed", "running", "stopped")
    ]
    _reset_steps(root, stuck)
    return _resume(root, data_dir, run_id)


def regenerate_step(
    root: Path, data_dir: Path, run_id: str, step_key: str
) -> dict[str, Any]:
    """Write one step again without rerunning the rest of the stage."""

    run = _require_run(root, run_id)
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    if run.status == STATUS_COMPLETED:
        raise WorkflowStateError("This run is complete. Start a new run instead.")
    roles = STEP_ROLES_BY_WORKFLOW.get(run.workflow_type, {})
    if step_key not in roles:
        raise WorkflowStateError("That step cannot be written again on its own.")
    steps = _steps(root, run_id)
    if not any(step.step_key == step_key for step in steps):
        raise WorkflowStateError("That step is not part of this run.")
    if step_key == "memory_update" and run.workflow_type in (
        CHAPTER_WORKFLOW_TYPE, EDITORIAL_WORKFLOW_TYPE,
    ):
        raise WorkflowStateError(
            "The story memory update runs only after you approve the chapter. "
            "It cannot be written again on its own."
        )
    reset_keys = {step_key}
    if run.workflow_type == CHAPTER_WORKFLOW_TYPE and step_key == "chapter_outline":
        reset_keys.add("outline_approval")
    elif (
        run.workflow_type == CHAPTER_WORKFLOW_TYPE and step_key == "chapter_draft"
    ) or (
        run.workflow_type == EDITORIAL_WORKFLOW_TYPE
        and step_key in ("repair", "repair2", "proofreading")
    ):
        reset_keys.add("memory_update")
    updated_data: str | None = None
    if run.workflow_type == CHAPTER_WORKFLOW_TYPE and step_key == "chapter_draft":
        data = _load_json(run.input_data)
        for key in (
            "previous_draft", "length_retry", "draft_part_1",
            "draft_part_1_words", "draft_words", "local_checks",
        ):
            data.pop(key, None)
        updated_data = _json(data)
    ids = [step.step_id for step in steps if step.step_key in reset_keys]
    _reset_steps(root, ids, clear_output=True)
    if updated_data is not None:
        return _resume(root, data_dir, run_id, input_data=updated_data)
    return _resume(root, data_dir, run_id)


def restore_previous(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    """Put back the step results saved before the last change request."""

    run = _require_run(root, run_id)
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    if run.status == STATUS_COMPLETED:
        raise WorkflowStateError("This run is complete.")
    data = _load_json(run.input_data)
    previous = data.get("previous_outputs")
    if not isinstance(previous, dict) or not previous:
        raise WorkflowStateError("There is no earlier version to restore for this run.")
    for step in _steps(root, run_id):
        if step.step_key in previous:
            _set_step(
                root,
                step.step_id,
                status="done",
                output=str(previous[step.step_key]),
                error=None,
                finished_at=_now(),
            )
    data.pop("previous_outputs", None)
    data.pop("previous_draft", None)
    data.pop("length_retry", None)
    for key in ("draft_part_1", "draft_part_1_words", "draft_words", "local_checks"):
        data.pop(key, None)
    return _resume(root, data_dir, run_id, input_data=_json(data))


def cancel(root: Path, run_id: str) -> dict[str, Any]:
    """Stop a run. Stored steps stay, so nothing the author read is lost."""

    run = _require_run(root, run_id)
    if run.status == STATUS_COMPLETED:
        raise WorkflowStateError("This run is already complete.")
    _set_run(root, run_id, status=STATUS_CANCELLED, error=None)
    if is_active(run_id):
        _tasks[run_id].cancel()
    _stop_running_steps(root, run_id)
    return run_dict(root, _require_run(root, run_id))


__all__ = [
    "BIBLE_STEP_DEFINITIONS",
    "BIBLE_WORKFLOW_TYPE",
    "CHAPTER_STEP_DEFINITIONS",
    "CHAPTER_WORKFLOW_TYPE",
    "EDITORIAL_STEP_DEFINITIONS",
    "EDITORIAL_WORKFLOW_TYPE",
    "PLOT_STEP_DEFINITIONS",
    "PLOT_WORKFLOW_TYPE",
    "PUBLISHING_STEP_DEFINITIONS",
    "PUBLISHING_WORKFLOW_TYPE",
    "STEP_DEFINITIONS",
    "WORKFLOW_TYPE",
    "WorkflowInputError",
    "WorkflowModelError",
    "WorkflowNotFoundError",
    "WorkflowStateError",
    "add_research_note",
    "add_research_source",
    "approve",
    "approve_outline",
    "approved_chapters",
    "approved_concept",
    "bible_dict",
    "cancel",
    "choose",
    "concept_dict",
    "continue_bible",
    "editorial_audits",
    "get_research",
    "get_run",
    "is_active",
    "latest_bible",
    "latest_plan",
    "latest_run",
    "latest_typed",
    "memory_overview",
    "plot_dict",
    "regenerate_step",
    "restore_previous",
    "retry",
    "revise",
    "revise_bible",
    "revise_plot",
    "run_dict",
    "start",
    "start_bible",
    "start_chapter",
    "start_editorial",
    "start_plot",
    "start_publishing",
    "story_impact",
]
