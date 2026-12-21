"""Tests for the ``novellire uninstall`` and ``novellire update`` commands."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.cli import uninstall as uninstall_module
from app.cli import update as update_module
from app.cli.commands import build_parser, main
from app.cli.paths import find_install_root
from app.cli.update import _parse_version

# -- argument parsing -------------------------------------------------------


def test_parser_accepts_uninstall_and_update() -> None:
    args = build_parser().parse_args(["uninstall"])
    assert args.command == "uninstall"
    args = build_parser().parse_args(["update"])
    assert args.command == "update"


def test_main_dispatches_uninstall_and_update(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_uninstall() -> int:
        calls.append("uninstall")
        return 0

    def fake_update() -> int:
        calls.append("update")
        return 0

    monkeypatch.setattr("app.cli.commands.run_uninstall", fake_uninstall)
    monkeypatch.setattr("app.cli.commands.run_update", fake_update)

    assert main(["uninstall"]) == 0
    assert main(["update"]) == 0
    assert calls == ["uninstall", "update"]


# -- version parsing -------------------------------------------------------


def test_parse_version_accepts_v_prefix() -> None:
    assert _parse_version("v1.2.3") == (1, 2, 3)
    assert _parse_version("1.0.0") == (1, 0, 0)
    assert _parse_version("latest") is None


# -- uninstall --------------------------------------------------------------


def test_uninstall_without_install_root_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(uninstall_module, "find_install_root", lambda: None)

    assert uninstall_module.run_uninstall() == 1
    assert "Could not find the Novellire installation root." in capsys.readouterr().err


def test_uninstall_without_script_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NOVELLIRE_INSTALL_ROOT", str(tmp_path))

    assert uninstall_module.run_uninstall() == 1
    assert "uninstaller was not found" in capsys.readouterr().err


def test_uninstall_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "uninstall.ps1").write_text("# stub", encoding="utf-8")
    monkeypatch.setenv("NOVELLIRE_INSTALL_ROOT", str(tmp_path))
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    assert uninstall_module.run_uninstall() == 0
    assert "Uninstallation cancelled." in capsys.readouterr().out


def test_uninstall_confirmed_runs_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "uninstall.ps1").write_text("# stub", encoding="utf-8")
    monkeypatch.setenv("NOVELLIRE_INSTALL_ROOT", str(tmp_path))
    monkeypatch.setattr("builtins.input", lambda prompt="": "y")

    calls: list[list[str]] = []

    class _Result:
        returncode = 0

    def fake_run(command: list[str], **kwargs: object) -> _Result:
        calls.append(list(command))
        return _Result()

    monkeypatch.setattr(uninstall_module.subprocess, "run", fake_run)

    assert uninstall_module.run_uninstall() == 0
    assert len(calls) == 1
    assert calls[0][0] in {"powershell.exe", "pwsh"}
    assert "-AllowRunning" in calls[0]


# -- update ----------------------------------------------------------------


def test_update_up_to_date(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        update_module, "_fetch_latest_release", lambda: {"tag_name": "v1.0.0", "assets": []}
    )

    assert update_module.run_update() == 0
    assert "Novellire is up to date" in capsys.readouterr().out


def test_update_no_network(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(update_module, "_fetch_latest_release", lambda: None)

    assert update_module.run_update() == 0
    assert "Could not check for updates" in capsys.readouterr().out


def test_update_newer_version_without_package(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        update_module, "_fetch_latest_release", lambda: {"tag_name": "v9.9.9", "assets": []}
    )

    assert update_module.run_update() == 1
    assert "No package found for this platform" in capsys.readouterr().err


def test_update_checksum_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    release = {
        "tag_name": "v9.9.9",
        "assets": [
            {"name": "Novellire-9.9.9-win64.zip", "browser_download_url": "https://example/zip"},
            {
                "name": "Novellire-9.9.9-win64.zip.sha256",
                "browser_download_url": "https://example/sha",
            },
        ],
    }
    monkeypatch.setattr(update_module, "_fetch_latest_release", lambda: release)
    monkeypatch.setattr(update_module, "_read_checksum", lambda url: "0" * 64)

    def fake_download(url: str, destination: Path) -> None:
        destination.write_bytes(b"not the real zip")

    monkeypatch.setattr(update_module, "_download", fake_download)

    assert update_module.run_update() == 1
    assert "checksum does not match" in capsys.readouterr().err


def test_find_install_root_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NOVELLIRE_INSTALL_ROOT", str(tmp_path))
    assert find_install_root() == tmp_path
