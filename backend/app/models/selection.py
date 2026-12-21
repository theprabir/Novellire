"""Choose the connection and model for one writing task.

The rules are the same for every task: use an explicitly chosen model, else the
task's own model choice, else the default model. Only imported, enabled and
available models can answer. Free-only mode blocks a connection the author
marked as charging money, and the daily request limit stops new calls when it is
reached.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from app.models import profiles, usage
from app.models.roles import get_role


@dataclass(frozen=True)
class Selection:
    """The connection to use, or the plain reason why there is none."""

    profile: profiles.Profile | None
    reason: str | None

    @property
    def usable(self) -> bool:
        return self.profile is not None and self.reason is None


def _pick_profile(
    registry: profiles.Registry, role_id: str, model_key: str | None
) -> tuple[profiles.Profile | None, str | None]:
    """Return the profile with ``model`` set, or a plain reason."""

    explicit = model_key or None
    if explicit:
        target = registry.find_model(explicit)
        if target is None:
            return (
                None,
                "The chosen model is not imported in Settings. Import it, or choose "
                "another model in the composer.",
            )
        profile, entry = target
        if not entry.enabled:
            return (
                None,
                "The chosen model is turned off in Settings. Turn it on, or choose another model.",
            )
        if not entry.available:
            return (
                None,
                f"The model “{entry.display_name or entry.model_id}” is no longer offered by "
                f"{profile.name}. Find models again in Settings, or choose another model.",
            )
        return replace(profile, model=entry.model_id), None

    assigned_key = registry.model_assignments.get(role_id)
    if assigned_key:
        target = registry.find_model(assigned_key)
        if target is not None:
            profile, entry = target
            if not entry.enabled:
                return (
                    None,
                    "The model chosen for this writing task is turned off in Settings. "
                    "Turn it on, or choose another model for the task.",
                )
            if not entry.available:
                return (
                    None,
                    f"The model chosen for this writing task is no longer offered by "
                    f"{profile.name}. Find models again in Settings, or choose another model.",
                )
            return replace(profile, model=entry.model_id), None

    legacy_provider = registry.assignments.get(role_id)
    if legacy_provider:
        legacy_profile = registry.find(legacy_provider)
        if legacy_profile is not None:
            resolved = registry._profile_for_model(legacy_profile)
            if resolved is not None:
                return resolved, None
            return (
                None,
                "The model connection chosen for this writing task has no imported, "
                "enabled model. Import and enable a model in Settings.",
            )

    if registry.active_model_key:
        target = registry.find_model(registry.active_model_key)
        if target is not None:
            profile, entry = target
            if entry.enabled and entry.available:
                return replace(profile, model=entry.model_id), None

    active = registry.active()
    if active is not None:
        resolved = registry._profile_for_model(active)
        if resolved is not None:
            return resolved, None

    for profile in registry.providers:
        resolved = registry._profile_for_model(profile)
        if resolved is not None:
            return resolved, None

    if not registry.providers:
        return (
            None,
            "No AI model is connected yet. Add a model connection in Settings, "
            "then send the message again. Your message is saved.",
        )
    return (
        None,
        "No model is imported and enabled yet. Open Settings, find the models offered "
        "by your connection, and import at least one.",
    )


def select_for_role(
    data_dir: Path, role_id: str, model_key: str | None = None
) -> Selection:
    """Return the connection and model a task should use, or why it cannot run."""

    get_role(role_id)  # a readable error for an unknown task
    registry = profiles.load_registry(data_dir)
    profile, reason = _pick_profile(registry, role_id, model_key)
    if profile is None:
        return Selection(None, reason)
    assert reason is None

    if registry.free_only and profile.charges_money:
        return Selection(
            None,
            "Free-only mode is on, and this connection may charge money. Choose a free "
            "local model in Settings, or turn free-only mode off.",
        )
    limit = registry.daily_request_limit
    if limit is not None and usage.requests_today(data_dir) >= limit:
        return Selection(
            None,
            f"Today's request limit of {limit} is reached. Novellire will not call the model "
            "again today. Raise the limit in Settings, or try again tomorrow.",
        )
    if not profile.configured:
        return Selection(
            None,
            "The model connection has no model name. Add one in Settings, "
            "then send the message again. Your message is saved.",
        )
    return Selection(profile, None)


__all__ = ["Selection", "select_for_role"]
