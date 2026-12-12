"""Runtime side of a running Novellire server: discovery, ports and control."""

from __future__ import annotations

from app.runtime.control import (
    health_snapshot,
    request_shutdown,
    wait_until_healthy,
    wait_until_stopped,
)
from app.runtime.ports import PortUnavailableError, choose_free_port, port_is_free
from app.runtime.registry import (
    InstanceRegistry,
    RuntimePayload,
    list_instance_payloads,
    remove_payload_file,
)

__all__ = [
    "InstanceRegistry",
    "PortUnavailableError",
    "RuntimePayload",
    "choose_free_port",
    "health_snapshot",
    "list_instance_payloads",
    "port_is_free",
    "remove_payload_file",
    "request_shutdown",
    "wait_until_healthy",
    "wait_until_stopped",
]
