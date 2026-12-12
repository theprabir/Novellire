"""API router assembly.

Routers are added in the order the interface needs them; every router is
versioned through the ``/api`` prefix and documented at ``/api/docs``.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import backups, projects, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(projects.router)
api_router.include_router(backups.router)

__all__ = ["api_router"]
