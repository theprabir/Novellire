"""Tests for the ``novellire`` command line interface.

The launcher is exercised through ``app.cli.commands.main`` (argument handling,
honest errors) and through real subprocesses for everything that starts a server,
because that is exactly how an author uses it.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from app.cli.commands import build_parser, main
from app.cli.console import _encoding_safe, banner, supports_colour
from app.cli.launcher import LaunchOptions
from app.core.config import AppSettings
from app.runtime.ports import PortUnavailableError

BACKEND_ROOT = Path(__file__).resolve().parents[1]


# -- argument parsing -------------------------------------------------------


def test_parser_accepts_documented_options() -> None:
    args = build_parser().parse_args(
        ["--project", "D:/Novels/One", "--new", "--name", "One", "--no-browser", "--port", "8765"]
    )

    assert args.project == "D:/Novels/One"
    assert args.new is True
    assert args.name == "One"
    assert args.no_browser is True
    assert args.port == 8765


def test_parser_defaults_to_starting_in_the_current_directory() -> None:
    args = build_parser().parse_args([])

    assert args.command is None
    assert args.project is None
    assert args.new is False
    assert args.port is None


def test_version_flag_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    from app import __version__

    with pytest.raises(SystemExit) as captured:
        build_parser().parse_args(["--version"])

    assert captured.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_help_flag_is_generated(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as captured:
        build_parser().parse_args(["--help"])

    output = capsys.readouterr().out
    assert captured.value.code == 0
    for command in ("novellire", "--project", "--new", "--version", "--no-browser",
                    "--port", "stop"):
        assert command in output


def test_unknown_command_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["publish"]) == 2
    assert "Unknown command" in capsys.readouterr().err


def test_name_without_new_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--name", "Ignored"]) == 2
    assert "--new" in capsys.readouterr().err


# -- honest failures --------------------------------------------------------


def test_missing_folder_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--project", str(tmp_path / "absent"), "--open", "--no-browser"])

    assert exit_code == 1
    assert capsys.readouterr().err.strip()


def test_file_instead_of_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("not a folder", encoding="utf-8")

    exit_code = main(["--project", str(target), "--no-browser", "--port", "1"])

    assert exit_code == 1
    assert "file" in capsys.readouterr().err.lower()


def test_busy_port_is_reported_as_a_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "Novel"
    folder.mkdir()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy = int(blocker.getsockname()[1])

        exit_code = main(
            ["--project", str(folder), "--new", "--name", "Busy", "--no-browser",
             "--port", str(busy)]
        )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "already in use" in captured.err
    assert not (folder / ".novellire").exists()  # nothing half-created


# -- console helpers --------------------------------------------------------


def test_banner_uses_ascii_rules() -> None:
    text = banner("The Silent Witness")

    assert text.splitlines()[0] == "Novellire: The Silent Witness"
    assert set(text.splitlines()[1]) == {"-"}


def test_banner_without_a_novel() -> None:
    assert banner().splitlines()[0] == "Novellire"


def test_encoding_safe_drops_unrepresentable_characters() -> None:
    class LegacyStream:
        encoding = "cp1252"

    assert _encoding_safe("plain", LegacyStream()) == "plain"  # type: ignore[arg-type]
    # The ellipsis exists in cp1252; the box drawing character does not.
    assert _encoding_safe("a\u2026", LegacyStream()) == "a\u2026"  # type: ignore[arg-type]
    assert _encoding_safe("a\u2500b", LegacyStream()) == "ab"  # type: ignore[arg-type]


def test_colour_is_disabled_for_non_terminals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")

    assert supports_colour() is False


# -- launcher behaviour -----------------------------------------------------


def test_launcher_reuses_a_running_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A second ``novellire --port N`` must reuse the running instance, not fight it."""

    from datetime import UTC, datetime

    from app.cli.launcher import start
    from app.runtime.registry import InstanceRegistry, RuntimePayload

    data_dir = tmp_path / "appdata"
    settings = AppSettings(
        environment="test", data_dir=data_dir, frontend_dir=None, cors_origins=()
    )
    monkeypatch.setenv("NOVELLIRE_DATA_DIR", str(data_dir))

    # A live Novellire belongs to *another* process and answers on this port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = int(listener.getsockname()[1])
        payload = RuntimePayload(
            pid=os.getpid() + 1,
            host="127.0.0.1",
            port=port,
            token="other-instance",
            version="0.2.0",
            started_at=datetime.now(UTC),
            project_name="Shared Novel",
            ui_url=f"http://127.0.0.1:{port}/#/project/shared",
        )
        InstanceRegistry(data_dir, payload).publish()

        outcome = start(
            LaunchOptions(folder=tmp_path / "Anything", port=port, open_browser=False),
            settings=settings,
        )

    assert outcome.reused_running is True
    assert outcome.url == payload.ui_url
    assert outcome.payload is None  # nothing of ours to shut down later
    assert "already running" in capsys.readouterr().out.lower()


