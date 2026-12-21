"""The ``novellire uninstall`` command."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from app.cli.console import echo, echo_error, hint
from app.cli.paths import find_install_root


def confirm(question: str) -> bool:
    """Ask a yes/no question and return ``True`` only for yes."""

    try:
        answer = input(question)
    except EOFError:  # pragma: no cover - interactive only
        return False
    return answer.strip().lower() in {"y", "yes"}


def run_uninstall() -> int:
    """Remove the installed Novellire application.

    Novel folders are never touched.
    """

    root = find_install_root()
    if root is None:
        echo_error("Could not find the Novellire installation root.")
        hint("Set NOVELLIRE_INSTALL_ROOT or run from an installed Novellire executable.")
        return 1

    script = root / "uninstall.ps1"
    if not script.is_file():
        echo_error(f"The uninstaller was not found at {script}.")
        return 1

    echo("This will remove the Novellire application from this computer.")
    echo("Your novel folders are not affected.")
    if not confirm("Continue? [y/N] "):
        echo("Uninstallation cancelled.")
        return 0

    return _run_script(script)


def _run_script(script: Path) -> int:
    """Run *script* with the platform shell. Stdio is inherited."""

    if os.name == "nt":
        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-AllowRunning",
        ]
    elif shutil.which("pwsh"):
        command = ["pwsh", "-NoProfile", "-File", str(script), "-AllowRunning"]
    else:
        echo_error("No PowerShell was found to run the uninstaller.")
        return 1
    completed = subprocess.run(command)
    return completed.returncode
