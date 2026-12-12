"""Manual end-to-end probe for the ``novellire`` command (Phase 2 verification).

Usage (from ``backend``):

    python -m app.cli.commands --new --name "The Silent Witness" --no-browser --port 8739

as a subprocess with a temporary working directory and application data
directory, then check that the project marker, the lock file and the runtime
payload exist and that the API answers. This script only orchestrates; it does
not replace the automated tests.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(url: str, timeout: float = 40.0) -> dict[str, object] | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:  # noqa: S310
                document = json.loads(response.read())
                return document if isinstance(document, dict) else None
        except Exception:
            time.sleep(0.2)
    return None


def main() -> int:
    workspace = Path(tempfile.mkdtemp(prefix="novellire-e2e-"))
    novel = workspace / "The Silent Witness"
    novel.mkdir(parents=True)
    data_dir = workspace / "appdata"
    port = free_port()

    env = dict(os.environ)
    env["NOVELLIRE_DATA_DIR"] = str(data_dir)
    env["NO_COLOR"] = "1"
    # The command runs from the novel folder; an installed Novellire provides
    # its package on sys.path, the development probe does the same explicitly.
    repo_backend = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(repo_backend)

    process = subprocess.Popen(  # noqa: S603 - fixed interpreter, no shell
        [
            sys.executable,
            "-m",
            "app.cli.commands",
            "--new",
            "--name",
            "The Silent Witness",
            "--no-browser",
            "--port",
            str(port),
        ],
        cwd=novel,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    health = wait_for(f"http://127.0.0.1:{port}/api/health")
    print("health:", health)

    project = wait_for(f"http://127.0.0.1:{port}/api/project")
    print("project:", json.dumps(project, indent=2)[:900] if project else None)

    marker = novel / ".novellire" / "project.json"
    print("marker exists:", marker.is_file())
    if marker.is_file():
        print("marker:", marker.read_text(encoding="utf-8")[:400])
    lock = novel / ".novellire" / "instance.lock"
    print("lock exists:", lock.is_file())
    payloads = list((data_dir / "runtime" / "instances").glob("*.json"))
    print("runtime payloads:", [p.name for p in payloads])

    # Ask the server to stop through its own endpoint (as `novellire stop` does).
    payload = json.loads(payloads[0].read_text(encoding="utf-8")) if payloads else {}
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/system/shutdown",
        method="POST",
        headers={"X-Novellire-Launch-Token": str(payload.get("token", ""))},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            print("shutdown:", response.status, response.read().decode())
    except Exception as exc:
        print("shutdown request failed:", exc)

    try:
        output, _ = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
    print("--- launcher output ---")
    print(output)
    print("exit code:", process.returncode)
    print("lock removed:", not lock.exists())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
