"""Tests for the creative development workflow and its stored checkpoints."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from app.context import AppRuntime, launch_folder_for
from app.core.config import AppSettings
from app.database.models import WorkflowRun, WorkflowStep
from app.database.session import session_scope
from app.main import create_app
from app.models import client as model_client
from app.models import profiles
from fastapi.testclient import TestClient

IDEA = (
    "A lighthouse keeper on a remote island finds a diary that describes a murder "
    "which has not happened yet."
)

BRAINSTORM = (
    "## Option 1: The keeper's diary\n"
    "The keeper must prevent a murder she is told about in advance, but every attempt "
    "brings the murder closer.\n\n"
    "## Option 2: The last light\n"
    "The diary belongs to the victim, and the keeper is the only suspect.\n\n"
    "## Option 3: The mainland\n"
    "The keeper is not the protagonist at all; a detective reads the diary years later."
)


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
    with TestClient(application) as test_client:
        test_client.post("/api/project/initialise", json={"name": "The Lighthouse"})
        yield test_client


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


class FakeModel:
    """Answers each workflow step with text that matches its task."""

    def __init__(self) -> None:
        self.prompts: list[list[dict[str, str]]] = []
        self.concept_calls = 0
        self.fail_first_concept = False
        self.block_first_concept = False

    async def stream(
        self,
        profile: profiles.Profile,
        messages: list[dict[str, str]],
        reported: model_client.StreamUsage | None = None,
    ) -> AsyncIterator[str]:
        self.prompts.append(messages)
        text = messages[-1]["content"]
        if "propose four clearly different directions" in text:
            answer = BRAINSTORM
        elif "develop the chosen direction" in text:
            self.concept_calls += 1
            if self.block_first_concept and self.concept_calls == 1:
                await asyncio.sleep(60)
            if self.fail_first_concept and self.concept_calls == 1:
                raise model_client.ProviderError(
                    "The AI service has reached its usage limit. Try again later."
                )
            answer = (
                f"# The Last Light\n\nLogline: A keeper must stop a murder she read about.\n\n"
                f"Version {self.concept_calls} of the concept."
            )
        elif "independent creative critic" in text:
            answer = "1. High — The keeper's motive is thin.\n2. Medium — The island feels empty."
        else:
            answer = "Premise strength: 4/5. Verdict: Ready to develop."
        for piece in answer.split(" "):
            yield piece + " "
        if reported is not None:
            reported.prompt_tokens = 100
            reported.completion_tokens = 20


@pytest.fixture()
def fake_model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    model = FakeModel()
    monkeypatch.setattr(model_client, "stream_completion", model.stream)
    return model


def wait_for(client: TestClient, run_id: str, predicate, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/workflows/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if predicate(last):
            return last
        time.sleep(0.05)
    raise AssertionError(f"The run did not reach the wanted state: {last}")


def waiting_at(client: TestClient, run_id: str, step: str) -> dict:
    return wait_for(
        client,
        run_id,
        lambda run: run["status"] == "waiting_author" and run["current_step"] == step,
    )


def start(client: TestClient, idea: str = IDEA) -> dict:
    response = client.post("/api/workflows/creative/start", json={"idea": idea, "genre": "Mystery"})
    assert response.status_code == 201, response.text
    return response.json()


def start_and_pause(client: TestClient) -> dict:
    run = start(client)
    return waiting_at(client, run["run_id"], "brainstorm")


def to_approval(client: TestClient) -> dict:
    run = start_and_pause(client)
    chosen = client.post(
        f"/api/workflows/runs/{run['run_id']}/choose",
        json={"direction": "Option 2: The last light", "note": ""},
    )
    assert chosen.status_code == 200, chosen.text
    return waiting_at(client, run["run_id"], "approval")


def step(run: dict, key: str) -> dict:
    return next(item for item in run["steps"] if item["step_key"] == key)


def test_a_run_needs_a_usable_model(app_client: TestClient) -> None:
    response = app_client.post("/api/workflows/creative/start", json={"idea": IDEA})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "workflow_no_model"
    assert "model" in response.json()["error"]["message"].lower()


def test_a_run_needs_a_real_idea(app_client: TestClient, configured: AppSettings) -> None:
    response = app_client.post("/api/workflows/creative/start", json={"idea": "Too short"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "workflow_input_invalid"


def test_the_workflow_pauses_after_brainstorming(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    run = start_and_pause(app_client)

    assert run["status"] == "waiting_author"
    assert "Option 2" in step(run, "brainstorm")["output"]
    assert step(run, "concept")["status"] == "pending"
    assert step(run, "concept")["output"] is None
    # Only the brainstorming prompt was sent: no concept work before the choice.
    assert len(fake_model.prompts) == 1


def test_choosing_a_direction_writes_the_concept_and_pauses_for_approval(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    run = to_approval(app_client)

    assert run["direction"] == "Option 2: The last light"
    for key in ("concept", "critique", "validation"):
        assert step(run, key)["status"] == "done", key
        assert step(run, key)["output"]
    assert "The Last Light" in step(run, "concept")["output"]
    assert step(run, "approval")["status"] == "pending"
    # Overview still has no approved concept.
    assert app_client.get("/api/workflows/creative").json()["concept"] is None


def test_only_approval_stores_the_concept(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    run = to_approval(app_client)

    approved = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/approve",
        json={"title": "The Last Light", "logline": "A keeper must stop a murder she read about."},
    )

    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    overview = app_client.get("/api/workflows/creative").json()
    assert overview["concept"]["title"] == "The Last Light"
    assert overview["concept"]["status"] == "approved"
    assert overview["concept"]["genre"] == "Mystery"
    assert "Version 1" in overview["concept"]["summary"]


def test_asking_for_changes_writes_the_concept_again(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    run = to_approval(app_client)

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Make the keeper the suspect."},
    )
    assert revised.status_code == 200, revised.text
    after = waiting_at(app_client, run["run_id"], "approval")

    assert after["revisions"] == ["Make the keeper the suspect."]
    assert "Version 2" in step(after, "concept")["output"]
    assert fake_model.concept_calls == 2


def test_a_second_run_cannot_start_while_one_is_open(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    start_and_pause(app_client)

    response = app_client.post("/api/workflows/creative/start", json={"idea": IDEA})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "workflow_state_invalid"


def test_a_failed_step_keeps_the_work_and_can_be_retried(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    fake_model.fail_first_concept = True
    run = start_and_pause(app_client)

    app_client.post(
        f"/api/workflows/runs/{run['run_id']}/choose",
        json={"direction": "Option 2: The last light"},
    )
    failed = wait_for(app_client, run["run_id"], lambda item: item["status"] == "failed")

    assert "usage limit" in failed["problem"]
    assert step(failed, "concept")["status"] == "failed"
    assert step(failed, "brainstorm")["output"]

    retried = app_client.post(f"/api/workflows/runs/{run['run_id']}/retry")
    assert retried.status_code == 200, retried.text
    after = waiting_at(app_client, run["run_id"], "approval")
    assert step(after, "concept")["status"] == "done"


def test_a_stored_run_can_be_resumed_after_an_interruption(
    app_client: TestClient,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: FakeModel,
) -> None:
    run = start_and_pause(app_client)
    # Simulate a process that stopped in the middle of the concept step.
    with session_scope(launch_folder) as session:
        stored_run = session.get(WorkflowRun, run["run_id"])
        assert stored_run is not None
        stored_run.status = "running"
        stored_run.current_step = "concept"
        session.add(stored_run)
        concept = session.get(WorkflowStep, _step_id(launch_folder, run["run_id"], "concept"))
        assert concept is not None
        concept.status = "running"
        session.add(concept)

    resumed = app_client.post(f"/api/workflows/runs/{run['run_id']}/retry")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["active"] is True
    waiting_at(app_client, run["run_id"], "approval")


def _step_id(root: Path, run_id: str, key: str) -> str:
    with session_scope(root) as session:
        rows = session.query(WorkflowStep).filter(WorkflowStep.run_id == run_id).all()
    return next(row.step_id for row in rows if row.step_key == key)


def test_cancelling_keeps_the_steps_that_are_stored(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    run = start_and_pause(app_client)

    cancelled = app_client.post(f"/api/workflows/runs/{run['run_id']}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert "Option 1" in step(cancelled.json(), "brainstorm")["output"]
    # A cancelled run does not block a new one.
    assert app_client.post("/api/workflows/creative/start", json={"idea": IDEA}).status_code == 201


def test_stopping_a_running_step_marks_it_stopped_and_retry_continues(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    fake_model.block_first_concept = True
    run = start_and_pause(app_client)
    chosen = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/choose",
        json={"direction": "Option 2: The last light"},
    )
    assert chosen.status_code == 200, chosen.text
    wait_for(
        app_client,
        run["run_id"],
        lambda item: step(item, "concept")["status"] == "running",
    )

    cancelled = app_client.post(f"/api/workflows/runs/{run['run_id']}/cancel")

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert step(cancelled.json(), "concept")["status"] == "stopped"
    assert step(cancelled.json(), "brainstorm")["output"]

    retried = app_client.post(f"/api/workflows/runs/{run['run_id']}/retry")
    assert retried.status_code == 200, retried.text
    after = waiting_at(app_client, run["run_id"], "approval")
    assert step(after, "concept")["status"] == "done"
    assert "Version 2" in step(after, "concept")["output"]


def test_an_unknown_run_is_not_found(app_client: TestClient) -> None:
    response = app_client.get("/api/workflows/runs/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "workflow_not_found"


def test_the_workflow_tasks_can_use_their_own_model(client: TestClient) -> None:
    roles = {role["role_id"]: role for role in client.get("/api/models").json()["roles"]}

    assert roles["brainstorming"]["available"] is True
    assert roles["concept"]["available"] is True
    assert roles["critique"]["available"] is True
    assert roles["validation"]["available"] is True
    assert roles["writing"]["available"] is False
