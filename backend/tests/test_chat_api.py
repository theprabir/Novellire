"""Tests for the chat interface: conversations, messages, attachments, settings."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from app.chat import providers, service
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
def app_client(settings: AppSettings, launch_folder: Path) -> Iterator[TestClient]:
    application = create_app(
        settings, runtime=AppRuntime(launch_folder=launch_folder_for(launch_folder))
    )
    with TestClient(application) as client:
        client.post("/api/project/initialise", json={"name": "The Silent Witness"})
        yield client


@pytest.fixture()
def configured(settings: AppSettings) -> AppSettings:
    providers.save_provider(
        settings.data_dir, providers.ProviderConfig(model="test-model")
    )
    return settings


@pytest.fixture()
def fake_model(monkeypatch: pytest.MonkeyPatch):
    prompts: list[list[dict[str, str]]] = []

    async def fake_stream(
        config: providers.ProviderConfig, messages: list[dict[str, str]]
    ) -> AsyncIterator[str]:
        prompts.append(messages)
        for piece in ["A ", "quiet ", "answer."]:
            yield piece

    monkeypatch.setattr(providers, "stream_completion", fake_stream)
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


def test_the_model_connection_never_returns_the_key(
    app_client: TestClient, tmp_data_dir: Path
) -> None:
    saved = app_client.put(
        "/api/settings/provider",
        json={
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b",
            "api_key": "secret-value",
        },
    )

    assert saved.status_code == 200
    body = saved.json()
    assert body["configured"] is True
    assert body["has_api_key"] is True
    assert "api_key" not in body

    # Leaving the key out keeps the saved one.
    app_client.put(
        "/api/settings/provider",
        json={"base_url": "http://127.0.0.1:11434/v1", "model": "llama3.1:8b"},
    )
    assert app_client.get("/api/settings/provider").json()["has_api_key"] is True

    stored = (tmp_data_dir / providers.PROVIDER_FILE).read_text(encoding="utf-8")
    assert "qwen2.5" not in stored
    assert "llama3.1:8b" in stored

    # An empty key removes the saved one.
    cleared = app_client.put(
        "/api/settings/provider",
        json={
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "llama3.1:8b",
            "api_key": "",
        },
    )
    assert cleared.json()["has_api_key"] is False
    assert app_client.get("/api/settings/provider").json()["has_api_key"] is False
    assert "secret-value" not in (tmp_data_dir / providers.PROVIDER_FILE).read_text(
        encoding="utf-8"
    )


def test_stopping_an_answer_keeps_the_text_it_received(
    app_client: TestClient,
    launch_folder: Path,
    configured: AppSettings,
    fake_model: list,
) -> None:
    conversation_id = start_conversation(app_client)
    config = providers.load_provider(configured.data_dir)

    async def run() -> list[dict]:
        stop = asyncio.Event()
        stream = service.reply_stream(
            launch_folder, conversation_id, "Tell me more.", [], config, stop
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
    config = providers.load_provider(configured.data_dir)

    async def run() -> None:
        stream = service.reply_stream(
            launch_folder, conversation_id, "Keep going.", [], config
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


def test_the_model_connection_can_be_tested(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_models(config: providers.ProviderConfig) -> list[str]:
        return ["qwen2.5:7b", "llama3.1:8b"]

    monkeypatch.setattr(providers, "list_models", fake_models)

    response = app_client.post("/api/settings/provider/test")

    assert response.status_code == 200
    assert response.json()["reachable"] is True
    assert response.json()["models"] == ["qwen2.5:7b", "llama3.1:8b"]
