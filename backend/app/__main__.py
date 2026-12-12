"""Development entry point: ``python -m app``.

This starts the local backend on the configured host/port (default
``127.0.0.1:8000``). The full ``novellire`` launcher with folder detection
is delivered in Phase 2; this module is the developer-facing equivalent.
"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from app.core.config import get_settings
from app.core.logging import configure_logging


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        prog="python -m app",
        description="Start the Novellire backend during development.",
    )
    parser.add_argument("--host", default=settings.host, help="Bind address (default: localhost).")
    parser.add_argument("--port", type=int, default=settings.port, help="Port to listen on.")
    parser.add_argument("--reload", action="store_true", help="Auto-reload on code changes.")
    parser.add_argument(
        "--log-level",
        default=settings.log_level.lower(),
        choices=["debug", "info", "warning", "error", "critical"],
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = get_settings()
    configure_logging(args.log_level, log_dir=settings.data_dir / "logs")

    uvicorn.run(
        "app.asgi:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level=args.log_level,
        access_log=settings.is_development,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
