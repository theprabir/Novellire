"""Argument parsing and command dispatch for ``novellire``."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from collections.abc import Sequence

from app import __version__
from app.cli.console import blank, echo, echo_error, hint
from app.cli.launcher import LaunchOptions, instance_notes, run_forever, start
from app.cli.uninstall import run_uninstall
from app.cli.update import run_update
from app.core.config import get_settings
from app.core.exceptions import NovellireError
from app.projects.layout import MARKER_FILE_NAME, PROJECT_DIR_NAME
from app.projects.locking import lock_is_active, process_exists, read_lock
from app.projects.manager import ProjectManager, resolve_folder
from app.runtime.control import request_shutdown, wait_until_stopped
from app.runtime.registry import list_instance_payloads, remove_payload_file

_DESCRIPTION = (
    "Novellire - your local-first AI novel-writing studio.\n"
    "Run it inside a novel folder to continue writing where you left off."
)

_EPILOG = """\
examples:
  novellire                     open the novel in this folder (or the welcome screen)
  novellire --new --name "The Silent Witness"
                                create a novel in this folder and open it
  novellire --project D:\\MyNovels\\Novel1
                                open a novel stored somewhere else
  novellire --port 8765         use a specific local port
  novellire --no-browser        start without opening a browser
  novellire stop                stop the Novellire running on this computer
  novellire status              list running instances and this folder's state
  novellire uninstall          run the uninstaller (removes the app, not your novels)
  novellire update             update to the latest release
"""


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser (kept separate so tests can inspect it)."""

    parser = argparse.ArgumentParser(
        prog="novellire",
        description=_DESCRIPTION,
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"Novellire {__version__}",
        help="show the installed version and exit",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default=None,
        help="optional command: stop | status | uninstall | update (default: start)",
    )
    parser.add_argument(
        "--project",
        metavar="FOLDER",
        help="open a specific novel folder instead of the current directory",
    )
    parser.add_argument(
        "--new",
        action="store_true",
        help="create a new novel in this folder",
    )
    parser.add_argument(
        "--name",
        metavar="TITLE",
        help="novel title used with --new (defaults to the folder name)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="open an existing novel in this folder; fail if it is not one",
    )
    parser.add_argument(
        "--port",
        type=int,
        metavar="PORT",
        help="local port to use (fails instead of silently choosing another)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="do not open the web interface in the browser",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging verbosity (default: INFO, or the NOVELLIRE_LOG_LEVEL setting)",
    )
    return parser


def _settings_data_dir() -> str:
    return str(get_settings().data_dir)


def _start(args: argparse.Namespace) -> int:
    try:
        folder = resolve_folder(args.project) if args.project else resolve_folder(None)
    except NovellireError as exc:
        echo_error(exc.message)
        return 1
    if args.name and not args.new:
        echo_error("--name can only be used together with --new.")
        return 2

    # Do not start a server just to discover the folder is unusable.
    if args.open and not (folder / PROJECT_DIR_NAME / MARKER_FILE_NAME).is_file():
        echo_error(f"{folder} is not a Novellire novel.")
        hint("Use --new to create a novel here, or omit --open to see the welcome screen.")
        return 1

    options = LaunchOptions(
        folder=folder,
        port=args.port,
        open_browser=not args.no_browser,
        initialise=args.new,
        name=args.name,
        open_existing=args.open,
        watch=True,
        log_level=args.log_level,
    )

    try:
        outcome = start(options)
    except NovellireError as exc:
        echo_error(exc.message)
        details = exc.details or {}
        if details.get("url"):
            hint(f"Novellire is already running here: {details['url']}")
        if exc.code == "port_unavailable":
            hint("Try `novellire --port 8765` with another free port.")
        return 1

    if outcome.reused_running:
        echo(f"Novellire is already open at {outcome.url}")
        return 0

    for note in instance_notes(folder):
        echo(note, kind="warning")

    _install_signal_handlers()
    try:
        run_forever(outcome, server=outcome.server)
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        echo("")
        echo("Stopping Novellire…")
    return 0


