"""Talking to an AI service through the OpenAI-compatible chat format.

Local servers (Ollama, LM Studio) and cloud services (OpenAI, OpenRouter,
Gemini's compatible endpoint) all understand this format, so one client covers
every saved connection. Errors are written for the author, not for a developer.
"""

from __future__ import annotations

import json
import re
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


@dataclass(frozen=True)
class ModelInfo:
    """What a provider told Novellire about one discovered model."""

    model_id: str
    display_name: str
    description: str = ""
    capabilities: tuple[str, ...] = ()
    context_window: int | None = None
    max_output_tokens: int | None = None
    category: str = "chat"

    def public(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "display_name": self.display_name,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "context_window": self.context_window,
            "max_output_tokens": self.max_output_tokens,
            "category": self.category,
        }


def _headers(profile: Profile) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if profile.api_key:
        headers["Authorization"] = f"Bearer {profile.api_key}"
    return headers


def _endpoint(profile: Profile, suffix: str) -> str:
    return f"{profile.base_url.rstrip('/')}/{suffix.lstrip('/')}"


#: Models that think before they answer. Novellire asks them to answer directly.
_DIRECT_MODELS = ("qwen3", "deepseek-r1-distill-qwen3")


def _direct_answer_fields(profile: Profile) -> dict[str, str]:
    """Turn thinking off for models that support it, so answers come faster.

    Ollama, and services that copy its OpenAI-compatible API, read the effort
    "none" as "do not think". Models without thinking ignore the field.
    """

    name = profile.model.strip().lower()
    if any(name.startswith(prefix) for prefix in _DIRECT_MODELS):
        return {"reasoning_effort": "none"}
    return {}


def _explain_status(code: int, *, discovering: bool = False) -> ProviderError:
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
        if discovering:
            return ProviderError(
                "The AI service did not offer a model list at that address. Check the address "
                "(it usually ends with /v1) and try again.",
                details={"status": code},
            )
        return ProviderError(
            "The AI service does not offer that model. Check the model name in Settings.",
            details={"status": code},
        )
    retryable = code in (500, 502, 503, 504)
    return ProviderError(
        f"The AI service returned an error (code {code}). Your conversation is safe.",
        details={"status": code, "retryable": retryable},
    )


def _stream_error(event: Any) -> ProviderError | None:
    """Turn an error object sent inside a stream into a clear, author-facing error."""

    payload = event
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if not isinstance(payload, dict) or "error" not in payload:
        return None
    error = payload.get("error")
    if not isinstance(error, dict):
        error = {}
    code = error.get("code")
    if not isinstance(code, int):
        code = None
    if code in (401, 403, 404, 429):
        base = _explain_status(code)
        return ProviderError(base.message, details={"status": code, "reason": "stream_error"})
    if code is not None:
        logger.warning("The AI service sent error code %s inside the stream", code)
        return ProviderError(
            f"The AI service stopped partway through its answer (code {code}). "
            "Try the step again.",
            details={"status": code, "reason": "stream_error", "retryable": True},
        )
    message = str(error.get("message") or "").strip()
    logger.warning("The AI service sent an error inside the stream: %s", message[:200])
    return ProviderError(
        "The AI service stopped partway through its answer. Try the step again.",
        details={"reason": "stream_error", "retryable": True},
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
        **_direct_answer_fields(profile),
    }
    if profile.max_output_tokens is not None:
        payload["max_tokens"] = profile.max_output_tokens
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

            done_seen = False
            finish_reason: str | None = None
            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done_seen = True
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                error = _stream_error(event)
                if error is not None:
                    raise error
                if usage is not None:
                    _read_usage(event, usage)
                if not isinstance(event, dict):
                    continue
                for choice in event.get("choices") or []:
                    if not isinstance(choice, dict):
                        continue
                    delta = choice.get("delta") or {}
                    if isinstance(delta, dict):
                        text = delta.get("content")
                        if text:
                            yield str(text)
                    reason = choice.get("finish_reason")
                    if reason:
                        finish_reason = str(reason)
            if finish_reason in ("length", "content_filter"):
                raise ProviderError(
                    "The AI service stopped its answer early (length limit or content "
                    "filter). The text was not saved. Try the step again.",
                    details={"reason": "length_limit"},
                )
            if not done_seen and finish_reason is None:
                raise ProviderError(
                    "The AI service closed the connection before the answer was complete. "
                    "The text was not saved. Try the step again.",
                    details={"reason": "stream_incomplete", "retryable": True},
                )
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


