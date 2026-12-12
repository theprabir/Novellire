"""Launcher shims so the command works with any capitalisation.

Windows already treats ``novellire``, ``Novellire`` and ``NOVELLIRE`` as the
same command, but plenty of people (and some shells) still type the capital
forms. Installing tiny same-code shims removes the question entirely, and the
main ``novellire`` entry point also lower-cases its own arguments and install
folder detection, so behaviour is identical however it is invoked.
"""

from __future__ import annotations

from app.cli.commands import main as _main


def _run() -> None:
    raise SystemExit(_main())


if __name__ == "__main__":  # pragma: no cover - installed entry point
    _run()
