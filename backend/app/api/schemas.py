"""API-facing data contracts (Pydantic schemas).

These models describe the public HTTP surface. Internal domain models stay
separate so the public API can evolve independently of storage details.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ServiceState = Literal["ok", "degraded"]


class ComponentHealth(BaseModel):
    """Health of one internal component."""

    name: str
    state: ServiceState
    detail: str | None = None


class HealthResponse(BaseModel):
    """Response of ``GET /api/health``.

    Used by the frontend (accurate connection indicator) and by the CLI and
    installer (verify a running backend before opening a browser).
    """

    status: ServiceState = Field(description="Overall application health.")
    app_version: str
    api_version: str
    environment: str
    uptime_seconds: float = Field(ge=0)
    server_time: datetime
    components: list[ComponentHealth] = Field(default_factory=list)


class ApiInfo(BaseModel):
    """Response of ``GET /api/info`` - safe, non-secret application information."""

    name: str
    version: str
    api_version: str
    implementation_status: dict[str, Literal["available", "under_development"]] = Field(
        default_factory=dict,
        description="Per-feature availability, so the UI never pretends a feature exists.",
    )
