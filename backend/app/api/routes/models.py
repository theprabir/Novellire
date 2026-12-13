"""Model management endpoints: connections, routing, limits and usage.

These settings belong to this computer, not to a novel. Every change answers
with the whole model screen, so the interface never has to guess a new state.
The key is stored in the application data folder and is never returned.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.dependencies import SettingsDep
from app.api.schemas import (
    ModelSettingsResponse,
    ProviderCreateRequest,
    ProviderTestResponse,
    ProviderUpdateRequest,
    RoutingUpdateRequest,
)
from app.core.config import AppSettings
from app.models import client, presets, profiles, roles, usage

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


@router.get("/models", response_model=ModelSettingsResponse, summary="Read model settings")
def read_models(settings: SettingsDep) -> ModelSettingsResponse:
    """Return the saved connections, the choices and this month's counts."""

    return _screen(settings)


@router.post(
    "/models/providers",
    response_model=ModelSettingsResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a model connection",
)
def add_provider(settings: SettingsDep, payload: ProviderCreateRequest) -> ModelSettingsResponse:
    """Save a new connection. The first one also becomes the default."""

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
        max_output_tokens=payload.max_output_tokens,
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
    """Save the default connection, the free-only switch and the daily limit."""

    profiles.update_routing(
        settings.data_dir,
        active_provider_id=payload.active_provider_id,
        free_only=payload.free_only,
        daily_request_limit=payload.daily_request_limit,
        assignments=payload.assignments,
    )
    return _screen(settings)


__all__ = ["router"]
