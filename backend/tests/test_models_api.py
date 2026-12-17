"""Tests for model management: connections, keys, routing, limits and usage."""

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
from app.models import profiles, selection, usage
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
    with TestClient(application) as test_client:
        test_client.post("/api/project/initialise", json={"name": "The Silent Witness"})
        yield test_client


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
        if reported is not None:
            reported.prompt_tokens = 21
            reported.completion_tokens = 4

    monkeypatch.setattr(model_client, "stream_completion", fake_stream)
    return prompts


def add_connection(
    client_http: TestClient,
    *,
    kind: str = "ollama",
    model: str = "qwen2.5:7b",
    api_key: str | None = None,
    charges_money: bool | None = None,
    base_url: str | None = None,
) -> dict:
    body: dict = {"kind": kind, "model": model}
    if api_key is not None:
        body["api_key"] = api_key
    if charges_money is not None:
        body["charges_money"] = charges_money
    if base_url is not None:
        body["base_url"] = base_url
    response = client_http.post("/api/models/providers", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_model_screen_starts_empty_and_names_the_known_services(
    client: TestClient,
) -> None:
    payload = client.get("/api/models").json()

    assert payload["providers"] == []
    assert payload["active_provider_id"] is None
    assert payload["free_only"] is False
    assert payload["daily_request_limit"] is None
    kinds = {preset["kind"] for preset in payload["presets"]}
    assert {"ollama", "lmstudio", "openai", "gemini", "openrouter", "custom"} <= kinds
    roles = {role["role_id"]: role for role in payload["roles"]}
    assert roles["chat"]["available"] is True
    assert roles["writing"]["available"] is True  # chapter writing is Phase 9
    assert payload["usage"]["today_requests"] == 0


def test_a_connection_can_be_added_changed_and_removed(client: TestClient) -> None:
    added = add_connection(client)

    assert len(added["providers"]) == 1
    connection = added["providers"][0]
    assert connection["name"] == "Ollama (on this computer)"
    assert connection["charges_money"] is False
    assert connection["configured"] is True
    assert added["active_provider_id"] == connection["provider_id"]

    changed = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"name": "Fast local model", "model": "llama3.1:8b"},
    )
    assert changed.status_code == 200
    assert changed.json()["providers"][0]["model"] == "llama3.1:8b"
    assert changed.json()["providers"][0]["name"] == "Fast local model"

    removed = client.delete(f"/api/models/providers/{connection['provider_id']}")
    assert removed.status_code == 200
    assert removed.json()["providers"] == []
    assert removed.json()["active_provider_id"] is None


def test_a_connection_limit_can_be_cleared(client: TestClient) -> None:
    added = add_connection(client)
    connection = added["providers"][0]
    assert connection["max_output_tokens"] is None

    set_limit = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"max_output_tokens": 2048},
    )
    assert set_limit.status_code == 200
    assert set_limit.json()["providers"][0]["max_output_tokens"] == 2048

    # Leaving the field out keeps the saved limit.
    kept = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"name": "Renamed"},
    )
    assert kept.status_code == 200
    assert kept.json()["providers"][0]["max_output_tokens"] == 2048

    cleared = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"max_output_tokens": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["providers"][0]["max_output_tokens"] is None


def test_the_key_is_never_returned_and_can_be_cleared(
    client: TestClient, tmp_data_dir: Path
) -> None:
    added = add_connection(client, kind="openai", model="gpt-4o-mini", api_key="secret-value")
    connection = added["providers"][0]

    assert connection["has_api_key"] is True
    assert "api_key" not in connection
    assert "secret-value" not in json.dumps(added)

    # Leaving the key out keeps it.
    kept = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"model": "gpt-4o"},
    )
    assert kept.json()["providers"][0]["has_api_key"] is True

    stored_file = tmp_data_dir / profiles.MODELS_FILE
    assert "secret-value" in stored_file.read_text(encoding="utf-8")

    cleared = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"api_key": ""},
    )
    assert cleared.json()["providers"][0]["has_api_key"] is False
    assert "secret-value" not in stored_file.read_text(encoding="utf-8")