def test_launcher_refuses_to_reuse_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from app.cli.launcher import start
    from app.runtime.registry import InstanceRegistry, RuntimePayload

    data_dir = tmp_path / "appdata"
    settings = AppSettings(
        environment="test", data_dir=data_dir, frontend_dir=None, cors_origins=()
    )
    monkeypatch.setenv("NOVELLIRE_DATA_DIR", str(data_dir))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = int(listener.getsockname()[1])
        InstanceRegistry(
            data_dir,
            RuntimePayload(
                pid=os.getpid() + 1,
                host="127.0.0.1",
                port=port,
                token="other",
                version="0.2.0",
                started_at=datetime.now(UTC),
            ),
        ).publish()

        with pytest.raises(PortUnavailableError):
            start(
                LaunchOptions(
                    folder=tmp_path,
                    port=port,
                    open_browser=False,
                    reuse_running=False,
                ),
                settings=settings,
            )


def test_cli_end_to_end_creates_and_restores_a_novel(tmp_path: Path) -> None:
    """The Phase 2 acceptance test: ``novellire`` in a folder, twice."""

    novel = tmp_path / "The Silent Witness"
    novel.mkdir()
    data_dir = tmp_path / "appdata"
    env = _env(data_dir)

    first = _run_detached(["--new", "--name", "The Silent Witness", "--no-browser"], novel, env)
    try:
        assert _wait_for_api(first.port)
        created = _api(first.port, "/api/project")
        assert created["project"]["name"] == "The Silent Witness"
        project_id = created["project"]["id"]
        assert (novel / ".novellire" / "project.json").is_file()
        assert (novel / ".novellire" / "instance.lock").is_file()
    finally:
        stopped = _run_cli(["stop"], tmp_path, env)
        output = _finish(first.process)
    assert stopped.returncode == 0, stopped.stderr
    assert first.process.returncode == 0, output
    assert "Novellire stopped" in output, output
    lock_file = novel / ".novellire" / "instance.lock"
    assert not lock_file.exists(), (
        output
        + "\n--- lock ---\n"
        + (lock_file.read_text(encoding="utf-8") if lock_file.exists() else "")
    )

    # Reopening the same folder restores the very same novel.
    second = _run_detached(["--no-browser"], novel, env)
    try:
        assert _wait_for_api(second.port)
        restored = _api(second.port, "/api/project")
        assert restored["project"]["id"] == project_id
        assert restored["project"]["name"] == "The Silent Witness"
    finally:
        _run_cli(["stop"], tmp_path, env)
        _finish(second.process)


def test_cli_stop_without_a_running_instance_is_honest(tmp_path: Path) -> None:
    result = _run_cli(["stop"], tmp_path, _env(tmp_path / "appdata"))

    assert result.returncode == 0
    assert "No Novellire instance" in result.stdout


def test_cli_status_reports_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "Status Novel"
    folder.mkdir()

    result = _run_cli(["status"], folder, _env(tmp_path / "appdata"))

    assert result.returncode == 0
    assert "This folder" in result.stdout
    assert "Empty folder" in result.stdout


def test_cli_status_reports_an_existing_novel(tmp_path: Path) -> None:
    from app.projects.manager import ProjectManager

    folder = tmp_path / "Existing"
    folder.mkdir()
    manager = ProjectManager(port=0, token="status-test")
    project = manager.initialise(folder, "Existing")
    manager.close()

    result = _run_cli(["status"], folder, _env(tmp_path / "appdata"))

    assert "Existing" in result.stdout
    assert project.marker.project_id in result.stdout


# -- helpers ----------------------------------------------------------------


class _Instance:
    def __init__(self, process: subprocess.Popen[str], port: int) -> None:
        self.process = process
        self.port = port


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _env(data_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["NOVELLIRE_DATA_DIR"] = str(data_dir)
    env["NOVELLIRE_HOST"] = "127.0.0.1"
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    env["NO_COLOR"] = "1"
    env.pop("NOVELLIRE_LAUNCH_TOKEN", None)
    return env


def _run_detached(args: list[str], cwd: Path, env: dict[str, str]) -> _Instance:
    port = _free_port()
    command = [sys.executable, "-m", "app.cli", *args, "--port", str(port)]
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return _Instance(process, port)


def _run_cli(args: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "app.cli", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _wait_for_api(port: int, timeout: float = 90.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            _api(port, "/api/system/status")
            return True
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(0.2)
    return False


def _api(port: int, path: str) -> dict[str, object]:
    url = f"http://127.0.0.1:{port}{path}"
    with urllib.request.urlopen(url, timeout=5) as response:
        document = json.loads(response.read())
    assert isinstance(document, dict)
    return document


def _finish(process: subprocess.Popen[str]) -> str:
    try:
        output, _ = process.communicate(timeout=90)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
    return output