async def _fetch_model_payload(profile: Profile) -> Any:
    """Ask a service for its model list and return the decoded JSON."""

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
        raise _explain_status(response.status_code, discovering=True)

    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError("That address did not answer with a model list.") from exc


def _model_entries(payload: Any) -> list[Any]:
    """Read the common model-list shapes used by compatible services."""

    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "models"):
            entries = payload.get(key)
            if isinstance(entries, list):
                return entries
    return []


async def list_models(profile: Profile) -> list[str]:
    """Ask the service which models it offers (used by the legacy test route)."""

    entries = _model_entries(await _fetch_model_payload(profile))
    models: list[str] = []
    for entry in entries:
        if isinstance(entry, dict) and entry.get("id"):
            models.append(str(entry["id"]))
    return sorted(models)


_REASONING_PATTERN = re.compile(
    r"(^|[/:_-])(o1|o3|o4|r1|qwq|thinking|reasoner|reasoning)([/:_-]|$)|reason|thinking",
    re.IGNORECASE,
)
_CODE_PATTERN = re.compile(r"code|coder|codestral|devstral", re.IGNORECASE)
_EMBEDDING_PATTERN = re.compile(r"embed|bge-|e5-|nomic-embed|text-embedding", re.IGNORECASE)
_IMAGE_PATTERN = re.compile(
    r"dall-e|gpt-image|stable-diffusion|sdxl|imagen|flux|image", re.IGNORECASE
)
_AUDIO_PATTERN = re.compile(
    r"whisper|tts|text-to-speech|speech|audio|transcrib|voice", re.IGNORECASE
)
_VISION_PATTERN = re.compile(r"vision|[-_]vl\b|llava|pixtral|gemma3", re.IGNORECASE)


