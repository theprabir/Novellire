"""Novellire backend application package."""

from __future__ import annotations

from importlib import metadata

#: Novellire version, following ``0.<phase>.<patch>``:
#:
#: - ``0``     — pre-release development; becomes ``1`` once Novellire is production-ready.
#: - ``<phase>`` — the completed development phase (1 = Foundation, 2 = CLI and project
#:   management, …). It advances only when a phase's acceptance criteria are met.
#: - ``<patch>`` — small changes within that phase.
#:
#: The version must match ``backend/pyproject.toml``, ``frontend/package.json`` and the newest entry
#: in ``CHANGELOG.md``.
__version__ = "0.1.0"


def get_version() -> str:
    """Return the installed Novellire version.

    Uses package metadata when Novellire is installed (release builds) and the
    source version otherwise.
    """

    try:
        return metadata.version("novellire")
    except metadata.PackageNotFoundError:
        return __version__


__version__ = get_version()
