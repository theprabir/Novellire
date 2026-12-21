"""Model management endpoints: connections, discovery, imports, routing and usage.

These settings belong to this computer, not to a novel. Every change answers
with the whole model screen, so the interface never has to guess a new state.
The key is stored in the application data folder and is never returned.

Models discovered from a provider are kept distinct from imported models. Only
imported, enabled models can be chosen for chat or a writing task.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.dependencies import SettingsDep
from app.api.schemas import (
    DiscoveredModelSummary,
    DiscoverModelsRequest,
    ImportModelsRequest,
    ModelImportRequest,
    ModelSettingsResponse,
    ProviderCreateRequest,
    ProviderDiscoveryResponse,
    ProviderModelUpdateRequest,
    ProviderTestResponse,
    ProviderUpdateRequest,
    RemoveModelRequest,
    RoutingUpdateRequest,
)
from app.core.config import AppSettings
from app.models import client, presets, profiles, roles, usage
from app.models.profiles import UNSET

router = APIRouter(tags=["models"])


def _screen(settings: AppSettings) -> ModelSettingsResponse:
    """Build the complete model screen from what is stored right now."""

    registry = profiles.load_registry(settings.data_dir)
    return ModelSettingsResponse(
        **registry.public(),
        roles=roles.role_payloads(),
        presets=presets.preset_payloads(),
        usage=usage.summary(settings.data_dir).public(),
    )


def _imported_models(payload: list[ModelImportRequest]) -> list[profiles.ImportedModel]:
    return [
        profiles.make_imported_model(
            model_id=item.model_id,
            display_name=item.display_name or item.model_id,
            description=item.description or "",
            capabilities=item.capabilities,
            context_window=item.context_window,
            max_output_tokens=item.max_output_tokens,
            category=item.category or "chat",
        )
        for item in payload
    ]


def _discovered_payload(
    info: client.ModelInfo,
    *,
    imported: bool = False,
    enabled: bool = False,
) -> DiscoveredModelSummary:
    return DiscoveredModelSummary(
        **info.public(),
        imported=imported,
        enabled=enabled,
        available=True,
    )


@router.get("/models", response_model=ModelSettingsResponse, summary="Read model settings")
def read_models(settings: SettingsDep) -> ModelSettingsResponse:
    """Return the saved connections, imported models, choices and usage counts."""

    return _screen(settings)


@router.post(
    "/models/discover",
    response_model=ProviderDiscoveryResponse,
    summary="Validate a connection and fetch its models",
)
async def discover_new_provider(
    settings: SettingsDep, payload: DiscoverModelsRequest
) -> ProviderDiscoveryResponse:
    """Validate unsaved connection details and list every model the service offers.

    Nothing is saved here: the interface shows the discovered models so the
    author can choose which ones to import.
    """

    preset = presets.preset_for(payload.kind)
    if preset is None:
        raise profiles.ProviderInvalidError("That kind of AI service is not known.")
    address = profiles._clean_address(
        payload.base_url if payload.base_url is not None else preset.base_url
    )
    profile = profiles.Profile(
        provider_id="discovery",
        kind=preset.kind,
        name=payload.name or preset.label,
        base_url=address,
        api_key=(payload.api_key or "").strip(),
        charges_money=(
            preset.charges_money if payload.charges_money is None else payload.charges_money
        ),
    )
    found = await client.discover_models(profile)
    return ProviderDiscoveryResponse(
        reachable=True,
        models=[_discovered_payload(item) for item in found],
    )


@router.post(
    "/models/providers/{provider_id}/discover",
    response_model=ProviderDiscoveryResponse,
    summary="Find models offered by a saved connection",
)
async def discover_provider(
    settings: SettingsDep, provider_id: str
) -> ProviderDiscoveryResponse:
    """Fetch the live model list and sync what Novellire knows about imported models."""

    registry = profiles.load_registry(settings.data_dir)
    profile = registry.find(provider_id)
    if profile is None:
        raise profiles.ProviderNotFoundError()
    found = await client.discover_models(profile)
    raw = [item.public() for item in found]
    _updated, current = profiles.sync_provider_models(settings.data_dir, provider_id, raw)
    by_id = {item.model_id: item for item in current.model_entries}
    return ProviderDiscoveryResponse(
        reachable=True,
        provider_id=provider_id,
        models=[
            _discovered_payload(
                item,
                imported=item.model_id in by_id,
                enabled=by_id[item.model_id].enabled if item.model_id in by_id else False,
            )
            for item in found
        ],
    )


@router.post(
    "/models/providers/{provider_id}/import",
    response_model=ModelSettingsResponse,
    summary="Import selected models for a connection",
)
def import_provider_models(
    settings: SettingsDep, provider_id: str, payload: ImportModelsRequest
) -> ModelSettingsResponse:
    """Add the selected models to the connection, skipping duplicates."""

    profiles.import_models(settings.data_dir, provider_id, _imported_models(payload.models))
    return _screen(settings)


@router.patch(
    "/models/providers/{provider_id}/models",
    response_model=ModelSettingsResponse,
    summary="Enable or disable an imported model",
)
def change_provider_model(
    settings: SettingsDep, provider_id: str, payload: ProviderModelUpdateRequest
) -> ModelSettingsResponse:
    """Turn one imported model on or off without removing it."""

    profiles.toggle_model(settings.data_dir, provider_id, payload.model_id, payload.enabled)
    return _screen(settings)


@router.post(
    "/models/providers/{provider_id}/models/remove",
    response_model=ModelSettingsResponse,
    summary="Remove an imported model",
)
def remove_provider_model(
    settings: SettingsDep, provider_id: str, payload: RemoveModelRequest
) -> ModelSettingsResponse:
    """Remove one imported model and clear choices that pointed at it."""

    profiles.remove_model(settings.data_dir, provider_id, payload.model_id)
    return _screen(settings)


@router.post(
    "/models/providers",
    response_model=ModelSettingsResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a model connection",
)
def add_provider(settings: SettingsDep, payload: ProviderCreateRequest) -> ModelSettingsResponse:
    """Save a new connection with optional imported models."""

    profiles.add_profile(
        settings.data_dir,
        kind=payload.kind,
        name=payload.name,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
        charges_money=payload.charges_money,
        temperature=payload.temperature,
        max_output_tokens=payload.max_output_tokens,
        models=_imported_models(payload.models),
    )
    return _screen(settings)


@router.patch(
    "/models/providers/{provider_id}",
    response_model=ModelSettingsResponse,
    summary="Change a model connection",
)
def change_provider(
    settings: SettingsDep, provider_id: str, payload: ProviderUpdateRequest
) -> ModelSettingsResponse:
    """Change the name, address, model, key or charge flag of one connection."""

    profiles.update_profile(
        settings.data_dir,
        provider_id,
        name=payload.name,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
        charges_money=payload.charges_money,
        temperature=payload.temperature,
        max_output_tokens=(
            payload.max_output_tokens
            if "max_output_tokens" in payload.model_fields_set
            else UNSET
        ),
    )
    return _screen(settings)


@router.delete(
    "/models/providers/{provider_id}",
    response_model=ModelSettingsResponse,
    summary="Remove a model connection",
)
def remove_provider(settings: SettingsDep, provider_id: str) -> ModelSettingsResponse:
    """Remove a connection and every choice that pointed at it."""

    profiles.remove_profile(settings.data_dir, provider_id)
    return _screen(settings)


@router.post(
    "/models/providers/{provider_id}/test",
    response_model=ProviderTestResponse,
    summary="Test a model connection",
)
async def test_provider(settings: SettingsDep, provider_id: str) -> ProviderTestResponse:
    """Ask the saved address which models it offers."""

    profile = profiles.load_registry(settings.data_dir).find(provider_id)
    if profile is None:
        raise profiles.ProviderNotFoundError()
    models = await client.list_models(profile)
    return ProviderTestResponse(reachable=True, models=models)


@router.put(
    "/models/routing",
    response_model=ModelSettingsResponse,
    summary="Change which model each task uses",
)
def change_routing(settings: SettingsDep, payload: RoutingUpdateRequest) -> ModelSettingsResponse:
    """Save the default model, task model choices, free-only switch and daily limit."""

    active_model_key = (
        payload.active_model_key if "active_model_key" in payload.model_fields_set else None
    )
    model_assignments = (
        payload.model_assignments
        if "model_assignments" in payload.model_fields_set
        else None
    )
    profiles.update_routing(
        settings.data_dir,
        active_provider_id=payload.active_provider_id,
        free_only=payload.free_only,
        daily_request_limit=payload.daily_request_limit,
        assignments=payload.assignments,
        active_model_key=active_model_key,
        model_assignments=model_assignments,
    )
    return _screen(settings)


__all__ = ["router"]
