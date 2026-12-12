"""ASGI entry point.

Run the backend from the ``backend`` folder with::

    .venv\\Scripts\\python.exe -m app

which uses :mod:`app.__main__` (see that module for optional development
flags such as auto-reload).
"""

from __future__ import annotations

from app.main import create_app

app = create_app()

__all__ = ["app", "create_app"]
