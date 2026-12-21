# -*- mode: python ; coding: utf-8 -*-
"""Build the Novellire Windows application with PyInstaller."""

from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(os.environ.get("NOVELLIRE_ROOT", Path.cwd())).resolve()
FRONTEND = ROOT / "frontend" / "dist"
if not (FRONTEND / "index.html").is_file():
    raise SystemExit(
        "frontend/dist/index.html is missing. Run `npm run build` in frontend first."
    )

datas = [(str(FRONTEND), "frontend")]
datas += collect_data_files("docx")

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    *collect_submodules("uvicorn"),
]

a = Analysis(
    [str(ROOT / "installer" / "windows" / "entry.py")],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Novellire",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Novellire",
)
