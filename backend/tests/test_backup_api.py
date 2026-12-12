"""Tests for backups, restore and export/import of a novel."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from app.context import AppRuntime, launch_folder_for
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
    application = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(application) as client:
        client.post("/api/project/initialise", json={"name": "The Silent Witness"})
        yield client


def test_create_backup_is_recorded(app_client: TestClient, launch_folder: Path) -> None:
    created = app_client.post("/api/project/backups", json={})

    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "verified"
    assert body["file"].startswith(".novellire/backups/backup_")
    assert (launch_folder / body["file"]).is_file()

    listed = app_client.get("/api/project/backups").json()["backups"]
    assert len(listed) == 1
    assert listed[0]["file"] == body["file"]
    assert listed[0]["exists"] is True


def test_backup_contains_database_and_documents(
    app_client: TestClient, launch_folder: Path
) -> None:
    (launch_folder / "Chapters" / "Chapter_001").mkdir(parents=True, exist_ok=True)
    (launch_folder / "Chapters" / "Chapter_001" / "outline.md").write_text(
        "# Outline\n", encoding="utf-8"
    )

    created = app_client.post("/api/project/backups", json={}).json()

    with zipfile.ZipFile(launch_folder / created["file"]) as archive:
        names = set(archive.namelist())

    assert ".novellire/project.db" in names
    assert ".novellire/project.json" in names
    assert "Chapters/Chapter_001/outline.md" in names


def test_restore_brings_back_the_old_content(
    app_client: TestClient, launch_folder: Path
) -> None:
    outline = launch_folder / "Chapters" / "Chapter_001" / "outline.md"
    outline.parent.mkdir(parents=True, exist_ok=True)
    outline.write_text("first version\n", encoding="utf-8")

    app_client.post("/api/project/backups", json={})
    backup_id = app_client.get("/api/project/backups").json()["backups"][0]["backup_id"]

    outline.write_text("second version\n", encoding="utf-8")

    restored = app_client.post(f"/api/project/backups/{backup_id}/restore")

    assert restored.status_code == 200, restored.text
    assert outline.read_text(encoding="utf-8") == "first version\n"
    # A safety copy of the replaced state is kept.
    assert (launch_folder / restored.json()["pre_restore_backup"]).is_file()


def test_restore_keeps_the_safety_backup_visible(
    app_client: TestClient, launch_folder: Path
) -> None:
    app_client.post("/api/project/backups", json={})
    backup_id = app_client.get("/api/project/backups").json()["backups"][0]["backup_id"]

    restored = app_client.post(f"/api/project/backups/{backup_id}/restore").json()

    # The restored database no longer holds the safety record, so the route
    # writes it again: the author can still see and use that copy.
    listed = app_client.get("/api/project/backups").json()["backups"]
    assert restored["pre_restore_backup"] in [item["file"] for item in listed]
    assert all(item["exists"] for item in listed)
    # The restored novel is still the one open in this window.
    assert app_client.get("/api/project").json()["project"]["id"]


def test_restore_of_unknown_backup_is_reported(app_client: TestClient) -> None:
    response = app_client.post("/api/project/backups/does-not-exist/restore")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "backup_restore_failed"


def test_retention_keeps_only_the_newest_backups(
    app_client: TestClient, launch_folder: Path
) -> None:
    for _ in range(3):
        response = app_client.post("/api/project/backups", json={"retention": 2})
        assert response.status_code == 201

    files = sorted((launch_folder / ".novellire" / "backups").glob("backup_*.zip"))
    assert len(files) == 2


def test_export_writes_an_archive_and_records_the_job(app_client: TestClient) -> None:
    exported = app_client.post("/api/project/export", json={})

    assert exported.status_code == 201
    body = exported.json()
    assert body["format"] == "archive"
    assert body["output_path"].startswith(".novellire/exports/")
    assert body["size_bytes"] > 0


def test_export_outside_the_novel_is_refused(app_client: TestClient, tmp_path: Path) -> None:
    response = app_client.post("/api/project/export", json={"destination": str(tmp_path)})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "project_export_failed"


def test_import_creates_a_novel_from_an_export(
    app_client: TestClient, launch_folder: Path, tmp_path: Path
) -> None:
    exported = app_client.post("/api/project/export", json={}).json()
    archive = launch_folder / exported["output_path"]
    original = app_client.get("/api/project").json()["project"]

    target = tmp_path / "Imported Novel"
    imported = app_client.post(
        "/api/project/import", json={"archive": str(archive), "folder": str(target)}
    )

    assert imported.status_code == 201, imported.text
    assert imported.json()["project"]["id"] == original["id"]
    assert (target / ".novellire" / "project.db").is_file()
    assert app_client.get("/api/project").json()["project"]["id"] == original["id"]


def test_import_refuses_a_filled_folder(
    app_client: TestClient, launch_folder: Path, tmp_path: Path
) -> None:
    exported = app_client.post("/api/project/export", json={}).json()
    archive = launch_folder / exported["output_path"]

    target = tmp_path / "Busy Folder"
    target.mkdir()
    (target / "notes.txt").write_text("mine", encoding="utf-8")

    response = app_client.post(
        "/api/project/import", json={"archive": str(archive), "folder": str(target)}
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "project_path_invalid"
    assert not (target / ".novellire").exists()


def test_import_rejects_a_foreign_archive(app_client: TestClient, tmp_path: Path) -> None:
    fake = tmp_path / "fake.zip"
    with zipfile.ZipFile(fake, "w") as archive:
        archive.writestr("hello.txt", "not a novel")

    response = app_client.post(
        "/api/project/import",
        json={"archive": str(fake), "folder": str(tmp_path / "Target")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "project_import_failed"
