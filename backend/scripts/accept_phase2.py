"""Verify the Phase 2 acceptance criteria with the real ``novellire`` command.

Checks, in order:

1. ``novellire --new`` in an empty folder creates and opens a novel.
2. Reopening the same folder restores the *same* project id.
3. A second invocation while the first is running reuses that instance.
4. ``--port`` conflict with another program fails honestly.
5. ``novellire stop`` stops the running instance and releases the lock.
6. An explicit ``--project`` path opens that novel.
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

BACKEND = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def env_for(data_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["NOVELLIRE_DATA_DIR"] = str(data_dir)
    env["NO_COLOR"] = "1"
    env["PYTHONPATH"] = str(BACKEND)
    return env


def cli(args: list[str], cwd: Path, data_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter, no shell
        [sys.executable, "-m", "app.cli", *args],
        cwd=cwd,
        env=env_for(data_dir),
        capture_output=True,
        text=True,
        timeout=180,
    )


def wait_until(port: int, timeout: float = 60.0) -> bool:
    """Wait until the API answers ``/api/project`` (created or not) honestly."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            api(port, "/api/system/status")
            return True
        except Exception:
            time.sleep(0.2)
    return False


def api(port: int, path: str, token: str | None = None) -> object:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token:
        request.add_header("X-Novellire-Launch-Token", token)
    with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
        return json.loads(response.read())


def payload_token(data_dir: Path) -> str | None:
    files = list((data_dir / "runtime" / "instances").glob("*.json"))
    if not files:
        return None
    return str(json.loads(files[0].read_text(encoding="utf-8"))["token"])


def run_instance(args: list[str], cwd: Path, data_dir: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(  # noqa: S603 - fixed interpreter, no shell
        [sys.executable, "-m", "app.cli", *args],
        cwd=cwd,
        env=env_for(data_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def finish(process: subprocess.Popen[str], label: str) -> int:
    try:
        output, _ = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
    print(f"[{label}] exit code: {process.returncode}")
    print(f"[{label}] output tail: {output.strip().splitlines()[-3:]}")
    return process.returncode


def main() -> int:
    failures: list[str] = []
    workspace = Path(tempfile.mkdtemp(prefix="novellire-accept-"))
    data_dir = workspace / "appdata"
    novel = workspace / "The Silent Witness"
    novel.mkdir(parents=True)
    other = workspace / "Second Novel"
    other.mkdir(parents=True)
    port_a, port_b, port_c = free_port(), free_port(), free_port()

    # 1. Create a novel in this folder.
    first = run_instance(
        ["--new", "--name", "The Silent Witness", "--no-browser", "--port", str(port_a)],
        novel,
        data_dir,
    )
    if not wait_until(port_a):
        first.kill()
        print("first instance never became healthy:", first.communicate()[0])
        return 1
    project = api(port_a, "/api/project")
    first_id = project["project"]["id"]  # type: ignore[index]
    print("1. created project:", first_id)

    # 3. A second invocation while running must reuse, not fight.
    second = cli(["--no-browser", "--port", str(port_a)], novel, data_dir)
    print("3. reuse output:", second.stdout.strip().splitlines()[-2:])
    if second.returncode != 0 or "already running" not in second.stdout.lower():
        failures.append("second invocation did not reuse the running instance")

    # 4. Explicit port already used by a foreign program must fail honestly.
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", port_b))
        blocker.listen(1)
        conflict = cli(["--no-browser", "--port", str(port_b)], other, data_dir)
    print("4. port conflict exit:", conflict.returncode, conflict.stderr.strip()[:120])
    if conflict.returncode == 0:
        failures.append("a busy port was accepted silently")

    # 5. `novellire stop` stops the running instance.
    stopped = cli(["stop"], workspace, data_dir)
    print("5. stop exit:", stopped.returncode, stopped.stdout.strip()[:150])
    finish(first, "first instance")
    if (novel / ".novellire" / "instance.lock").exists():
        failures.append("stopping did not release the project lock")

    # 2. Reopening the same folder restores the same project.
    reopen = run_instance(["--no-browser", "--port", str(port_a)], novel, data_dir)
    if not wait_until(port_a):
        failures.append("reopening did not become healthy")
    restored = api(port_a, "/api/project")
    restored_id = restored["project"]["id"]  # type: ignore[index]
    print("2. restored project:", restored_id)
    if restored_id != first_id:
        failures.append("reopening restored a different project id")
    cli(["stop"], workspace, data_dir)
    finish(reopen, "reopened instance")

    # 6. An explicit --project opens that novel.
    explicit = run_instance(
        ["--project", str(other), "--new", "--name", "Second Novel", "--no-browser",
         "--port", str(port_c)],
        workspace,
        data_dir,
    )
    if not wait_until(port_c):
        failures.append("explicit project launch did not become healthy")
    explicit_project = api(port_c, "/api/project")
    print("6. explicit project:", explicit_project["project"]["name"])  # type: ignore[index]
    if explicit_project["project"]["name"] != "Second Novel":  # type: ignore[index]
        failures.append("--project did not open the requested novel")
    token = payload_token(data_dir)
    cli(["stop"], workspace, data_dir)
    finish(explicit, "explicit instance")

    print()
    if failures:
        print("FAILURES:")
        for failure in failures:
            print(" -", failure)
        return 1
    print("All Phase 2 acceptance checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
