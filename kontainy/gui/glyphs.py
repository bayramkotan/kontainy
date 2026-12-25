"""kontainy — the small drawings a stylesheet needs but cannot make.

⚠️ A stylesheet that restyles a QComboBox, QSpinBox or QCheckBox takes the
native arrow and tick away with it. The usual trick — a triangle made of
CSS borders — is a browser trick; Qt draws it as a stray speck. So every
dropdown in kontainy ended in a dot, the spin boxes had no visible
buttons, and a ticked box was a plain coloured square.

The files are written once per colour, because each theme needs its own,
and named after what they contain, so a new version never reads an old one.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

_PATHS = {
    "down": "M3.5 6l4.5 4.5L12.5 6",
    "up": "M3.5 10L8 5.5 12.5 10",
    "menu": "M2.5 4.5h11M2.5 8h11M2.5 11.5h11",
    "check": "M3.5 8.5l3 3 6-7",
}


def _svg(name: str, colour: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
            f'viewBox="0 0 16 16"><path d="{_PATHS[name]}" fill="none" '
            f'stroke="{colour}" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round"/></svg>')


def glyph(name: str, colour: str, folder: Path = None) -> str:
    """A stylesheet `image:` value for one drawing in one colour.

    Where the file cannot be written the answer is "none": a control
    without its arrow still works, and a window that will not open over an
    arrow does not.
    """
    text = _svg(name, colour)
    digest = hashlib.sha256(text.encode()).hexdigest()[:10]
    try:
        if folder is None:
            from ..utils.config import data_dir
            folder = data_dir() / "ui"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}-{digest}.svg"
        if not path.is_file():
            path.write_text(text, encoding="utf-8")
    except OSError:
        return "none"
    return f'url("{path.as_posix()}")'
