"""Tests for novel project discovery, initialisation, restoration and locking.

These cover the Phase 2 acceptance criteria directly:

* running Novellire in a folder opens that folder as the novel,
* reopening the same folder restores the same project,
* separate folders stay completely independent,
* nothing is ever overwritten and invalid folders are refused clearly.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from app.projects.errors import (
    ProjectAlreadyInitialisedError,
    ProjectLockedError,
    ProjectMarkerInvalidError,
    ProjectNotFoundError,
    ProjectPathInvalidError,
    ProjectVersionError,
)
from app.projects.layout import PROJECT_DIR_NAME, ProjectLayout
from app.projects.locking import read_lock
from app.projects.manager import ProjectManager, resolve_folder
from app.projects.marker import PROJECT_FORMAT_VERSION, ProjectMarker
from sqlmodel import select


@pytest.fixture()
def manager(free_port: int) -> ProjectManager:
    return ProjectManager(port=free_port, token="test-token", host="127.0.0.1")


def _novel(tmp_path: Path, name: str = "The Silent Witness") -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def test_initialise_creates_a_complete_novel_folder(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = tmp_path / "A New Novel"

    project = manager.initialise(folder, "A New Novel")

    assert project.marker.name == "A New Novel"
    assert project.marker.format_version == PROJECT_FORMAT_VERSION
    assert (folder / PROJECT_DIR_NAME / "project.json").is_file()
    for expected in ("StoryBible", "Plot", "Chapters", "Manuscript", "Research"):
        assert (folder / expected).is_dir(), expected


NEW_MEMORY_TABLES = (
    "chapter_summaries",
    "story_events",
    "unresolved_threads",
    "memory_updates",
)


def _table_names(folder: Path) -> set[str]:
    import sqlite3

    database = folder / PROJECT_DIR_NAME / "project.db"
    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    finally:
        connection.close()
    return {row[0] for row in rows}


def test_reopening_a_pre_phase_11_novel_adds_the_memory_tables(
    tmp_path: Path, manager: ProjectManager
) -> None:
    """A novel made before Phase 11 opens cleanly and gains the new tables."""

    import sqlite3

    from app.database.models import Chapter
    from app.database.session import session_scope

    folder = _novel(tmp_path, "An Older Novel")
    created = manager.initialise(folder, "An Older Novel")
    manager.close()

    # Make the folder look like a novel from before Phase 11: the new tables
    # are gone, and an approved chapter of the old shape is still inside.
    database = folder / PROJECT_DIR_NAME / "project.db"
    connection = sqlite3.connect(database)
    try:
        for table in NEW_MEMORY_TABLES:
            connection.execute(f"DROP TABLE IF EXISTS {table}")
        connection.commit()
    finally:
        connection.close()
    assert not (set(NEW_MEMORY_TABLES) & _table_names(folder))

    with session_scope(folder) as session:
        session.add(Chapter(
            project_id=created.marker.project_id,
            chapter_number=1,
            title="The first chapter",
            status="approved",
            approved_content="Mara climbed to the lamp room.",
            is_approved=True,
        ))

    reopened = manager.open(folder)

    assert reopened.marker.project_id == created.marker.project_id
    tables = _table_names(folder)
    for table in NEW_MEMORY_TABLES:
        assert table in tables, table
    with session_scope(folder) as session:
        chapter = session.scalars(
            select(Chapter).where(Chapter.project_id == created.marker.project_id)
        ).first()
    assert chapter is not None
    assert chapter.approved_content == "Mara climbed to the lamp room."
    manager.close()

    # The memory endpoints answer on the upgraded novel, with empty memory.
    from app.workflows import engine

    overview = engine.memory_overview(folder)
    assert overview["summaries"] == []
    assert overview["facts"] == []
    impact = engine.story_impact(folder, "lamp room")
    assert {row["kind"] for row in impact["found"]} == {"Chapter"}


def test_initialise_derives_the_name_from_the_folder(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = _novel(tmp_path, "The Missing Portrait")

    project = manager.initialise(folder)

    assert project.marker.name == "The Missing Portrait"


def test_initialise_never_overwrites_an_existing_project(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = _novel(tmp_path)
    first = manager.initialise(folder, "Original")
    manager.close()

    with pytest.raises(ProjectAlreadyInitialisedError):
        manager.initialise(folder, "Replacement")

    marker = ProjectLayout(root=folder).require_marker()
    assert marker.project_id == first.marker.project_id
    assert marker.name == "Original"


def test_initialise_keeps_existing_unrelated_files(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    keep = folder / "notes.txt"
    keep.write_text("my own notes", encoding="utf-8")

    manager.initialise(folder, "Mixed Folder")

    assert keep.read_text(encoding="utf-8") == "my own notes"


def test_reopening_the_same_folder_restores_the_same_project_id(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = _novel(tmp_path)
    created = manager.initialise(folder, "The Silent Witness")
    manager.close()

    reopened = manager.open(folder)

    assert reopened.marker.project_id == created.marker.project_id
    assert reopened.marker.created_at == created.marker.created_at
    assert reopened.marker.last_opened_at >= created.marker.created_at


def test_project_id_survives_a_folder_rename(tmp_path: Path, manager: ProjectManager) -> None:
    original = _novel(tmp_path, "Working Title")
    project = manager.initialise(original, "Working Title")
    manager.close()

    renamed = tmp_path / "Final Title"
    original.rename(renamed)

    reopened = manager.open(renamed)

    assert reopened.marker.project_id == project.marker.project_id
    assert reopened.layout.root == renamed.resolve()


def test_project_survives_being_moved_elsewhere(tmp_path: Path, manager: ProjectManager) -> None:
    source = _novel(tmp_path / "draft", "Novel")
    project = manager.initialise(source, "Moved Novel")
    manager.close()

    destination = tmp_path / "library"
    destination.mkdir()
    shutil.move(str(source), str(destination / "Novel"))

    reopened = manager.open(destination / "Novel")

    assert reopened.marker.project_id == project.marker.project_id


def test_two_novels_stay_completely_independent(
    tmp_path: Path, free_port: int
) -> None:
    first = ProjectManager(port=free_port, token="token-a")
    second = ProjectManager(port=free_port, token="token-b")
    folder_a = _novel(tmp_path, "Novel A")
    folder_b = _novel(tmp_path, "Novel B")

    project_a = first.initialise(folder_a, "Novel A")
    project_b = second.initialise(folder_b, "Novel B")

    assert project_a.marker.project_id != project_b.marker.project_id
    assert first.current is not None and first.current.layout.root == folder_a.resolve()
    assert second.current is not None and second.current.layout.root == folder_b.resolve()
    # Each novel keeps its own state; nothing from A leaks into B.
    assert (folder_a / PROJECT_DIR_NAME / "project.json").is_file()
    assert (folder_b / PROJECT_DIR_NAME / "project.json").is_file()
    first.close()
    second.close()


def test_opening_a_missing_folder_is_a_clear_error(
    tmp_path: Path, manager: ProjectManager
) -> None:
    with pytest.raises(ProjectNotFoundError):
        manager.open(tmp_path / "does-not-exist")


def test_an_ordinary_folder_is_not_a_project(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    (folder / "report.docx").write_bytes(b"binary")

    state = manager.inspect(folder)

    assert state.exists is True
    assert state.is_project is False
    assert state.is_empty is False
    assert state.marker_error is None


def test_empty_folder_is_reported_as_empty(tmp_path: Path, manager: ProjectManager) -> None:
    state = manager.inspect(_novel(tmp_path))

    assert state.exists is True
    assert state.is_empty is True
    assert state.is_project is False


def test_missing_folder_is_reported(tmp_path: Path, manager: ProjectManager) -> None:
    state = manager.inspect(tmp_path / "nothing-here")

    assert state.exists is False
    assert state.is_project is False


def test_invalid_marker_is_reported_instead_of_opened(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = _novel(tmp_path)
    internal = folder / PROJECT_DIR_NAME
    internal.mkdir()
    (internal / "project.json").write_text('{"unexpected": true}', encoding="utf-8")

    state = manager.inspect(folder)

    assert state.is_project is False
    assert state.marker_error is not None

    with pytest.raises(ProjectMarkerInvalidError):
        manager.open(folder)


def test_unsupported_format_version_is_refused(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    project = manager.initialise(folder, "Future Novel")
    manager.close()

    marker_path = folder / PROJECT_DIR_NAME / "project.json"
    document = json.loads(marker_path.read_text(encoding="utf-8"))
    document["format_version"] = PROJECT_FORMAT_VERSION + 99
    marker_path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectVersionError) as captured:
        manager.open(folder)

    assert captured.value.details is not None
    assert captured.value.details.get("format_version") == PROJECT_FORMAT_VERSION + 99
    # The refusal must explain itself and must not modify the marker.
    assert json.loads(marker_path.read_text(encoding="utf-8"))["format_version"] == (
        PROJECT_FORMAT_VERSION + 99
    )
    assert project.marker.project_id == document["project_id"]


def test_second_instance_of_the_same_novel_is_refused(
    tmp_path: Path, manager: ProjectManager, free_port: int
) -> None:
    """A live Novellire in another process must not be displaced."""

    folder = _novel(tmp_path)
    project = manager.initialise(folder, "Locked Novel")
    manager.close()

    # Pretend a *different, live* Novellire instance holds the novel: its PID is
    # real (our own process stands in for it) and its port is actually open.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        holder_port = int(listener.getsockname()[1])
        lock_path = folder / PROJECT_DIR_NAME / "instance.lock"
        lock_path.write_text(
            json.dumps(
                {
                    "project_id": project.marker.project_id,
                    "pid": os.getpid(),
                    "host": "127.0.0.1",
                    "port": holder_port,
                    "token": "a-different-instance",
                    "started_at": project.marker.created_at.isoformat(),
                    "application_version": "0.1.0",
                }
            ),
            encoding="utf-8",
        )

        other = ProjectManager(port=free_port, token="another-token")
        with pytest.raises(ProjectLockedError) as captured:
            other.open(folder)

    assert captured.value.http_status == 409
    assert captured.value.details is not None
    assert captured.value.details.get("url") == f"http://127.0.0.1:{holder_port}"
    # The other instance's lock is left untouched.
    assert read_lock(lock_path) is not None
    assert read_lock(lock_path).token == "a-different-instance"  # type: ignore[union-attr]


def test_closing_releases_the_lock(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    manager.initialise(folder, "Released Novel")
    lock_path = folder / PROJECT_DIR_NAME / "instance.lock"
    assert lock_path.is_file()

    manager.close()

    assert not lock_path.exists()
    assert manager.current is None


def test_stale_lock_from_a_dead_process_is_recovered(
    tmp_path: Path, manager: ProjectManager
) -> None:
    folder = _novel(tmp_path)
    project = manager.initialise(folder, "Crashed Novel")
    manager.close()

    lock_path = folder / PROJECT_DIR_NAME / "instance.lock"
    lock_path.write_text(
        json.dumps(
            {
                "project_id": project.marker.project_id,
                "pid": 999_999,
                "host": "127.0.0.1",
                "port": 65000,
                "token": "stale",
                "started_at": project.marker.created_at.isoformat(),
                "application_version": "0.1.0",
            }
        ),
        encoding="utf-8",
    )

    # A lock whose process is gone must never block the author.
    reopened = manager.open(folder)

    assert reopened.marker.project_id == project.marker.project_id
    assert read_lock(lock_path) is not None
    manager.close()


def test_internal_folder_cannot_be_used_as_a_novel(tmp_path: Path) -> None:
    with pytest.raises(ProjectPathInvalidError):
        resolve_folder(tmp_path / "novel" / PROJECT_DIR_NAME / "memory")


def test_marker_document_is_readable_and_stable(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    project = manager.initialise(folder, "Documented Novel")

    document = json.loads((folder / PROJECT_DIR_NAME / "project.json").read_text(encoding="utf-8"))

    assert document["project_id"] == project.marker.project_id
    assert document["name"] == "Documented Novel"
    assert document["format_version"] == PROJECT_FORMAT_VERSION
    assert document["database_path"] == ".novellire/project.db"
    # Paths are always relative to the novel folder, never absolute.
    assert not Path(document["database_path"]).is_absolute()
    uuid.UUID(document["project_id"])  # a stable, parseable identity


def test_marker_timestamps_are_utc(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    project = manager.initialise(folder, "Timed Novel")

    for value in (project.marker.created_at, project.marker.last_opened_at):
        assert value is not None
        assert value.tzinfo is not None
        assert value.utcoffset() == timedelta(0)


def test_ensure_open_reuses_the_active_project(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    first = manager.initialise(folder, "Kept")

    again = manager.ensure_open(folder)

    assert again is first
    manager.close()


def test_marker_validation_rejects_unsafe_names(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)

    project = manager.initialise(folder, "  A   Spaced   Title  ")

    assert project.marker.name == "A Spaced Title"
    manager.close()


def test_open_is_read_only_capable(tmp_path: Path, manager: ProjectManager) -> None:
    folder = _novel(tmp_path)
    manager.initialise(folder, "Inspected Novel")
    manager.close()

    project = manager.open(folder, read_only=True, activate=False)

    assert project.opened_read_only is True
    assert project.lock is None
    assert manager.current is None
    assert not (folder / PROJECT_DIR_NAME / "instance.lock").exists()


def test_marker_create_uses_relative_paths() -> None:
    marker = ProjectMarker.create("Relative Novel")

    assert marker.database_path == ".novellire/project.db"
    assert marker.settings_path == ".novellire/settings.json"
    assert not os.path.isabs(marker.database_path)
