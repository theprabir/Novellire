"""Tests for the chat interface: conversations, messages, attachments, settings."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from app.chat import service
from app.context import AppRuntime, launch_folder_for
from app.core.config import AppSettings
from app.main import create_app
from app.models import client as model_client
from app.models import profiles, selection
from fastapi.testclient import TestClient


@pytest.fixture()
def launch_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "The Silent Witness"
    folder.mkdir()
    return folder


@pytest.fixture()
def app_client(settings: AppSettings, launch_folder: Path) -> Iterator[TestClient]:
    application = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(application) as client:
        client.post("/api/project/initialise", json={"name": "The Silent Witness"})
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
def fake_model(monkeypatch: pytest.MonkeyPatch):
    prompts: list[list[dict[str, str]]] = []

    async def fake_stream(
        profile: profiles.Profile,
        messages: list[dict[str, str]],
        reported: model_client.StreamUsage | None = None,
    ) -> AsyncIterator[str]:
        prompts.append(messages)
        for piece in ["A ", "quiet ", "answer."]:
            yield piece

    monkeypatch.setattr(model_client, "stream_completion", fake_stream)
    return prompts


def read_events(response) -> list[tuple[str, dict]]:
    """Turn a server-sent-event body into (name, data) pairs."""

    events: list[tuple[str, dict]] = []
    for block in "".join(response.iter_text()).split("\n\n"):
        if not block.strip():
            continue
        name = ""
        data: dict = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        events.append((name, data))
    return events


def start_conversation(client: TestClient) -> str:
    response = client.post("/api/chat/conversations", json={})
    assert response.status_code == 201
    return response.json()["conversation_id"]


def send(client: TestClient, conversation_id: str, body: dict) -> list[tuple[str, dict]]:
    with client.stream(
        "POST", f"/api/chat/conversations/{conversation_id}/messages", json=body
    ) as response:
        assert response.status_code == 200, response.read()
        return read_events(response)


def test_a_conversation_can_be_started_and_listed(app_client: TestClient) -> None:
    created = app_client.post("/api/chat/conversations", json={"title": "Chapter ideas"})

    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Chapter ideas"
    assert body["is_archived"] is False

    listed = app_client.get("/api/chat/conversations").json()["conversations"]
    assert [item["conversation_id"] for item in listed] == [body["conversation_id"]]


def test_answer_is_streamed_and_both_messages_are_saved(
    app_client: TestClient, configured: AppSettings, fake_model: list
) -> None:
    conversation_id = start_conversation(app_client)

    events = send(app_client, conversation_id, {"content": "Help me open chapter one."})

    assert [name for name, _ in events] == ["user", "delta", "delta", "delta", "done"]
    assert events[0][1]["message"]["role"] == "user"

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["content"] == "A quiet answer."
    # The title comes from the first message, so the sidebar is readable.
    assert detail["conversation"]["title"] == "Help me open chapter one."

    # The model receives a brief and the conversation, never the whole novel.
    prompt = fake_model[0]
    assert prompt[0]["role"] == "system"
    assert "The Silent Witness" in prompt[0]["content"]
    assert prompt[-1] == {"role": "user", "content": "Help me open chapter one."}


def test_messages_are_still_there_after_novellire_restarts(
    settings: AppSettings,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: list,
) -> None:
    first_app = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(first_app) as first:
        first.post("/api/project/initialise", json={"name": "The Silent Witness"})
        conversation_id = start_conversation(first)
        send(first, conversation_id, {"content": "Remember this sentence."})

    # A new process releases the lock and reopens the same novel folder.
    second = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(second) as restarted:
        opened = restarted.post("/api/project/open", json={})
        assert opened.status_code == 200, opened.text
        detail = restarted.get(f"/api/chat/conversations/{conversation_id}")

    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert [message["content"] for message in messages] == [
        "Remember this sentence.",
        "A quiet answer.",
    ]


def test_a_conversation_can_be_renamed_archived_and_deleted(
    app_client: TestClient, configured: AppSettings, fake_model: list
) -> None:
    conversation_id = start_conversation(app_client)

    renamed = app_client.patch(
        f"/api/chat/conversations/{conversation_id}", json={"title": "Ending ideas"}
    )
    assert renamed.json()["title"] == "Ending ideas"

    app_client.patch(
        f"/api/chat/conversations/{conversation_id}", json={"is_archived": True}
    )
    assert app_client.get("/api/chat/conversations").json()["conversations"] == []
    archived = app_client.get(
        "/api/chat/conversations?include_archived=true"
    ).json()["conversations"]
    assert archived[0]["conversation_id"] == conversation_id

    deleted = app_client.delete(f"/api/chat/conversations/{conversation_id}")
    assert deleted.status_code == 204
    assert app_client.get(f"/api/chat/conversations/{conversation_id}").status_code == 404


def test_a_conversation_from_another_novel_is_not_found(app_client: TestClient) -> None:
    response = app_client.get("/api/chat/conversations/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "conversation_not_found"


def test_without_a_model_the_message_is_kept_and_the_reason_is_shown(
    app_client: TestClient,
) -> None:
    conversation_id = start_conversation(app_client)

    events = send(app_client, conversation_id, {"content": "Is anyone there?"})

    assert [name for name, _ in events] == ["user", "error"]
    assert "No AI model is connected yet" in events[1][1]["message"]

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [message["role"] for message in detail["messages"]] == ["user"]


def test_a_text_attachment_is_stored_and_sent_to_the_model(
    app_client: TestClient,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: list,
) -> None:
    conversation_id = start_conversation(app_client)
    uploaded = app_client.post(
        "/api/chat/attachments",
        files={"file": ("notes.md", b"# Notes\nThe butler did it.", "text/markdown")},
        data={"conversation_id": conversation_id},
    )

    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()
    assert attachment["filename"] == "notes.md"
    stored = list((launch_folder / ".novellire" / "attachments").iterdir())
    assert len(stored) == 1

    send(
        app_client,
        conversation_id,
        {"content": "Use my notes.", "attachment_ids": [attachment["attachment_id"]]},
    )

    prompt = fake_model[0]
    assert "Attached file: notes.md" in prompt[-1]["content"]
    assert "The butler did it." in prompt[-1]["content"]

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert detail["messages"][0]["attachments"][0]["filename"] == "notes.md"

    downloaded = app_client.get(f"/api/chat/attachments/{attachment['attachment_id']}")
    assert downloaded.status_code == 200
    assert downloaded.content == b"# Notes\nThe butler did it."


def test_an_unsupported_attachment_is_refused_with_a_plain_reason(
    app_client: TestClient,
) -> None:
    response = app_client.post(
        "/api/chat/attachments",
        files={"file": ("chapter.pdf", b"%PDF-1.7", "application/pdf")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "attachment_failed"
    assert "PDF and Word attachments arrive in a later phase" in response.json()["error"]["message"]


def test_a_message_is_refused_with_a_plain_reason_in_free_only_mode(
    app_client: TestClient, settings: AppSettings
) -> None:
    profiles.save_registry(
        settings.data_dir,
        profiles.Registry(
            providers=(
                profiles.Profile(
                    provider_id="paid",
                    kind="openai",
                    name="OpenAI",
                    base_url="https://api.openai.com/v1",
                    model="gpt-4o-mini",
                    api_key="key",
                    charges_money=True,
                ),
            ),
            active_provider_id="paid",
            free_only=True,
        ),
    )
    conversation_id = start_conversation(app_client)

    events = send(app_client, conversation_id, {"content": "Can you answer?"})

    assert [name for name, _ in events] == ["user", "error"]
    assert "Free-only mode is on" in events[1][1]["message"]


def test_stopping_an_answer_keeps_the_text_it_received(
    app_client: TestClient,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: list,
) -> None:
    conversation_id = start_conversation(app_client)
    chosen = selection.select_for_role(configured.data_dir, "chat")

    async def run() -> list[dict]:
        stop = asyncio.Event()
        stream = service.reply_stream(
            launch_folder,
            conversation_id,
            "Tell me more.",
            [],
            chosen,
            configured.data_dir,
            "chat",
            stop,
        )
        assert (await stream.__anext__())["event"] == "user"
        assert (await stream.__anext__())["event"] == "delta"
        stop.set()
        rest = [event async for event in stream]
        await stream.aclose()
        return rest

    rest = asyncio.run(run())

    assert [event["event"] for event in rest] == ["stopped"]
    # The saved text is trimmed, like every other stored message.
    assert rest[0]["data"]["message"]["content"] == "A"

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [(item["role"], item["content"]) for item in detail["messages"]] == [
        ("user", "Tell me more."),
        ("assistant", "A"),
    ]


def test_an_aborted_answer_keeps_the_text_it_received(
    app_client: TestClient,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: list,
) -> None:
    conversation_id = start_conversation(app_client)
    chosen = selection.select_for_role(configured.data_dir, "chat")

    async def run() -> None:
        stream = service.reply_stream(
            launch_folder,
            conversation_id,
            "Keep going.",
            [],
            chosen,
            configured.data_dir,
            "chat",
        )
        await stream.__anext__()
        await stream.__anext__()
        # The window closed, so the request is cancelled.
        await stream.aclose()

    asyncio.run(run())

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [item["content"] for item in detail["messages"]] == ["Keep going.", "A"]


def test_stopping_when_no_answer_runs_says_so(app_client: TestClient) -> None:
    conversation_id = start_conversation(app_client)

    response = app_client.post(f"/api/chat/conversations/{conversation_id}/stop")

    assert response.status_code == 200
    assert response.json() == {"stopping": False}


def test_writing_role_uses_its_task_model_and_approved_context(
    app_client: TestClient,
    settings: AppSettings,
    launch_folder: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.database.models import Chapter, StoryBibleRecord
    from app.database.session import session_scope
    from app.projects.layout import ProjectLayout

    seen: list[tuple[str, str, list[dict[str, str]]]] = []

    async def fake_stream(
        profile: profiles.Profile,
        messages: list[dict[str, str]],
        reported: model_client.StreamUsage | None = None,
    ) -> AsyncIterator[str]:
        seen.append((profile.provider_id, profile.model, messages))
        for piece in ["A ", "quiet ", "answer."]:
            yield piece

    monkeypatch.setattr(model_client, "stream_completion", fake_stream)

    first = app_client.post(
        "/api/models/providers",
        json={"kind": "ollama", "name": "Local", "model": "qwen2.5:7b"},
    ).json()
    local = first["providers"][0]
    second = app_client.post(
        "/api/models/providers",
        json={
            "kind": "openai",
            "name": "Cloud",
            "model": "gpt-4o-mini",
            "api_key": "k",
        },
    ).json()
    cloud = second["providers"][1]
    local_key = f"{local['provider_id']}::qwen2.5:7b"
    cloud_key = f"{cloud['provider_id']}::gpt-4o-mini"
    routed = app_client.put(
        "/api/models/routing",
        json={
            "active_provider_id": local["provider_id"],
            "active_model_key": local_key,
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {},
            "model_assignments": {"brainstorming": cloud_key},
        },
    )
    assert routed.status_code == 200, routed.text

    empty = app_client.get("/api/chat/context").json()
    assert empty == {
        "novel_name": "The Silent Witness",
        "story_bible": None,
        "latest_chapter": None,
        "approved_chapter_count": 0,
    }

    project_id = ProjectLayout(launch_folder).require_marker().project_id
    with session_scope(launch_folder) as session:
        session.add(
            StoryBibleRecord(
                project_id=project_id,
                title="The Last Light",
                overview="A keeper must stop a murder she read about.",
                research_dossier="Lighthouse records.",
                characters_data=json.dumps([{"name": "Elin Marek"}]),
                status="approved",
            )
        )
        session.add(
            Chapter(
                project_id=project_id,
                chapter_number=1,
                title="The lamp room",
                status="approved",
                approved_content="Elin climbs the lamp room stairs.",
                is_approved=True,
            )
        )

    context = app_client.get("/api/chat/context").json()
    assert context["novel_name"] == "The Silent Witness"
    assert context["story_bible"]["title"] == "The Last Light"
    assert "keeper" in context["story_bible"]["overview_preview"]
    assert context["story_bible"]["character_names"] == ["Elin Marek"]
    assert context["latest_chapter"] == {"chapter_number": 1, "title": "The lamp room"}
    assert context["approved_chapter_count"] == 1

    conversation_id = start_conversation(app_client)
    events = send(
        app_client,
        conversation_id,
        {"content": "Brainstorm three directions.", "role": "brainstorming"},
    )
    assert [name for name, _ in events] == ["user", "delta", "delta", "delta", "done"]
    provider_id, model, messages = seen[-1]
    assert provider_id == cloud["provider_id"]
    assert model == "gpt-4o-mini"
    system_text = "\n".join(
        item["content"] for item in messages if item["role"] == "system"
    )
    assert "Approved story context" in system_text
    assert "Story Bible: The Last Light" in system_text
    assert "Elin Marek" in system_text
    assert "Latest approved chapter: 1 — The lamp room" in system_text
    assert "Elin climbs the lamp room stairs." in system_text

    # An explicit model key in the composer wins over the chat default.
    send(
        app_client,
        conversation_id,
        {"content": "Use the local model.", "role": "chat", "model_key": local_key},
    )
    provider_id, model, messages = seen[-1]
    assert provider_id == local["provider_id"]
    assert model == "qwen2.5:7b"
    # Ordinary chat does not add the approved story context.
    chat_system = [item["content"] for item in messages if item["role"] == "system"]
    assert len(chat_system) == 1
    assert "Approved story context" not in chat_system[0]

    # A model that was never imported is refused with a plain reason, and the
    # author's message is still kept.
    refused = send(
        app_client,
        conversation_id,
        {"content": "Use a missing model.", "role": "chat", "model_key": "nope::missing"},
    )
    assert [name for name, _ in refused] == ["user", "error"]
    assert "not imported in Settings" in refused[-1][1]["message"]
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert detail["messages"][-1]["role"] == "user"
    assert detail["messages"][-1]["content"] == "Use a missing model."


def test_messages_can_be_edited_regenerated_and_deleted(
    app_client: TestClient, configured: AppSettings, fake_model: list
) -> None:
    conversation_id = start_conversation(app_client)
    send(app_client, conversation_id, {"content": "First question."})
    send(app_client, conversation_id, {"content": "Second question."})

    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [item["role"] for item in detail["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    first_id, old_answer_id, second_user_id, old_last_id = [
        item["message_id"] for item in detail["messages"]
    ]

    edited = app_client.patch(
        f"/api/chat/conversations/{conversation_id}/messages/{second_user_id}",
        json={"content": "Edited second question.", "truncate_after": True},
    )
    assert edited.status_code == 200
    assert edited.json()["content"] == "Edited second question."
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [item["content"] for item in detail["messages"]] == [
        "First question.",
        "A quiet answer.",
        "Edited second question.",
    ]

    with app_client.stream(
        "POST",
        f"/api/chat/conversations/{conversation_id}/regenerate",
        json={},
    ) as response:
        assert response.status_code == 200
        events = read_events(response)
    assert [name for name, _ in events] == ["delta", "delta", "delta", "done"]
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert [item["role"] for item in detail["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert detail["messages"][-1]["content"] == "A quiet answer."
    latest_answer_id = detail["messages"][-1]["message_id"]
    assert latest_answer_id != old_last_id

    with app_client.stream(
        "POST",
        f"/api/chat/conversations/{conversation_id}/regenerate",
        json={"message_id": latest_answer_id},
    ) as response:
        assert response.status_code == 200
        assert [name for name, _ in read_events(response)] == [
            "delta",
            "delta",
            "delta",
            "done",
        ]
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert len(detail["messages"]) == 4
    assert detail["messages"][-1]["message_id"] != latest_answer_id

    not_latest = app_client.post(
        f"/api/chat/conversations/{conversation_id}/regenerate",
        json={"message_id": old_answer_id},
    )
    assert not_latest.status_code == 400
    assert not_latest.json()["error"]["code"] == "message_invalid"

    kept_later = app_client.patch(
        f"/api/chat/conversations/{conversation_id}/messages/{first_id}",
        json={"content": "Opening question.", "truncate_after": False},
    )
    assert kept_later.status_code == 200
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert len(detail["messages"]) == 4
    assert detail["messages"][0]["content"] == "Opening question."

    deleted = app_client.delete(
        f"/api/chat/conversations/{conversation_id}/messages/{first_id}"
    )
    assert deleted.status_code == 204
    detail = app_client.get(f"/api/chat/conversations/{conversation_id}").json()
    assert detail["messages"][0]["content"] == "A quiet answer."
    assert len(detail["messages"]) == 3

    missing = app_client.delete(
        f"/api/chat/conversations/{conversation_id}/messages/{first_id}"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "message_not_found"



