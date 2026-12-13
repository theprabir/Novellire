"""Talking to an AI service through the OpenAI-compatible chat format.

Local servers (Ollama, LM Studio) and cloud services (OpenAI, OpenRouter,
Gemini's compatible endpoint) all understand this format, so one client covers
every saved connection. Errors are written for the author, not for a developer.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import status

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.models.profiles import Profile

logger = get_logger("models.client")

#: How long Novellire waits for more answer text before it gives up.
READ_TIMEOUT_SECONDS = 120.0


class ProviderError(NovellireError):
    """The AI model could not answer."""

    code = "chat_provider_error"
    http_status = status.HTTP_502_BAD_GATEWAY
    default_message = "The AI model could not answer. Your conversation is safe."


@dataclass
class StreamUsage:
    """Token counts the service reported for one answer, when it reports any."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    @property
    def reported(self) -> bool:
        return self.prompt_tokens is not None or self.completion_tokens is not None


def _headers(profile: Profile) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if profile.api_key:
        headers["Authorization"] = f"Bearer {profile.api_key}"
    return headers


def _endpoint(profile: Profile, suffix: str) -> str:
    return f"{profile.base_url.rstrip('/')}/{suffix.lstrip('/')}"


def _explain_status(code: int) -> ProviderError:
    if code in (401, 403):
        return ProviderError(
            "The AI service refused the key. Check the key in Settings.",
            details={"status": code},
        )
    if code == 429:
        return ProviderError(
            "The AI service has reached its usage limit. Your conversation is safe. "
            "Try again later, or choose another model in Settings.",
            details={"status": code},
        )
    if code == 404:
        return ProviderError(
            "The AI service does not offer that model. Check the model name in Settings.",
            details={"status": code},
        )
    return ProviderError(
        f"The AI service returned an error (code {code}). Your conversation is safe.",
        details={"status": code},
    )


async def stream_completion(
    profile: Profile, messages: list[dict[str, str]], usage: StreamUsage | None = None
) -> AsyncIterator[str]:
    """Yield the answer text from the model, piece by piece."""

    if not profile.configured:
        raise ProviderError(
            "No AI model is connected yet. Add one in Settings to start chatting."
        )

    payload: dict[str, Any] = {
        "model": profile.model,
        "messages": messages,
        "stream": True,
        "temperature": profile.temperature,
        "max_tokens": profile.max_output_tokens,
    }
    timeout = httpx.Timeout(connect=10.0, read=READ_TIMEOUT_SECONDS, write=30.0, pool=10.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client, client.stream(
            "POST",
            _endpoint(profile, "chat/completions"),
            headers=_headers(profile),
            json=payload,
        ) as response:
            if response.status_code != 200:
                await response.aread()
                raise _explain_status(response.status_code)

            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if usage is not None:
                    _read_usage(event, usage)
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    text = delta.get("content")
                    if text:
                        yield str(text)
    except httpx.HTTPError as exc:
        logger.warning("The AI service could not be reached: %s", type(exc).__name__)
        raise ProviderError(
            "Novellire cannot reach the AI service. Check the connection address in Settings, "
            "and make sure the model server is running.",
            details={"reason": "unreachable"},
        ) from exc


def _read_usage(event: Any, usage: StreamUsage) -> None:
    """Keep the token counts when the service puts them in a stream chunk."""

    if not isinstance(event, dict):
        return
    reported = event.get("usage")
    if not isinstance(reported, dict):
        return
    if isinstance(reported.get("prompt_tokens"), int):
        usage.prompt_tokens = int(reported["prompt_tokens"])
    if isinstance(reported.get("completion_tokens"), int):
        usage.completion_tokens = int(reported["completion_tokens"])


async def list_models(profile: Profile) -> list[str]:
    """Ask the service which models it offers (used by the Settings test)."""

    if not profile.base_url.strip():
        raise ProviderError("Set the connection address first.")
    timeout = httpx.Timeout(connect=8.0, read=20.0, write=10.0, pool=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(_endpoint(profile, "models"), headers=_headers(profile))
    except httpx.HTTPError as exc:
        raise ProviderError(
            "Novellire cannot reach that address. Check it and make sure the service is running.",
            details={"reason": "unreachable"},
        ) from exc

    if response.status_code != 200:
        raise _explain_status(response.status_code)

    try:
        payload = response.json()
    except ValueError as exc:
        raise ProviderError("That address did not answer with a model list.") from exc

    entries = payload.get("data") if isinstance(payload, dict) else None
    models: list[str] = []
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("id"):
            models.append(str(entry["id"]))
    return sorted(models)


__all__ = [
    "READ_TIMEOUT_SECONDS",
    "ProviderError",
    "StreamUsage",
    "list_models",
    "stream_completion",
]
