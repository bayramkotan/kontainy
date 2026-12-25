"""kontainy — the words of a label, without the pictures in front of them.

One function, in core, because both sides need it: an `Action` is built by
the providers and drawn by the window, and the CLI reads the same label.
"""

from __future__ import annotations

#: Below the emoji planes but still a picture: play, stop, gears, arrows.
_DECORATION = frozenset(
    "\u25b6\u25a0\u21bb\u2139\u2328\u23f8\u23fa\u2b07\u2b06\u2b50\ufe0f")


def _is_picture(char: str) -> bool:
    code = ord(char)
    return (char in _DECORATION or code > 0x1F000
            or 0x2600 <= code <= 0x27BF)


def plain_label(text: str) -> str:
    """A label's words, without the emoji somebody reached for.

    ⚠️ The glyphs came from whatever was nearest in the emoji picker, so
    they shared no family, no weight and no metrics, and on a machine
    without a colour emoji font they were grey boxes. A label that is
    nothing BUT a glyph is returned as it is.
    """
    out = text.strip()
    while out and _is_picture(out[0]):
        out = out[1:].lstrip()
    return out or text.strip()
