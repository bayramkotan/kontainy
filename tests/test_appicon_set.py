"""K127 — the application's own icon, at every size it is shown.

The icon that shipped until now was a blue-and-green settings panel with
three sliders in it: nothing to do with the warm, flat language the rest
of the application uses, nothing to do with containers, and at 16 pixels
the sliders fell below one pixel and left a grey blur.

⚠️ Most of these tests are about the small sizes and the filenames,
because those are the two things that look fine on a developer's screen
and wrong on everybody else's: a 512px drawing scaled down by a panel,
and a theme file whose name is not the icon's name.
"""

import struct
from pathlib import Path

import pytest

from kontainy.core import appicon

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


# --- the sources -------------------------------------------------------------------
def test_the_drawings_are_the_source_and_the_pngs_are_derived():
    """⚠️ A hand-edited PNG is a second truth about what the application
    looks like, and it is the one that survives — until the next run of
    tools/make_icons.py silently overwrites it."""
    assert (ASSETS / "icon.svg").is_file()
    assert (ASSETS / "icon-small.svg").is_file()
    assert (ROOT / "tools" / "make_icons.py").is_file()


def test_small_sizes_are_drawn_separately_rather_than_resampled():
    """The detailed drawing shows a layer inside the open box. At 16px
    those strokes are under a pixel wide and collapse into a smudge, so
    there is a plain variant for the sizes that cannot carry them."""
    detailed = (ASSETS / "icon.svg").read_text(encoding="utf-8")
    plain = (ASSETS / "icon-small.svg").read_text(encoding="utf-8")
    assert detailed != plain
    assert detailed.count("<path") > plain.count("<path")


# --- every size exists, and is its own render --------------------------------------
@pytest.mark.parametrize("size", [16, 20, 24, 32, 48, 64, 128, 256, 512, 1024])
def test_every_size_ships(size):
    assert (ASSETS / f"icon-{size}.png").is_file(), size


def test_make_icons_draws_the_small_sizes_from_the_plain_source(tmp_path,
                                                                monkeypatch):
    """Which drawing each size comes from, observed rather than assumed.

    ⚠️ This replaced a test that compared the 16px file against a Pillow
    resample of the 512px one. That test wanted Pillow, which kontainy
    does not depend on and the runner does not install — so it passed
    here and failed there, which is this project's oldest lesson wearing
    a new hat: CI is a different machine, not a second run.

    It was also a vacuous assertion. Rewritten to look for the detailed
    drawing's inner layer, it could never fail either: at 48px and under
    that layer does not survive rasterisation at all, in EITHER drawing.
    The two sources do differ at those sizes — the detailed one's extra
    paths bleed into the antialiasing and soften the result, which is
    exactly why the small sizes are drawn separately — but no single
    colour proves it. So this asks the builder what it did instead.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "make_icons", ROOT / "tools" / "make_icons.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    drawn = {}

    def fake_render(source, size, target):
        drawn[size] = source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(size))

    monkeypatch.setattr(module, "render", fake_render)
    monkeypatch.setattr(module, "ASSETS", tmp_path)
    for name in ("icon.svg", "icon-small.svg"):
        (tmp_path / name).write_bytes((ASSETS / name).read_bytes())

    assert module.main() == 0
    assert drawn, "nothing was drawn"
    for size in module.SMALL:
        assert drawn[size] == "icon-small.svg", size
    for size in module.LARGE:
        assert drawn[size] == "icon.svg", size
    # The split has to sit where the drawings actually diverge on screen.
    assert max(module.SMALL) < min(module.LARGE)


# --- the names the desktop reads ---------------------------------------------------
@pytest.mark.parametrize("size", [16, 20, 24, 32, 48, 64, 128, 256, 512])
def test_the_theme_tree_names_every_file_after_the_application(size):
    """⚠️ An icon theme names an icon by its FILENAME. Installed as
    `icon-512.png`, the icon was called "icon-512", so `Icon=kontainy` in
    the .desktop file matched nothing and the shortcut showed the
    desktop's generic application picture instead."""
    assert (ASSETS / "icons" / f"{size}x{size}" / "kontainy.png").is_file()


def test_a_scalable_copy_is_shipped_too():
    assert (ASSETS / "icons" / "scalable" / "kontainy.svg").is_file()


def test_the_packaging_installs_every_size_under_its_own_directory():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        assert f"hicolor/{size}x{size}/apps" in text, size
        assert f'["assets/icons/{size}x{size}/kontainy.png"]' in text, size
    assert "hicolor/scalable/apps" in text


# --- Windows -----------------------------------------------------------------------
def test_the_ico_carries_every_size_windows_asks_for():
    """⚠️ Pillow's ICO writer resamples ONE image for every size, and in
    testing wrote only the 16x16 entry while reporting success. Explorer
    then had nothing but a 16px image to show at 256."""
    blob = (ASSETS / "icon.ico").read_bytes()
    reserved, kind, count = struct.unpack("<HHH", blob[:6])
    assert (reserved, kind) == (0, 1)
    sizes = []
    for index in range(count):
        entry = blob[6 + 16 * index:22 + 16 * index]
        width = entry[0] or 256
        sizes.append(width)
    assert sorted(sizes) == [16, 20, 24, 32, 48, 64, 128, 256]


def test_each_ico_entry_points_at_real_bytes():
    blob = (ASSETS / "icon.ico").read_bytes()
    count = struct.unpack("<H", blob[4:6])[0]
    for index in range(count):
        entry = blob[6 + 16 * index:22 + 16 * index]
        length, offset = struct.unpack("<II", entry[8:16])
        assert length > 0
        assert offset + length <= len(blob)
        assert blob[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"


# --- what the application does with them -------------------------------------------
def test_the_window_can_always_find_an_icon():
    assert appicon.find_icon(".png") is not None
    assert appicon.find_icon(".ico") is not None


def test_a_shortcut_is_offered_every_size_not_only_the_largest():
    """⚠️ It used to copy the 512px file alone into the user's theme, so a
    panel asking for 24px scaled a 512px image down itself — a smudge with
    a bright edge, which is how a correct icon still looks wrong in the one
    place people see it."""
    found = appicon.theme_icons()
    assert [size for size, _ in found] == appicon.THEME_SIZES
    assert all(path.is_file() for _, path in found)


def test_an_installation_from_before_this_release_still_finds_its_icon():
    """The theme files were renamed. A copy installed under the old names
    must not end up with no icon at all."""
    assert "share/icons/hicolor/512x512/apps/icon-512.png" in appicon._INSTALLED
    assert "share/pixmaps/icon.png" in appicon._INSTALLED


def test_the_shortcut_still_names_the_icon_rather_than_a_path():
    """`Icon=/usr/bin/kontainy` points at an ELF binary, and a desktop
    that cannot read it shows the shortcut as broken."""
    from kontainy.core import shortcut

    entry = shortcut.desktop_entry("kontainy")
    assert "Icon=kontainy" in entry
    assert "Icon=/" not in entry