def _first_int(entry: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = entry.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            number = int(value.strip())
            if number > 0:
                return number
    return None


def _nested_dict(entry: dict[str, Any], key: str) -> dict[str, Any]:
    value = entry.get(key)
    return value if isinstance(value, dict) else {}


def _modalities(entry: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    for container in (entry, _nested_dict(entry, "architecture"), _nested_dict(entry, "metadata")):
        for key in ("input_modalities", "output_modalities", "modalities"):
            value = container.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        found.add(item.strip().lower())
            elif isinstance(value, dict):
                for name, enabled in value.items():
                    if enabled and isinstance(name, str):
                        found.add(name.strip().lower())
            elif isinstance(value, str):
                found.add(value.strip().lower())
    return found


def _raw_capabilities(entry: dict[str, Any]) -> tuple[set[str], bool]:
    tags: set[str] = set()
    explicit = entry.get("capabilities")
    if isinstance(explicit, dict):
        for name, enabled in explicit.items():
            if enabled and isinstance(name, str):
                tags.add(name.strip().lower())
    elif isinstance(explicit, list):
        for item in explicit:
            if isinstance(item, str):
                tags.add(item.strip().lower())
    supported = entry.get("supported_parameters")
    if isinstance(supported, list):
        for item in supported:
            if isinstance(item, str):
                tags.add(item.strip().lower())
    free = False
    pricing = entry.get("pricing")
    if isinstance(pricing, dict):
        prompt_price = str(pricing.get("prompt", "")).strip()
        completion_price = str(pricing.get("completion", "")).strip()
        if prompt_price in {"0", "0.0", "0.00"} and completion_price in {
            "0",
            "0.0",
            "0.00",
        }:
            free = True
    return tags, free


def _normalise_model_id(profile: Profile, value: str) -> str:
    model_id = value.strip()[:300]
    if profile.kind == "gemini" and model_id.startswith("models/"):
        model_id = model_id[len("models/") :]
    return model_id


def _model_info(profile: Profile, raw: Any) -> ModelInfo | None:
    if isinstance(raw, str):
        entry: dict[str, Any] = {"id": raw}
    elif isinstance(raw, dict):
        entry = raw
    else:
        return None
    identifier = entry.get("id") or entry.get("name") or entry.get("model")
    if not isinstance(identifier, str) or not identifier.strip():
        return None
    model_id = _normalise_model_id(profile, identifier)
    if not model_id:
        return None

    lower = model_id.lower()
    type_value = str(entry.get("type") or entry.get("model_type") or "").lower()
    raw_tags, free = _raw_capabilities(entry)
    modalities = _modalities(entry)
    combined = " ".join(sorted(raw_tags)) + " " + " ".join(sorted(modalities))
    hint = lower + " " + type_value + " " + combined

    category = "chat"
    if "embed" in type_value or _EMBEDDING_PATTERN.search(lower) or "embedding" in raw_tags:
        category = "embedding"
    elif (
        _IMAGE_PATTERN.search(lower)
        or "image" in type_value
        or ("image" in raw_tags and "chat" not in raw_tags)
    ):
        category = "image"
    elif _AUDIO_PATTERN.search(lower) or "audio" in type_value:
        category = "audio"
    elif _REASONING_PATTERN.search(hint) or any(
        tag in raw_tags for tag in ("reasoning", "thinking", "include_reasoning")
    ):
        category = "reasoning"
    elif _CODE_PATTERN.search(lower):
        category = "code"

    capabilities: list[str] = []

    def add(tag: str) -> None:
        if tag not in capabilities and len(capabilities) < 10:
            capabilities.append(tag)

    if category in {"chat", "reasoning", "code"}:
        add("chat")
    if category != "chat":
        add(category)
    if category == "reasoning":
        add("reasoning")
    if category == "code":
        add("code")
    if (
        "vision" in raw_tags
        or "image" in modalities
        or "vision" in combined
        or _VISION_PATTERN.search(lower)
    ) and category not in {"embedding", "image", "audio"}:
        add("vision")
    if (
        any(tag in raw_tags for tag in ("tools", "tool_use", "function_calling", "functions"))
        or "tools" in combined
        or bool(entry.get("tool_support"))
    ) and category not in {"embedding", "image", "audio"}:
        add("tools")
    if free:
        add("free")

    description_value = entry.get("description")
    description = ""
    if isinstance(description_value, str):
        cleaned = description_value.strip()
        if cleaned:
            description = cleaned[:1200] + ("…" if len(cleaned) > 1200 else "")

    name_value = entry.get("display_name") or entry.get("displayName") or entry.get("name")
    display_name = model_id
    if isinstance(name_value, str) and name_value.strip():
        candidate = " ".join(name_value.split())[:160]
        # OpenRouter uses "vendor/model" as name; prefer the readable path.
        display_name = candidate

    top_provider = _nested_dict(entry, "top_provider")
    context_window = _first_int(
        entry,
        (
            "context_length",
            "context_window",
            "max_context_tokens",
            "max_context_length",
            "max_position_embeddings",
            "inputTokenLimit",
        ),
    ) or _first_int(top_provider, ("context_length", "context_window")) or _first_int(
        _nested_dict(entry, "model_info"), ("context_length", "n_ctx_train")
    )
    max_output_tokens = _first_int(
        entry,
        ("max_completion_tokens", "max_output_tokens", "max_tokens", "outputTokenLimit"),
    ) or _first_int(top_provider, ("max_completion_tokens", "max_output_tokens"))

    return ModelInfo(
        model_id=model_id,
        display_name=display_name,
        description=description,
        capabilities=tuple(capabilities),
        context_window=context_window,
        max_output_tokens=max_output_tokens,
        category=category,
    )


async def discover_models(profile: Profile) -> list[ModelInfo]:
    """Fetch and describe every model a service offers.

    Different compatible services return different fields. Missing details are
    left empty; Novellire never invents a context window or capability.
    """

    entries = _model_entries(await _fetch_model_payload(profile))
    seen: set[str] = set()
    models: list[ModelInfo] = []
    for raw in entries:
        info = _model_info(profile, raw)
        if info is None or info.model_id in seen:
            continue
        seen.add(info.model_id)
        models.append(info)
    category_order = ("chat", "reasoning", "code", "embedding", "image", "audio", "other")
    models.sort(
        key=lambda item: (
            category_order.index(item.category) if item.category in category_order else 99,
            item.display_name.lower(),
            item.model_id,
        )
    )
    return models


__all__ = [
    "READ_TIMEOUT_SECONDS",
    "ModelInfo",
    "ProviderError",
    "StreamUsage",
    "discover_models",
    "list_models",
    "stream_completion",
]
