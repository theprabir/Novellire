"""Tests for logging configuration."""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.logging import configure_logging, get_logger


def _remove_handlers(logger: logging.Logger, names: set[str]) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, "name", None) in names:
            handler.close()
            logger.removeHandler(handler)


def test_console_handler_is_installed_once() -> None:
    configure_logging("INFO")
    configure_logging("DEBUG")
    stderr_handlers = [h for h in logging.getLogger().handlers if h.name == "novellire-stderr"]
    assert len(stderr_handlers) == 1
    assert logging.getLogger().level == logging.DEBUG


def test_logger_names_are_namespaced() -> None:
    assert get_logger("test").name == "novellire.test"
    assert get_logger("novellire.existing").name == "novellire.existing"


def test_file_logging_writes_rotating_file(tmp_path: Path) -> None:
    configure_logging("INFO", log_dir=tmp_path)
    try:
        logger = get_logger("file-test")
        logger.info("hello from the test suite")
        log_file = tmp_path / "novellire.log"
        assert log_file.is_file()
        assert "hello from the test suite" in log_file.read_text(encoding="utf-8")
    finally:
        _remove_handlers(logging.getLogger(), {"novellire-file"})


def test_unwritable_log_directory_does_not_crash(tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("i am a file, not a directory", encoding="utf-8")
    configure_logging("INFO", log_dir=blocked)  # must not raise
