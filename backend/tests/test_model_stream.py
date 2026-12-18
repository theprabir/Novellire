"""Tests for the stream reader: cut-off and in-stream error answers must fail."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import pytest
from app.models import client as model_client
from app.models import profiles

PROFILE = profiles.Profile(
    provider_id="test-provider",
    kind="custom",
    name="Test model",
    base_url="http://127.0.0.1:11434/v1",
    model="test-model",
)


class _FakeStream:
    status_code = 200

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    async def aread(self) -> bytes:
        return b""

    async def __aenter__(self) -> "_FakeStream":
        return self

    async def __aexit__(self, *_args: object) -> bool:
        return False

    async def aiter_lines(self) -> AsyncIterator[str]:
        for line in self._lines:
            yield line


def install_stream(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> None:
    class _FakeClient:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FakeClient":
            return self

        async def __aexit__(self, *_args: object) -> bool:
            return False

        def stream(self, *_args: object, **_kwargs: object) -> _FakeStream:
            return _FakeStream(lines)

    monkeypatch.setattr(model_client.httpx, "AsyncClient", _FakeClient)


def data_line(payload: object) -> str:
    return "data: " + json.dumps(payload)


async def collect() -> str:
    parts: list[str] = []
    async for piece in model_client.stream_completion(PROFILE, []):
        parts.append(piece)
    return "".join(parts)


@pytest.mark.anyio
async def test_a_complete_stream_returns_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    install_stream(
        monkeypatch,
        [
            data_line({"choices": [{"delta": {"content": "Hello "}}]}),
            data_line({"choices": [{"delta": {"content": "there."}, "finish_reason": "stop"}]}),
            "data: [DONE]",
        ],
    )
    assert await collect() == "Hello there."


@pytest.mark.anyio
async def test_an_error_inside_the_stream_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_stream(
        monkeypatch,
        [
            data_line({"choices": [{"delta": {"content": "Half an answer"}}]}),
            data_line([{"error": {"code": 503, "message": "high demand"}}]),
        ],
    )
    with pytest.raises(model_client.ProviderError) as caught:
        await collect()
    assert caught.value.details.get("reason") == "stream_error"
    assert caught.value.details.get("retryable") is True


@pytest.mark.anyio
async def test_a_stream_without_an_end_marker_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_stream(
        monkeypatch,
        [data_line({"choices": [{"delta": {"content": "Half an answer"}}]})],
    )
    with pytest.raises(model_client.ProviderError) as caught:
        await collect()
    assert caught.value.details.get("reason") == "stream_incomplete"


@pytest.mark.anyio
async def test_a_length_cut_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    install_stream(
        monkeypatch,
        [
            data_line({"choices": [{"delta": {"content": "Cut"}, "finish_reason": "length"}]}),
            "data: [DONE]",
        ],
    )
    with pytest.raises(model_client.ProviderError) as caught:
        await collect()
    assert caught.value.details.get("reason") == "length_limit"
