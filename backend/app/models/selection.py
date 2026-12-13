"""Choose the connection for one writing task.

The rules are the same for every task: use the task's own choice, else the
default connection. Free-only mode blocks a connection the author marked as
charging money, and the daily request limit stops new calls when it is reached.
"""

from __future__ import annotations

from dataclasses import dataclass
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


def select_for_role(data_dir: Path, role_id: str) -> Selection:
    """Return the connection a task should use, or why it cannot run."""

    get_role(role_id)  # a readable error for an unknown task
    registry = profiles.load_registry(data_dir)
    profile = registry.for_role(role_id)

    if profile is None:
        return Selection(
            None,
            "No AI model is connected yet. Add a model connection in Settings, "
            "then send the message again. Your message is saved.",
        )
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
