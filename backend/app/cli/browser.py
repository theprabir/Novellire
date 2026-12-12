"""Opening the interface in the author's default browser."""

from __future__ import annotations

import webbrowser

from app.core.logging import get_logger

logger = get_logger("cli.browser")


def open_browser(url: str) -> bool:
    """Open *url* in the default browser.

    Returns ``True`` when the operating system accepted the request. A browser
    that cannot be opened is not fatal: the URL is always printed so the author
    can open it manually.
    """

    try:
        opened = webbrowser.open(url, new=2, autoraise=True)
    except Exception as exc:  # pragma: no cover - platform specific
        logger.warning("Could not open a browser for %s: %s", url, exc)
        return False
    logger.debug("Browser open request for %s accepted=%s", url, opened)
    return bool(opened)
