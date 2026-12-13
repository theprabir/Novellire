"""Model management: connections, role routing, keys and usage.

Phase 5 turns the single Phase 4 connection into a small registry of saved
connections. One connection holds one model. Any writing task can point at the
main connection or at its own. Keys stay in the application data folder and
never enter a novel folder.
"""

from app.models import client, presets, profiles, roles, selection, usage

__all__ = ["client", "presets", "profiles", "roles", "selection", "usage"]