def _install_signal_handlers() -> None:
    """Make Ctrl+C stop the server gracefully on every platform."""

    def _noop(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    for name in ("SIGINT", "SIGBREAK"):
        signum = getattr(signal, name, None)
        if signum is None:
            continue
        try:  # noqa: SIM105 - signal support differs per platform
            signal.signal(signum, _noop)
        except (ValueError, OSError):  # pragma: no cover - non-main thread
            pass


def _stop(args: argparse.Namespace) -> int:
    data_dir = get_settings().data_dir
    payloads = list_instance_payloads(data_dir)
    if not payloads:
        echo("No Novellire instance is running on this computer.")
        return 0

    stopped = 0
    for payload in payloads:
        if args.port and payload.port != args.port:
            continue
        echo(f"Stopping Novellire on port {payload.port}…")
        if not request_shutdown(payload.host, payload.port, payload.token):
            if process_exists(payload.pid):
                echo_error(
                    f"Novellire on port {payload.port} did not accept the stop request. "
                    "Close its terminal window instead."
                )
                continue
            remove_payload_file(data_dir, payload)
            stopped += 1
            continue
        wait_until_stopped(payload.host, payload.port)
        remove_payload_file(data_dir, payload)
        stopped += 1

    if stopped:
        echo("Novellire stopped. Your novels are safe.", kind="success")
        return 0
    echo("Nothing was stopped.", kind="warning")
    return 1


def _status(args: argparse.Namespace) -> int:
    data_dir = get_settings().data_dir
    folder = resolve_folder(args.project) if args.project else resolve_folder(None)
    echo(f"Novellire {__version__}")
    hint(f"Application data: {data_dir}")
    blank()

    payloads = list_instance_payloads(data_dir)
    if payloads:
        echo("Running instances:")
        for payload in payloads:
            project = f" - {payload.project_name}" if payload.project_name else ""
            echo(f"  port {payload.port}{project}  {payload.base_url}  (pid {payload.pid})")
    else:
        echo("No Novellire instance is running.")

    blank()
    manager = ProjectManager(port=0, token="status")
    state = manager.inspect(folder)
    echo(f"This folder: {folder}")
    if state.marker_error:
        echo(f"  Problem: {state.marker_error}", kind="warning")
    elif state.is_project and state.marker is not None:
        echo(f"  Novel: {state.marker.name}", kind="success")
        echo(f"  Project id: {state.marker.project_id}")
        echo(f"  Format version: {state.marker.format_version}")
    elif not state.exists:
        echo("  The folder does not exist yet.")
    elif state.is_empty:
        echo("  Empty folder - Novellire can create a novel here.")
    else:
        echo("  Not a Novellire novel yet.")

    lock = read_lock(folder / ".novellire" / "instance.lock")
    if lock is not None:
        if lock_is_active(lock):
            echo(f"  Currently open at {lock.url}", kind="warning")
        else:
            echo("  A previous session ended unexpectedly; it will be restored.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``novellire`` command."""

    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    command = (args.command or "").lower()
    if command in {"", "start", "open", "run"}:
        return _start(args)
    if command == "stop":
        return _stop(args)
    if command == "status":
        return _status(args)
    if command == "uninstall":
        return run_uninstall()
    if command == "update":
        return run_update()

    echo_error(f"Unknown command: {args.command}")
    hint("Available commands: stop, status, uninstall, update (or run without a command to start).")
    parser.print_usage(sys.stderr)
    return 2


def run() -> None:
    """Console-script entry point that never raises a traceback at the author."""

    try:
        raise SystemExit(main())
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        os.write(1, b"\nStopped.\n")
        raise SystemExit(130) from None


if __name__ == "__main__":  # pragma: no cover - `python -m app.cli.commands`
    run()


__all__ = ["build_parser", "main", "run"]
