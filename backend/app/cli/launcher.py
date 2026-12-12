"""The Novellire launcher: from a terminal in a novel folder to an open studio.

One invocation of ``novellire`` does all of this:

1. decide which folder the author means (current directory by default),
2. refuse to fight another running instance for the same novel,
3. choose a free port (or honour an explicitly requested one),
4. open the novel, or leave the welcome screen to decide,
5. start the local backend, wait until it really answers,
6. publish a runtime payload so ``novellire stop`` and a second invocation can
   find this instance,
7. open the browser,
8. shut down cleanly (releasing the project lock) on Ctrl+C or ``novellire stop``.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import uvicorn

from app import __version__
from app.cli.browser import open_browser
from app.cli.console import banner, blank, echo, hint
from app.context import AppRuntime, launch_folder_for
from app.core.config import AppSettings, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import new_launch_token
from app.main import create_app
from app.projects.errors import ProjectError
from app.projects.locking import port_is_accepting, process_exists, read_lock
from app.projects.manager import OpenProject, ProjectManager, resolve_folder
from app.runtime.control import (
    request_shutdown,
    wait_until_healthy,
    wait_until_stopped,
)
from app.runtime.ports import PortUnavailableError, choose_free_port
from app.runtime.registry import InstanceRegistry, RuntimePayload

logger = get_logger("cli.launcher")


@dataclass
class LaunchOptions:
    """Everything the launcher needs to know before starting."""

    folder: Path | None = None
    port: int | None = None
    open_browser: bool = True
    initialise: bool = False
    name: str | None = None
    open_existing: bool = False
    reuse_running: bool = True
    watch: bool = True
    log_level: str | None = None


@dataclass
class LaunchOutcome:
    """Result of a launch attempt (useful for the CLI and the tests)."""

    url: str
    port: int
    project: OpenProject | None = None
    reused_running: bool = False
    payload: RuntimePayload | None = None
    server: uvicorn.Server | None = None
    notes: list[str] = field(default_factory=list)


class _StopRequest:
    """Thread-safe stop flag shared by the signal handler and the server."""

    def __init__(self) -> None:
        self.event = threading.Event()

    def request(self) -> None:
        self.event.set()

    @property
    def requested(self) -> bool:
        return self.event.is_set()


def _instance_payload_for(data_dir: Path, port: int) -> RuntimePayload | None:
    """Return the payload of a live Novellire instance listening on *port*.

    The published payload decides (it lists the token needed to talk to that
    instance); the port probe is only used to confirm the server still answers,
    with a second chance for a server that has just been asked to stop.
    """

    from app.runtime.registry import list_instance_payloads

    candidates = [item for item in list_instance_payloads(data_dir) if item.port == port]
    for payload in candidates:
        if payload.pid == os.getpid():
            # Our own process published it: nothing to reuse, we are the server.
            return payload if port_is_accepting(payload.host, payload.port) else None
        if port_is_accepting(payload.host, payload.port):
            return payload
    for payload in candidates:  # graceful restart window
        if process_exists(payload.pid) and port_is_accepting(payload.host, payload.port):
            return payload
    return None


def _project_url(base_url: str, project: OpenProject | None) -> str:
    if project is None:
        return f"{base_url}/#/welcome"
    return f"{base_url}/#/project/{project.marker.project_id}"


def _describe_project(project: OpenProject) -> None:
    marker = project.marker
    echo(f"Novel: {marker.name}", kind="success")
    hint(f"Folder: {project.layout.root}")
    hint(f"Created: {marker.created_at:%d %B %Y}")
    if marker.last_opened_at is not None:
        hint(f"Last opened: {marker.last_opened_at:%d %B %Y, %H:%M} UTC")


def _open_target(
    manager: ProjectManager, folder: Path | None, options: LaunchOptions
) -> OpenProject | None:
    """Open the novel the author asked for, or return ``None`` for the welcome screen.

    ``folder`` is always the terminal's directory (or ``--project``); the author
    must never be dropped into a different novel.
    """

    if folder is None:
        return None

    state = manager.inspect(folder)
    if state.marker_error:
        raise ProjectError(
            f"Novellire cannot open this folder: {state.marker_error}",
            details={"reason": "invalid_project"},
        )

    if options.initialise:
        project = manager.initialise(folder, options.name)
        echo(f"Created a new novel in {folder}", kind="success")
        return project

    if state.is_project:
        return manager.open(folder)

    if not state.exists or state.is_empty:
        # An ordinary (or not yet existing) folder: let the welcome screen ask.
        return None

    if options.open_existing:
        raise ProjectError(
            f"{folder} is not a Novellire novel. Use --new to create one here.",
            details={"reason": "not_a_project"},
        )

    # A folder with unrelated files: never touch it, ask in the welcome screen.
    return None


def _ensure_folder_usable(folder: Path | None) -> None:
    if folder is None:
        return
    if folder.exists() and not folder.is_dir():
        raise ProjectError(
            f"{folder} is a file, not a folder. Choose a folder for your novel.",
            details={"reason": "not_a_directory"},
        )


def start(
    options: LaunchOptions,
    *,
    settings: AppSettings | None = None,
) -> LaunchOutcome:
    """Start the local Novellire backend and prepare the interface URL."""

    resolved = settings or get_settings()
    level = (options.log_level or resolved.log_level).upper()
    configure_logging(level, log_dir=resolved.data_dir / "logs")

    requested = str(options.folder) if options.folder is not None else None
    folder = resolve_folder(requested)
    _ensure_folder_usable(folder)

    host = resolved.host
    base_url = (
        f"http://127.0.0.1:{options.port}"
        if host in {"0.0.0.0", "::", ""}
        else f"http://{host}:{options.port}"
    )

    # 1. An explicit port that is already serving *Novellire* means the app is
    #    already running: reuse it rather than reporting a port conflict.
    if options.port is not None:
        running = _instance_payload_for(resolved.data_dir, options.port)
        if running is not None:
            if not options.reuse_running:
                raise PortUnavailableError(
                    f"Novellire is already running at {running.base_url}.",
                    details={"url": running.base_url},
                )
            echo(f"Novellire is already running ({running.base_url}).")
            if options.open_browser:
                open_browser(running.ui_url or running.base_url)
            return LaunchOutcome(
                url=running.ui_url or running.base_url,
                port=running.port,
                reused_running=True,
                notes=["Novellire was already running; no second instance was started."],
            )

    port = choose_free_port(host, preferred=options.port)
    if options.port is None:
        base_url = (
            f"http://127.0.0.1:{port}"
            if host in {"0.0.0.0", "::", ""}
            else f"http://{host}:{port}"
        )

    token = new_launch_token()
    manager = ProjectManager(port=port, token=token, host=host)
    project: OpenProject | None = None
    try:
        project = _open_target(manager, folder, options)
    except ProjectError:
        manager.close()
        raise

    # The interface URL is published so a second `novellire` can point the
    # browser straight at the same novel instead of a generic address.
    url = _project_url(base_url, project)
    payload = RuntimePayload(
        pid=os.getpid(),
        host=host,
        port=port,
        token=token,
        version=__version__,
        started_at=datetime.now(UTC),
        project_root=str(project.layout.root) if project else None,
        project_name=project.marker.name if project else None,
        project_id=project.marker.project_id if project else None,
        ui_url=url,
    )
    registry = InstanceRegistry(resolved.data_dir, payload)

    runtime = AppRuntime(
        booted_at=time.monotonic(),
        project_manager=manager,
        launch_folder=launch_folder_for(folder),
    )
    runtime.attach_registry(registry)

    application = create_app(resolved, runtime=runtime, launch_token=token)

    config = uvicorn.Config(
        application,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    # The API asks the server to stop through this handle (``novellire stop``).
    runtime.server = server

    registry.publish()

    thread = threading.Thread(target=server.run, name="novellire-server", daemon=True)
    thread.start()

    if not wait_until_healthy(host, port):
        server.should_exit = True
        thread.join(timeout=10)
        registry.remove()
        if manager.current is not None:
            manager.close()
        raise ProjectError(
            "Novellire could not start its local server. Check the log for details.",
            details={"reason": "startup_timeout"},
        )

    echo(banner(project.marker.name if project else None))
    blank()
    if project is not None:
        _describe_project(project)
        echo("Everything is restored. Opening your studio…", kind="success")
    else:
        echo(f"Folder: {folder}")
        echo("This folder is not a Novellire novel yet - the welcome screen will ask.")

    blank()
    echo(f"Open in your browser: {url}", kind="info")
    echo("Keep this window open while you write. Press Ctrl+C to stop Novellire.")

    if options.open_browser:
        open_browser(url)

    return LaunchOutcome(
        url=url,
        port=port,
        project=project,
        payload=payload,
        server=server,
        notes=["Press Ctrl+C to stop Novellire."],
    )


def run_forever(
    outcome: LaunchOutcome,
    *,
    settings: AppSettings | None = None,
    stop_request: _StopRequest | None = None,
    server: uvicorn.Server | None = None,
) -> None:
    """Keep the server alive until it is asked to stop.

    Stopping can be requested three ways, all handled here:

    * ``novellire stop`` (or the interface) asks the API, which sets
      ``server.should_exit`` - detected by watching that flag,
    * Ctrl+C / the stop flag in *stop_request*,
    * a server that exited on its own (for example a fatal startup error).
    """

    resolved = settings or get_settings()
    request = stop_request or _StopRequest()
    if outcome.payload is None:
        return  # nothing we started (an existing instance keeps running)

    stopping = getattr(server, "should_exit", None) is True
    try:
        while not request.requested and not stopping:
            time.sleep(0.2)
            stopping = getattr(server, "should_exit", None) is True
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        echo("")
        echo("Stopping Novellire…")

    # Two scenarios:
    #
    # 1. ``stopping = False`` (Ctrl+C / ``_StopRequest``) - we must ask the
    #    server to stop via the API, then wait for it to finish its shutdown,
    #    which runs the lifespan ``finally`` block that releases the project
    #    lock.
    #
    # 2. ``stopping = True`` (external ``novellire stop`` already set
    #    ``server.should_exit``) - the server *is* shutting down on its daemon
    #    thread but the lifespan teardown has not necessarily run yet.  We must
    #    still wait for the port to close so the daemon thread has time to
    #    finish before the main process exits (which would kill it mid-`finally`
    #    and leak the project lock).
    #
    if not stopping:
        request_shutdown(resolved.host, outcome.port, outcome.payload.token)

    wait_until_stopped(resolved.host, outcome.port)

    from app.runtime.registry import remove_payload_file

    remove_payload_file(resolved.data_dir, outcome.payload)
    echo("Novellire stopped. Your novels are safe.", kind="success")


def instance_notes(folder: Path | None) -> list[str]:
    """Informational lines about the folder (used after startup)."""

    if folder is None:
        return []
    lock = read_lock(folder / ".novellire" / "instance.lock")
    if lock is None:
        return []
    if lock.pid != os.getpid() and process_exists(lock.pid):
        return [f"This novel is also open at {lock.url}."]
    if lock.pid != os.getpid():
        return ["A previous session of this novel ended unexpectedly; it has been restored."]
    return []


__all__ = [
    "LaunchOptions",
    "LaunchOutcome",
    "instance_notes",
    "run_forever",
    "start",
]
