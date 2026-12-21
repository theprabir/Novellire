"""Central application configuration for Novellire.

Two distinct kinds of settings exist and must not be confused:

* **Application settings** (this module) are machine/user level: where the
  application data directory lives, which bind address the local server uses,
  the log level, etc. They are read from environment variables prefixed with
  ``NOVELLIRE_`` and never from a novel project folder.

* **Project settings** belong to one novel folder and are stored inside that
  folder's ``.novellire`` directory (implemented in a later phase).

Configuration values are resolved once per process through :func:`get_settings`
and cached, so that environment changes require an application restart - the
same behaviour the installed desktop application exhibits.
"""

from __future__ import annotations

import os
import platform
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

APP_NAME = "Novellire"
APP_SLUG = "novellire"

#: Set once the codebase is packaged for distribution (e.g. by PyInstaller).
#: Development runs keep the unpackaged layout.
FROZEN: bool = bool(getattr(sys, "frozen", False))

#: Development frontend origins allowed to call the API while Vite runs.
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def _default_environment() -> Environment:
    """A packaged build is a production build; a checkout is a development one."""

    return "production" if FROZEN else "development"


def _bundle_roots() -> list[Path]:
    """Folders that can hold files bundled beside the frozen executable."""

    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if FROZEN:
        executable_dir = Path(sys.executable).resolve().parent
        roots.extend((executable_dir, executable_dir / "_internal"))

    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return unique


def _default_frontend_dir() -> Path | None:
    """Find the built interface inside a packaged build.

    Development runs use the Vite server, so the backend serves no interface
    until ``NOVELLIRE_FRONTEND_DIR`` points at a build. A frozen build carries
    the build in its bundle and serves it without extra configuration.
    """

    if not FROZEN:
        return None
    roots = _bundle_roots()
    for root in roots:
        candidate = root / "frontend"
        if (candidate / "index.html").is_file():
            return candidate
    # Return the expected location so startup logs can name the missing build.
    return roots[0] / "frontend" if roots else None


def _default_data_dir() -> Path:
    """Return the per-user application data directory for this platform.

    Windows: ``%LOCALAPPDATA%\\Novellire``
    macOS:   ``~/Library/Application Support/Novellire``
    Linux:   ``$XDG_DATA_HOME/novellire`` (or ``~/.local/share/novellire``)
    """

    if os.name == "nt":
        base_nt = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base_nt:
            return Path(base_nt) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME

    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / APP_SLUG


def _default_host() -> str:
    return "127.0.0.1"


class AppSettings(BaseSettings):
    """Immutable, validated application configuration.

    Every field can be overridden with an environment variable using the
    ``NOVELLIRE_`` prefix, e.g. ``NOVELLIRE_PORT=9000``.
    """

    model_config = SettingsConfigDict(
        env_prefix="NOVELLIRE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    environment: Environment = Field(default_factory=_default_environment)
    host: str = Field(default_factory=_default_host)
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"
    data_dir: Path = Field(default_factory=_default_data_dir)
    #: Serve the built frontend from the backend when it exists (production).
    frontend_dir: Path | None = Field(default_factory=_default_frontend_dir)
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS  # type: ignore[assignment]

    @field_validator("data_dir", "frontend_dir")
    @classmethod
    def _expand_user_path(cls, value: Path | None) -> Path | None:
        if value is None:
            return None
        return Path(value).expanduser()

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Allow comma-separated origins via environment variables."""

        if isinstance(value, str):
            stripped = value.strip()
            if not stripped or stripped.startswith("["):
                return value  # empty string / JSON list (pydantic-settings parses those)
            return tuple(part.strip() for part in stripped.split(",") if part.strip())
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def base_url(self) -> str:
        """URL used by the launcher and browser integration."""

        if self.host in {"0.0.0.0", "::", ""}:
            return f"http://127.0.0.1:{self.port}"
        return f"http://{self.host}:{self.port}"


def build_settings(**overrides: object) -> AppSettings:
    """Create settings with explicit overrides - primarily used by tests."""

    return AppSettings(**overrides)  # type: ignore[arg-type]


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return the process-wide settings instance (cached)."""

    return AppSettings()


def reset_settings_cache() -> None:
    """Clear the cached settings - used by tests after patching the env."""

    get_settings.cache_clear()


def runtime_description(settings: AppSettings) -> dict[str, str]:
    """Small, log-safe summary of the runtime (contains no secrets)."""

    return {
        "application": APP_NAME,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "environment": settings.environment,
        "bind": f"{settings.host}:{settings.port}",
        "data_dir": str(settings.data_dir),
        "frozen": str(FROZEN),
    }
