"""Connection to an AI model for the chat interface.

Phase 4 needs one real way to talk to a model. Novellire uses the
OpenAI-compatible chat format, which local servers (Ollama, LM Studio) and
cloud providers (OpenAI, OpenRouter) all understand.

Native provider integrations, per-agent model assignment, free-only mode and
full key management arrive in Phase 5. Until then the connection settings live
in the application data folder, never inside a novel folder.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import status

from app.core.exceptions import NovellireError
from app.core.logging import get_logger

logger = get_logger("chat.providers")

#: File in the application data folder that holds the model connection.
PROVIDER_FILE = "provider.json"

#: Safe default: a local model server, which needs no key and no payment.
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"


class ProviderError(NovellireError):
    """The AI model could not answer."""

    code = "chat_provider_error"
    http_status = status.HTTP_502_BAD_GATEWAY
    default_message = "The AI model could not answer. Your conversation is safe."


@dataclass(frozen=True)
class ProviderConfig:
    """Where the chat model lives and how to call it."""

    base_url: str = DEFAULT_BASE_URL
    model: str = ""
    api_key: str = ""
    temperature: float = 0.7
    max_output_tokens: int = 2048
    timeout_seconds: float = 120.0

    @property
    def configured(self) -> bool:
        return bool(self.base_url.strip()) and bool(self.model.strip())

    def public(self) -> dict[str, Any]:
        """Describe this connection without the secret."""

        return {
            "base_url": self.base_url,
            "model": self.model,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "timeout_seconds": self.timeout_seconds,
            "has_api_key": bool(self.api_key),
            "configured": self.configured,
        }


def provider_path(data_dir: Path) -> Path:
    return data_dir / PROVIDER_FILE


def load_provider(data_dir: Path) -> ProviderConfig:
    """Read the saved connection, or return the local default."""

    path = provider_path(data_dir)
    if not path.is_file():
        return ProviderConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("The model connection file could not be read; using the default.")
        return ProviderConfig()
    if not isinstance(data, dict):
        return ProviderConfig()
    return ProviderConfig(
        base_url=str(data.get("base_url") or DEFAULT_BASE_URL),
        model=str(data.get("model") or ""),
        api_key=str(data.get("api_key") or ""),
        temperature=float(data.get("temperature", 0.7)),
        max_output_tokens=int(data.get("max_output_tokens", 2048)),
        timeout_seconds=float(data.get("timeout_seconds", 120.0)),
    )


def save_provider(data_dir: Path, config: ProviderConfig) -> None:
    """Write the connection settings, readable by this user only where possible."""

    data_dir.mkdir(parents=True, exist_ok=True)
    path = provider_path(data_dir)
    temporary = path.with_suffix(".tmp")
    payload = asdict(config)
    try:
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        if os.name == "posix":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    logger.info("Saved the model connection (base_url=%s, model=%s)", config.base_url, config.model)


def _headers(config: ProviderConfig) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    return headers


def _endpoint(config: ProviderConfig, suffix: str) -> str:
    return f"{config.base_url.rstrip('/')}/{suffix.lstrip('/')}"


def _explain_status(code: int) -> ProviderError:
    if code in (401, 403):
        return ProviderError(
            "The AI provider refused the key. Check the key in Settings.",
            details={"status": code},
        )
    if code == 429:
        return ProviderError(
            "The AI provider has reached its usage limit. Your conversation is safe. "
            "Try again later, or choose another model in Settings.",
            details={"status": code},
        )
    if code == 404:
        return ProviderError(
            "The AI provider does not offer that model. Check the model name in Settings.",
            details={"status": code},
        )
    return ProviderError(
        f"The AI provider returned an error (code {code}). Your conversation is safe.",
        details={"status": code},
    )


async def stream_completion(
    config: ProviderConfig, messages: list[dict[str, str]]
) -> AsyncIterator[str]:
    """Yield the answer text from the model, piece by piece."""

    if not config.configured:
        raise ProviderError(
            "No AI model is connected yet. Add one in Settings to start chatting."
        )

    payload: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "stream": True,
        "temperature": config.temperature,
        "max_tokens": config.max_output_tokens,
    }
    timeout = httpx.Timeout(
        connect=10.0, read=config.timeout_seconds, write=30.0, pool=10.0
    )

    try:
        async with httpx.AsyncClient(timeout=timeout) as client, client.stream(
            "POST",
            _endpoint(config, "chat/completions"),
            headers=_headers(config),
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
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    text = delta.get("content")
                    if text:
                        yield str(text)
    except httpx.HTTPError as exc:
        logger.warning("The AI model could not be reached: %s", type(exc).__name__)
        raise ProviderError(
            "Novellire cannot reach the AI model. Check the connection address in Settings, "
            "and make sure the model server is running.",
            details={"reason": "unreachable"},
        ) from exc


async def list_models(config: ProviderConfig) -> list[str]:
    """Ask the provider which models it offers (used by the Settings test)."""

    if not config.base_url.strip():
        raise ProviderError("Set the connection address first.")
    timeout = httpx.Timeout(connect=8.0, read=20.0, write=10.0, pool=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                _endpoint(config, "models"), headers=_headers(config)
            )
    except httpx.HTTPError as exc:
        raise ProviderError(
            "Novellire cannot reach that address. Check it and make sure the server is running.",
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
    "DEFAULT_BASE_URL",
    "PROVIDER_FILE",
    "ProviderConfig",
    "ProviderError",
    "list_models",
    "load_provider",
    "provider_path",
    "save_provider",
    "stream_completion",
]
