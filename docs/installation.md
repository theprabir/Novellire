# Novellire — Installation guide

This guide is for writers who want to install Novellire. You do not need Python, Node.js, or a
development environment.

## Requirements

- Windows 10 or Windows 11 (64-bit).
- About 250 MB of free disk space.
- A local terminal and a default web browser.

The application installs in your user folder. It does not need administrator rights.

## Install

Install with this command:

```powershell
irm https://novellire.pages.dev/install.ps1 | iex
```

The installer is served from this address. The package is pulled from the GitHub release. You can also install from a package file as a fallback:

```powershell
powershell -ExecutionPolicy Bypass -File installer\install.ps1 `
  -PackagePath .\Novellire-1.0.0-win64.zip
```

The installer:

1. Checks the package SHA256 checksum.
2. Stops if Novellire is running or the checksum does not match.
3. Installs the application in `%LOCALAPPDATA%\Programs\Novellire`.
4. Adds the `novellire` command to your user PATH.
5. Creates a Start Menu shortcut unless you pass `-NoStartMenu`.
6. Runs `Novellire.exe --version` to verify the install.

Open a new terminal after installation.

## Start a novel

Open a terminal in the folder where you keep your novel and run:

```powershell
novellire
```

If the folder is empty, the welcome screen asks you to create a novel. Use `--new` to create one
without the welcome screen:

```powershell
novellire --new --name "My Novel"
```

Keep the terminal window open while you write. Press Ctrl+C to stop Novellire.

## Update

Run the new installer package. Novellire replaces only its application files. It keeps:

- your novel folders;
- application settings;
- provider connections and API keys.

Before an update, the installer copies the application data folder to
`%LOCALAPPDATA%\Novellire-backups`. If an update fails, the previous application folder is restored.
Novel databases use additive table creation, so opening an older novel adds missing tables and keeps
existing data.

You can also run `novellire update` in a terminal. It checks GitHub for the latest release. If a
newer version exists, it downloads the package, verifies the checksum, and runs the official
installer. If no newer version exists, it says so.

## Uninstall

Run this command in a terminal:

```powershell
novellire uninstall
```

The command asks for confirmation, then runs the uninstaller. The uninstaller removes the application,
the `novellire` command, the PATH entry, and the Start Menu shortcut. It asks before it removes
application settings and provider keys. It never deletes a novel folder.

If another Novellire instance is still running, close it first (for example with `novellire stop`),
then run `novellire uninstall`.

The uninstaller script is also shipped in the package at
`%LOCALAPPDATA%\Programs\Novellire\uninstall.ps1`.

## Build a package

These steps are for developers.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -r requirements-build.txt

cd ..\frontend
npm install
npm run build

cd ..
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -SkipFrontend
```

The package is written to `installer\out\Novellire-<version>-win64.zip` with a `.sha256` file.
Publish both files, and use their HTTPS address in the official install command.

The frozen application carries the built interface in its bundle. It serves the interface on
`127.0.0.1` and opens your default browser. It does not use the developer's Python or Node.js
installation.

## Installation layout

| Path | Contents |
| --- | --- |
| `%LOCALAPPDATA%\Programs\Novellire\app` | Application files. |
| `%LOCALAPPDATA%\Programs\Novellire\bin\novellire.cmd` | Launcher on your PATH. |
| `%LOCALAPPDATA%\Programs\Novellire\uninstall.ps1` | Uninstaller script (also run by `novellire uninstall`). |
| `%LOCALAPPDATA%\Novellire` | Settings, logs, connections, and API keys. |
| `%LOCALAPPDATA%\Novellire-backups` | Settings backups made before updates. |
| Your novel folder | Story files and the novel database. |
