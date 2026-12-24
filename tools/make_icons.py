#!/usr/bin/env python3
"""Build every icon kontainy ships, from the two SVG sources.

⚠️ The PNGs and the .ico in assets/ are DERIVED. They are checked in so
that installing from a wheel needs no drawing tools, but nothing is ever
edited there by hand: edit assets/icon.svg or assets/icon-small.svg and
run this. A hand-touched PNG is a second truth about what the application
looks like, and it is the one that survives, because the next run of this
script silently overwrites it.

Two sources, not one, and the reason is the 16-pixel render. The large
drawing shows a layer inside the open box; at 16px those strokes fall
below one pixel and collapse into a smudge. Apple and Microsoft both say
to draw small sizes separately rather than resample, so there is a plain
variant for 48px and under.

    python3 tools/make_icons.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

#: Sizes drawn from the detailed source, and from the plain one.
LARGE = [64, 128, 256, 512, 1024]
SMALL = [16, 20, 24, 32, 48]

#: What Windows reads out of a .ico. 256 is the one Explorer shows large.
ICO_SIZES = [16, 20, 24, 32, 48, 64, 128, 256]

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def render(source: Path, size: int, target: Path) -> None:
    import cairosvg

    target.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(url=str(source), write_to=str(target),
                     output_width=size, output_height=size)


def build_ico(pngs: dict, target: Path) -> None:
    """One .ico holding every size, each from ITS OWN render.

    ⚠️ Written by hand because Pillow's ICO writer takes a single image
    and resamples it for every size asked for — so the detailed drawing
    ends up shrunk to 16px, which is the exact thing the small variant
    exists to prevent. In testing it also wrote only the 16x16 entry and
    reported success.
    """
    blobs = [pngs[size].read_bytes() for size in ICO_SIZES]
    offset = 6 + 16 * len(ICO_SIZES)
    entries = b""
    for size, blob in zip(ICO_SIZES, blobs):
        # 0 means 256 in this field; it is one byte wide.
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32,
                               len(blob), offset)
        offset += len(blob)
    target.write_bytes(struct.pack("<HHH", 0, 1, len(ICO_SIZES))
                       + entries + b"".join(blobs))


def main() -> int:
    detailed = ASSETS / "icon.svg"
    plain = ASSETS / "icon-small.svg"
    for source in (detailed, plain):
        if not source.is_file():
            print(f"missing source: {source}", file=sys.stderr)
            return 1

    made = {}
    for size in LARGE:
        made[size] = ASSETS / f"icon-{size}.png"
        render(detailed, size, made[size])
    for size in SMALL:
        made[size] = ASSETS / f"icon-{size}.png"
        render(plain, size, made[size])

    # The names kontainy's own code looks for, kept as they are.
    (ASSETS / "icon.png").write_bytes(made[256].read_bytes())

    # The icon theme names a file by what it IS, so every one of these is
    # called kontainy.png. A theme directory holding "icon-512.png" is an
    # icon named "icon-512", which no .desktop file will ever ask for.
    for size, path in made.items():
        if size in ICO_SIZES or size == 512:
            target = ASSETS / "icons" / f"{size}x{size}" / "kontainy.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    scalable = ASSETS / "icons" / "scalable" / "kontainy.svg"
    scalable.parent.mkdir(parents=True, exist_ok=True)
    scalable.write_bytes(detailed.read_bytes())

    build_ico(made, ASSETS / "icon.ico")
    print(f"built {len(made)} PNGs, the theme tree and icon.ico")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
