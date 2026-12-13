"""Saved model connections and the rules for using them.

The registry lives in the application data folder (``models.json``), never in a
novel folder, so changing a connection never touches story data and exporting a
novel never carries a key. One connection holds one model.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from fastapi import status

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.models.presets import preset_for
from app.models.roles import get_role

logger = get_logger("models.profiles")

#: File in the application data folder that holds the connections.
MODELS_FILE = "models.json"

#: Phase 4 file, converted on first read of the new file.
LEGACY_PROVIDER_FILE = "provider.json"

#: A guard against a broken file flooding the settings screen.
MAX_PROVIDERS = 20


class ProviderNotFoundError(NovellireError):
    """That model connection is not saved."""

    code = "provider_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "That model connection is not saved in Novellire."


class ProviderInvalidError(NovellireError):
    """A model connection cannot be saved with these values."""

    code = "provider_invalid"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "That model connection cannot be saved. Check the name, address and model."


@dataclass(frozen=True)
class Profile:
    """One saved connection: an address, a model and an optional key."""

    provider_id: str
    kind: str
    name: str
    base_url: str
    model: str = ""
    api_key: str = ""
    charges_money: bool = False
    temperature: float = 0.7
    max_output_tokens: int = 2048

    @property
    def configured(self) -> bool:
        return bool(self.base_url.strip()) and bool(self.model.strip())

    def public(self) -> dict[str, Any]:
        """Describe this connection without the secret."""

        return {
            "provider_id": self.provider_id,
            "kind": self.kind,
            "name": self.name,
            "base_url": self.base_url,
            "model": self.model,
            "charges_money": self.charges_money,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "has_api_key": bool(self.api_key),
            "configured": self.configured,
        }


@dataclass(frozen=True)
class Registry:
    """Every saved connection plus the way Novellire chooses between them."""

    providers: tuple[Profile, ...] = ()
    active_provider_id: str | None = None
    free_only: bool = False
    daily_request_limit: int | None = None
    assignments: dict[str, str] = field(default_factory=dict)

    def find(self, provider_id: str | None) -> Profile | None:
        if not provider_id:
            return None
        return next((item for item in self.providers if item.provider_id == provider_id), None)

    def active(self) -> Profile | None:
        return self.find(self.active_provider_id)

    def for_role(self, role_id: str) -> Profile | None:
        """The connection a writing task uses, or the active one."""

        return self.find(self.assignments.get(role_id)) or self.active()

    def public(self) -> dict[str, Any]:
        return {
            "providers": [item.public() for item in self.providers],
            "active_provider_id": self.active_provider_id,
            "free_only": self.free_only,
            "daily_request_limit": self.daily_request_limit,
            "assignments": dict(self.assignments),
        }


def models_path(data_dir: Path) -> Path:
    return data_dir / MODELS_FILE


def _clean_name(value: str, fallback: str) -> str:
    name = " ".join(value.split()) or fallback
    return name[:80]


def _clean_temperature(value: float) -> float:
    return min(2.0, max(0.0, round(float(value), 2)))


def _clean_max_output(value: int) -> int:
    return min(32000, max(1, int(value)))


def _clean_address(value: str) -> str:
    address = value.strip().rstrip("/")
    if not address:
        raise ProviderInvalidError("Type the address of the AI service. For example http://127.0.0.1:11434/v1.")
    if not address.startswith(("http://", "https://")):
        raise ProviderInvalidError("The address must start with http:// or https://.")
    if len(address) > 500:
        raise ProviderInvalidError("The address is too long.")
    return address


def _normalise_assignments(values: dict[str, Any]) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for role_id, provider_id in values.items():
        get_role(role_id)  # raises a readable error for an unknown task
        if provider_id:
            assignments[role_id] = str(provider_id)
    return assignments


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _profile_from_record(data: dict[str, Any]) -> Profile | None:
    provider_id = str(data.get("provider_id") or "")
    base_url = str(data.get("base_url") or "").strip()
    if not provider_id or not base_url:
        return None
    kind = str(data.get("kind") or "custom")
    preset = preset_for(kind)
    return Profile(
        provider_id=provider_id,
        kind=kind,
        name=_clean_name(str(data.get("name") or ""), preset.label if preset else "AI service"),
        base_url=base_url,
        model=str(data.get("model") or ""),
        api_key=str(data.get("api_key") or ""),
        charges_money=bool(data.get("charges_money", False)),
        temperature=_clean_temperature(data.get("temperature", 0.7)),
        max_output_tokens=_clean_max_output(data.get("max_output_tokens", 2048)),
    )


def _legacy_profile(data: dict[str, Any]) -> Profile | None:
    """Turn the single Phase 4 connection into one saved connection."""

    base_url = str(data.get("base_url") or "").strip()
    model = str(data.get("model") or "")
    api_key = str(data.get("api_key") or "")
    if not base_url or (not model and not api_key):
        return None
    paid = any(
        host in base_url
        for host in ("api.openai.com", "openrouter.ai", "generativelanguage.googleapis.com")
    )
    return Profile(
        provider_id=uuid.uuid4().hex[:12],
        kind="custom",
        name="My model",
        base_url=base_url.rstrip("/"),
        model=model,
        api_key=api_key,
        charges_money=paid,
        temperature=_clean_temperature(data.get("temperature", 0.7)),
        max_output_tokens=_clean_max_output(data.get("max_output_tokens", 2048)),
    )


def _load(data_dir: Path) -> Registry:
    path = models_path(data_dir)
    data = _read_json(path) if path.is_file() else None

    if data is None:
        legacy_path = data_dir / LEGACY_PROVIDER_FILE
        legacy = _read_json(legacy_path) if legacy_path.is_file() else None
        profile = _legacy_profile(legacy) if legacy else None
        if profile is None:
            return Registry()
        logger.info("Moved the Phase 4 model connection into the model list.")
        return Registry(providers=(profile,), active_provider_id=profile.provider_id)

    providers: list[Profile] = []
    for record in data.get("providers") or []:
        if not isinstance(record, dict):
            continue
        profile = _profile_from_record(record)
        if profile is not None:
            providers.append(profile)

    active = data.get("active_provider_id")
    active_id = str(active) if active else None
    if active_id and not any(item.provider_id == active_id for item in providers):
        active_id = providers[0].provider_id if providers else None

    limit = data.get("daily_request_limit")
    assignments: dict[str, Any] = data.get("assignments") or {}
    return Registry(
        providers=tuple(providers[:MAX_PROVIDERS]),
        active_provider_id=active_id,
        free_only=bool(data.get("free_only", False)),
        daily_request_limit=int(limit) if isinstance(limit, int) and limit > 0 else None,
        assignments=_normalise_assignments(assignments) if isinstance(assignments, dict) else {},
    )


def load_registry(data_dir: Path) -> Registry:
    """Read the saved connections, or an empty registry."""

    try:
        return _load(data_dir)
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("The model list could not be read: %s", type(exc).__name__)
        return Registry()


def _payload(registry: Registry) -> dict[str, Any]:
    return {
        "version": 1,
        "active_provider_id": registry.active_provider_id,
        "free_only": registry.free_only,
        "daily_request_limit": registry.daily_request_limit,
        "assignments": dict(registry.assignments),
        "providers": [asdict(item) for item in registry.providers],
    }


def save_registry(data_dir: Path, registry: Registry) -> None:
    """Write the connections, readable by this user only where the system allows."""

    data_dir.mkdir(parents=True, exist_ok=True)
    path = models_path(data_dir)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(_payload(registry), indent=2), encoding="utf-8")
        if os.name == "posix":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


# -- changes ------------------------------------------------------------------


def add_profile(
    data_dir: Path,
    *,
    kind: str,
    name: str | None,
    base_url: str | None,
    model: str,
    api_key: str | None,
    charges_money: bool | None,
    temperature: float = 0.7,
    max_output_tokens: int = 2048,
) -> tuple[Registry, Profile]:
    """Save a new connection and make it the active one when it is the first."""

    registry = load_registry(data_dir)
    if len(registry.providers) >= MAX_PROVIDERS:
        raise ProviderInvalidError(
            f"Novellire keeps at most {MAX_PROVIDERS} model connections. Remove one first."
        )

    preset = preset_for(kind)
    if preset is None:
        raise ProviderInvalidError("That kind of AI service is not known.")
    address = _clean_address(base_url if base_url is not None else preset.base_url)
    profile = Profile(
        provider_id=uuid.uuid4().hex[:12],
        kind=preset.kind,
        name=_clean_name(name or "", preset.label),
        base_url=address,
        model=model.strip()[:200],
        api_key=(api_key or "").strip(),
        charges_money=preset.charges_money if charges_money is None else charges_money,
        temperature=_clean_temperature(temperature),
        max_output_tokens=_clean_max_output(max_output_tokens),
    )
    updated = Registry(
        providers=(*registry.providers, profile),
        active_provider_id=registry.active_provider_id or profile.provider_id,
        free_only=registry.free_only,
        daily_request_limit=registry.daily_request_limit,
        assignments=registry.assignments,
    )
    save_registry(data_dir, updated)
    logger.info("Saved model connection %s (%s)", profile.name, profile.kind)
    return updated, profile


def update_profile(
    data_dir: Path,
    provider_id: str,
    *,
    name: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    charges_money: bool | None = None,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> tuple[Registry, Profile]:
    """Change one connection. ``api_key=None`` keeps the saved key."""

    registry = load_registry(data_dir)
    current = registry.find(provider_id)
    if current is None:
        raise ProviderNotFoundError()

    updated_profile = replace(
        current,
        name=_clean_name(name, current.name) if name is not None else current.name,
        base_url=_clean_address(base_url) if base_url is not None else current.base_url,
        model=model.strip()[:200] if model is not None else current.model,
        api_key=api_key.strip() if api_key is not None else current.api_key,
        charges_money=charges_money if charges_money is not None else current.charges_money,
        temperature=(
            _clean_temperature(temperature) if temperature is not None else current.temperature
        ),
        max_output_tokens=(
            _clean_max_output(max_output_tokens)
            if max_output_tokens is not None
            else current.max_output_tokens
        ),
    )
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    updated = replace(registry, providers=providers)
    save_registry(data_dir, updated)
    return updated, updated_profile


def remove_profile(data_dir: Path, provider_id: str) -> Registry:
    """Remove a connection and every choice that pointed at it."""

    registry = load_registry(data_dir)
    if registry.find(provider_id) is None:
        raise ProviderNotFoundError()

    providers = tuple(item for item in registry.providers if item.provider_id != provider_id)
    assignments = {
        role: chosen for role, chosen in registry.assignments.items() if chosen != provider_id
    }
    active = registry.active_provider_id
    if active == provider_id:
        active = providers[0].provider_id if providers else None
    updated = replace(
        registry,
        providers=providers,
        active_provider_id=active,
        assignments=assignments,
    )
    save_registry(data_dir, updated)
    return updated


def update_routing(
    data_dir: Path,
    *,
    active_provider_id: str | None,
    free_only: bool,
    daily_request_limit: int | None,
    assignments: dict[str, str | None],
) -> Registry:
    """Change which connection the chat and each task use, and the limits."""

    registry = load_registry(data_dir)
    if active_provider_id is not None and registry.find(active_provider_id) is None:
        raise ProviderNotFoundError()

    merged = dict(registry.assignments)
    for role_id, provider_id in assignments.items():
        get_role(role_id)
        if provider_id:
            if registry.find(provider_id) is None:
                raise ProviderNotFoundError()
            merged[role_id] = provider_id
        else:
            merged.pop(role_id, None)

    limit = daily_request_limit
    if limit is not None and not (1 <= limit <= 1000):
        raise ProviderInvalidError("The daily request limit must be between 1 and 1000.")

    updated = replace(
        registry,
        active_provider_id=active_provider_id,
        free_only=free_only,
        daily_request_limit=limit,
    )
    updated = replace(updated, assignments=merged)
    save_registry(data_dir, updated)
    return updated


__all__ = [
    "LEGACY_PROVIDER_FILE",
    "MAX_PROVIDERS",
    "MODELS_FILE",
    "Profile",
    "ProviderInvalidError",
    "ProviderNotFoundError",
    "Registry",
    "add_profile",
    "load_registry",
    "models_path",
    "remove_profile",
    "save_registry",
    "update_profile",
    "update_routing",
]
