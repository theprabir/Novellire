"""Tests for Phase 12 publishing: the manuscript file and the whole-novel review.

The manuscript is built only from approved chapters, in order. The
whole-novel review stores its report only on the author's approval, and it
never rewrites a chapter. The stand-in model answers like the workflow tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pytest
from app.context import AppRuntime, launch_folder_for
from app.core.config import AppSettings
from app.main import create_app
from app.models import client as model_client
from app.models import profiles
from app.models.roles import get_role
from docx import Document
from fastapi.testclient import TestClient

from tests.test_workflows_api import (
    FakeModel as SharedFakeModel,
)
from tests.test_workflows_api import (
    approve_chapter_one,
    step,
    waiting_at,
)

WHOLE_NOVEL_REVIEW = (
    "1. High — Pacing: The middle chapters repeat the same discovery scene.\n"
    "2. Medium — Dialogue: Mara explains the diary instead of reacting to it.\n"
    "Verdict: Needs work.\n\n"
    "The three most important remaining changes start with the repeated scene."
)


class FakeModel(SharedFakeModel):
    """Shared answers, plus one for the whole-novel review."""

    async def stream(self, profile, messages, reported=None):
        self.prompts.append(messages)
        text = "\n".join(str(message.get("content") or "") for message in messages)
        if "review the finished novel as a whole" in text:
            for piece in WHOLE_NOVEL_REVIEW.split(" "):
                yield piece + " "
            if reported is not None:
                reported.prompt_tokens = 100
                reported.completion_tokens = 20
            return
        async for piece in super().stream(profile, messages, reported):
            yield piece


@pytest.fixture()
def launch_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "The Lighthouse"
    folder.mkdir()
    return folder


@pytest.fixture()
def app_client(settings: AppSettings, launch_folder: Path) -> Iterator[TestClient]:
    application = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(application) as client:
        client.post("/api/project/initialise", json={"name": "The Lighthouse"})
        yield client


@pytest.fixture()
def configured(settings: AppSettings) -> AppSettings:
    profiles.save_registry(
        settings.data_dir,
        profiles.Registry(
            providers=(
                profiles.Profile(
                    provider_id="test-provider",
                    kind="custom",
                    name="Test model",
                    base_url="http://127.0.0.1:11434/v1",
                    model="test-model",
                ),
            ),
            active_provider_id="test-provider",
        ),
    )
    return settings


@pytest.fixture()
def fake_model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    model = FakeModel()
    monkeypatch.setattr(model_client, "stream_completion", model.stream)
    return model


def _approved_chapter(
    client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_chapter_one(client)


def _docx_texts(path: Path) -> list[str]:
    document = Document(BytesIO(path.read_bytes()))
    return [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]


# -- manuscript -----------------------------------------------------------------


def test_manuscript_keeps_only_approved_chapters_in_order(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel, launch_folder: Path
) -> None:
    _approved_chapter(app_client, configured, fake_model)

    overview = app_client.get("/api/workflows/publishing").json()
    assert overview["chapter_count"] == 1
    assert overview["chapters"][0]["chapter_number"] == 1

    created = app_client.post("/api/manuscript", json={"format": "docx"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["format"] == "docx"
    assert body["chapters"] == 1
    assert body["file"].startswith("Manuscript/exports/the-lighthouse-")
    assert body["file"].endswith(".docx")
    path = launch_folder / body["file"]
    assert path.is_file()

    texts = _docx_texts(path)
    assert any("The Lighthouse" in text for text in texts)
    assert "Contents" in texts
    assert any("Chapter 1" in text for text in texts)
    assert any("Mara climbed to the lamp" in text for text in texts)

    listed = app_client.get("/api/workflows/publishing").json()["exports"]
    assert len(listed) == 1
    assert listed[0]["job_id"] == body["job_id"]
    assert listed[0]["file"] == body["file"]

    downloaded = app_client.get(f"/api/manuscript/exports/{body['job_id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == path.read_bytes()


def test_manuscript_markdown_and_text_hold_the_chapter(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel, launch_folder: Path
) -> None:
    _approved_chapter(app_client, configured, fake_model)

    markdown = app_client.post("/api/manuscript", json={"format": "markdown"}).json()
    text = app_client.post("/api/manuscript", json={"format": "txt"}).json()

    assert markdown["file"].endswith(".md")
    assert text["file"].endswith(".txt")
    markdown_text = (launch_folder / markdown["file"]).read_text(encoding="utf-8")
    assert "Mara climbed to the lamp" in markdown_text
    assert "Chapter 1" in (launch_folder / text["file"]).read_text(encoding="utf-8")


def test_manuscript_without_approved_chapters_fails_cleanly(app_client: TestClient) -> None:
    overview = app_client.get("/api/manuscript").json()
    assert overview["chapter_count"] == 0

    created = app_client.post("/api/manuscript", json={"format": "docx"})
    assert created.status_code == 400
    assert "approved chapter" in created.json()["error"]["message"].lower()


def test_unknown_manuscript_export_is_reported(app_client: TestClient) -> None:
    response = app_client.get("/api/manuscript/exports/nope/download")
    assert response.status_code == 404


# -- whole-novel review ----------------------------------------------------------


def test_publishing_role_is_available() -> None:
    role = get_role("publishing")
    assert role is not None
    assert role.available is True
    assert role.phase == 12


def test_whole_novel_review_needs_an_approved_chapter(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    response = app_client.post("/api/workflows/publishing/start")
    assert response.status_code == 409
    assert "approved chapter" in response.json()["error"]["message"].lower()


def test_whole_novel_review_runs_and_stores_only_on_approval(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    _approved_chapter(app_client, configured, fake_model)

    started = app_client.post("/api/workflows/publishing/start")
    assert started.status_code == 201, started.text
    run_id = started.json()["run_id"]

    ready = waiting_at(app_client, run_id, "approval")
    assert ready["workflow_type"] == "publishing"
    assert step(ready, "whole_novel_review")["status"] == "done"
    assert "Verdict: Needs work" in (step(ready, "whole_novel_review")["output"] or "")

    # The built-in context step read the finished novel, not a model answer.
    report_path = launch_folder / "Reports/whole_novel_review.md"
    assert not report_path.exists()

    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["publishing_counts"] == {"chapters": 1, "findings": 2}

    assert report_path.is_file()
    report = report_path.read_text(encoding="utf-8")
    assert "Whole-novel review" in report
    assert "Pacing" in report

    # Approval never rewrites the approved chapter text.
    overview = app_client.get("/api/workflows/chapter").json()
    assert overview["chapters"][0]["approved_content"] is not None
    assert "Mara climbed" in overview["chapters"][0]["approved_content"]


def test_whole_novel_review_revise_writes_no_report(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    _approved_chapter(app_client, configured, fake_model)
    started = app_client.post("/api/workflows/publishing/start")
    run_id = started.json()["run_id"]
    waiting_at(app_client, run_id, "approval")

    revised = app_client.post(
        f"/api/workflows/runs/{run_id}/revise",
        json={"note": "Name pacing before dialogue."},
    )
    assert revised.status_code == 200, revised.text
    assert not (launch_folder / "Reports/whole_novel_review.md").exists()

    app_client.post(f"/api/workflows/runs/{run_id}/cancel")
    assert not (launch_folder / "Reports/whole_novel_review.md").exists()
