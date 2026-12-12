"""Local server port selection.

Novellire must never silently start on a *different* port than the one the user
asked for. When a port is requested explicitly and it is busy, that is an error
the user can act on.
"""

from __future__ import annotations

import socket

from app.core.exceptions import NovellireError


class PortUnavailableError(NovellireError):
    """The requested local port is already in use."""

    code = "port_unavailable"
    default_message = (
        "That port is already in use on this computer. Close the other program, or let "
        "Novellire choose a free port by omitting the port option."
    )


#: Ephemeral range recommended by RFC 6335 for automatic port selection.
_EPHEMERAL_RANGE = range(49152, 65536)


def port_is_free(host: str, port: int) -> bool:
    """Return ``True`` when Novellire can bind *host*:*port*."""

    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        # Match uvicorn's behaviour: no SO_REUSEADDR, so a listening port on
        # Windows (and a lingering socket on Linux) is detected reliably.
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def choose_free_port(host: str, *, preferred: int | None = None) -> int:
    """Return a free port.

    *preferred* is honoured when free; otherwise an ephemeral port is chosen by
    the operating system. An explicitly requested port is never replaced.
    """

    if preferred is not None:
        if not port_is_free(host, preferred):
            raise PortUnavailableError(
                f"Port {preferred} is already in use on this computer.",
                details={"port": preferred},
            )
        return preferred

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, 0))
        except OSError as exc:  # pragma: no cover - defensive
            raise PortUnavailableError(
                "Novellire could not find a free local port.", details={"reason": str(exc)}
            ) from exc
        return int(sock.getsockname()[1])


__all__ = ["PortUnavailableError", "choose_free_port", "port_is_free"]
