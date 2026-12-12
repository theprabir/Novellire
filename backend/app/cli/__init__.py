"""The ``novellire`` command line interface.

The command is the product's front door: a non-technical author opens a
terminal in their novel folder, types ``novellire`` and expects the studio to
open with that novel restored.

Design rules:

* The current directory decides the novel - never something else silently.
* A folder that is already a novel opens directly; an ordinary folder shows the
  welcome screen so the author decides what happens.
* Nothing is ever overwritten, and a second instance never fights the first.
* Every message is written for a person, not for a log parser.
"""

from __future__ import annotations

from app.cli.commands import build_parser, main

__all__ = ["build_parser", "main"]
