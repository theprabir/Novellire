"""Tests for port selection, the instance registry and startup/shutdown helpers."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.runtime.ports import PortUnavailableError, choose_free_port, port_is_free
from app.runtime.registry import (
    InstanceRegistry,
    RuntimePayload,
    list_instance_payloads,
    payload_path,
    remove_payload_file,
)


def _listener() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    return sock


def test_free_port_is_accepted_and_returned() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        candidate = int(probe.getsockname()[1])

    assert port_is_free("127.0.0.1", candidate) is True
    assert choose_free_port("127.0.0.1", preferred=candidate) == candidate


def test_busy_port_is_never_silently_replaced() -> None:
    """The promise in the docs: an explicit port is honoured or refused."""

    with _listener() as listener:
        busy = int(listener.getsockname()[1])
        assert port_is_free("127.0.0.1", busy) is False
        with pytest.raises(PortUnavailableError) as captured:
            choose_free_port("127.0.0.1", preferred=busy)

    assert captured.value.details is not None
    assert captured.value.details.get("port") == busy


def test_automatic_port_is_free() -> None:
    chosen = choose_free_port("127.0.0.1")

    assert 1024 < chosen <= 65535
    assert port_is_free("127.0.0.1", chosen) is True


def _payload(data_dir: Path, *, port: int = 8123, pid: int | None = None) -> RuntimePayload:
    import os

    return RuntimePayload(
        pid=pid if pid is not None else os.getpid(),
        host="127.0.0.1",
        port=port,
        token="secret-token",
        version="0.2.0",
        started_at=datetime.now(UTC),
        project_name="The Silent Witness",
        project_id="abcd",
        ui_url=f"http://127.0.0.1:{port}/#/project/abcd",
    )


def test_registry_publish_and_remove(tmp_data_dir: Path) -> None:
    payload = _payload(tmp_data_dir)
    registry = InstanceRegistry(tmp_data_dir, payload)

    registry.publish()

    published = list_instance_payloads(tmp_data_dir)
    assert [item.port for item in published] == [8123]
    assert published[0].project_name == "The Silent Witness"
    assert payload_path(tmp_data_dir, payload.pid, payload.port).is_file()

    registry.remove()
    assert list_instance_payloads(tmp_data_dir) == []


def test_registry_survives_unreadable_payloads(tmp_data_dir: Path) -> None:
    registry = InstanceRegistry(tmp_data_dir, _payload(tmp_data_dir))
    registry.publish()
    broken = tmp_data_dir / "runtime" / "instances" / "999-1.json"
    broken.write_text("garbage", encoding="utf-8")

    published = list_instance_payloads(tmp_data_dir)

    assert len(published) == 1  # the broken file is skipped, the good one remains


def test_registry_payload_round_trips_through_json(tmp_data_dir: Path) -> None:
    payload = _payload(tmp_data_dir)
    InstanceRegistry(tmp_data_dir, payload).publish()

    restored = list_instance_payloads(tmp_data_dir)[0]

    assert restored == payload
    assert restored.base_url == "http://127.0.0.1:8123"


def test_registry_directory_missing_is_not_an_error(tmp_data_dir: Path) -> None:
    assert list_instance_payloads(tmp_data_dir) == []


def test_remove_payload_file_is_idempotent(tmp_data_dir: Path) -> None:
    payload = _payload(tmp_data_dir)
    registry = InstanceRegistry(tmp_data_dir, payload)
    registry.publish()

    remove_payload_file(tmp_data_dir, payload)
    remove_payload_file(tmp_data_dir, payload)  # second call must not raise

    assert list_instance_payloads(tmp_data_dir) == []


def test_wildcard_host_reports_a_usable_base_url(tmp_data_dir: Path) -> None:
    payload = RuntimePayload(
        pid=1,
        host="0.0.0.0",
        port=9000,
        token="t",
        version="0.2.0",
        started_at=datetime.now(UTC),
    )

    assert payload.base_url == "http://127.0.0.1:9000"


def test_payload_with_project_describes_the_novel(tmp_data_dir: Path) -> None:
    base = _payload(tmp_data_dir)

    updated = base.with_project(root=Path("D:/Novels/One"), name="One", project_id="p1")

    assert updated.project_name == "One"
    assert updated.project_id == "p1"
    assert updated.port == base.port
