"""Tests for the project HTTP API used by the welcome screen and workspace."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.config import AppSettings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def launch_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "The Silent Witness"
    folder.mkdir()
    return folder


@pytest.fixture()
def app_client(settings: AppSettings, launch_folder: Path):
    """A client for an application started from *launch_folder*."""

    from contextlib import closing

    from app.context import AppRuntime, launch_folder_for

    application = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with closing(TestClient(application)) as client:
        yield client


def test_no_project_is_open_initially(app_client: TestClient) -> None:
    response = app_client.get("/api/project")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_active_project"


def test_inspect_reports_the_launch_folder(app_client: TestClient, launch_folder: Path) -> None:
    response = app_client.get("/api/project/inspect")

    assert response.status_code == 200
    body = response.json()
    assert body["is_project"] is False
    assert body["exists"] is True
    assert body["is_empty"] is True
    assert body["folder"] == launch_folder.name
    # The welcome screen needs the folder, but only deliberately.
    assert str(launch_folder.resolve()) == body["path"]


def test_initialise_creates_and_opens_the_novel(
    app_client: TestClient, launch_folder: Path
) -> None:
    response = app_client.post("/api/project/initialise", json={"name": "The Silent Witness"})

    assert response.status_code == 201
    body = response.json()
    assert body["project"]["name"] == "The Silent Witness"
    assert body["layout"]["database"] == ".novellire/project.db"
    assert body["settings"]["settings_version"] == 1
    assert (launch_folder / ".novellire" / "project.json").is_file()

    current = app_client.get("/api/project")
    assert current.status_code == 200
    assert current.json()["project"]["id"] == body["project"]["id"]


def test_project_response_never_leaks_an_absolute_folder(
    app_client: TestClient,
) -> None:
    app_client.post("/api/project/initialise", json={"name": "Privacy Check"})

    body = app_client.get("/api/project").json()

    serialised = str(body)
    assert ":\\" not in serialised  # no Windows absolute paths
    assert len(body["project"]["folder"]) < 260


def test_initialise_refuses_to_overwrite(app_client: TestClient) -> None:
    first = app_client.post("/api/project/initialise", json={"name": "Original"})
    assert first.status_code == 201

    second = app_client.post("/api/project/initialise", json={"name": "Replacement"})

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "project_already_initialised"
    # The original novel is untouched.
    assert app_client.get("/api/project").json()["project"]["name"] == "Original"


def test_open_restores_an_existing_novel(app_client: TestClient, launch_folder: Path) -> None:
    created = app_client.post("/api/project/initialise", json={"name": "Restored"}).json()
    app_client.post("/api/project/close")

    reopened = app_client.post("/api/project/open")

    assert reopened.status_code == 200
    assert reopened.json()["project"]["id"] == created["project"]["id"]


def test_open_missing_folder_is_reported(app_client: TestClient, tmp_path: Path) -> None:
    response = app_client.post("/api/project/open", json={"folder": str(tmp_path / "absent")})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "project_not_found"


def test_settings_can_be_updated(app_client: TestClient) -> None:
    app_client.post("/api/project/initialise", json={"name": "Settings Novel"})

    updated = app_client.put("/api/project/settings", json={"editor_notes": "Keep it dark."})

    assert updated.status_code == 200
    assert updated.json()["settings"]["editor_notes"] == "Keep it dark."
    assert app_client.get("/api/project").json()["settings"]["editor_notes"] == "Keep it dark."


def test_close_releases_the_novel(app_client: TestClient, launch_folder: Path) -> None:
    app_client.post("/api/project/initialise", json={"name": "Closing Novel"})

    closed = app_client.post("/api/project/close")

    assert closed.status_code == 204
    assert app_client.get("/api/project").status_code == 404
    assert not (launch_folder / ".novellire" / "instance.lock").exists()


def test_inspect_flags_a_locked_novel(app_client: TestClient, launch_folder: Path) -> None:
    app_client.post("/api/project/initialise", json={"name": "Locked Novel"})

    body = app_client.get("/api/project/inspect").json()

    assert body["is_project"] is True
    assert body["locked"] is True
    assert body["locked_by"] is not None


def test_initialise_validates_the_project_path(app_client: TestClient) -> None:
    response = app_client.post(
        "/api/project/initialise", json={"folder": "C:/Novels/.novellire/memory"}
    )

    assert response.status_code in {400, 422}
    assert response.json()["error"]["code"] == "project_path_invalid"


def test_inspect_reports_a_broken_marker(app_client: TestClient, launch_folder: Path) -> None:
    internal = launch_folder / ".novellire"
    internal.mkdir()
    (internal / "project.json").write_text("{ broken", encoding="utf-8")

    body = app_client.get("/api/project/inspect").json()

    assert body["is_project"] is False
    assert body["problem"]


def test_shifted_settings_are_reported_for_an_unopened_folder(tmp_path: Path) -> None:
    """Opening a nonexistent folder must not create anything."""

    from app.context import AppRuntime, launch_folder_for

    target = tmp_path / "not-created"
    settings = AppSettings(
        environment="test", data_dir=tmp_path / "appdata", frontend_dir=None, cors_origins=()
    )
    application = create_app(settings, runtime=AppRuntime(launch_folder=launch_folder_for(target)))
    with TestClient(application) as client:
        body = client.get("/api/project/inspect").json()

    assert body["exists"] is False
    assert body["is_project"] is False
    assert not target.exists()


def test_settings_limits_are_saved_and_validated(app_client: TestClient) -> None:
    created = app_client.post(
        "/api/project/initialise",
        json={
            "name": "Limited Novel",
            "min_word_count": 80000,
            "max_word_count": 100000,
            "min_chapter_count": 12,
            "max_chapter_count": 12,
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["settings"]["min_word_count"] == 80000
    assert created.json()["settings"]["min_chapter_count"] == 12
    assert created.json()["settings"]["max_chapter_count"] == 12

    updated = app_client.put(
        "/api/project/settings",
        json={
            "min_word_count": 50000,
            "max_word_count": 90000,
            "min_chapter_count": 10,
            "max_chapter_count": 15,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["settings"]["max_word_count"] == 90000
    assert updated.json()["settings"]["max_chapter_count"] == 15

    bad = app_client.put(
        "/api/project/settings",
        json={"min_word_count": 90000, "max_word_count": 50000},
    )
    assert bad.status_code == 400
    assert "minimum word count" in bad.json()["error"]["message"].lower()
    # The saved limits are unchanged after a refused update.
    assert app_client.get("/api/project").json()["settings"]["min_word_count"] == 50000
