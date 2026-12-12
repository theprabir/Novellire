"""Process-wide application context shared by the API and the launcher."""

from __future__ import annotations

import time
from pathlib import Path

from app.projects.manager import OpenProject, ProjectManager


class AppRuntime:
    """State of one running Novellire instance.

    The start time is intentionally independent from the settings object so that
    tests can construct a runtime without touching environment variables.
    """

    def __init__(
        self,
        booted_at: float | None = None,
        *,
        project_manager: ProjectManager | None = None,
        launch_folder: str | None = None,
        server: object | None = None,
    ) -> None:
        self.booted_at = booted_at if booted_at is not None else time.monotonic()
        self.project_manager = project_manager
        #: Folder the launcher was started from (shown by the welcome screen).
        self.launch_folder = launch_folder
        #: The uvicorn ``Server`` when this instance runs a real server, so the
        #: API can stop it (``novellire stop``).
        self.server = server
        #: Publishes the active project to other Novellire processes.
        self.registry: object | None = None
        if project_manager is not None:
            project_manager.on_change = self._publish_project

    def attach_project_manager(self, project_manager: ProjectManager) -> None:
        """Use *project_manager* for this instance (the launcher's, or a new one)."""

        self.project_manager = project_manager
        project_manager.on_change = self._publish_project
        project = self.current_project
        if project is not None:
            self._publish_project(project)

    @property
    def current_project(self) -> OpenProject | None:
        return self.project_manager.current if self.project_manager else None

    def register_project(self, project: OpenProject) -> None:
        """Record *project* as open in this instance."""

        if self.project_manager is not None:
            self.project_manager.activate(project)

    def clear_project(self) -> None:
        if self.project_manager is not None:
            self.project_manager.close()

    def attach_registry(self, registry: object) -> None:
        """Publish this instance's current project whenever it changes."""

        self.registry = registry
        project = self.current_project
        if project is not None:
            self._publish_project(project)

    def _publish_project(self, project: OpenProject | None) -> None:
        publisher = self.registry
        update = getattr(publisher, "update_project", None)
        if update is None or project is None:
            return
        update(
            root=project.layout.root,
            name=project.marker.name,
            project_id=project.marker.project_id,
        )


def launch_folder_for(folder: str | Path | None) -> str | None:
    """Normalise the folder Novellire was started from."""

    if folder is None:
        return None
    return str(Path(folder).expanduser().resolve(strict=False))


__all__ = ["AppRuntime", "launch_folder_for"]
