"""The creative development workflow.

The workflow takes the author's idea to one approved story concept. It has five
steps, each stored in the novel database as a checkpoint:

1. Brainstorming — four different directions.
2. Concept development — the chosen direction becomes a concept (needs a choice).
3. Creative critique — an independent review of the concept.
4. Idea validation — can the concept carry a novel?
5. Author approval — only approval writes the concept to the novel.

The run pauses at step 2 until the author chooses a direction and at step 5 until
the author approves. Everything is stored, so a closed window or a restarted
application never loses the work: the author resumes from the saved checkpoint.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import status
from sqlmodel import select

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import (
    Character,
    Location,
    Relationship,
    ResearchNote,
    ResearchSource,
    StoryBibleRecord,
    StoryConcept,
    TimelineEntry,
    WorkflowRun,
    WorkflowStep,
    WorldRule,
)
from app.database.session import session_scope
from app.models import client as model_client
from app.models import selection
from app.models.usage import estimate_tokens, record
from app.projects.layout import ProjectLayout
from app.workflows import prompts

logger = get_logger("workflows")

WORKFLOW_TYPE = "creative_development"
BIBLE_WORKFLOW_TYPE = "research_and_story_bible"

STATUS_RUNNING = "running"
STATUS_WAITING = "waiting_author"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

#: (step key, title, model role; no role means a human step)
STEP_DEFINITIONS: tuple[tuple[str, str, str | None], ...] = (
    ("brainstorm", "Brainstorming", "brainstorming"),
    ("concept", "Concept development", "concept"),
    ("critique", "Creative critique", "critique"),
    ("validation", "Idea validation", "validation"),
    ("approval", "Your approval", None),
)

STEP_ROLES = {key: role for key, _, role in STEP_DEFINITIONS if role}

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
    WORKFLOW_TYPE: dict(STEP_ROLES),
    BIBLE_WORKFLOW_TYPE: {
        key: role for key, _, role in BIBLE_STEP_DEFINITIONS if role
    },
}

#: Steps after which the run pauses for the author, per workflow.
_PAUSE_AFTER: dict[str, dict[str, str]] = {
    WORKFLOW_TYPE: {"brainstorm": "direction"},
    BIBLE_WORKFLOW_TYPE: {"scenario": "research"},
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
            .order_by(WorkflowStep.created_at)
        ).all()
        for row in rows:
            session.expunge(row)
        return list(rows)


def _next_open_step(steps: list[WorkflowStep]) -> WorkflowStep | None:
    return next((step for step in steps if step.status != "done"), None)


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
        "revisions": [str(item) for item in data.get("revisions") or []],
        "concept_id": output.get("concept_id"),
        "bible_id": output.get("bible_id"),
        "waiting_for": (
            _PAUSE_AFTER.get(run.workflow_type, {}).get(run.current_step or "")
            if run.status == STATUS_WAITING
            else None
        ),
        "research_sources": _research_sources(root),
        "research_notes": _research_notes(root),
        "problem": problem,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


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
            .order_by(ResearchSource.created_at)
        ).all()
        return [_source_dict(row) for row in rows]


def _research_notes(root: Path) -> list[dict[str, Any]]:
    with session_scope(root) as session:
        rows = session.scalars(
            select(ResearchNote)
            .where(ResearchNote.project_id == _project_id(root))
            .order_by(ResearchNote.created_at)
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
            .order_by(WorkflowRun.started_at.desc())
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


def _latest_concept_row(root: Path) -> StoryConcept | None:
    with session_scope(root) as session:
        concept = session.scalars(
            select(StoryConcept)
            .where(StoryConcept.project_id == _project_id(root))
            .order_by(StoryConcept.created_at.desc())
        ).first()
        if concept is None:
            return None
        session.expunge(concept)
    return concept


def latest_bible(root: Path) -> StoryBibleRecord | None:
    with session_scope(root) as session:
        bible = session.scalars(
            select(StoryBibleRecord)
            .where(StoryBibleRecord.project_id == _project_id(root))
            .order_by(StoryBibleRecord.created_at.desc())
        ).first()
        if bible is None:
            return None
        session.expunge(bible)
    return bible


def _prompt_data(root: Path, run: WorkflowRun) -> dict[str, Any]:
    data = _load_json(run.input_data)
    steps = _steps(root, run.run_id)
    for key in (
        "brainstorm", "concept", "critique", "validation",
        "scenario", "dossier", "characters", "world", "relationships",
        "timeline", "overview",
    ):
        data[key] = _text(steps, key)
    if run.workflow_type == BIBLE_WORKFLOW_TYPE:
        concept = _latest_concept_row(root)
        if concept:
            data["concept"] = concept.summary
            data["concept_title"] = concept.title
            data["concept_logline"] = concept.logline
            data["concept_id"] = concept.concept_id
        data["research_sources"] = _research_sources(root)
        data["research_notes"] = _research_notes(root)
    return data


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
    reported = model_client.StreamUsage()
    parts: list[str] = []
    async for delta in model_client.stream_completion(profile, messages, reported):
        parts.append(delta)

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
        text = await _ask_step(data_dir, step.step_key, prompt_data, roles[step.step_key])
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

            if not await _run_model_step(root, data_dir, run, step):
                return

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
) -> tuple[list[dict[str, str]], dict[str, Any], list[dict[str, str]], list[dict[str, str]]]:
    characters: list[dict[str, str]] = []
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


def _write_bible_files(
    root: Path, title: str, *, overview: str, dossier: str,
    characters: list[dict[str, str]], world: dict[str, Any],
    relationships: list[dict[str, str]], timeline: list[dict[str, str]],
) -> None:
    base = root / "StoryBible"
    for directory in ("characters", "world", "relationships", "research"):
        (base / directory).mkdir(parents=True, exist_ok=True)

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")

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

    concept = _latest_concept_row(root)
    title = (concept.title if concept else "Story Bible")[:200]
    dossier = _text(steps, "dossier")
    characters, world, relationships, timeline = _parse_bible_sections(steps)
    approval = next((s for s in steps if s.step_key == "approval"), None)

    with session_scope(root) as session:
        bible = StoryBibleRecord(
            project_id=run.project_id,
            run_id=run_id,
            concept_id=concept.concept_id if concept else None,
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
            row = session.get(WorkflowStep, approval.step_id)
            if row is not None:
                row.status = "done"
                row.finished_at = _now()
                session.add(row)

    _write_bible_files(root, title, overview=overview, dossier=dossier,
                       characters=characters, world=world,
                       relationships=relationships, timeline=timeline)
    refresh = _require_run(root, run_id)
    return run_dict(root, refresh)


def revise_bible(root: Path, data_dir: Path, run_id: str, *, note: str) -> dict[str, Any]:
    """Ask for changes to the bible: every bible step except the plan runs again."""

    run = _require_run(root, run_id)
    if run.workflow_type != BIBLE_WORKFLOW_TYPE:
        raise WorkflowStateError("This run is not a research and Story Bible run.")
    _require_waiting(root, run, "approval")
    clean = " ".join(note.split())
    if not clean:
        raise WorkflowInputError("Write what should change first.")
    data = _load_json(run.input_data)
    data["revisions"] = [*data.get("revisions", []), clean[:2000]]
    rerun = [step.step_id for step in _steps(root, run_id) if step.step_key != "scenario"]
    _reset_steps(root, rerun, clear_output=True)
    return _resume(root, data_dir, run_id, input_data=_json(data))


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


def start_bible(root: Path, data_dir: Path) -> dict[str, Any]:
    """Create a research and Story Bible run from the approved concept."""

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
    with session_scope(root) as session:
        run = WorkflowRun(
            project_id=_project_id(root),
            workflow_type=BIBLE_WORKFLOW_TYPE,
            status=STATUS_RUNNING,
            current_step="scenario",
            input_data=_json({
                "concept_id": concept.concept_id,
                "revisions": [],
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


def approve(
    root: Path, run_id: str, *, title: str | None, logline: str | None
) -> dict[str, Any]:
    """Author approval. Bible runs write a Story Bible; creative runs write a concept."""

    run = _require_run(root, run_id)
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
            row = session.get(WorkflowStep, approval.step_id)
            if row is not None:
                row.status = "done"
                row.finished_at = _now()
                session.add(row)
    return run_dict(root, _require_run(root, run_id))


def revise(root: Path, data_dir: Path, run_id: str, *, note: str) -> dict[str, Any]:
    """The author asks for changes; the work after the first pause runs again."""

    run = _require_run(root, run_id)
    if run.workflow_type == BIBLE_WORKFLOW_TYPE:
        return revise_bible(root, data_dir, run_id, note=note)
    _require_waiting(root, run, "approval")
    clean = " ".join(note.split())
    if not clean:
        raise WorkflowInputError("Write what should change first.")

    data = _load_json(run.input_data)
    data["revisions"] = [*data.get("revisions", []), clean[:2000]]
    rerun = [
        step.step_id for step in _steps(root, run_id) if step.step_key != "brainstorm"
    ]
    _reset_steps(root, rerun, clear_output=True)
    return _resume(root, data_dir, run_id, input_data=_json(data))


def retry(root: Path, data_dir: Path, run_id: str) -> dict[str, Any]:
    """Run again from the first unfinished step, after a failure or a restart."""

    run = _require_run(root, run_id)
    if run.status == STATUS_RUNNING and is_active(run_id):
        raise WorkflowStateError("This run is still working. Wait for it to pause.")
    if run.status == STATUS_COMPLETED:
        raise WorkflowStateError("This run is complete. Start a new development run instead.")
    if run.status == STATUS_WAITING:
        raise WorkflowStateError(
            "This run waits for you. Choose a direction, approve the concept, or ask for changes."
        )

    stuck = [
        step.step_id
        for step in _steps(root, run_id)
        if step.status in ("failed", "running", "stopped")
    ]
    _reset_steps(root, stuck)
    return _resume(root, data_dir, run_id)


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
    "STEP_DEFINITIONS",
    "WORKFLOW_TYPE",
    "WorkflowInputError",
    "WorkflowModelError",
    "WorkflowNotFoundError",
    "WorkflowStateError",
    "add_research_note",
    "add_research_source",
    "approve",
    "approved_concept",
    "bible_dict",
    "cancel",
    "choose",
    "concept_dict",
    "continue_bible",
    "get_research",
    "get_run",
    "is_active",
    "latest_bible",
    "latest_run",
    "latest_typed",
    "retry",
    "revise",
    "revise_bible",
    "run_dict",
    "start",
    "start_bible",
]
