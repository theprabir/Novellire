"""The ``novellire update`` command."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

from app import __version__
from app.cli.console import echo, echo_error

GITHUB_LATEST_URL = "https://api.github.com/repos/theprabir/Novellire/releases/latest"
INSTALLER_SHIM_URL = "https://novellire.pages.dev/install.ps1"

Asset = dict[str, Any]
Release = dict[str, Any]


def run_update() -> int:
    """Update Novellire to the latest GitHub release."""

    installed = __version__
    release = _fetch_latest_release()
    if release is None:
        echo("Could not check for updates (no network).")
        return 0

    tag = release.get("tag_name")
    latest = _parse_version(tag) if isinstance(tag, str) else None
    current = _parse_version(installed)
    if latest is None or current is None:
        echo("Could not compare the installed and latest versions.")
        return 1
    if latest <= current:
        echo(f"Novellire is up to date (v{installed}).")
        return 0

    assets_value = release.get("assets")
    if not isinstance(assets_value, list):
        echo_error("The release has no asset list.")
        return 1
    assets: list[Asset] = [item for item in assets_value if isinstance(item, dict)]

    package_asset = _select_package_asset(assets)
    if package_asset is None:
        echo_error("No package found for this platform in the latest release.")
        return 1
    package_name = package_asset.get("name")
    if not isinstance(package_name, str):
        echo_error("The package asset has no name.")
        return 1

    checksum_asset = _find_checksum_asset(assets, package_name)
    if checksum_asset is None:
        echo_error("The package checksum is missing from the release.")
        return 1
    checksum_url = checksum_asset.get("browser_download_url")
    package_url = package_asset.get("browser_download_url")
    if not isinstance(checksum_url, str) or not isinstance(package_url, str):
        echo_error("The release asset links are invalid.")
        return 1

    try:
        expected = _read_checksum(checksum_url)
    except (OSError, ValueError):
        echo_error("The package checksum could not be read.")
        return 1

    with tempfile.TemporaryDirectory(prefix="novellire-update-") as temp:
        temp_dir = Path(temp)
        package_path = temp_dir / package_name
        try:
            _download(package_url, package_path)
        except OSError:
            echo_error("The package could not be downloaded.")
            return 1
        if _sha256_file(package_path) != expected:
            echo_error("The package checksum does not match. Update stopped.")
            return 1
        return _run_installer(temp_dir, package_path)


def _fetch_latest_release() -> Release | None:
    """Fetch the latest GitHub release, or ``None`` when offline."""

    try:
        with urllib.request.urlopen(GITHUB_LATEST_URL, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _parse_version(text: str) -> tuple[int, ...] | None:
    """Parse a version like ``1.0.0`` or ``v1.0.0`` into a tuple of ints."""

    cleaned = text.strip()
    if cleaned.startswith("v"):
        cleaned = cleaned[1:]
    numbers: list[int] = []
    for part in cleaned.split(".")[:3]:
        if not part.isdigit():
            return None
        numbers.append(int(part))
    if not numbers:
        return None
    return tuple(numbers)


def _platform_suffix() -> str:
    """Return the file suffix of the package for the current platform."""

    if os.name == "nt":
        return ".zip"
    if sys.platform == "darwin":
        return ".dmg"
    return ".tar.gz"


def _select_package_asset(assets: list[Asset]) -> Asset | None:
    """Return the first asset that matches the current platform."""

    suffix = _platform_suffix()
    for asset in assets:
        name = asset.get("name")
        if isinstance(name, str) and name.endswith(suffix):
            return asset
    return None


def _find_checksum_asset(assets: list[Asset], package_name: str) -> Asset | None:
    """Return the asset that holds the SHA256 of *package_name*."""

    wanted = package_name + ".sha256"
    for asset in assets:
        if asset.get("name") == wanted:
            return asset
    return None


def _read_checksum(url: str) -> str:
    """Download a checksum file and return its first token."""

    with urllib.request.urlopen(url, timeout=60) as response:
        text = response.read().decode("utf-8").strip()
    parts = text.split()
    if not parts:
        raise ValueError("The checksum file is empty.")
    token: str = parts[0]
    return token


def _download(url: str, destination: Path) -> None:
    """Download *url* and write the bytes to *destination*."""

    with urllib.request.urlopen(url, timeout=120) as response, destination.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)


def _sha256_file(path: Path) -> str:
    """Return the SHA256 hex digest of the file at *path*."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_installer(temp_dir: Path, package_path: Path) -> int:
    """Download the installer shim and run it with *package_path*."""

    installer_path = temp_dir / "install.ps1"
    try:
        _download(INSTALLER_SHIM_URL, installer_path)
    except OSError:
        echo_error("The installer script could not be downloaded.")
        return 1

    if os.name == "nt":
        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(installer_path),
            "-PackagePath",
            str(package_path),
        ]
    elif shutil.which("pwsh"):
        command = [
            "pwsh",
            "-NoProfile",
            "-File",
            str(installer_path),
            "-PackagePath",
            str(package_path),
        ]
    else:
        echo_error("No PowerShell was found to run the installer.")
        return 1
    completed = subprocess.run(command)
    return completed.returncode
