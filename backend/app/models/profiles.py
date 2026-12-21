"""Saved model connections, imported models and the rules for using them.

The registry lives in the application data folder (``models.json``), never in a
novel folder, so changing a connection never touches story data and exporting a
novel never carries a key.

A connection belongs to one AI service (its address and optional key). The
models offered by that service are discovered live and kept separate from the
models the author explicitly imported. Only imported, enabled models can be
chosen for chat or for a writing task.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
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

#: A guard against importing an unreasonable number of models per connection.
MAX_IMPORTED_MODELS = 300

#: Separates the connection id and the model id in a model key.
MODEL_KEY_SEPARATOR = "::"

MODEL_CATEGORIES = ("chat", "reasoning", "code", "embedding", "image", "audio", "other")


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


class ModelNotFoundError(NovellireError):
    """That model is not imported for this connection."""

    code = "model_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "That model is not imported for this connection."


def make_model_key(provider_id: str, model_id: str) -> str:
    """Build the stable key for one imported model on one connection."""

    return f"{provider_id}{MODEL_KEY_SEPARATOR}{model_id}"


def split_model_key(key: str) -> tuple[str, str] | None:
    """Split a model key into connection id and model id, when it is valid."""

    if MODEL_KEY_SEPARATOR not in key:
        return None
    provider_id, model_id = key.split(MODEL_KEY_SEPARATOR, 1)
    if not provider_id or not model_id:
        return None
    return provider_id, model_id


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ImportedModel:
    """One model the author chose to import from a connection."""

    model_id: str
    display_name: str = ""
    description: str = ""
    capabilities: tuple[str, ...] = ()
    context_window: int | None = None
    max_output_tokens: int | None = None
    category: str = "chat"
    enabled: bool = True
    available: bool = True
    imported_at: str = ""

    def public(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "display_name": self.display_name or self.model_id,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "context_window": self.context_window,
            "max_output_tokens": self.max_output_tokens,
            "category": self.category or "chat",
            "enabled": self.enabled,
            "available": self.available,
            "imported_at": self.imported_at or None,
        }


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _clean_description(value: Any, limit: int = 1200) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "…"
    return cleaned


def _clean_capabilities(values: Any) -> tuple[str, ...]:
    if isinstance(values, str):
        raw: list[Any] = [values]
    elif isinstance(values, (list, tuple, set)):
        raw = list(values)
    else:
        raw = []
    seen: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        tag = " ".join(item.strip().lower().split())[:32]
        if tag and tag not in seen:
            seen.append(tag)
        if len(seen) >= 12:
            break
    return tuple(seen)


def _clean_optional_int(value: Any, maximum: int = 10_000_000) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return min(maximum, number)


def _clean_category(value: Any) -> str:
    if isinstance(value, str):
        category = value.strip().lower()
        if category in MODEL_CATEGORIES:
            return category
    return "chat"


def make_imported_model(
    *,
    model_id: str,
    display_name: Any = "",
    description: Any = "",
    capabilities: Any = (),
    context_window: Any = None,
    max_output_tokens: Any = None,
    category: Any = "chat",
    enabled: bool = True,
    available: bool = True,
    imported_at: str = "",
) -> ImportedModel:
    """Clean one model record before it is stored or returned."""

    cleaned_id = _clean_text(model_id, 300)
    if not cleaned_id:
        raise ProviderInvalidError("The model name is empty. Choose a model to import.")
    return ImportedModel(
        model_id=cleaned_id,
        display_name=_clean_text(display_name, 160) or cleaned_id,
        description=_clean_description(description),
        capabilities=_clean_capabilities(capabilities),
        context_window=_clean_optional_int(context_window),
        max_output_tokens=_clean_optional_int(max_output_tokens),
        category=_clean_category(category),
        enabled=bool(enabled),
        available=bool(available),
        imported_at=imported_at or _now(),
    )


@dataclass(frozen=True)
class Profile:
    """One saved connection: an address, a key and its imported models."""

    provider_id: str
    kind: str
    name: str
    base_url: str
    model: str = ""
    api_key: str = ""
    charges_money: bool = False
    temperature: float = 0.7
    max_output_tokens: int | None = None
    imported_models: tuple[ImportedModel, ...] = ()
    last_synced_at: str | None = None

    @property
    def model_entries(self) -> tuple[ImportedModel, ...]:
        """The stored imported models, with a legacy single model included."""

        if self.imported_models:
            return self.imported_models
        if self.model.strip():
            return (
                ImportedModel(
                    model_id=self.model.strip(),
                    display_name=self.model.strip(),
                    enabled=True,
                    available=True,
                ),
            )
        return ()

    @property
    def enabled_models(self) -> tuple[ImportedModel, ...]:
        return tuple(item for item in self.model_entries if item.enabled)

    @property
    def configured(self) -> bool:
        return bool(self.base_url.strip()) and bool(self.enabled_models)

    def public(self) -> dict[str, Any]:
        """Describe this connection without the secret."""

        entries = self.model_entries
        enabled = self.enabled_models
        primary = self.model.strip() or (enabled[0].model_id if enabled else "")
        return {
            "provider_id": self.provider_id,
            "kind": self.kind,
            "name": self.name,
            "base_url": self.base_url,
            "model": primary,
            "charges_money": self.charges_money,
            "temperature": self.temperature,
            "max_output_tokens": self.max_output_tokens,
            "has_api_key": bool(self.api_key),
            "configured": self.configured,
            "models": [item.public() for item in entries],
            "imported_model_count": len(entries),
            "enabled_model_count": len(enabled),
            "last_synced_at": self.last_synced_at,
        }


@dataclass(frozen=True)
class Registry:
    """Every saved connection plus the way Novellire chooses between them."""

    providers: tuple[Profile, ...] = ()
    active_provider_id: str | None = None
    free_only: bool = False
    daily_request_limit: int | None = None
    assignments: dict[str, str] = field(default_factory=dict)
    active_model_key: str | None = None
    model_assignments: dict[str, str] = field(default_factory=dict)

    def find(self, provider_id: str | None) -> Profile | None:
        if not provider_id:
            return None
        return next((item for item in self.providers if item.provider_id == provider_id), None)

    def active(self) -> Profile | None:
        return self.find(self.active_provider_id)

    def find_model(self, model_key: str | None) -> tuple[Profile, ImportedModel] | None:
        if not model_key:
            return None
        parsed = split_model_key(model_key)
        if parsed is None:
            return None
        provider_id, model_id = parsed
        profile = self.find(provider_id)
        if profile is None:
            return None
        entry = next((item for item in profile.model_entries if item.model_id == model_id), None)
        if entry is None:
            return None
        return profile, entry

    def _profile_for_model(
        self, profile: Profile, preferred_model: str | None = None
    ) -> Profile | None:
        entries = profile.model_entries
        enabled = [item for item in entries if item.enabled and item.available]
        chosen: ImportedModel | None = None
        if preferred_model:
            chosen = next((item for item in enabled if item.model_id == preferred_model), None)
        if chosen is None and profile.model:
            chosen = next((item for item in enabled if item.model_id == profile.model), None)
        if chosen is None and enabled:
            chosen = enabled[0]
        if chosen is None:
            return None
        return replace(profile, model=chosen.model_id)

    def _model_key_for_profile(self, profile: Profile) -> str | None:
        resolved = self._profile_for_model(profile)
        if resolved is None or not resolved.model:
            return None
        return make_model_key(profile.provider_id, resolved.model)

    def for_role(self, role_id: str) -> Profile | None:
        """The connection and model a writing task uses, or the default one."""

        assignment = self.model_assignments.get(role_id)
        if assignment:
            target = self.find_model(assignment)
            if target is not None:
                profile, entry = target
                if entry.enabled and entry.available:
                    return replace(profile, model=entry.model_id)

        legacy_provider = self.assignments.get(role_id)
        if legacy_provider:
            legacy_profile = self.find(legacy_provider)
            if legacy_profile is not None:
                resolved = self._profile_for_model(legacy_profile)
                if resolved is not None:
                    return resolved

        if self.active_model_key:
            target = self.find_model(self.active_model_key)
            if target is not None:
                profile, entry = target
                if entry.enabled and entry.available:
                    return replace(profile, model=entry.model_id)

        active = self.active()
        if active is not None:
            resolved = self._profile_for_model(active)
            if resolved is not None:
                return resolved

        for profile in self.providers:
            resolved = self._profile_for_model(profile)
            if resolved is not None:
                return resolved
        return None

    def default_model_key(self) -> str | None:
        if self.active_model_key:
            target = self.find_model(self.active_model_key)
            if target is not None and target[1].enabled and target[1].available:
                return self.active_model_key
        active = self.active()
        if active is not None:
            key = self._model_key_for_profile(active)
            if key:
                return key
        for profile in self.providers:
            key = self._model_key_for_profile(profile)
            if key:
                return key
        return None

    def available_models(self) -> list[dict[str, Any]]:
        """Only imported, enabled and currently available models."""

        models: list[dict[str, Any]] = []
        for profile in self.providers:
            preset = preset_for(profile.kind)
            local = bool(preset.local) if preset else False
            for entry in profile.model_entries:
                if not entry.enabled or not entry.available:
                    continue
                models.append(
                    {
                        "key": make_model_key(profile.provider_id, entry.model_id),
                        "provider_id": profile.provider_id,
                        "provider_name": profile.name,
                        "provider_kind": profile.kind,
                        "model_id": entry.model_id,
                        "display_name": entry.display_name or entry.model_id,
                        "description": entry.description,
                        "capabilities": list(entry.capabilities),
                        "context_window": entry.context_window,
                        "max_output_tokens": entry.max_output_tokens,
                        "category": entry.category or "chat",
                        "charges_money": profile.charges_money,
                        "local": local,
                    }
                )
        return models

    def public(self) -> dict[str, Any]:
        return {
            "providers": [item.public() for item in self.providers],
            "active_provider_id": self.active_provider_id,
            "active_model_key": self.active_model_key,
            "free_only": self.free_only,
            "daily_request_limit": self.daily_request_limit,
            "assignments": dict(self.assignments),
            "model_assignments": dict(self.model_assignments),
            "available_models": self.available_models(),
        }


def models_path(data_dir: Path) -> Path:
    return data_dir / MODELS_FILE


def _clean_name(value: str, fallback: str) -> str:
    name = " ".join(value.split()) or fallback
    return name[:80]


def _clean_temperature(value: float) -> float:
    return min(2.0, max(0.0, round(float(value), 2)))


def _clean_max_output(value: int | None) -> int | None:
    if value is None:
        return None
    return min(32000, max(1, int(value)))


def _clean_address(value: str) -> str:
    address = value.strip().rstrip("/")
    if not address:
        raise ProviderInvalidError(
            "Type the address of the AI service. For example http://127.0.0.1:11434/v1."
        )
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


def _normalise_model_assignments(values: dict[str, Any]) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for role_id, key in values.items():
        get_role(role_id)
        if key:
            assignments[role_id] = str(key)
    return assignments


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _imported_from_record(data: dict[str, Any]) -> ImportedModel | None:
    model_id = str(data.get("model_id") or data.get("id") or data.get("model") or "").strip()
    if not model_id:
        return None
    try:
        return make_imported_model(
            model_id=model_id,
            display_name=data.get("display_name") or data.get("name") or model_id,
            description=data.get("description") or "",
            capabilities=data.get("capabilities") or (),
            context_window=data.get("context_window"),
            max_output_tokens=data.get("max_output_tokens"),
            category=data.get("category") or "chat",
            enabled=bool(data.get("enabled", True)),
            available=bool(data.get("available", True)),
            imported_at=str(data.get("imported_at") or ""),
        )
    except ProviderInvalidError:
        return None


def _sync_primary(profile: Profile, preferred: str | None = None) -> Profile:
    """Keep ``model`` equal to an enabled imported model, or empty."""

    entries = profile.imported_models
    if not entries and profile.model.strip():
        entries = (
            ImportedModel(
                model_id=profile.model.strip(),
                display_name=profile.model.strip(),
                enabled=True,
                available=True,
            ),
        )
    enabled_ids = [item.model_id for item in entries if item.enabled]
    candidate = preferred if preferred is not None else profile.model.strip()
    if candidate not in enabled_ids:
        candidate = enabled_ids[0] if enabled_ids else ""
    return replace(profile, model=candidate, imported_models=entries)


def _profile_from_record(data: dict[str, Any]) -> Profile | None:
    provider_id = str(data.get("provider_id") or "")
    base_url = str(data.get("base_url") or "").strip()
    if not provider_id or not base_url:
        return None
    kind = str(data.get("kind") or "custom")
    preset = preset_for(kind)
    model = str(data.get("model") or "")
    raw_models: Any = data.get("imported_models")
    if not isinstance(raw_models, list):
        fallback_models: Any = data.get("models")
        raw_models = fallback_models if isinstance(fallback_models, list) else []

    imported: list[ImportedModel] = []
    seen: set[str] = set()
    for record in raw_models:
        if not isinstance(record, dict):
            continue
        entry = _imported_from_record(record)
        if entry is not None and entry.model_id not in seen:
            seen.add(entry.model_id)
            imported.append(entry)
    if not imported and model.strip():
        imported.append(
            make_imported_model(
                model_id=model.strip(),
                display_name=model.strip(),
                enabled=True,
                available=True,
            )
        )

    profile = Profile(
        provider_id=provider_id,
        kind=kind,
        name=_clean_name(str(data.get("name") or ""), preset.label if preset else "AI service"),
        base_url=base_url,
        model=model,
        api_key=str(data.get("api_key") or ""),
        charges_money=bool(data.get("charges_money", False)),
        temperature=_clean_temperature(data.get("temperature", 0.7)),
        max_output_tokens=_clean_max_output(data.get("max_output_tokens")),
        imported_models=tuple(imported[:MAX_IMPORTED_MODELS]),
        last_synced_at=(
            str(data["last_synced_at"]) if isinstance(data.get("last_synced_at"), str) else None
        ),
    )
    return _sync_primary(profile, preferred=model.strip() or None)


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
    imported = (
        (
            make_imported_model(
                model_id=model.strip(),
                display_name=model.strip(),
                enabled=True,
                available=True,
            ),
        )
        if model.strip()
        else ()
    )
    return Profile(
        provider_id=uuid.uuid4().hex[:12],
        kind="custom",
        name="My model",
        base_url=base_url.rstrip("/"),
        model=model.strip(),
        api_key=api_key,
        charges_money=paid,
        temperature=_clean_temperature(data.get("temperature", 0.7)),
        max_output_tokens=_clean_max_output(data.get("max_output_tokens")),
        imported_models=imported,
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
        return Registry(
            providers=(profile,),
            active_provider_id=profile.provider_id,
            active_model_key=(
                make_model_key(profile.provider_id, profile.model) if profile.model else None
            ),
        )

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

    active_model = data.get("active_model_key")
    active_model_key = str(active_model) if active_model else None
    limit = data.get("daily_request_limit")
    assignments: dict[str, Any] = data.get("assignments") or {}
    model_assignments: dict[str, Any] = data.get("model_assignments") or {}
    return Registry(
        providers=tuple(providers[:MAX_PROVIDERS]),
        active_provider_id=active_id,
        active_model_key=active_model_key,
        free_only=bool(data.get("free_only", False)),
        daily_request_limit=int(limit) if isinstance(limit, int) and limit > 0 else None,
        assignments=_normalise_assignments(assignments) if isinstance(assignments, dict) else {},
        model_assignments=(
            _normalise_model_assignments(model_assignments)
            if isinstance(model_assignments, dict)
            else {}
        ),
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
        "version": 2,
        "active_provider_id": registry.active_provider_id,
        "active_model_key": registry.active_model_key,
        "free_only": registry.free_only,
        "daily_request_limit": registry.daily_request_limit,
        "assignments": dict(registry.assignments),
        "model_assignments": dict(registry.model_assignments),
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


def _merge_imported(
    existing: tuple[ImportedModel, ...], incoming: list[ImportedModel]
) -> tuple[ImportedModel, ...]:
    """Add new models and refresh metadata of existing ones, without duplicates."""

    current = {item.model_id: item for item in existing}
    order = [item.model_id for item in existing]
    for raw in incoming:
        cleaned = make_imported_model(
            model_id=raw.model_id,
            display_name=raw.display_name,
            description=raw.description,
            capabilities=raw.capabilities,
            context_window=raw.context_window,
            max_output_tokens=raw.max_output_tokens,
            category=raw.category,
            enabled=True,
            available=True,
            imported_at=raw.imported_at,
        )
        previous = current.get(cleaned.model_id)
        if previous is None:
            current[cleaned.model_id] = cleaned
            order.append(cleaned.model_id)
        else:
            current[cleaned.model_id] = replace(
                previous,
                display_name=cleaned.display_name or previous.display_name,
                description=cleaned.description or previous.description,
                capabilities=cleaned.capabilities or previous.capabilities,
                context_window=cleaned.context_window or previous.context_window,
                max_output_tokens=cleaned.max_output_tokens or previous.max_output_tokens,
                category=cleaned.category if cleaned.category != "chat" else previous.category,
                available=True,
            )
    if len(order) > MAX_IMPORTED_MODELS:
        raise ProviderInvalidError(
            f"A connection can keep at most {MAX_IMPORTED_MODELS} imported models."
        )
    return tuple(current[model_id] for model_id in order)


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
    max_output_tokens: int | None = None,
    models: list[ImportedModel] | None = None,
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
    incoming = list(models or [])
    if model.strip():
        incoming.append(make_imported_model(model_id=model.strip(), display_name=model.strip()))
    imported = _merge_imported((), incoming)

    profile = Profile(
        provider_id=uuid.uuid4().hex[:12],
        kind=preset.kind,
        name=_clean_name(name or "", preset.label),
        base_url=address,
        model=model.strip(),
        api_key=(api_key or "").strip(),
        charges_money=preset.charges_money if charges_money is None else charges_money,
        temperature=_clean_temperature(temperature),
        max_output_tokens=_clean_max_output(max_output_tokens),
        imported_models=imported,
    )
    profile = _sync_primary(profile, preferred=model.strip() or None)
    active_provider = registry.active_provider_id or profile.provider_id
    active_model_key = registry.active_model_key
    if active_model_key is None and profile.model:
        active_model_key = make_model_key(profile.provider_id, profile.model)
    updated = Registry(
        providers=(*registry.providers, profile),
        active_provider_id=active_provider,
        active_model_key=active_model_key,
        free_only=registry.free_only,
        daily_request_limit=registry.daily_request_limit,
        assignments=registry.assignments,
        model_assignments=registry.model_assignments,
    )
    save_registry(data_dir, updated)
    logger.info("Saved model connection %s (%s)", profile.name, profile.kind)
    return updated, profile


class _Unset:
    """Marker for a field the caller did not change."""


UNSET = _Unset()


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
    max_output_tokens: int | _Unset | None = UNSET,
) -> tuple[Registry, Profile]:
    """Change one connection.

    ``name``, ``base_url``, ``api_key``, ``charges_money`` and ``temperature``
    keep their saved value when ``None``. For ``max_output_tokens`` the
    sentinel ``UNSET`` keeps the saved value; pass ``None`` to clear it.
    """

    registry = load_registry(data_dir)
    current = registry.find(provider_id)
    if current is None:
        raise ProviderNotFoundError()

    entries = current.model_entries
    preferred = current.model
    if model is not None:
        new_model = model.strip()[:300]
        if new_model:
            entry = make_imported_model(model_id=new_model, display_name=new_model)
            entries = _merge_imported(entries, [entry])
            preferred = new_model
            # Re-enable a previously disabled model when it is chosen explicitly.
            entries = tuple(
                replace(item, enabled=True, available=True)
                if item.model_id == new_model
                else item
                for item in entries
            )

    updated_profile = replace(
        current,
        name=_clean_name(name, current.name) if name is not None else current.name,
        base_url=_clean_address(base_url) if base_url is not None else current.base_url,
        model=preferred,
        api_key=api_key.strip() if api_key is not None else current.api_key,
        charges_money=charges_money if charges_money is not None else current.charges_money,
        temperature=(
            _clean_temperature(temperature) if temperature is not None else current.temperature
        ),
        max_output_tokens=(
            current.max_output_tokens
            if not isinstance(max_output_tokens, (int, type(None)))
            else _clean_max_output(max_output_tokens)
        ),
        imported_models=entries,
    )
    updated_profile = _sync_primary(updated_profile, preferred=preferred)
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    updated = replace(registry, providers=providers)
    if model is not None and updated.active_model_key is None and updated_profile.model:
        updated = replace(
            updated,
            active_model_key=make_model_key(provider_id, updated_profile.model),
        )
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
    model_assignments = {
        role: key
        for role, key in registry.model_assignments.items()
        if (split_model_key(key) or ("", ""))[0] != provider_id
    }
    active = registry.active_provider_id
    if active == provider_id:
        active = providers[0].provider_id if providers else None
    active_model_key = registry.active_model_key
    if active_model_key:
        parsed = split_model_key(active_model_key)
        if parsed is not None and parsed[0] == provider_id:
            active_model_key = None
    updated = replace(
        registry,
        providers=providers,
        active_provider_id=active,
        active_model_key=active_model_key,
        assignments=assignments,
        model_assignments=model_assignments,
    )
    if updated.active_model_key is None:
        updated = replace(updated, active_model_key=updated.default_model_key())
    save_registry(data_dir, updated)
    return updated


def import_models(
    data_dir: Path, provider_id: str, models: list[ImportedModel]
) -> tuple[Registry, Profile]:
    """Import selected models for one connection, skipping duplicates."""

    registry = load_registry(data_dir)
    profile = registry.find(provider_id)
    if profile is None:
        raise ProviderNotFoundError()
    if not models:
        raise ProviderInvalidError("Choose at least one model to import.")

    merged = _merge_imported(profile.model_entries, models)
    updated_profile = _sync_primary(
        replace(profile, imported_models=merged, last_synced_at=_now()),
        preferred=profile.model or None,
    )
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    updated = replace(registry, providers=providers)
    if updated_profile.model:
        current_key = (
            make_model_key(provider_id, updated_profile.model) if updated_profile.model else None
        )
        if updated.active_model_key is None:
            updated = replace(updated, active_model_key=current_key)
    save_registry(data_dir, updated)
    return updated, updated_profile


def toggle_model(
    data_dir: Path, provider_id: str, model_id: str, enabled: bool
) -> tuple[Registry, Profile]:
    """Turn one imported model on or off without removing it."""

    registry = load_registry(data_dir)
    profile = registry.find(provider_id)
    if profile is None:
        raise ProviderNotFoundError()
    target_id = model_id.strip()
    entries = profile.model_entries
    if not any(item.model_id == target_id for item in entries):
        raise ModelNotFoundError()

    changed = tuple(
        replace(item, enabled=enabled) if item.model_id == target_id else item for item in entries
    )
    updated_profile = _sync_primary(replace(profile, imported_models=changed))
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    key = make_model_key(provider_id, target_id)
    active_model_key = registry.active_model_key
    model_assignments = dict(registry.model_assignments)
    if not enabled:
        if active_model_key == key:
            active_model_key = None
        model_assignments = {
            role: chosen for role, chosen in model_assignments.items() if chosen != key
        }
    updated = replace(
        registry,
        providers=providers,
        active_model_key=active_model_key,
        model_assignments=model_assignments,
    )
    if updated.active_model_key is None:
        updated = replace(updated, active_model_key=updated.default_model_key())
    save_registry(data_dir, updated)
    return updated, updated_profile


def remove_model(data_dir: Path, provider_id: str, model_id: str) -> tuple[Registry, Profile]:
    """Remove one imported model from a connection."""

    registry = load_registry(data_dir)
    profile = registry.find(provider_id)
    if profile is None:
        raise ProviderNotFoundError()
    target_id = model_id.strip()
    entries = profile.model_entries
    if not any(item.model_id == target_id for item in entries):
        raise ModelNotFoundError()

    remaining = tuple(item for item in entries if item.model_id != target_id)
    updated_profile = _sync_primary(replace(profile, imported_models=remaining))
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    key = make_model_key(provider_id, target_id)
    active_model_key = registry.active_model_key
    if active_model_key == key:
        active_model_key = None
    model_assignments = {
        role: chosen
        for role, chosen in registry.model_assignments.items()
        if chosen != key
    }
    updated = replace(
        registry,
        providers=providers,
        active_model_key=active_model_key,
        model_assignments=model_assignments,
    )
    if updated.active_model_key is None:
        updated = replace(updated, active_model_key=updated.default_model_key())
    save_registry(data_dir, updated)
    return updated, updated_profile


def sync_provider_models(
    data_dir: Path, provider_id: str, discovered: list[dict[str, Any]]
) -> tuple[Registry, Profile]:
    """Mark imported models available or unavailable after a discovery.

    Discovered models are never added automatically. Existing imported models
    only get refreshed metadata and an accurate availability flag.
    """

    registry = load_registry(data_dir)
    profile = registry.find(provider_id)
    if profile is None:
        raise ProviderNotFoundError()

    by_id: dict[str, dict[str, Any]] = {}
    for item in discovered:
        model_id = str(item.get("model_id") or "").strip()
        if model_id:
            by_id[model_id] = item

    updated_entries: list[ImportedModel] = []
    for entry in profile.model_entries:
        found = by_id.get(entry.model_id)
        if found is None:
            updated_entries.append(replace(entry, available=False))
            continue
        capabilities = _clean_capabilities(found.get("capabilities")) or entry.capabilities
        updated_entries.append(
            replace(
                entry,
                display_name=(
                    _clean_text(found.get("display_name"), 160)
                    or entry.display_name
                    or entry.model_id
                ),
                description=_clean_description(found.get("description")) or entry.description,
                capabilities=capabilities,
                context_window=(
                    _clean_optional_int(found.get("context_window")) or entry.context_window
                ),
                max_output_tokens=(
                    _clean_optional_int(found.get("max_output_tokens"))
                    or entry.max_output_tokens
                ),
                category=_clean_category(found.get("category") or entry.category),
                available=True,
            )
        )
    updated_profile = _sync_primary(
        replace(profile, imported_models=tuple(updated_entries), last_synced_at=_now())
    )
    providers = tuple(
        updated_profile if item.provider_id == provider_id else item for item in registry.providers
    )
    updated = replace(registry, providers=providers)
    save_registry(data_dir, updated)
    return updated, updated_profile


def update_routing(
    data_dir: Path,
    *,
    active_provider_id: str | None,
    free_only: bool,
    daily_request_limit: int | None,
    assignments: dict[str, str | None],
    active_model_key: str | None = None,
    model_assignments: dict[str, str | None] | None = None,
) -> Registry:
    """Change which connection and model the chat and each task use, and the limits."""

    registry = load_registry(data_dir)
    if active_provider_id is not None and registry.find(active_provider_id) is None:
        raise ProviderNotFoundError()

    if active_model_key is not None:
        target = registry.find_model(active_model_key)
        if target is None:
            raise ProviderInvalidError(
                "That model is not imported for any connection. Import it first."
            )
        if not target[1].enabled:
            raise ProviderInvalidError("That model is turned off. Enable it first.")
        active_provider_id = target[0].provider_id

    merged = dict(registry.assignments)
    for role_id, provider_id in assignments.items():
        get_role(role_id)
        if provider_id:
            if registry.find(provider_id) is None:
                raise ProviderNotFoundError()
            merged[role_id] = provider_id
        else:
            merged.pop(role_id, None)

    merged_models = dict(registry.model_assignments)
    if model_assignments is not None:
        for role_id, key in model_assignments.items():
            get_role(role_id)
            if key:
                target = registry.find_model(key)
                if target is None:
                    raise ProviderInvalidError(
                        "One of the chosen task models is not imported. Import it first."
                    )
                if not target[1].enabled:
                    raise ProviderInvalidError(
                        "One of the chosen task models is turned off. Enable it first."
                    )
                merged_models[role_id] = key
            else:
                merged_models.pop(role_id, None)

    if active_model_key is None:
        # Keep a valid model key that belongs to the chosen default connection,
        # and replace it when the caller switches only the connection.
        current = registry.find_model(registry.active_model_key)
        if active_provider_id is not None and (
            current is None or current[0].provider_id != active_provider_id
        ):
            profile = registry.find(active_provider_id)
            active_model_key = registry._model_key_for_profile(profile) if profile else None
        elif current is not None and (
            active_provider_id is None or current[0].provider_id == active_provider_id
        ):
            active_model_key = registry.active_model_key

    limit = daily_request_limit
    if limit is not None and not (1 <= limit <= 1000):
        raise ProviderInvalidError("The daily request limit must be between 1 and 1000.")

    updated = replace(
        registry,
        active_provider_id=active_provider_id,
        active_model_key=active_model_key,
        free_only=free_only,
        daily_request_limit=limit,
        assignments=merged,
        model_assignments=merged_models,
    )
    save_registry(data_dir, updated)
    return updated


__all__ = [
    "LEGACY_PROVIDER_FILE",
    "MAX_IMPORTED_MODELS",
    "MAX_PROVIDERS",
    "MODELS_FILE",
    "MODEL_CATEGORIES",
    "MODEL_KEY_SEPARATOR",
    "ImportedModel",
    "ModelNotFoundError",
    "Profile",
    "ProviderInvalidError",
    "ProviderNotFoundError",
    "Registry",
    "add_profile",
    "import_models",
    "load_registry",
    "make_imported_model",
    "make_model_key",
    "models_path",
    "remove_model",
    "remove_profile",
    "save_registry",
    "split_model_key",
    "sync_provider_models",
    "toggle_model",
    "update_profile",
    "update_routing",
]
