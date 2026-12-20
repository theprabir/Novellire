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
        self.fail_part2_remaining = 0
        self.part1_calls = 0
        self.part2_calls = 0
        self.extension_calls = 0
        self.trim_calls = 0
        self.repair_calls = 0
        self.draft_prefix = ""
        self.memory_event_title = "The diary is found"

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
        elif "plan the research this novel needs" in text:
            answer = (
                "## Topics\n- Lighthouse watches and fog signals: "
                "verify procedures."
            )
        elif "write the research dossier" in text:
            answer = (
                "## Lighthouse watches\nThe keeper works night watches. "
                "Still to check: fog signal timing."
            )
        elif "develop the Story Bible characters" in text:
            answer = (
                "## Character: Mara Ellison\nRole: Protagonist\nAge: 34\n"
                "Appearance: Tall, weathered hands\nPersonality: Stubborn\n"
                "Background: Former mainland clerk\nMotivations: Prevent the murder\n"
                "Goals: Keep the light\nFears: Being blamed\nSecrets: Reads the diary nightly\n"
                "Speech patterns: Short sentences\nBehaviour: Rituals at dusk\n"
                "Arc: Trusts others\n\n"
                "## Character: Tomas Reed\nRole: Antagonist\nAge: 51\n"
                "Appearance: Grey beard\nPersonality: Patient\nBackground: Island ferryman\n"
                "Motivations: Silence\nGoals: Remove the keeper\nFears: The diary\nSecrets: None\n"
                "Speech patterns: Soft\nBehaviour: Watches the light\nArc: Exposed"
            )
        elif "build the Story Bible world" in text:
            answer = (
                "## Location: Blackrock Island\nDescription: A rocky island with one lighthouse.\n"
                "Type: Island\n\n## Rule: The diary rule\nCategory: Mystery\n"
                "Description: The diary describes murders before they happen."
            )
        elif "describe the relationships between" in text:
            answer = (
                "## Relationship: Mara Ellison and Tomas Reed\nType: Suspicion\n"
                "Status: Current\nDescription: Mara suspects Tomas of knowing about the diary."
            )
        elif "write the story timeline" in text:
            answer = (
                "## Timeline: The diary is found\nDate: Year 1, spring\n"
                "Description: Mara finds the diary in the lamp room."
            )
        elif "one-page overview of this Story Bible" in text:
            answer = (
                "The Last Light follows Mara on Blackrock Island. "
                "Open questions: who wrote the diary?"
            )
        elif "write the master plot for this novel" in text:
            answer = (
                "## Plot point: The diary is found\n"
                "Act: 1\nSequence: 1\nChapter: 1\nType: inciting\n"
                "Characters: Mara Ellison\n"
                "Description: Mara finds the diary in the lamp room.\n\n"
                "## Plot point: The murder is prevented\n"
                "Act: 3\nSequence: 2\nChapter: 9\nType: climax\n"
                "Characters: Mara Ellison, Tomas Reed\n"
                "Description: Mara stops the murder the diary described."
            )
        elif "write the mystery architecture" in text:
            answer = (
                "## Clue: The wet lamp room floor\n"
                "Description: The floor is wet before any fog.\n"
                "Introduced chapter: 1\nIntroduced scene: Lamp room\n"
                "Noticed by: Mara Ellison\nUnderstood by: Mara Ellison\n"
                "Actual significance: Someone entered before Mara.\n"
                "Initial interpretation: Condensation from the fog.\n"
                "Alternative interpretation: A hidden visitor.\n"
                "Red herring: no\nResolved chapter: 9"
            )
        elif "write the planned story timeline" in text:
            answer = (
                "## Timeline: The diary is found\n"
                "Date: Year 1, spring\nDuration: One night\n"
                "Location: Lamp room\nChapter: 1\nCharacters: Mara Ellison\n"
                "Description: Mara finds the diary."
            )
        elif "write the character arcs for this plot" in text:
            answer = (
                "## Arc: Mara Ellison\n"
                "Start: Keeps the light alone.\n"
                "Turns: She trusts Tomas Reed.\n"
                "End: She shares the watch."
            )
        elif "write the chapter outlines for the whole novel" in text:
            answer = (
                "## Chapter: 1\n"
                "Title: The lamp room\n"
                "Purpose: Open on Blackrock Island.\n"
                "Opening: Mara climbs to the lamp room.\n"
                "Conflict: The diary predicts a murder.\n"
                "Scenes: 1. Mara finds the diary | 2. She reads the first entry\n"
                "Characters: Mara Ellison\n"
                "Objectives: Mara Ellison: understand the diary\n"
                "Clues introduced: The wet lamp room floor\n"
                "Clues reinforced: \n"
                "Emotion: Unease\n"
                "Hook: The entry names a date.\n"
                "Transition: Mara locks the lamp room.\n\n"
                "## Chapter: 9\n"
                "Title: The prevented murder\n"
                "Purpose: Reach the climax.\n"
                "Opening: The fog closes in.\n"
                "Conflict: Mara must stop the murder.\n"
                "Scenes: 1. Mara waits in the lamp room | 2. Tomas Reed is exposed\n"
                "Characters: Mara Ellison, Tomas Reed\n"
                "Objectives: Mara Ellison: prevent the murder\n"
                "Clues introduced: \n"
                "Clues reinforced: The wet lamp room floor\n"
                "Emotion: Resolve\n"
                "Hook: The diary gains a new entry.\n"
                "Transition: Dawn over Blackrock Island."
            )
        elif "write the detailed outline for chapter" in text:
            nl = chr(10)
            answer = nl.join([
                "Title: The lamp room",
                "",
                "## Scene 1",
                "Location: Lamp room",
                "Time: Dawn",
                "Characters: Mara Ellison",
                "POV: Mara Ellison",
                "Target words: 2000",
                "Objective: Find the diary",
                "Conflict: The entry names a murder",
                "New information: The diary is real",
                "Outcome: Mara reads the entry",
                "Transition: She reads the entry a second time",
                "",
                "## Scene 2",
                "Location: Lamp room",
                "Time: Later that dawn",
                "Characters: Mara Ellison",
                "POV: Mara Ellison",
                "Target words: 2000",
                "Objective: Understand the entry",
                "Conflict: The entry names a date",
                "New information: The murder has not happened yet",
                "Outcome: Mara locks the lamp room",
                "Transition: She goes down to the kitchen",
            ])
        elif "write part 1 of 2 of the draft of chapter" in text.lower():
            self.part1_calls += 1
            if "Make the entry colder" in text:
                answer = (
                    "# Chapter 1: The lamp room\n\n"
                    "Wind pressed at the glass. Mara climbed at dawn instead."
                )
            else:
                answer = (
                    "# Chapter 1: The lamp room\n\n"
                    + self.draft_prefix
                    + "Mara climbed to the lamp room before dawn and opened the diary."
                )
        elif "write part 2 of 2 of the draft of chapter" in text.lower():
            self.part2_calls += 1
            if self.fail_part2_remaining > 0:
                self.fail_part2_remaining -= 1
                raise model_client.ProviderError(
                    "The AI service stopped before part 2 finished. Try again later."
                )
            if "Make the entry colder" in text:
                answer = "Mara read the entry once as dawn broke."
            else:
                answer = "She read the entry twice.\n\nWord count check: about 4,500 words."
        elif (
            "write only new prose that continues from its final sentence"
            in text.lower()
        ):
            self.extension_calls += 1
            answer = (
                "She counted the wet boards and listened to the fog against the glass. "
                "The diary lay open in her hands."
            )
        elif "tighten the chapter draft above" in text.lower():
            self.trim_calls += 1
            answer = "Mara climbed into the lamp room."
        elif "repair the chapter draft above" in text.lower():
            self.repair_calls += 1
            answer = "Mara climbed to the lamp room before dawn and opened the diary."
        elif "write the complete draft of chapter" in text:
            if "Make the entry colder" in text:
                answer = "Wind pressed at the glass. Mara climbed at dawn instead."
            elif "Expand the previous draft below" in text:
                answer = (
                    "Mara climbed to the lamp room before dawn and opened the diary. "
                    "She read the entry twice."
                )
            else:
                answer = "Mara climbed to the lamp room before dawn and opened the diary."
        elif "audit this chapter against the approved master plot" in text:
            answer = (
                "1. Medium \u2014 Pacing: The entry arrives late.\n"
                "Verdict: Needs work\n\nWhat already works:\n- The hook holds."
            )
        elif "audit this chapter for continuity" in text:
            answer = (
                "1. High \u2014 Facts: Mara reads the entry twice.\n"
                "Verdict: Needs work\n\nWhat already works:\n- Names agree."
            )
        elif (
            "audit this chapter for mystery fairness" in text
            or "audit this chapter for character" in text
            or "audit this chapter for style" in text
        ):
            answer = "No problems found."
        elif "recheck this repaired chapter" in text:
            if "Second repair text." in text:
                answer = "1. Still open: pacing\nVerdict: Needs work"
            else:
                answer = "1. Fixed\nVerdict: Ready"
        elif "update the story memory for chapter" in text:
            answer = (
                "## Summary\nMara finds the diary and learns someone entered.\n\n"
                "## Fact: Mara Ellison\nPredicate: found\nObject: the diary\n"
                "Category: event\n\n"
                "## Knowledge: Mara Ellison\nType: knows\n"
                "Fact: The diary describes murders.\n\n"
                "## Knowledge: Reader\nType: knows\n"
                "Fact: Mara found a diary that says a murder will come.\n\n"
                f"## Event: {self.memory_event_title}\nDate: Year 1, spring\n"
                "Duration: One night\nLocation: Lamp room\n"
                "Characters: Mara Ellison; Tomas Reed (ferryman, asleep)\n"
                "Description: Mara finds the diary in the lamp room.\n\n"
                "## Thread: Who wrote the diary\nStatus: open\n"
                "Detail: The author is unknown.\n\n"
                "## Clue update: The wet lamp room floor\n"
                "Action: advanced\nDetail: Mara noticed the wet floor."
            )
        elif "proofread this chapter" in text:
            if "dawn instead" in text:
                answer = "Wind pressed at the glass. Mara climbed at dawn instead."
            elif "Second repair text." in text:
                answer = "Second repair text, proofread."
            else:
                answer = "Mara finds the diary wet on the desk."
        elif "repair this chapter" in text:
            if "Make the entry colder" in text:
                answer = "Wind pressed at the glass. Mara climbs at dawn instead."
            elif "Still open:" in text:
                answer = "Second repair text."
            else:
                answer = "Mara finds the diary wet on the desk."
        elif "validate this plot plan" in text:
            answer = (
                "1. Medium — Chapter 1 carries two clues.\n"
                "Verdict: Ready to write.\n\nWhat already works:\n- The clue resolves."
            )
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
    assert roles["research"]["available"] is True
    assert roles["plot"]["available"] is True
    assert roles["writing"]["available"] is True  # chapter writing is Phase 9