def test_the_charge_flag_comes_from_the_service_and_can_be_changed(
    client: TestClient,
) -> None:
    added = add_connection(client, kind="openai", model="gpt-4o-mini", api_key="k")
    connection = added["providers"][0]
    assert connection["charges_money"] is True

    changed = client.patch(
        f"/api/models/providers/{connection['provider_id']}",
        json={"charges_money": False},
    )
    assert changed.json()["providers"][0]["charges_money"] is False


def test_a_connection_is_tested_through_its_address(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = add_connection(client)
    connection = added["providers"][0]

    async def fake_models(profile: profiles.Profile) -> list[str]:
        assert profile.base_url == "http://127.0.0.1:11434/v1"
        return ["llama3.1:8b", "qwen2.5:7b"]

    monkeypatch.setattr(model_client, "list_models", fake_models)

    response = client.post(f"/api/models/providers/{connection['provider_id']}/test")

    assert response.status_code == 200
    assert response.json() == {"reachable": True, "models": ["llama3.1:8b", "qwen2.5:7b"]}


def test_free_only_mode_blocks_a_connection_that_may_charge_money(
    client: TestClient, settings: AppSettings
) -> None:
    added = add_connection(client, kind="openai", model="gpt-4o-mini", api_key="k")
    provider_id = added["providers"][0]["provider_id"]

    routing = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "free_only": True,
            "daily_request_limit": None,
            "assignments": {},
        },
    )
    assert routing.status_code == 200
    assert routing.json()["free_only"] is True

    chosen = selection.select_for_role(settings.data_dir, "chat")
    assert chosen.profile is None
    assert chosen.reason is not None
    assert "Free-only mode is on" in chosen.reason


def test_free_only_mode_allows_a_local_model(
    client: TestClient, settings: AppSettings
) -> None:
    added = add_connection(client)
    provider_id = added["providers"][0]["provider_id"]
    client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "free_only": True,
            "daily_request_limit": None,
            "assignments": {},
        },
    )

    chosen = selection.select_for_role(settings.data_dir, "chat")
    assert chosen.usable is True


def test_the_daily_request_limit_stops_new_requests(
    client: TestClient, settings: AppSettings
) -> None:
    added = add_connection(client)
    provider_id = added["providers"][0]["provider_id"]
    client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "free_only": False,
            "daily_request_limit": 2,
            "assignments": {},
        },
    )

    for _ in range(2):
        usage.record(
            settings.data_dir,
            role="chat",
            provider_id=provider_id,
            model="qwen2.5:7b",
            outcome="done",
            prompt_tokens=10,
            completion_tokens=5,
            estimated=True,
        )

    chosen = selection.select_for_role(settings.data_dir, "chat")
    assert chosen.profile is None
    assert chosen.reason is not None
    assert "request limit" in chosen.reason


def test_a_writing_task_can_use_its_own_connection(
    client: TestClient, settings: AppSettings
) -> None:
    first = add_connection(client, model="qwen2.5:7b")["providers"][0]
    second = add_connection(client, kind="lmstudio", model="mistral:7b")["providers"][1]

    saved = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": first["provider_id"],
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {"chat": second["provider_id"]},
        },
    )
    assert saved.status_code == 200
    assert saved.json()["assignments"] == {"chat": second["provider_id"]}

    chosen = selection.select_for_role(settings.data_dir, "chat")
    assert chosen.profile is not None
    assert chosen.profile.provider_id == second["provider_id"]


def test_a_removed_connection_is_forgotten_everywhere(
    client: TestClient, settings: AppSettings
) -> None:
    first = add_connection(client, model="qwen2.5:7b")["providers"][0]
    second = add_connection(client, kind="lmstudio", model="mistral:7b")["providers"][1]
    client.put(
        "/api/models/routing",
        json={
            "active_provider_id": first["provider_id"],
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {"chat": second["provider_id"]},
        },
    )

    client.delete(f"/api/models/providers/{second['provider_id']}")

    registry = profiles.load_registry(settings.data_dir)
    assert registry.assignments == {}
    assert registry.for_role("chat") is not None
    assert registry.for_role("chat").provider_id == first["provider_id"]  # type: ignore[union-attr]


