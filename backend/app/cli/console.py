"""Console output helpers for the ``novellire`` command.

Colour is used only when the terminal really supports it and the author has not
disabled it (``NO_COLOR``). Novellire output must stay readable everywhere:
CI logs, redirected files and Windows terminals without ANSI support.
"""

from __future__ import annotations

import os
import sys
from typing import Literal, TextIO

Echo = Literal["info", "success", "warning", "error", "muted"]

_COLOURS: dict[Echo, str] = {
    "info": "\x1b[36m",
    "success": "\x1b[32m",
    "warning": "\x1b[33m",
    "error": "\x1b[31m",
    "muted": "\x1b[90m",
}
_RESET = "\x1b[0m"

#: Output is wrapped so it survives narrow terminals and pasted log files.
_WRAP_WIDTH = 84


def _encoding_safe(text: str, stream: TextIO) -> str:
    """Return *text* with characters the target stream cannot encode removed.

    Windows consoles may still use legacy code pages (cp1252) where box drawing
    and typographic characters do not exist; Novellire output must never crash
    and never show garbled bytes because of a decoration.

    ``str.encode(..., "replace")`` is deliberately *not* used on the original
    string: the strict codec used for probing writes the replacement for the
    offending character into the exception object, which would leak a stray
    character into the output.
    """

    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        # Drop only the characters the code page cannot represent.
        return "".join(char for char in text if _encodable(char, encoding))
    except LookupError:  # pragma: no cover - unknown codec name
        return text.encode("ascii", errors="ignore").decode("ascii")
    return text


def _encodable(char: str, encoding: str) -> bool:
    try:
        char.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def supports_colour(stream: TextIO | None = None) -> bool:
    """Return ``True`` when ANSI colours should be emitted to *stream*."""

    target = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    if not getattr(target, "isatty", lambda: False)():
        return False
    if os.name != "nt":
        return True
    # Modern Windows terminals (Windows Terminal, VS Code, ConEmu) understand
    # ANSI; the legacy console does not unless virtual terminal processing was
    # requested (which Python does automatically from 3.6 for stdout).
    try:
        os.system("")
    except OSError:  # pragma: no cover - defensive
        return False
    return True


def style(text: str, kind: Echo, *, stream: TextIO | None = None) -> str:
    if not supports_colour(stream):
        return text
    return f"{_COLOURS[kind]}{text}{_RESET}"


def echo(message: str = "", *, kind: Echo = "info", stream: TextIO | None = None) -> None:
    """Print a single line of ``novellire`` output."""

    target = stream or sys.stdout
    print(_encoding_safe(style(message, kind, stream=target), target), file=target)


def echo_error(message: str) -> None:
    echo(message, kind="error", stream=sys.stderr)


def hint(message: str) -> None:
    echo(f"  {message}", kind="muted")


def banner(project_name: str | None = None) -> str:
    """The small header shown when Novellire starts."""

    title = f"Novellire{f': {project_name}' if project_name else ''}"
    # Plain ASCII rules: terminals that still use legacy code pages
    # cannot show box drawing characters.
    return f"{title}\n{'-' * min(len(title) + 4, _WRAP_WIDTH)}"


def blank() -> None:
    print()
