"""Tests for the local-first security policy."""

from __future__ import annotations

import pytest
from app.core.config import AppSettings
from app.core.security import (
    LAUNCH_TOKEN_HEADER,
    ProjectPathError,
    is_loopback_host,
    new_launch_token,
    resolve_within,
)
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("127.1.2.3", True),
        ("::1", True),
        ("[::1]", True),
        ("localhost", True),
        ("LOCALHOST", True),
        ("192.168.1.20", False),
        ("8.8.8.8", False),
        ("evil.example.com", False),
        ("", False),
        ("localhost.evil.com", False),
    ],
)
def test_is_loopback_host(host: str, expected: bool) -> None:
    assert is_loopback_host(host) is expected


def test_launch_token_is_random_and_url_safe() -> None:
    first, second = new_launch_token(), new_launch_token()
    assert first != second
    assert len(first) >= 24


def test_foreign_origin_is_rejected(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert response.status_code == 403
    assert "this computer" in response.text


def test_local_origin_is_allowed(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200

    ipv6 = client.get("/api/health", headers={"Origin": "http://[::1]:5173"})
    assert ipv6.status_code == 200


def test_origin_spoofing_with_local_host_substring_is_rejected(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://localhost.evil.com"})
    assert response.status_code == 403


def test_preflight_requests_from_foreign_origin_are_rejected(client: TestClient) -> None:
    response = client.options(
        "/api/health",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 403


def test_same_origin_page_can_open_a_novel_without_the_token(settings: AppSettings) -> None:
    application = create_app(settings, launch_token="secret-token")
    with TestClient(application, base_url="http://127.0.0.1:8765") as token_client:
        response = token_client.post(
            "/api/project/open",
            headers={"Origin": "http://127.0.0.1:8765"},
            json={"folder": ""},
        )
    assert response.status_code != 403


def test_other_local_origin_still_needs_the_launch_token(settings: AppSettings) -> None:
    application = create_app(settings, launch_token="secret-token")
    with TestClient(application, base_url="http://127.0.0.1:8765") as token_client:
        blocked = token_client.post(
            "/api/project/open",
            headers={"Origin": "http://127.0.0.1:9999"},
            json={"folder": ""},
        )
        assert blocked.status_code == 403
        allowed = token_client.post(
            "/api/project/open",
            headers={
                "Origin": "http://127.0.0.1:9999",
                LAUNCH_TOKEN_HEADER: "secret-token",
            },
            json={"folder": ""},
        )
    assert allowed.status_code != 403


def test_resolve_within_accepts_child_paths(tmp_path) -> None:
    root = tmp_path / "novel"
    root.mkdir()
    resolved = resolve_within(root, "StoryBible/premise.md")
    assert resolved == (root / "StoryBible" / "premise.md").resolve()
    assert resolve_within(root, root) == root.resolve()


def test_resolve_within_rejects_traversal(tmp_path) -> None:
    root = tmp_path / "novel"
    root.mkdir()
    with pytest.raises(ProjectPathError) as excinfo:
        resolve_within(root, "../secrets.txt")
    assert excinfo.value.details["reason"] == "path_traversal"

    with pytest.raises(ProjectPathError):
        resolve_within(root, tmp_path / "elsewhere")

    with pytest.raises(ProjectPathError):
        resolve_within(root, "StoryBible/../../outside.md")
