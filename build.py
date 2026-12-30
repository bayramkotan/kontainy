#!/usr/bin/env python3
"""
kontainy — PyInstaller build driver

Called by .github/workflows/build.yml in three shapes, the same contract
VenvStudio uses:

    python build.py            one file, windowed   -> dist/kontainy[.exe]
    python build.py --debug    one file, console    (retry when windowed fails)
    python build.py --onedir   a directory          -> dist/kontainy/  (AppImage)

Builds are made in CI, never locally — see the handoff.

⚠️ The `kontainy` package loads one thing from disk at runtime: the page the
window shows (kontainy/web). The settings catalogue, the diagnostic rules and
the Learn content are Python modules and are collected as code. What also
needs declaring is the Qt platform plugin set, because PyInstaller's automatic
analysis misses ``xcb`` dependencies often enough to produce a binary that
dies with "could not load the Qt platform plugin".
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = "kontainy"
ENTRY = ROOT / "main.py"
ICON_PNG = ROOT / "assets" / "icon.png"
ICON_ICO = ROOT / "assets" / "icon.ico"
ICON_ICNS = ROOT / "assets" / "icon.icns"

# Imported dynamically or only from inside Qt, so PyInstaller cannot see them.
HIDDEN_IMPORTS = [
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
    # The window is a page: Qt's web view and what it is built on. QtQuick,
    # QtQml and QtPositioning are its own dependencies, so they may not be
    # excluded below.
    "PySide6.QtWebChannel", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "kontainy.gui.desk_window",
    "kontainy.core.catalog.docker", "kontainy.core.catalog.podman",
    "kontainy.core.catalog.run_flags", "kontainy.core.catalog.quadlet",
    "kontainy.rules.catalog", "kontainy.learn.content", "kontainy.core.templates",
]

# PySide6 ships far more than kontainy uses; excluding the heavy modules keeps
# the binary roughly half the size and shortens the build noticeably.
EXCLUDES = [
    "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtNetworkAuth", "PySide6.QtBluetooth", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtTest",
    "tkinter", "matplotlib", "numpy", "scipy", "pandas", "PIL",
]


def version() -> str:
    """Read APP_VERSION without importing PySide6."""
    text = (ROOT / "kontainy" / "core" / "constants.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("APP_VERSION"):
            return line.split("=", 1)[1].strip().strip('"\'')
    return "0.0.0"


def icon_argument() -> list:
    if platform.system() == "Windows" and ICON_ICO.is_file():
        return ["--icon", str(ICON_ICO)]
    if platform.system() == "Darwin" and ICON_ICNS.is_file():
        return ["--icon", str(ICON_ICNS)]
    if ICON_PNG.is_file():
        return ["--icon", str(ICON_PNG)]
    print("note: no icon found under assets/, building without one")
    return []


def build(onedir: bool = False, debug: bool = False) -> int:
    for folder in ("build", "dist"):
        shutil.rmtree(ROOT / folder, ignore_errors=True)

    command = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP,
        "--noconfirm", "--clean",
        "--onedir" if onedir else "--onefile",
        # The package is imported as `kontainy.*`; PyInstaller needs the
        # root on the search path or every `from kontainy.core…` import fails at
        # analysis time.
        "--paths", str(ROOT),
    ]
    command += ["--console"] if debug else ["--windowed"]
    command += icon_argument()

    for module in HIDDEN_IMPORTS:
        command += ["--hidden-import", module]
    for module in EXCLUDES:
        command += ["--exclude-module", module]

    # The window's page. It is read as a file, so nothing can find it alone.
    command += ["--add-data",
                f"{ROOT / 'kontainy' / 'web'}{os.pathsep}kontainy/web"]

    # Collect the whole package so nothing is dropped by static analysis.
    command += ["--collect-submodules", "kontainy"]

    if platform.system() == "Linux":
        # Without the platform plugins the binary starts and immediately dies
        # with "could not load the Qt platform plugin xcb".
        command += ["--collect-binaries", "PySide6"]

    command.append(str(ENTRY))

    print(f"building {APP} {version()} on {platform.system()} "
          f"({'onedir' if onedir else 'onefile'}"
          f"{', console' if debug else ', windowed'})")
    print(" ".join(command))

    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    target = ROOT / "dist" / (APP if onedir else
                              (f"{APP}.exe" if os.name == "nt" else APP))
    if not target.exists():
        print(f"error: expected output {target} was not produced")
        return 1

    if target.is_file():
        size = target.stat().st_size / (1024 * 1024)
        print(f"built {target} ({size:.1f} MB)")
    else:
        total = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
        print(f"built {target}/ ({total / (1024 * 1024):.1f} MB)")
    return 0


def main() -> int:
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0
    return build(onedir="--onedir" in sys.argv, debug="--debug" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
