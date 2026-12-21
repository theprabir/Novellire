"""Tests for application configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import app.core.config as config_module
import pytest
from app.core.config import AppSettings, get_settings, reset_settings_cache
from pydantic import ValidationError


def test_defaults_are_local_first() -> None:
    settings = AppSettings()
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert "localhost" in " ".join(settings.cors_origins)


def test_frozen_build_finds_the_bundled_frontend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundle = tmp_path / "bundle"
    frontend = bundle / "frontend"
    frontend.mkdir(parents=True)
    (frontend / "index.html").write_text("<html></html>", encoding="utf-8")

    monkeypatch.setattr(config_module, "FROZEN", True)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)

    settings = AppSettings()
    assert settings.environment == "production"
    assert settings.frontend_dir == frontend


def test_development_build_does_not_serve_a_stale_frontend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_module, "FROZEN", False)

    assert config_module._default_environment() == "development"
    assert config_module._default_frontend_dir() is None


def test_environment_variables_override_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("NOVELLIRE_PORT", "9123")
    monkeypatch.setenv("NOVELLIRE_LOG_LEVEL", "debug")
    monkeypatch.setenv("NOVELLIRE_DATA_DIR", str(tmp_path / "data"))
    reset_settings_cache()

    settings = get_settings()
    assert settings.port == 9123
    assert settings.log_level == "DEBUG"
    assert settings.data_dir == tmp_path / "data"


def test_cached_settings_are_reused_until_reset() -> None:
    first = get_settings()
    assert get_settings() is first
    reset_settings_cache()
    assert get_settings() is not first


def test_invalid_port_is_rejected() -> None:
    with pytest.raises(ValidationError):
        AppSettings(port=0)
    with pytest.raises(ValidationError):
        AppSettings(port=70000)


def test_cors_origins_accept_comma_separated_string() -> None:
    settings = AppSettings(cors_origins="http://localhost:5173, http://127.0.0.1:5173")
    assert settings.cors_origins == ("http://localhost:5173", "http://127.0.0.1:5173")


def test_cors_origins_accept_json_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVELLIRE_CORS_ORIGINS", '["http://localhost:3000"]')
    settings = AppSettings()
    assert settings.cors_origins == ("http://localhost:3000",)


def test_empty_cors_origins_disables_cors(monkeypatch: pytest.MonkeyPatch) -> None:
    # An explicit value that pydantic-settings can parse as an empty list.
    monkeypatch.setenv("NOVELLIRE_CORS_ORIGINS", "[]")
    assert AppSettings().cors_origins == ()
    assert AppSettings(cors_origins=()).cors_origins == ()


def test_base_url_prefers_loopback_when_binding_all_interfaces() -> None:
    assert AppSettings(port=8765).base_url == "http://127.0.0.1:8765"
    assert AppSettings(host="0.0.0.0", port=9000).base_url == "http://127.0.0.1:9000"


def test_settings_are_frozen() -> None:
    settings = AppSettings()
    with pytest.raises(ValidationError):
        settings.port = 1  # type: ignore[misc]


def test_data_dir_expands_user_home() -> None:
    settings = AppSettings(data_dir=Path("~/novellire-test"))
    assert str(settings.data_dir).startswith(str(Path.home()))


def test_default_data_dir_is_the_per_user_application_directory(tmp_path: Path) -> None:
    settings = AppSettings()
    repository_root = Path(__file__).resolve().parents[2]
    assert settings.data_dir.is_absolute()
    assert repository_root not in settings.data_dir.parents
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        assert settings.data_dir.parent == Path(os.environ["LOCALAPPDATA"])
        assert settings.data_dir.name == "Novellire"
