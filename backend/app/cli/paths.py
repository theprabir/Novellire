"""Locate the Novellire installation root."""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: Environment variable that overrides the installation root (used by tests).
INSTALL_ROOT_ENV = "NOVELLIRE_INSTALL_ROOT"


def find_install_root() -> Path | None:
    """Return the installation root, or ``None`` when it cannot be found.

    The root is the parent of the folder that contains the running
    executable, for example ``%LOCALAPPDATA%\\Programs\\Novellire`` when the
    executable lives in ``<root>\\app``.
    """

    override = os.environ.get(INSTALL_ROOT_ENV)
    if override:
        return Path(override)
    executable = getattr(sys, "executable", None)
    if not executable or Path(executable).name.startswith("python"):
        return None
    return Path(executable).resolve().parent.parent
