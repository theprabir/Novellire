"""Local-first security primitives.

Novellire binds to localhost by default. This module provides the guards that
enforce that policy and the helpers used to validate any path that travels
through the HTTP API (path traversal protection is a mandatory guard that
exists from the first phase, before project management is implemented).
"""

from __future__ import annotations

import ipaddress
import os
import secrets
from pathlib import Path

from fastapi import status

from app.core.exceptions import NovellireError

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

#: Header injected by the launcher so that the browser interface can prove it
#: was opened by Novellire itself (defence against other websites reaching the
#: local server via DNS rebinding or CSRF).
LAUNCH_TOKEN_HEADER = "X-Novellire-Launch-Token"


class ProjectPathError(NovellireError):
    code = "invalid_path"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "That location cannot be used for a novel project."


def new_launch_token() -> str:
    """Create a random token shared between the launcher and the backend."""

    return secrets.token_urlsafe(24)


def is_loopback_host(host: str) -> bool:
    """Return ``True`` when *host* refers to this computer only."""

    candidate = (host or "").strip().strip("[]").lower()
    if candidate in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def origin_is_trusted(origin: str | None) -> bool:
    """Return ``True`` when an ``Origin`` header is absent or local.

    Requests without ``Origin`` (CLI tools, health checks, tests) are always
    accepted. The server itself is bound to localhost by configuration.
    """

    if not origin:
        return True
    scheme_sep = origin.find("://")
    authority = origin[scheme_sep + 3 :] if scheme_sep != -1 else origin
    authority = authority.split("/", 1)[0]
    if authority.startswith("["):  # IPv6 literal, e.g. [::1]:5173
        end = authority.find("]")
        host = authority[1:end] if end != -1 else authority
    else:
        host = authority.rsplit(":", 1)[0]
    return is_loopback_host(host)


def resolve_within(root: Path, candidate: str | os.PathLike[str]) -> Path:
    """Resolve *candidate* and ensure it stays inside *root*.

    Raises :class:`ProjectPathError` for attempts to escape the root folder
    using ``..`` segments or absolute paths. The check is lexical on resolved
    paths; it does not require the target to exist.
    """

    root_resolved = root.resolve(strict=False)
    raw = Path(candidate).expanduser()
    target = raw if raw.is_absolute() else root_resolved / raw
    target_resolved = target.resolve(strict=False)

    try:
        target_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ProjectPathError(
            "Novellire only works inside the selected novel folder.",
            details={"reason": "path_traversal"},
        ) from exc
    return target_resolved
