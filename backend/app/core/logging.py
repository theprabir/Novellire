"""Structured, human-readable logging for Novellire.

The desktop application is usually started from a terminal inside a novel
folder, so logs are written to stderr in a compact format by default and,
when requested, to rotating files inside the application data directory.
Application logs never contain API keys or novel content - callers must keep
secrets out of log messages.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

from app.core.config import APP_SLUG

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-28s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_APP_HANDLER_NAME = "novellire-stderr"
_FILE_HANDLER_NAME = "novellire-file"


class _DynamicLevelFilter(logging.Filter):
    """Overrides a handler's level with the current root logger level.

    This lets the user change the log level at runtime (for example through a
    future settings screen) without re-creating handlers.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        root_level = logging.getLogger().level
        return record.levelno >= root_level


def _ensure_root_handler(level: str) -> None:
    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        if getattr(handler, "name", None) == _APP_HANDLER_NAME:
            return

    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_APP_HANDLER_NAME)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    handler.addFilter(_DynamicLevelFilter())
    root.addHandler(handler)


def _attach_file_handler(log_dir: Path) -> None:
    """Attach the rotating file handler, moving it if the log directory changed.

    Only one process owns the file handler, so a second ``configure_logging``
    call (a test suite, an embedded launcher, a future settings change) must
    point that handler at the requested directory instead of keeping the first.
    """

    root = logging.getLogger()
    target = log_dir / f"{APP_SLUG}.log"

    for existing in list(root.handlers):
        if getattr(existing, "name", None) != _FILE_HANDLER_NAME:
            continue
        if getattr(existing, "baseFilename", None) == str(target.resolve()):
            return
        root.removeHandler(existing)
        existing.close()

    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            target,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
    except OSError as exc:  # pragma: no cover - depends on filesystem state
        logging.getLogger(__name__).warning(
            "Could not create log file in %s (%s); continuing with console logging.",
            log_dir,
            exc.strerror or exc,
        )
        return

    file_handler.set_name(_FILE_HANDLER_NAME)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    root.addHandler(file_handler)


def configure_logging(level: str = "INFO", *, log_dir: Path | None = None) -> None:
    """Initialise application logging. Safe to call multiple times."""

    _ensure_root_handler(level.upper())

    if log_dir is not None:
        _attach_file_handler(log_dir)

    # Uvicorn manages its own handlers; keep its access log quiet on stderr
    # duplication but preserve its error reporting.
    for noisy in ("uvicorn.access",):
        logging.getLogger(noisy).propagate = False

    logging.captureWarnings(True)
    logging.getLogger(__name__).debug("Logging initialised at level %s", level.upper())


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced application logger."""

    if not name.startswith(APP_SLUG):
        name = f"{APP_SLUG}.{name}"
    return logging.getLogger(name)