def approve_concept(client: TestClient) -> dict:
    run = to_approval(client)
    approved = client.post(
        f"/api/workflows/runs/{run['run_id']}/approve",
        json={"title": "The Last Light", "logline": "A keeper must stop a murder she read about."},
    )
    assert approved.status_code == 200, approved.text
    return approved.json()


def start_bible(client: TestClient) -> dict:
    response = client.post("/api/workflows/bible/start")
    assert response.status_code == 201, response.text
    return response.json()


def test_bible_needs_an_approved_concept(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    response = app_client.post("/api/workflows/bible/start")

    assert response.status_code == 409
    assert "concept" in response.json()["error"]["message"].lower()


def test_bible_pauses_for_research_then_approval_stores_canon(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_concept(app_client)
    run = start_bible(app_client)
    waiting = waiting_at(app_client, run["run_id"], "scenario")

    assert waiting["workflow_type"] == "research_and_story_bible"
    assert waiting["status"] == "waiting_author"
    assert waiting.get("waiting_for") == "research"
    assert step(waiting, "dossier")["status"] == "pending"

    source = app_client.post(
        "/api/workflows/research/sources",
        json={
            "title": "Island lighthouse records",
            "url": "https://example.test/lights",
            "source_type": "web",
            "reliability": "high",
            "notes": "Watch routines.",
        },
    )
    assert source.status_code == 201, source.text
    note = app_client.post(
        "/api/workflows/research/notes",
        json={
            "run_id": run["run_id"],
            "source_id": source.json()["source_id"],
            "topic": "Fog signals",
            "content": "Signals sound during fog at regular intervals.",
        },
    )
    assert note.status_code == 201, note.text

    research = app_client.get("/api/workflows/research")
    assert research.status_code == 200, research.text
    assert research.json()["sources"][0]["title"] == "Island lighthouse records"
    assert research.json()["notes"][0]["topic"] == "Fog signals"

    continued = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/continue-bible", json={"note": ""}
    )
    assert continued.status_code == 200, continued.text
    ready = waiting_at(app_client, run["run_id"], "approval")

    bible_steps = (
        "scenario", "dossier", "characters", "world", "relationships",
        "timeline", "overview",
    )
    for key in bible_steps:
        assert step(ready, key)["status"] == "done", key
        assert step(ready, key)["output"], key
    dossier_text = " ".join(
        message["content"]
        for prompt in fake_model.prompts
        for message in prompt
        if "research dossier" in message["content"].lower()
    )
    assert "Fog signals" in dossier_text

    approved = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/approve", json={}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["bible_id"]

    overview = app_client.get("/api/workflows/bible").json()
    bible = overview["bible"]
    assert bible["title"] == "The Last Light"
    assert bible["characters"][0]["name"] == "Mara Ellison"
    assert bible["world"]["locations"][0]["name"] == "Blackrock Island"
    assert bible["world"]["rules"][0]["name"] == "The diary rule"
    assert bible["relationships"][0]["type"] == "Suspicion"
    assert bible["timeline"][0]["title"] == "The diary is found"

    assert (launch_folder / "StoryBible" / "characters" / "mara-ellison.md").is_file()
    assert (launch_folder / "StoryBible" / "research" / "dossier.md").is_file()
    assert (launch_folder / "StoryBible" / "timeline.md").is_file()


def test_bible_revise_rewrites_after_the_plan(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_concept(app_client)
    run = start_bible(app_client)
    waiting_at(app_client, run["run_id"], "scenario")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/continue-bible", json={})
    waiting_at(app_client, run["run_id"], "approval")
    prompts_before = len(fake_model.prompts)

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise", json={"note": "Make Mara younger."}
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "approval")

    assert ready["revisions"] == ["Make Mara younger."]
    assert len(fake_model.prompts) > prompts_before
    assert app_client.get("/api/workflows/bible").json()["bible"] is None


def test_bible_rerun_uses_the_newest_approved_concept(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_bible(app_client)
    first = app_client.get("/api/workflows/bible").json()
    assert first["bible"]["title"] == "The Last Light"
    assert first["concept_changed"] is False

    # The author changes the story idea in Creative development and approves a new concept.
    changed = app_client.post(
        "/api/workflows/creative/start",
        json={"idea": IDEA + " Add a second keeper on the island.", "genre": "Mystery"},
    )
    assert changed.status_code == 201, changed.text
    second_id = changed.json()["run_id"]
    waiting_at(app_client, second_id, "brainstorm")
    app_client.post(
        f"/api/workflows/runs/{second_id}/choose",
        json={"direction": "Option 2: The last light", "note": ""},
    )
    waiting_at(app_client, second_id, "approval")
    app_client.post(
        f"/api/workflows/runs/{second_id}/approve",
        json={"title": "The Last Light Returns", "logline": "A new idea."},
    )

    changed_overview = app_client.get("/api/workflows/bible").json()
    assert changed_overview["concept_changed"] is True
    assert changed_overview["concept"]["title"] == "The Last Light Returns"
    # The old bible is still the approved one until a rerun is approved.
    assert changed_overview["bible"]["title"] == "The Last Light"

    prompts_before = len(fake_model.prompts)
    rerun = app_client.post(
        "/api/workflows/bible/start", json={"note": "Use the new concept only."}
    )
    assert rerun.status_code == 201, rerun.text
    run_id = rerun.json()["run_id"]
    assert rerun.json()["concept_id"]
    waiting_at(app_client, run_id, "scenario")
    scenario_text = fake_model.prompts[prompts_before][-1]["content"]
    assert "Version 2" in scenario_text
    assert "Use the new concept only." in scenario_text

    app_client.post(f"/api/workflows/runs/{run_id}/continue-bible", json={})
    waiting_at(app_client, run_id, "approval")
    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    final = app_client.get("/api/workflows/bible").json()
    assert final["bible"]["title"] == "The Last Light Returns"
    assert final["concept_changed"] is False


def approve_bible(client: TestClient) -> dict:
    approve_concept(client)
    run = start_bible(client)
    waiting_at(client, run["run_id"], "scenario")
    client.post(f"/api/workflows/runs/{run['run_id']}/continue-bible", json={})
    waiting_at(client, run["run_id"], "approval")
    approved = client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    return approved.json()


def start_plot(client: TestClient) -> dict:
    response = client.post("/api/workflows/plot/start")
    assert response.status_code == 201, response.text
    return response.json()


def test_plot_needs_an_approved_bible(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    response = app_client.post("/api/workflows/plot/start")

    assert response.status_code == 409
    assert "bible" in response.json()["error"]["message"].lower()


def test_plot_run_writes_every_section_then_approval_stores_the_plan(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_bible(app_client)
    run = start_plot(app_client)
    ready = waiting_at(app_client, run["run_id"], "approval")

    assert ready["workflow_type"] == "plot_architecture"
    assert ready["status"] == "waiting_author"
    for key in (
        "master_plot", "mystery", "plot_timeline", "arcs",
        "chapters", "plot_validation",
    ):
        assert step(ready, key)["status"] == "done", key
        assert step(ready, key)["output"], key
    # Nothing is canon before approval.
    assert app_client.get("/api/workflows/plot").json()["plot"] is None
    master_text = " ".join(
        message["content"]
        for prompt in fake_model.prompts
        for message in prompt
        if "write the master plot" in message["content"].lower()
    )
    assert "Mara Ellison" in master_text

    approved = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/approve", json={}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completed"
    assert approved.json()["plot_id"]

    overview = app_client.get("/api/workflows/plot").json()
    plan = overview["plot"]
    assert plan["title"] == "The Last Light"
    assert "## Plot point: The diary is found" in plan["master_plot"]
    assert plan["clues"][0]["label"] == "The wet lamp room floor"
    assert plan["clues"][0]["is_red_herring"] is False
    assert plan["timeline"][0]["title"] == "The diary is found"
    assert plan["arcs"][0]["name"] == "Mara Ellison"
    assert [c["chapter_number"] for c in plan["chapters"]] == [1, 9]
    assert plan["chapters"][0]["title"] == "The lamp room"
    assert "Ready to write" in plan["validation"]
    assert overview["bible"]["title"] == "The Last Light"

    assert (launch_folder / "Plot" / "master_plot.md").is_file()
    assert (launch_folder / "Plot" / "mystery.md").is_file()
    assert (launch_folder / "Plot" / "timeline.md").is_file()
    assert (launch_folder / "Plot" / "arcs.md").is_file()
    assert (launch_folder / "Plot" / "chapters" / "chapter_01.md").is_file()
    assert (launch_folder / "Plot" / "chapters" / "chapter_09.md").is_file()
    assert (launch_folder / "Plot" / "validation.md").is_file()



def test_plot_revise_rewrites_every_step(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_bible(app_client)
    run = start_plot(app_client)
    waiting_at(app_client, run["run_id"], "approval")
    prompts_before = len(fake_model.prompts)

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Give Mara a second turn."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "approval")

    assert ready["revisions"] == ["Give Mara a second turn."]
    assert len(fake_model.prompts) > prompts_before
    assert app_client.get("/api/workflows/plot").json()["plot"] is None


def test_plot_rerun_uses_the_newest_approved_bible(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_bible(app_client)
    first_run = start_plot(app_client)
    first_ready = waiting_at(app_client, first_run["run_id"], "approval")
    app_client.post(
        f"/api/workflows/runs/{first_run['run_id']}/approve", json={}
    )
    assert first_ready["status"] == "waiting_author"
    first_overview = app_client.get("/api/workflows/plot").json()
    first_bible_id = first_overview["bible"]["bible_id"]
    assert first_overview["bible_changed"] is False
    assert first_overview["plot"]["bible_id"] == first_bible_id

    # Rerun the Story Bible with the same concept, then approve the new bible.
    rerun_bible = start_bible(app_client)
    waiting_at(app_client, rerun_bible["run_id"], "scenario")
    app_client.post(
        f"/api/workflows/runs/{rerun_bible['run_id']}/continue-bible", json={}
    )
    waiting_at(app_client, rerun_bible["run_id"], "approval")
    app_client.post(
        f"/api/workflows/runs/{rerun_bible['run_id']}/approve", json={}
    )
    changed = app_client.get("/api/workflows/plot").json()
    assert changed["bible_changed"] is True
    old_plan_id = changed["plot"]["plan_id"]

    prompts_before = len(fake_model.prompts)
    rerun_plot = app_client.post(
        "/api/workflows/plot/start", json={"note": "Keep the same ending."}
    )
    assert rerun_plot.status_code == 201, rerun_plot.text
    plot_run_id = rerun_plot.json()["run_id"]
    ready = waiting_at(app_client, plot_run_id, "approval")
    master_text = fake_model.prompts[prompts_before][-1]["content"]
    assert "Keep the same ending." in master_text
    # The previous plan stays approved until the rerun is approved.
    assert app_client.get("/api/workflows/plot").json()["plot"]["plan_id"] == old_plan_id
    approved = app_client.post(
        f"/api/workflows/runs/{plot_run_id}/approve", json={}
    )
    assert approved.status_code == 200, approved.text
    final = app_client.get("/api/workflows/plot").json()
    assert final["plot"]["plan_id"] != old_plan_id
    assert final["bible"]["bible_id"] != first_bible_id
    assert final["plot"]["bible_id"] == final["bible"]["bible_id"]
    assert final["bible_changed"] is False
    assert ready["workflow_type"] == "plot_architecture"


def approve_plot(client: TestClient) -> dict:
    approve_bible(client)
    run = start_plot(client)
    waiting_at(client, run["run_id"], "approval")
    approved = client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    return approved.json()


def start_chapter(client: TestClient, number: int = 1, target: int | None = None) -> dict:
    body: dict = {"chapter_number": number}
    if target:
        body["word_count_target"] = target
    response = client.post("/api/workflows/chapter/start", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_chapter_needs_an_approved_plan(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    response = app_client.post("/api/workflows/chapter/start", json={"chapter_number": 1})

    assert response.status_code == 409
    assert "plot" in response.json()["error"]["message"].lower()


def test_chapter_run_outlines_approves_and_drafts(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)

    # The context step is built here, then the detailed outline is written.
    ready = waiting_at(app_client, run["run_id"], "outline_approval")
    assert ready["workflow_type"] == "chapter_production"
    assert ready["waiting_for"] == "outline"
    assert step(ready, "context")["status"] == "done"
    assert "Blackrock" in step(ready, "context")["output"] or "Mara" in step(
        ready, "context"
    )["output"]
    assert "Scene 1" in step(ready, "chapter_outline")["output"]
    assert step(ready, "chapter_draft")["status"] == "pending"
    # Nothing is a stored chapter text before the outline approval.
    assert app_client.get("/api/workflows/chapter").json()["chapters"][0][
        "approved_content"
    ] is None

    approved_outline = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/approve-outline"
    )
    assert approved_outline.status_code == 200, approved_outline.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert "Mara climbed" in step(ready, "chapter_draft")["output"]
    assert app_client.get("/api/workflows/chapter").json()["chapters"][0][
        "approved_content"
    ] is None

    approved = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "running"
    done = wait_for(
        app_client, run["run_id"], lambda item: item["status"] == "completed"
    )
    assert step(done, "memory_update")["status"] == "done"
    assert done["chapter_id"]
    assert done["chapter_number"] == 1

    chapters = app_client.get("/api/workflows/chapter").json()["chapters"]
    assert len(chapters) == 1
    chapter = chapters[0]
    assert chapter["status"] == "approved"
    assert chapter["is_approved"] is True
    assert "Mara climbed" in chapter["approved_content"]
    assert chapter["word_count"] > 0
    assert chapter["current_draft_version"] == 1
    assert chapter["drafts"][0]["version"] == 1
    assert chapter["drafts"][0]["is_approved"] is True

    base = launch_folder / "Chapters" / "Chapter_001"
    assert (base / "outline.md").is_file()
    assert (base / "draft_001.md").is_file()
    assert (base / "approved.md").is_file()
    assert "Mara climbed" in (base / "approved.md").read_text(encoding="utf-8")


def test_chapter_outline_can_be_revised_before_a_draft(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    prompts_before = len(fake_model.prompts)

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Open in the lamp room at dawn."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "outline_approval")

    assert ready["revisions"] == ["Open in the lamp room at dawn."]
    assert len(fake_model.prompts) > prompts_before
    assert app_client.get("/api/workflows/chapter").json()["chapters"][0][
        "approved_content"
    ] is None


def test_chapter_draft_can_be_revised_and_stores_a_new_version(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Make the entry colder."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert ready["revisions"] == ["Make the entry colder."]
    assert "dawn instead" in step(ready, "chapter_draft")["output"]

    approved = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    wait_for(
        app_client, run["run_id"], lambda item: item["status"] == "completed"
    )
    chapter = app_client.get("/api/workflows/chapter").json()["chapters"][0]
    assert chapter["current_draft_version"] == 1
    assert "dawn instead" in chapter["approved_content"]


def test_chapter_two_receives_chapter_one_in_its_context(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    wait_for(
        app_client, run["run_id"], lambda item: item["status"] == "completed"
    )

    second = start_chapter(app_client, 9)
    ready = waiting_at(app_client, second["run_id"], "outline_approval")
    context = step(ready, "context")["output"]
    assert "Previous approved chapter 1" in context
    assert "Mara climbed" in context


def test_latest_previous_chapter_is_not_cut_for_the_prompt() -> None:
    from app.database.models import Chapter as ChapterRow
    from app.workflows import engine, prompts

    long_text = "measurement " * 900
    old = ChapterRow(chapter_number=1, title="Old", approved_content=long_text)
    latest = ChapterRow(chapter_number=2, title="New", approved_content=long_text)

    old_block = engine._previous_chapter_block(old)
    latest_block = engine._previous_chapter_block(latest, latest=True)
    assert "ending only" in old_block
    assert len(old_block) < 6200
    assert "ending only" in latest_block
    assert len(latest_block) < 6200
    assert "measurement measurement" in latest_block

    draft_prompt = prompts.chapter_draft_messages(
        {"chapter_number": 3, "approved_outline": "## Scene 1\nLocation: <>"}
    )[1]["content"]
    assert "the approved detailed outline wins" in draft_prompt
    assert "do not repeat events it already shows" in draft_prompt
    memory_prompt = prompts.memory_update_messages(
        {"chapter_number": 3, "chapter_draft": "Some chapter text."}
    )[1]["content"]
    assert "Cover the whole chapter" in memory_prompt


def test_chapter_roles_are_available(client: TestClient) -> None:
    roles = {role["role_id"]: role for role in client.get("/api/models").json()["roles"]}

    assert roles["chapter_planning"]["available"] is True
    assert roles["writing"]["available"] is True


def approve_chapter_one(client: TestClient) -> None:
    approve_plot(client)
    run = start_chapter(client, 1)
    waiting_at(client, run["run_id"], "outline_approval")
    client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(client, run["run_id"], "approval")
    response = client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert response.status_code == 200, response.text
    wait_for(client, run["run_id"], lambda item: item["status"] == "completed")


def test_editorial_needs_an_approved_chapter(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    response = app_client.post(
        "/api/workflows/editorial/start", json={"chapter_number": 1}
    )

    assert response.status_code == 409
    assert "chapter" in response.json()["error"]["message"].lower()


def test_editorial_run_audits_repairs_and_approves(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_chapter_one(app_client)
    response = app_client.post(
        "/api/workflows/editorial/start", json={"chapter_number": 1}
    )
    assert response.status_code == 201, response.text
    run_id = response.json()["run_id"]

    ready = waiting_at(app_client, run_id, "approval")
    assert ready["workflow_type"] == "editorial_review"
    assert ready["waiting_for"] is None
    assert step(ready, "audit_plot")["status"] == "done"
    assert "Pacing" in step(ready, "audit_plot")["output"]
    assert "Facts" in step(ready, "audit_continuity")["output"]
    assert step(ready, "repair")["status"] == "done"
    assert step(ready, "recheck")["status"] == "done"
    assert step(ready, "proofreading")["status"] == "done"
    assert step(ready, "memory_update")["status"] == "pending"
    # The first recheck said Ready, so the second repair cycle is skipped.
    assert step(ready, "repair2")["status"] == "skipped"
    assert step(ready, "repair2")["output"] is None
    assert step(ready, "recheck2")["status"] == "skipped"
    # The approved chapter is unchanged until the editorial approval.
    chapter = app_client.get("/api/workflows/chapter").json()["chapters"][0]
    assert "Mara climbed" in chapter["approved_content"]
    assert app_client.get("/api/workflows/editorial").json()["audits"] == []

    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "running"
    done = wait_for(app_client, run_id, lambda item: item["status"] == "completed")
    assert done["chapter_number"] == 1
    assert step(done, "memory_update")["status"] == "done"

    overview = app_client.get("/api/workflows/editorial").json()
    audits = overview["audits"]
    assert len(audits) == 2
    assert audits[0]["audit_type"] == "plot"
    assert audits[0]["severity"] == "medium"
    assert audits[0]["category"] == "Pacing"
    assert audits[1]["audit_type"] == "continuity"
    assert audits[1]["severity"] == "high"

    chapter = overview["chapters"][0]
    assert chapter["is_approved"] is True
    assert chapter["current_draft_version"] == 2
    assert "finds the diary wet" in chapter["approved_content"]

    base = launch_folder / "Chapters" / "Chapter_001"
    assert (base / "audits.md").is_file()
    assert "Pacing" in (base / "audits.md").read_text(encoding="utf-8")
    assert "finds the diary wet" in (base / "approved.md").read_text(encoding="utf-8")
    # Editorial approval must not erase the outline saved by chapter production.
    assert "Scene 1" in (base / "outline.md").read_text(encoding="utf-8")


def test_editorial_reapproval_updates_chapter_event_without_a_duplicate(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_chapter_one(app_client)
    before = app_client.get("/api/workflows/memory").json()["events"]
    assert len(before) == 1
    first_event_id = before[0]["event_id"]

    response = app_client.post(
        "/api/workflows/editorial/start", json={"chapter_number": 1}
    )
    run_id = response.json()["run_id"]
    waiting_at(app_client, run_id, "approval")
    fake_model.memory_event_title = "The diary is opened at dawn"
    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    wait_for(app_client, run_id, lambda item: item["status"] == "completed")

    events = app_client.get("/api/workflows/memory").json()["events"]
    chapter_events = [row for row in events if row["source_chapter"] == 1]
    assert len(chapter_events) == 1
    assert chapter_events[0]["event_id"] == first_event_id
    assert chapter_events[0]["title"] == "The diary is opened at dawn"


def test_editorial_can_be_revised_at_approval(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_chapter_one(app_client)
    response = app_client.post(
        "/api/workflows/editorial/start", json={"chapter_number": 1}
    )
    run_id = response.json()["run_id"]
    waiting_at(app_client, run_id, "approval")

    revised = app_client.post(
        f"/api/workflows/runs/{run_id}/revise",
        json={"note": "Make the entry colder."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run_id, "approval")
    assert ready["revisions"] == ["Make the entry colder."]
    assert "dawn instead" in step(ready, "proofreading")["output"]

    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    wait_for(app_client, run_id, lambda item: item["status"] == "completed")
    chapter = app_client.get("/api/workflows/editorial").json()["chapters"][0]
    assert "dawn instead" in chapter["approved_content"]


def test_editorial_runs_second_repair_when_recheck_needs_work(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_chapter_one(app_client)
    response = app_client.post(
        "/api/workflows/editorial/start", json={"chapter_number": 1}
    )
    run_id = response.json()["run_id"]

    revised = app_client.post(
        f"/api/workflows/runs/{run_id}/revise",
        json={"note": "Still open: the pacing is slow."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run_id, "approval")

    assert step(ready, "repair")["status"] == "done"
    assert "Needs work" in step(ready, "recheck")["output"]
    assert step(ready, "repair2")["status"] == "done"
    assert "Second repair text" in step(ready, "repair2")["output"]
    assert step(ready, "recheck2")["status"] == "done"
    assert step(ready, "proofreading")["status"] == "done"
    assert "Second repair text, proofread." in step(ready, "proofreading")["output"]

    approved = app_client.post(f"/api/workflows/runs/{run_id}/approve", json={})
    assert approved.status_code == 200, approved.text
    wait_for(app_client, run_id, lambda item: item["status"] == "completed")
    chapter = app_client.get("/api/workflows/editorial").json()["chapters"][0]
    assert "Second repair text, proofread." in chapter["approved_content"]
    outline = (
        launch_folder / "Chapters" / "Chapter_001" / "outline.md"
    ).read_text(encoding="utf-8")
    assert "Scene 1" in outline


def test_memory_is_stored_only_after_chapter_approval(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert step(ready, "memory_update")["status"] == "pending"
    # The memory update has not been sent to the model before approval.
    assert not any(
        "update the story memory for chapter" in prompt[-1]["content"].lower()
        for prompt in fake_model.prompts
    )
    before = app_client.get("/api/workflows/memory").json()
    assert before["summaries"] == []
    assert before["facts"] == []
    # Clues stay active until an approved chapter records the payoff.
    assert before["clues"][0]["resolution_status"] == "active"

    approved = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "running"
    done = wait_for(
        app_client, run["run_id"], lambda item: item["status"] == "completed"
    )
    assert step(done, "memory_update")["status"] == "done"
    assert any(
        "update the story memory for chapter" in prompt[-1]["content"].lower()
        for prompt in fake_model.prompts
    )
    overview = app_client.get("/api/workflows/memory").json()
    assert overview["summaries"][0]["summary"].startswith("Mara finds the diary")
    assert any(
        row["subject"] == "Mara Ellison" and row["object"] == "the diary"
        for row in overview["facts"]
    )
    assert overview["knowledge"][0]["character"] == "Mara Ellison"
    assert overview["knowledge"][0]["fact"] == "The diary describes murders."
    reader = [row for row in overview["knowledge"] if row["character"] == "Reader"]
    assert reader and "diary" in reader[0]["fact"]
    # CharacterKnowledge rows do not show up again as "known by" facts.
    assert not any(row["predicate"] == "known by" for row in overview["facts"])
    assert overview["events"][0]["title"] == "The diary is found"
    assert overview["events"][0]["characters"] == [
        "Mara Ellison", "Tomas Reed (ferryman, asleep)"
    ]
    assert overview["threads"][0]["title"] == "Who wrote the diary"
    assert overview["threads"][0]["status"] == "open"
    clue = {row["description"]: row for row in overview["clues"]}[
        "The floor is wet before any fog."
    ]
    assert clue["introduced_chapter"] == 1
    assert clue["resolution_status"] == "active"
    assert clue["resolved_chapter"] is None
    assert overview["updates"][0]["chapter_number"] == 1
    assert overview["updates"][0]["counts"]["facts"] == 1
    assert overview["updates"][0]["counts"]["events"] == 1
    summary_file = launch_folder / "Chapters" / "Chapter_001" / "summary.md"
    assert "Mara finds the diary" in summary_file.read_text(encoding="utf-8")


def test_next_chapter_receives_stored_memory(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_chapter_one(app_client)
    second = start_chapter(app_client, 9)
    ready = waiting_at(app_client, second["run_id"], "outline_approval")
    context = step(ready, "context")["output"]
    assert "Story memory from approved chapters" in context
    assert "Mara finds the diary and learns someone entered." in context
    assert "Mara Ellison found the diary" in context
    assert "Who knows what" in context
    assert "The diary describes murders." in context
    assert "Reader (knows)" in context
    assert "known by" not in context
    assert "Who wrote the diary" in context
    assert "The floor is wet before any fog." in context


def test_revise_and_cancel_write_no_memory(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")
    app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Make the entry colder."},
    )
    waiting_at(app_client, run["run_id"], "approval")
    assert app_client.get("/api/workflows/memory").json()["facts"] == []
    assert not any(
        "update the story memory for chapter" in prompt[-1]["content"].lower()
        for prompt in fake_model.prompts
    )
    cancelled = app_client.post(f"/api/workflows/runs/{run['run_id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    overview = app_client.get("/api/workflows/memory").json()
    assert overview["summaries"] == []
    assert overview["updates"] == []
    assert overview["rejected_counts"]["cancelled_runs"] >= 1


def test_memory_impact_finds_stored_items(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_chapter_one(app_client)
    response = app_client.post(
        "/api/workflows/memory/impact", json={"query": "diary"}
    )
    assert response.status_code == 200, response.text
    found = response.json()["found"]
    kinds = {row["kind"] for row in found}
    assert "Fact" in kinds
    assert "Open question" in kinds
    assert response.json()["count"] >= 2

    missing = app_client.post(
        "/api/workflows/memory/impact", json={"query": "zzz-nothing"}
    )
    assert missing.json()["count"] == 0
    blank = app_client.post("/api/workflows/memory/impact", json={"query": " "})
    assert blank.status_code == 400


def test_memory_role_is_available(client: TestClient) -> None:
    roles = {role["role_id"]: role for role in client.get("/api/models").json()["roles"]}

    assert roles["memory"]["available"] is True


def test_editorial_roles_are_available(client: TestClient) -> None:
    roles = {role["role_id"]: role for role in client.get("/api/models").json()["roles"]}

    assert roles["continuity"]["available"] is True
    assert roles["character"]["available"] is True
    assert roles["style"]["available"] is True
    assert roles["proofreading"]["available"] is True


def save_limits(
    client: TestClient,
    *,
    min_words: int | None = None,
    max_words: int | None = None,
    min_chapters: int | None = None,
    max_chapters: int | None = None,
) -> None:
    response = client.put(
        "/api/project/settings",
        json={
            "min_word_count": min_words,
            "max_word_count": max_words,
            "min_chapter_count": min_chapters,
            "max_chapter_count": max_chapters,
        },
    )
    assert response.status_code == 200, response.text


def chapter_prompt(client_prompts: list[list[dict[str, str]]], needle: str) -> str:
    return next(
        prompt[-1]["content"]
        for prompt in client_prompts
        if needle in prompt[-1]["content"].lower()
    )


def test_exact_chapter_limits_are_passed_to_the_plot_and_enforced(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    save_limits(app_client, min_words=6000, max_words=8000, min_chapters=2, max_chapters=2)
    approve_bible(app_client)
    run = start_plot(app_client)
    waiting_at(app_client, run["run_id"], "approval")

    outlines = chapter_prompt(fake_model.prompts, "write the chapter outlines for the whole novel")
    assert "exactly 2 chapters" in outlines
    assert "Each chapter must be between 6,000 and 8,000 words long." in outlines
    master = chapter_prompt(fake_model.prompts, "write the master plot for this novel")
    assert "exactly 2 chapters" in master
    assert "Each chapter must be between 6,000 and 8,000 words long." in master

    approved = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    # A chapter outside the exact chapter plan cannot start.
    beyond = app_client.post("/api/workflows/chapter/start", json={"chapter_number": 3})
    assert beyond.status_code == 409
    assert "exactly 2 chapters" in beyond.json()["error"]["message"]

    # The word limits are per chapter, not divided across the chapter count.
    chapter_run = start_chapter(app_client, 1)
    waiting_at(app_client, chapter_run["run_id"], "outline_approval")
    outline = chapter_prompt(fake_model.prompts, "write the detailed outline for chapter")
    assert "between 6,000 and 8,000 words" in outline


def test_plot_chapter_count_must_match_the_author_range(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    save_limits(app_client, min_chapters=3, max_chapters=4)
    approve_bible(app_client)
    run = start_plot(app_client)
    waiting_at(app_client, run["run_id"], "approval")

    outlines = chapter_prompt(fake_model.prompts, "write the chapter outlines for the whole novel")
    assert "between 3 and 4 chapters" in outlines

    refused = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert refused.status_code == 409
    assert "2 chapter" in refused.json()["error"]["message"]
    assert app_client.get("/api/workflows/plot").json()["plot"] is None


def test_a_single_step_can_be_written_again_without_rerunning_the_stage(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")

    prompts_before = len(fake_model.prompts)
    response = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/steps/chapter_draft/regenerate"
    )
    assert response.status_code == 200, response.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert "Mara climbed" in step(ready, "chapter_draft")["output"]
    # Only the two draft parts ran. The memory update waits for approval.
    assert len(fake_model.prompts) - prompts_before == 2
    assert step(ready, "memory_update")["status"] == "pending"

    prompts_before = len(fake_model.prompts)
    refused = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/steps/memory_update/regenerate"
    )
    assert refused.status_code == 409
    assert len(fake_model.prompts) - prompts_before == 0


def test_previous_version_can_be_restored_after_a_change_request(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")
    original = step(ready, "chapter_draft")["output"]

    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Make the entry colder."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert ready["has_previous"] is True
    assert "dawn instead" in step(ready, "chapter_draft")["output"]

    restored = app_client.post(f"/api/workflows/runs/{run['run_id']}/restore")
    assert restored.status_code == 200, restored.text
    back = waiting_at(app_client, run["run_id"], "approval")
    assert step(back, "chapter_draft")["output"] == original
    assert back["has_previous"] is False


def test_repeated_change_notes_are_deduplicated(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    for _ in range(2):
        response = app_client.post(
            f"/api/workflows/runs/{run['run_id']}/revise",
            json={"note": "Open in the lamp room at dawn."},
        )
        assert response.status_code == 200, response.text
        ready = waiting_at(app_client, run["run_id"], "outline_approval")
    assert ready["revisions"] == ["Open in the lamp room at dawn."]


def chapter_part_prompts(prompts_list, part: int) -> list[str]:
    marker = f"write part {part} of 2 of the draft of chapter"
    return [
        prompt[-1]["content"]
        for prompt in prompts_list
        if marker in prompt[-1]["content"].lower()
    ]


def test_a_chapter_is_written_in_two_parts_and_cleaned_locally(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    save_limits(app_client, min_words=5, max_words=40)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")

    first = chapter_part_prompts(fake_model.prompts, 1)
    second = chapter_part_prompts(fake_model.prompts, 2)
    assert len(first) == 1
    assert len(second) == 1
    assert "scenes 1 to 1 of the approved outline" in first[0]
    assert "scenes 2 to 2 of the approved outline" in second[0]
    assert "Part 1 is already written" in second[0]
    assert "Mara climbed to the lamp room before dawn and opened the diary." in second[0]

    draft = step(ready, "chapter_draft")["output"]
    assert "# Chapter 1" not in draft
    assert "Word count check" not in draft
    assert draft == (
        "Mara climbed to the lamp room before dawn and opened the diary.\n\n"
        "She read the entry twice."
    )
    assert ready["local_checks"] == []
    assert step(ready, "memory_update")["status"] == "pending"


def test_part_one_is_saved_as_a_checkpoint_and_reused_on_retry(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    import json

    from app.database.models import WorkflowRun
    from app.database.session import session_scope

    save_limits(app_client, min_words=5, max_words=40)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    fake_model.fail_part2_remaining = 1
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    failed = wait_for(app_client, run["run_id"], lambda item: item["status"] == "failed")
    assert failed.get("problem")
    assert fake_model.part1_calls == 1
    assert fake_model.part2_calls == 1

    with session_scope(launch_folder) as session:
        stored_run = session.get(WorkflowRun, run["run_id"])
        assert stored_run is not None
        stored = json.loads(stored_run.input_data or "{}")
    assert "Mara climbed" in stored.get("draft_part_1", "")

    retried = app_client.post(f"/api/workflows/runs/{run['run_id']}/retry")
    assert retried.status_code == 200, retried.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    # Part 1 came from the checkpoint; only part 2 ran again.
    assert fake_model.part1_calls == 1
    assert fake_model.part2_calls == 2
    assert "She read the entry twice." in step(ready, "chapter_draft")["output"]


def test_a_short_chapter_draft_gets_one_extension_and_is_flagged(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    approve_plot(app_client)
    run = start_chapter(app_client, 1, target=5000)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")

    first = chapter_part_prompts(fake_model.prompts, 1)
    second = chapter_part_prompts(fake_model.prompts, 2)
    assert len(first) == 1
    assert len(second) == 1
    assert "hard minimum of 2,500 words" in first[0]
    extension_prompts = [
        prompt[-1]["content"]
        for prompt in fake_model.prompts
        if "write only new prose that continues from its final sentence"
        in prompt[-1]["content"].lower()
    ]
    # One extension per short part, then one final guard call: 3 at most.
    assert len(extension_prompts) == 3
    assert fake_model.extension_calls == 3
    assert "You must write at least" in extension_prompts[0]
    draft = step(ready, "chapter_draft")["output"]
    assert "She counted the wet boards" in draft
    assert step(ready, "memory_update")["status"] == "pending"
    assert ready["warning"] is not None
    assert "below the required minimum" in ready["warning"]
    assert "will not update story memory" in ready["warning"]
    checks_here = {item["check"] for item in ready["local_checks"]}
    assert "word_count" in checks_here

    approved = app_client.post(f"/api/workflows/runs/{run['run_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    done = wait_for(
        app_client, run["run_id"], lambda item: item["status"] == "completed"
    )
    assert step(done, "memory_update")["status"] == "skipped"
    memory_after = app_client.get("/api/workflows/memory").json()
    assert memory_after["summaries"] == []
    assert memory_after["updates"] == []


def test_part_length_checks_extend_short_parts_inside_the_range(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    # 40-80 words: each part floor is 20 words. The fake writes 11 and 5 words,
    # so both parts get one extension before the chapter is assembled.
    save_limits(app_client, min_words=40, max_words=80)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")

    first = chapter_part_prompts(fake_model.prompts, 1)[0]
    second = chapter_part_prompts(fake_model.prompts, 2)[0]
    assert "hard minimum of 20 words" in first
    assert "hard minimum of 20 words" in second
    assert fake_model.extension_calls == 2
    # Part 1 was extended before part 2 started, so part 2 saw the new ending.
    assert "She counted the wet boards" in second
    draft = step(ready, "chapter_draft")["output"]
    words = len(draft.split())
    assert 40 <= words <= 80
    assert "She counted the wet boards" in draft
    assert ready["warning"] is None
    assert all(item["check"] != "word_count" for item in ready["local_checks"])
    assert step(ready, "memory_update")["status"] == "pending"


def test_length_plan_follows_any_author_range() -> None:
    from app.workflows import checks, prompts

    plan = checks.chapter_length_plan(4000, 6000)
    parts = plan["parts"]
    assert plan["goal"] == 4700
    assert [part["floor"] for part in parts] == [2000, 2000]
    assert all(part["target"] >= part["floor"] for part in parts)
    assert 4000 <= sum(part["target"] for part in parts) <= 6000
    assert sum(part["floor"] for part in parts) == 4000

    small = checks.chapter_length_plan(1500, 2500)
    small_parts = small["parts"]
    assert small["goal"] == 1850
    assert sum(part["floor"] for part in small_parts) == 1500
    assert 1500 <= sum(part["target"] for part in small_parts) <= 2500

    exact = checks.chapter_length_plan(3000, 3000)
    exact_parts = exact["parts"]
    assert sum(part["floor"] for part in exact_parts) == 3000
    assert sum(part["target"] for part in exact_parts) <= 3000

    min_only = checks.chapter_length_plan(3000, None)
    assert min_only["maximum"] is None
    assert [part["floor"] for part in min_only["parts"]] == [1500, 1500]

    max_only = checks.chapter_length_plan(None, 2000)
    assert max_only["minimum"] is None
    assert [part["floor"] for part in max_only["parts"]] == [None, None]
    assert sum(part["target"] for part in max_only["parts"]) <= 2000

    no_limits = checks.chapter_length_plan(None, None)
    assert no_limits["goal"] is None
    assert all(part["floor"] is None for part in no_limits["parts"])

    outline_prompt = prompts.chapter_outline_messages({
        "chapter_number": 4,
        "chapter_context": "Story context.",
        "chapter_min_words": 1500,
        "chapter_max_words": 2500,
        "chapter_goal_words": 1850,
    })[1]["content"]
    assert "Plan 2 scenes" in outline_prompt
    assert "about 925 words" in outline_prompt
    part_prompt = prompts.chapter_draft_part1_messages({
        "chapter_number": 4,
        "chapter_context": "Story context.",
        "approved_outline": "## Scene 1",
        "part_scenes": "scenes 1 to 1 of the approved outline",
        "part_target_words": 1064,
        "part_min_words": 750,
    })[1]["content"]
    assert "Aim for about 1,064 words" in part_prompt
    assert "hard minimum of 750 words" in part_prompt


def test_a_change_request_writes_both_parts_again(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    save_limits(app_client, min_words=5, max_words=40)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")

    prompts_before = len(fake_model.prompts)
    response = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/steps/chapter_draft/regenerate"
    )
    assert response.status_code == 200, response.text
    waiting_at(app_client, run["run_id"], "approval")
    fresh = fake_model.prompts[prompts_before:]
    assert len(chapter_part_prompts(fresh, 1)) == 1
    assert len(chapter_part_prompts(fresh, 2)) == 1
    assert fake_model.extension_calls == 0

    prompts_before = len(fake_model.prompts)
    revised = app_client.post(
        f"/api/workflows/runs/{run['run_id']}/revise",
        json={"note": "Make the entry colder."},
    )
    assert revised.status_code == 200, revised.text
    ready = waiting_at(app_client, run["run_id"], "approval")
    revise_prompts = fake_model.prompts[prompts_before:]
    for part in (1, 2):
        part_prompts = chapter_part_prompts(revise_prompts, part)
        assert len(part_prompts) == 1
        assert "Make the entry colder." in part_prompts[0]
    assert "dawn instead" in step(ready, "chapter_draft")["output"]
    assert ready["revisions"] == ["Make the entry colder."]
    assert ready["has_previous"] is True


def test_a_long_chapter_draft_gets_one_trim(
    app_client: TestClient, configured: AppSettings, fake_model: FakeModel
) -> None:
    save_limits(app_client, min_words=5, max_words=8)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")

    trim_prompts = [
        prompt[-1]["content"]
        for prompt in fake_model.prompts
        if "tighten the chapter draft above" in prompt[-1]["content"].lower()
    ]
    assert len(trim_prompts) == 1
    assert fake_model.trim_calls == 1
    assert step(ready, "chapter_draft")["output"] == "Mara climbed into the lamp room."
    assert step(ready, "memory_update")["status"] == "pending"
    assert ready["warning"] is None


def test_local_checks_clean_titles_meta_and_count_prose_only() -> None:
    from app.workflows import checks

    raw = (
        "# Chapter 3: The Bridge\n\n"
        "## Scene 1\n\n"
        "Mara crossed the bridge at dawn.\n\n"
        "* * *\n\n"
        "The fog lifted.\n\n"
        "Word count check: this draft has about 4,500 words."
    )
    cleaned = checks.strip_model_artifacts(raw)
    assert cleaned == "Mara crossed the bridge at dawn.\n\nThe fog lifted."
    assert checks.prose_word_count(cleaned) == 9
    findings = checks.check_chapter(
        "Mara paused. Note to the author: check this.\n\n" + cleaned,
        minimum=20,
        maximum=100,
    )
    names = {item["check"] for item in findings}
    assert "meta_text" in names
    assert "word_count" in names


def test_chapter_context_has_style_world_cast_and_no_master_plot(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    from app.workflows import engine

    approve_plot(app_client)
    style = launch_folder / "StoryBible" / "style_guide.md"
    style.write_text(
        "# Writing style guide\n\nThird person limited, past tense. Short sentences.\n",
        encoding="utf-8",
    )
    run = start_chapter(app_client, 1)
    ready = waiting_at(app_client, run["run_id"], "outline_approval")
    context = step(ready, "context")["output"]
    assert "Third person limited" in context
    assert "World rules (follow them):" in context
    assert "The diary rule" in context
    assert "Blackrock Island" in context
    assert "Character: Mara Ellison" in context
    assert "Master plot:" not in context
    assert "## Plot point" not in context

    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    waiting_at(app_client, run["run_id"], "approval")
    draft_prompts = [
        prompt[-1]["content"]
        for prompt in fake_model.prompts
        if "draft of chapter" in prompt[-1]["content"].lower()
        and (
            "write part 1 of 2" in prompt[-1]["content"].lower()
            or "write part 2 of 2" in prompt[-1]["content"].lower()
        )
    ]
    assert len(draft_prompts) == 2
    draft_text = "\n".join(draft_prompts)
    assert "Third person limited" in draft_text
    assert "Approved outline for this chapter from the plot plan" not in draft_text
    assert "Master plot:" not in draft_text
    rebuilt = engine._chapter_context(launch_folder, 1, include_plan_outline=False)
    assert "Third person limited" in rebuilt
    assert "Master plot:" not in rebuilt


def test_memory_keeps_newest_facts_and_hides_knowledge_rows(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    from app.database.models import StoryFact
    from app.database.session import project_id_from_root, session_scope
    from app.workflows import engine

    approve_plot(app_client)
    project_id = project_id_from_root(launch_folder)
    with session_scope(launch_folder) as session:
        for index in range(1, 71):
            session.add(StoryFact(
                project_id=project_id,
                category="event",
                subject=f"Thing {index}",
                predicate="is",
                object=f"value {index}",
                source_chapter=1,
                is_approved=True,
            ))
        session.add(StoryFact(
            project_id=project_id,
            category="knowledge",
            subject="A hidden knowledge row",
            predicate="known by",
            object="Mara Ellison",
            source_chapter=1,
            is_approved=True,
        ))
    context = engine._chapter_context(launch_folder, 9)
    assert "Thing 70 is value 70" in context
    assert "Thing 1 is value 1" not in context
    assert "known by" not in context
    assert "A hidden knowledge row" not in context


def test_quality_helpers_clean_titles_names_and_repeated_openings() -> None:
    from app.workflows import checks, engine

    assert checks.clean_title("<Into the Salt Flats>") == "Into the Salt Flats"
    assert checks.clean_title('  **"The Altered Rag Paper"**  ') == "The Altered Rag Paper"
    assert engine._outline_title(
        "Title: <Into the Salt Flats>\n## Scene 1\nLocation: <Flats>"
    ) == "Into the Salt Flats"
    cleaned_outline = checks.clean_outline_fields(
        "Title: <Into the Salt Flats>\n"
        "## Scene 1\nLocation: <Breakwater>\nTime: <3:00 a.m., Day Two>\n"
    )
    assert "Title: Into the Salt Flats" in cleaned_outline
    assert "Location: Breakwater" in cleaned_outline
    assert "Time: 3:00 a.m., Day Two" in cleaned_outline
    assert checks.split_names(
        "Ilyan Marr, Jabez (turnkey, sleeping)"
    ) == ["Ilyan Marr", "Jabez (turnkey, sleeping)"]
    assert checks.split_names(
        "Mara Ellison; Tomas Reed (ferryman, asleep)"
    ) == ["Mara Ellison", "Tomas Reed (ferryman, asleep)"]

    previous_paragraph = (
        "The wind ran across the salt flats and counted each marker stone "
        "in the dark before dawn broke over the eastern ridge."
    )
    new_paragraph = (
        "Mara knelt beside the iron box and lifted the lid with both hands."
    )
    previous = previous_paragraph + "\n\n" + (
        "She closed the door behind her and listened to the tide turn "
        "against the black rocks below the lighthouse wall."
    )
    draft = previous_paragraph + "\n\n" + new_paragraph
    assert checks.strip_previous_chapter_repeats(draft, previous) == new_paragraph
    findings = checks.check_chapter(
        new_paragraph + "\n\n" + previous_paragraph,
        minimum=1,
        maximum=100,
        previous_text=previous,
    )
    assert any(item["check"] == "previous_chapter_copy" for item in findings)


def test_quality_prompts_require_continuity_and_accuracy() -> None:
    from app.workflows import prompts

    outline_prompt = prompts.chapter_outline_messages({
        "chapter_number": 5,
        "chapter_context": "Story context.",
        "chapter_min_words": 4000,
        "chapter_max_words": 6000,
    })[1]["content"]
    assert "Never write angle brackets" in outline_prompt
    assert "remaining-day count" in outline_prompt
    assert "invent a second copy" in outline_prompt

    draft_prompt = prompts.chapter_draft_part1_messages({
        "chapter_number": 5,
        "chapter_context": "Story context.",
        "approved_outline": "## Scene 1",
        "part_scenes": "scenes 1 to 1 of the approved outline",
        "part_target_words": 2000,
        "part_min_words": 1000,
    })[1]["content"]
    assert "Do not copy, repeat or paraphrase" in draft_prompt
    assert "never invent a duplicate" in draft_prompt
    assert "remaining-day count" in draft_prompt
    assert "do not reopen with its last paragraphs" in draft_prompt

    memory_prompt = prompts.memory_update_messages({
        "chapter_number": 5,
        "chapter_context": "Story context.",
        "final_text": "Approved chapter text.",
    })[1]["content"]
    assert "different number of days left" in memory_prompt
    assert "Do not merge two objects into one fact" in memory_prompt
    assert "full names separated by semicolons" in memory_prompt
    assert "Action: resolved only when" in memory_prompt

    repair_prompt = prompts.chapter_draft_repair_messages({
        "chapter_number": 5,
        "chapter_context": "Story context.",
        "approved_outline": "## Scene 1",
        "previous_draft": "Draft text.",
        "local_findings": [{
            "severity": "high",
            "check": "previous_chapter_copy",
            "message": "Copied paragraph.",
        }],
    })[1]["content"]
    assert "Remove copied or repeated text from earlier chapters" in repair_prompt
    assert "Copied paragraph." in repair_prompt


def test_memory_countdown_is_aligned_to_approved_text() -> None:
    from app.workflows import engine

    parsed = {
        "summary": "Only six days left before the execution.",
        "facts": [{"object": "six days remaining"}],
        "events": [{"description": "At dawn, six days left."}],
        "threads": [{"detail": "He has six days left."}],
    }
    engine._align_memory_countdown(
        parsed,
        "He had five days remaining. The clerk repeated that five days left.",
    )
    assert parsed["summary"] == "Only five days left before the execution."
    assert parsed["facts"][0]["object"] == "five days remaining"
    assert parsed["events"][0]["description"] == "At dawn, five days left."
    assert parsed["threads"][0]["detail"] == "He has five days left."


def test_memory_overview_hides_future_clues_and_planned_resolutions(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
    launch_folder: Path,
) -> None:
    from sqlalchemy import select

    from app.database.models import Clue
    from app.database.session import project_id_from_root, session_scope

    approve_chapter_one(app_client)
    project_id = project_id_from_root(launch_folder)
    with session_scope(launch_folder) as session:
        existing = session.scalars(
            select(Clue).where(Clue.project_id == project_id)
        ).first()
        assert existing is not None
        existing.resolution_status = "resolved"
        existing.resolved_chapter = 9
        session.add(Clue(
            project_id=project_id,
            description="A chapter nine clue.",
            introduced_chapter=9,
            resolved_chapter=9,
            resolution_status="resolved",
            is_approved=True,
        ))
    overview = app_client.get("/api/workflows/memory").json()
    clue = {
        row["description"]: row for row in overview["clues"]
    }["The floor is wet before any fog."]
    assert clue["resolution_status"] == "active"
    assert clue["resolved_chapter"] is None
    assert not any(
        row["description"] == "A chapter nine clue." for row in overview["clues"]
    )


def test_repeated_draft_triggers_quality_repair(
    app_client: TestClient,
    configured: AppSettings,
    fake_model: FakeModel,
) -> None:
    save_limits(app_client, min_words=5, max_words=40)
    approve_plot(app_client)
    run = start_chapter(app_client, 1)
    waiting_at(app_client, run["run_id"], "outline_approval")
    fake_model.draft_prefix = "The wet floor waited. " * 4
    app_client.post(f"/api/workflows/runs/{run['run_id']}/approve-outline")
    ready = waiting_at(app_client, run["run_id"], "approval")
    assert fake_model.repair_calls == 1
    draft = step(ready, "chapter_draft")["output"]
    assert "wet floor waited" not in draft
    assert "Mara climbed to the lamp room" in draft
    assert all(
        item["check"] != "repeated_phrase" for item in ready["local_checks"]
    )