def test_an_unknown_task_or_connection_is_refused(client: TestClient) -> None:
    added = add_connection(client)
    provider_id = added["providers"][0]["provider_id"]

    unknown_role = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {"telepathy": provider_id},
        },
    )
    assert unknown_role.status_code == 400
    assert unknown_role.json()["error"]["code"] == "role_not_found"

    unknown_provider = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": "nope",
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {},
        },
    )
    assert unknown_provider.status_code == 404

    missing = client.patch("/api/models/providers/nope", json={"model": "x"})
    assert missing.status_code == 404


def test_an_address_without_http_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/models/providers",
        json={"kind": "custom", "base_url": "127.0.0.1:1234/v1", "model": "x"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "provider_invalid"


def test_the_phase_4_connection_is_moved_into_the_model_list(
    client: TestClient, tmp_data_dir: Path
) -> None:
    (tmp_data_dir / profiles.LEGACY_PROVIDER_FILE).write_text(
        json.dumps(
            {
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "old-key",
                "temperature": 0.5,
                "max_output_tokens": 1024,
                "timeout_seconds": 120.0,
            }
        ),
        encoding="utf-8",
    )

    payload = client.get("/api/models").json()

    assert len(payload["providers"]) == 1
    connection = payload["providers"][0]
    assert connection["name"] == "My model"
    assert connection["model"] == "gpt-4o-mini"
    assert connection["has_api_key"] is True
    # A known paid address is marked as paid, so free-only mode works at once.
    assert connection["charges_money"] is True
    assert connection["temperature"] == 0.5
    assert payload["active_provider_id"] == connection["provider_id"]


def test_a_chat_answer_is_counted_in_the_usage_summary(
    app_client: TestClient, fake_model: list
) -> None:
    added = add_connection(app_client)
    assert added["providers"][0]["configured"] is True

    conversation = app_client.post("/api/chat/conversations", json={}).json()
    path = f"/api/chat/conversations/{conversation['conversation_id']}/messages"
    with app_client.stream("POST", path, json={"content": "Hello"}) as response:
        assert response.status_code == 200
        "".join(response.iter_text())

    summary = app_client.get("/api/models").json()["usage"]
    assert summary["today_requests"] == 1
    assert summary["today_tokens"] == 25
    assert summary["tokens_are_estimated"] is False


def test_usage_without_reported_tokens_is_marked_as_estimated(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_connection(app_client)

    async def fake_stream(
        profile: profiles.Profile,
        messages: list[dict[str, str]],
        reported: model_client.StreamUsage | None = None,
    ) -> AsyncIterator[str]:
        yield "A "
        yield "short answer."

    monkeypatch.setattr(service.model_client, "stream_completion", fake_stream)

    conversation = app_client.post("/api/chat/conversations", json={}).json()
    path = f"/api/chat/conversations/{conversation['conversation_id']}/messages"
    with app_client.stream("POST", path, json={"content": "Hi"}) as response:
        assert response.status_code == 200
        "".join(response.iter_text())

    summary = app_client.get("/api/models").json()["usage"]
    assert summary["today_requests"] == 1
    assert summary["today_tokens"] > 0
    assert summary["tokens_are_estimated"] is True


def test_the_settings_file_never_lives_in_a_novel_folder(
    app_client: TestClient, launch_folder: Path, tmp_data_dir: Path
) -> None:
    add_connection(app_client, kind="openai", api_key="secret-value")

    assert (tmp_data_dir / profiles.MODELS_FILE).is_file()
    assert not (launch_folder / ".novellire" / profiles.MODELS_FILE).exists()


def test_discovery_reads_openai_openrouter_gemini_and_ollama_shapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads: dict[str, object] = {
        "openai": {"object": "list", "data": [{"id": "gpt-4o-mini", "object": "model"}]},
        "openrouter": {
            "data": [
                {
                    "id": "acme/reasoner",
                    "name": "Acme Reasoner",
                    "description": "A careful reasoning model.",
                    "context_length": 64000,
                    "top_provider": {"max_completion_tokens": 8000},
                    "pricing": {"prompt": "0", "completion": "0.00"},
                    "supported_parameters": ["tools"],
                    "architecture": {"input_modalities": ["text", "image"]},
                }
            ]
        },
        "gemini": {
            "models": [
                {
                    "name": "models/gemini-2.0-flash",
                    "displayName": "Gemini 2.0 Flash",
                    "description": "Fast Gemini model.",
                    "inputTokenLimit": 1048576,
                    "outputTokenLimit": 8192,
                }
            ]
        },
        "ollama": {"models": [{"name": "qwen2.5:7b"}]},
    }

    async def fake_payload(profile: profiles.Profile) -> object:
        return payloads[profile.kind]

    monkeypatch.setattr(model_client, "_fetch_model_payload", fake_payload)

    def discovered(kind: str) -> list[model_client.ModelInfo]:
        profile = profiles.Profile(
            provider_id=kind,
            kind=kind,
            name=kind,
            base_url="http://127.0.0.1:9/v1",
            model="",
        )
        return asyncio.run(model_client.discover_models(profile))

    openai = discovered("openai")
    assert len(openai) == 1
    assert openai[0].model_id == "gpt-4o-mini"
    assert openai[0].category == "chat"
    assert openai[0].capabilities == ("chat",)
    assert openai[0].context_window is None
    assert openai[0].description == ""

    openrouter = discovered("openrouter")
    assert openrouter[0].display_name == "Acme Reasoner"
    assert openrouter[0].description == "A careful reasoning model."
    assert openrouter[0].context_window == 64000
    assert openrouter[0].max_output_tokens == 8000
    assert openrouter[0].category == "reasoning"
    assert set(openrouter[0].capabilities) == {"chat", "reasoning", "vision", "tools", "free"}

    gemini = discovered("gemini")
    assert gemini[0].model_id == "gemini-2.0-flash"
    assert gemini[0].display_name == "Gemini 2.0 Flash"
    assert gemini[0].context_window == 1048576
    assert gemini[0].max_output_tokens == 8192

    ollama = discovered("ollama")
    assert ollama[0].model_id == "qwen2.5:7b"
    assert ollama[0].display_name == "qwen2.5:7b"


def test_discovering_a_new_connection_does_not_save_the_key_or_models(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, str]] = []

    async def fake_discover(profile: profiles.Profile) -> list[model_client.ModelInfo]:
        seen.append((profile.base_url, profile.api_key))
        return [
            model_client.ModelInfo(
                model_id="gpt-4o-mini",
                display_name="GPT-4o mini",
                description="Fast small model.",
                capabilities=("chat", "tools"),
                context_window=128000,
                max_output_tokens=4096,
            )
        ]

    monkeypatch.setattr(model_client, "discover_models", fake_discover)

    response = client.post(
        "/api/models/discover",
        json={
            "kind": "openai",
            "base_url": "https://api.openai.com/v1/",
            "api_key": "sk-secret",
        },
    )

    assert response.status_code == 200
    assert seen == [("https://api.openai.com/v1", "sk-secret")]
    body = response.json()
    assert body["reachable"] is True
    assert body["models"] == [
        {
            "model_id": "gpt-4o-mini",
            "display_name": "GPT-4o mini",
            "description": "Fast small model.",
            "capabilities": ["chat", "tools"],
            "context_window": 128000,
            "max_output_tokens": 4096,
            "category": "chat",
            "imported": False,
            "enabled": False,
            "available": True,
        }
    ]
    assert "sk-secret" not in response.text
    assert client.get("/api/models").json()["providers"] == []

    async def refused(profile: profiles.Profile) -> list[model_client.ModelInfo]:
        raise model_client.ProviderError(
            "The AI service refused the key. Check the key in Settings.",
            details={"status": 401},
        )

    monkeypatch.setattr(model_client, "discover_models", refused)
    failed = client.post(
        "/api/models/discover",
        json={"kind": "openai", "api_key": "sk-wrong"},
    )
    assert failed.status_code == 502
    assert "refused the key" in failed.json()["error"]["message"]
    assert "sk-wrong" not in failed.text
    assert client.get("/api/models").json()["providers"] == []


def test_discovered_models_stay_separate_until_imported_and_toggled(
    client: TestClient, settings: AppSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = add_connection(client, kind="openai", model="", api_key="k")
    provider_id = added["providers"][0]["provider_id"]
    assert added["providers"][0]["models"] == []
    assert added["available_models"] == []

    async def two_models(profile: profiles.Profile) -> list[model_client.ModelInfo]:
        return [
            model_client.ModelInfo(
                model_id="gpt-4o-mini",
                display_name="GPT-4o mini",
                description="Fast small model.",
                capabilities=("chat", "tools"),
                context_window=128000,
                max_output_tokens=4096,
            ),
            model_client.ModelInfo(
                model_id="gpt-4o",
                display_name="GPT-4o",
                capabilities=("chat", "vision"),
                context_window=128000,
            ),
        ]

    monkeypatch.setattr(model_client, "discover_models", two_models)
    discovery = client.post(f"/api/models/providers/{provider_id}/discover")
    assert discovery.status_code == 200
    assert [item["model_id"] for item in discovery.json()["models"]] == [
        "gpt-4o-mini",
        "gpt-4o",
    ]
    assert all(item["imported"] is False for item in discovery.json()["models"])

    # Discovery alone never imports a model or exposes it to chat.
    screen = client.get("/api/models").json()
    assert screen["providers"][0]["models"] == []
    assert screen["available_models"] == []
    no_import = selection.select_for_role(settings.data_dir, "chat")
    assert no_import.profile is None
    assert "No model is imported" in (no_import.reason or "")

    imported = client.post(
        f"/api/models/providers/{provider_id}/import",
        json={
            "models": [
                {
                    "model_id": "gpt-4o-mini",
                    "display_name": "GPT-4o mini",
                    "description": "Fast small model.",
                    "capabilities": ["chat", "tools"],
                    "context_window": 128000,
                    "max_output_tokens": 4096,
                    "category": "chat",
                }
            ]
        },
    )
    assert imported.status_code == 200
    key = f"{provider_id}::gpt-4o-mini"
    body = imported.json()
    assert [item["model_id"] for item in body["providers"][0]["models"]] == ["gpt-4o-mini"]
    assert [item["key"] for item in body["available_models"]] == [key]
    assert body["active_model_key"] == key
    model = body["available_models"][0]
    assert model["provider_name"] == "OpenAI"
    assert model["capabilities"] == ["chat", "tools"]
    assert model["context_window"] == 128000

    # Importing the same model again skips the duplicate and can add a new one.
    again = client.post(
        f"/api/models/providers/{provider_id}/import",
        json={
            "models": [
                {"model_id": "gpt-4o-mini", "display_name": "GPT-4o mini"},
                {"model_id": "gpt-4o", "display_name": "GPT-4o"},
            ]
        },
    )
    ids = [item["model_id"] for item in again.json()["providers"][0]["models"]]
    assert ids == ["gpt-4o-mini", "gpt-4o"]
    assert len(again.json()["available_models"]) == 2

    disabled = client.patch(
        f"/api/models/providers/{provider_id}/models",
        json={"model_id": "gpt-4o-mini", "enabled": False},
    )
    assert disabled.status_code == 200
    assert [item["model_id"] for item in disabled.json()["available_models"]] == ["gpt-4o"]
    assert disabled.json()["active_model_key"] == f"{provider_id}::gpt-4o"
    chosen = selection.select_for_role(settings.data_dir, "chat", model_key=key)
    assert chosen.profile is None
    assert chosen.reason is not None and "turned off" in chosen.reason

    removed = client.post(
        f"/api/models/providers/{provider_id}/models/remove",
        json={"model_id": "gpt-4o-mini"},
    )
    assert removed.status_code == 200
    assert [item["model_id"] for item in removed.json()["providers"][0]["models"]] == [
        "gpt-4o"
    ]
    missing = client.post(
        f"/api/models/providers/{provider_id}/models/remove",
        json={"model_id": "gpt-4o-mini"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "model_not_found"


def test_sync_marks_missing_models_unavailable_and_task_models_can_be_chosen(
    client: TestClient, settings: AppSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = add_connection(client, kind="openai", model="", api_key="k")
    provider_id = added["providers"][0]["provider_id"]

    async def both(profile: profiles.Profile) -> list[model_client.ModelInfo]:
        return [
            model_client.ModelInfo(model_id="gpt-4o-mini", display_name="GPT-4o mini"),
            model_client.ModelInfo(model_id="gpt-4o", display_name="GPT-4o"),
        ]

    monkeypatch.setattr(model_client, "discover_models", both)
    assert client.post(f"/api/models/providers/{provider_id}/discover").status_code == 200
    imported = client.post(
        f"/api/models/providers/{provider_id}/import",
        json={"models": [{"model_id": "gpt-4o-mini"}, {"model_id": "gpt-4o"}]},
    )
    assert imported.status_code == 200
    mini_key = f"{provider_id}::gpt-4o-mini"
    full_key = f"{provider_id}::gpt-4o"

    saved = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "active_model_key": full_key,
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {},
            "model_assignments": {"brainstorming": mini_key},
        },
    )
    assert saved.status_code == 200
    assert saved.json()["active_model_key"] == full_key
    assert saved.json()["model_assignments"] == {"brainstorming": mini_key}

    chat = selection.select_for_role(settings.data_dir, "chat")
    assert chat.profile is not None and chat.profile.model == "gpt-4o"
    writing = selection.select_for_role(settings.data_dir, "brainstorming")
    assert writing.profile is not None and writing.profile.model == "gpt-4o-mini"
    explicit = selection.select_for_role(settings.data_dir, "chat", model_key=mini_key)
    assert explicit.profile is not None and explicit.profile.model == "gpt-4o-mini"

    unknown = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": provider_id,
            "active_model_key": "nope::missing",
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {},
            "model_assignments": {},
        },
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "provider_invalid"

    async def only_mini(profile: profiles.Profile) -> list[model_client.ModelInfo]:
        return [model_client.ModelInfo(model_id="gpt-4o-mini", display_name="GPT-4o mini")]

    monkeypatch.setattr(model_client, "discover_models", only_mini)
    synced = client.post(f"/api/models/providers/{provider_id}/discover")
    assert synced.status_code == 200
    assert synced.json()["models"] == [
        {
            "model_id": "gpt-4o-mini",
            "display_name": "GPT-4o mini",
            "description": "",
            "capabilities": [],
            "context_window": None,
            "max_output_tokens": None,
            "category": "chat",
            "imported": True,
            "enabled": True,
            "available": True,
        }
    ]
    screen = client.get("/api/models").json()
    entries = {item["model_id"]: item for item in screen["providers"][0]["models"]}
    assert entries["gpt-4o"]["available"] is False
    assert [item["key"] for item in screen["available_models"]] == [mini_key]
    gone = selection.select_for_role(settings.data_dir, "chat", model_key=full_key)
    assert gone.profile is None
    assert gone.reason is not None and "no longer offered" in gone.reason


def test_switching_only_the_default_connection_moves_the_default_model(
    client: TestClient, settings: AppSettings
) -> None:
    first = add_connection(client, model="qwen2.5:7b")["providers"][0]
    second = add_connection(client, kind="lmstudio", model="mistral:7b")["providers"][1]

    switched = client.put(
        "/api/models/routing",
        json={
            "active_provider_id": second["provider_id"],
            "free_only": False,
            "daily_request_limit": None,
            "assignments": {},
        },
    )
    assert switched.status_code == 200
    assert switched.json()["active_provider_id"] == second["provider_id"]
    assert switched.json()["active_model_key"] == f"{second['provider_id']}::mistral:7b"
    chosen = selection.select_for_role(settings.data_dir, "chat")
    assert chosen.profile is not None
    assert chosen.profile.provider_id == second["provider_id"]
    assert chosen.profile.model == "mistral:7b"
    assert first["provider_id"] != second["provider_id"]
