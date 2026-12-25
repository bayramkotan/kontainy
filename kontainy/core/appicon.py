"""
kontainy — finding the application's own icon

Three places need it: the window's title bar, the taskbar, and the desktop
shortcut. A fourth copy of this search is what made the equivalent code in
VenvStudio wrong, so there is one function and everything calls it.

The order matters. An INSTALLED copy must find its own files rather than a
repository that happens to be lying around, so sys.prefix comes first, then
a frozen bundle, then the checkout. Without that, running the installed
kontainy from a directory that contains a git clone would use the clone's
icon — and when the clone changed, the installed application would change
with it.
"""

from __future__ import annotations

import sys
from pathlib import Path

#: Installed names, in the order data-files puts them there. ⚠️ The theme
#: files are called kontainy.png, not icon-512.png: an icon theme names an
#: icon by its filename, so the old name installed an icon called
#: "icon-512" that no .desktop file would ever ask for. The old paths stay
#: in the list so a copy installed before 0.1.8 still finds its own icon.
_INSTALLED = [
    "share/icons/hicolor/512x512/apps/kontainy.png",
    "share/icons/hicolor/256x256/apps/kontainy.png",
    "share/kontainy/icon-512.png",
    "share/pixmaps/icon.png",
    "share/kontainy/icon-1024.png",
    "share/icons/hicolor/512x512/apps/icon-512.png",
]
_ICO = "share/kontainy/icon.ico"

#: Every size the theme tree holds, largest first — what a shortcut copies
#: into the user's own theme so each menu gets the size it asks for.
THEME_SIZES = [512, 256, 128, 64, 48, 32, 24, 20, 16]


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def find_icon(ext: str = ".png") -> Path | None:
    """The best icon available, or None — never a guess.

    Returning None is a real answer: a shortcut with no icon shows the
    desktop's generic one, which is honest. VenvStudio used to write
    `Icon=/usr/bin/venvstudio` instead, and a desktop that cannot read an
    ELF binary showed the shortcut as broken.
    """
    names = [_ICO] + _INSTALLED if ext == ".ico" else _INSTALLED
    for name in names:
        candidate = Path(sys.prefix) / name
        if candidate.is_file():
            return candidate

    if getattr(sys, "frozen", False):                  # PyInstaller
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        for name in ("icon.ico", "icon-512.png", "icon.png"):
            candidate = base / name
            if candidate.is_file() and candidate.suffix == ext:
                return candidate

    assets = _repo_root() / "assets"
    for name in (("icon.ico",) if ext == ".ico"
                 else ("icon-512.png", "icon.png", "icon-1024.png")):
        candidate = assets / name
        if candidate.is_file():
            return candidate
    return None


def theme_icons() -> list:
    """(size, path) for every size available, largest first.

    ⚠️ A shortcut used to copy the 512px file alone into the user's icon
    theme, so a panel asking for 24px got a 512px image scaled down by the
    desktop — and a drawing made for 512 pixels, shrunk to 24, is a smudge
    with a bright edge. Each size here is a separate render.
    """
    found = []
    for size in THEME_SIZES:
        for base in (Path(sys.prefix) / f"share/icons/hicolor/{size}x{size}"
                     / "apps" / "kontainy.png",
                     _repo_root() / "assets" / "icons" / f"{size}x{size}"
                     / "kontainy.png"):
            if base.is_file():
                found.append((size, base))
                break
    return found


def app_icon():
    """The icon with every size it was drawn in; null when there is none.

    ⚠️ Handing Qt one 512px file makes a 22px mark out of a drawing meant
    for 512. The small sizes have a simpler drawing of their own, and Qt
    picks the nearest one it is given.
    """
    from PySide6.QtGui import QIcon
    path = find_icon(".ico" if sys.platform == "win32" else ".png")
    icon = QIcon(str(path)) if path is not None else QIcon()
    for _size, drawn in theme_icons():
        icon.addFile(str(drawn))
    return icon


def set_window_icon(widget) -> None:
    """Give a window the application's icon, where there is one."""
    icon = app_icon()
    if not icon.isNull():
        widget.setWindowIcon(icon)


def claim_taskbar_identity() -> None:
    """Windows: without this the taskbar shows Python's icon.

    An application started through pythonw or a pip-generated wrapper is
    grouped under Python unless it declares its own AppUserModelID, and no
    amount of setWindowIcon changes that.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "bayramkotan.kontainy")
    except (AttributeError, OSError):
        pass
