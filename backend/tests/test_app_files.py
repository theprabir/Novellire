"""Tests for the small, safe JSON file helpers used by project state."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from app.core.app_files import InvalidDataFileError, read_json, write_json_atomic


def test_write_then_read_round_trips(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    payload = {"name": "The Silent Witness", "count": 3, "nested": {"ok": True}}

    write_json_atomic(target, payload, overwrite=True)

    assert read_json(target) == payload
    assert json.loads(target.read_text(encoding="utf-8")) == payload


def test_write_refuses_to_overwrite_by_default(tmp_path: Path) -> None:
    target = tmp_path / "marker.json"
    write_json_atomic(target, {"version": 1})

    with pytest.raises(FileExistsError):
        write_json_atomic(target, {"version": 2})

    assert read_json(target) == {"version": 1}


def test_write_replaces_content_atomically(tmp_path: Path) -> None:
    target = tmp_path / "marker.json"
    write_json_atomic(target, {"version": 1})
    write_json_atomic(target, {"version": 2}, overwrite=True)

    assert read_json(target) == {"version": 2}
    # No temporary files are left behind on success.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["marker.json"]


def test_write_creates_missing_parent_directories(tmp_path: Path) -> None:
    target = tmp_path / "runtime" / "instances" / "1-8000.json"
    write_json_atomic(target, {"pid": 1})

    assert read_json(target) == {"pid": 1}


def test_read_missing_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(InvalidDataFileError) as captured:
        read_json(tmp_path / "missing.json")

    assert "missing.json" in captured.value.message
    assert captured.value.http_status == 500


def test_read_invalid_json_is_a_clear_error(tmp_path: Path) -> None:
    target = tmp_path / "broken.json"
    target.write_text("{ not json", encoding="utf-8")

    with pytest.raises(InvalidDataFileError) as captured:
        read_json(target)

    assert captured.value.details is not None
    assert captured.value.details.get("reason") == "invalid_json"


def test_written_file_is_not_world_readable_on_posix(tmp_path: Path) -> None:
    if os.name == "nt":  # Windows uses ACLs; the POSIX mode check does not apply
        pytest.skip("POSIX permission bits are not meaningful on Windows")

    target = tmp_path / "secret.json"
    write_json_atomic(target, {"token": "value"})

    mode = target.stat().st_mode & 0o777
    assert mode & 0o077 == 0
