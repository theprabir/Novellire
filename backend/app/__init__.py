"""Novellire backend application package."""

from __future__ import annotations

#: Novellire version, following ``0.<phase>.<patch>``:
#:
#: - ``0``     — pre-release development; becomes ``1`` once Novellire is production-ready.
#: - ``<phase>`` — the completed development phase (1 = Foundation, 2 = CLI and project
#:   management, …). It advances only when a phase's acceptance criteria are met.
#: - ``<patch>`` — small changes within that phase.
#:
#: The version must match ``backend/pyproject.toml``, ``frontend/package.json`` and the newest entry
#: in ``CHANGELOG.md``.
__version__ = "0.12.2"

def get_version() -> str:
    """Return the Novellire version.

    The source constant is the single source of truth so a checkout and an
    installed build always report the same version.
    """

    return __version__