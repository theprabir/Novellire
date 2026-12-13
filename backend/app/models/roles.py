"""The writing tasks that can use their own model.

Only the chat exists today. The other rows are listed so the settings screen
and the stored choices are ready, but they are marked as not available until
the phase that builds that task arrives.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import status

from app.core.exceptions import NovellireError


class UnknownRoleError(NovellireError):
    """The named writing task does not exist."""

    code = "role_not_found"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "That writing task is not known."


@dataclass(frozen=True)
class AgentRole:
    role_id: str
    label: str
    phase: int
    available: bool

    def public(self) -> dict[str, object]:
        return {
            "role_id": self.role_id,
            "label": self.label,
            "phase": self.phase,
            "available": self.available,
        }


ROLES: tuple[AgentRole, ...] = (
    AgentRole("chat", "Chat", 4, True),
    AgentRole("brainstorming", "Brainstorming", 6, True),
    AgentRole("concept", "Concept development", 6, True),
    AgentRole("critique", "Creative critique", 6, True),
    AgentRole("validation", "Idea validation", 6, True),
    AgentRole("research", "Research", 7, False),
    AgentRole("plot", "Plot architecture", 8, False),
    AgentRole("chapter_planning", "Chapter planning", 9, False),
    AgentRole("writing", "Chapter writing", 9, False),
    AgentRole("continuity", "Continuity review", 10, False),
    AgentRole("character", "Character review", 10, False),
    AgentRole("style", "Style editing", 10, False),
    AgentRole("proofreading", "Proofreading", 10, False),
)

_BY_ID = {role.role_id: role for role in ROLES}


def get_role(role_id: str) -> AgentRole:
    role = _BY_ID.get(role_id)
    if role is None:
        raise UnknownRoleError()
    return role


def role_payloads() -> list[dict[str, object]]:
    return [role.public() for role in ROLES]


__all__ = ["ROLES", "AgentRole", "UnknownRoleError", "get_role", "role_payloads"]
