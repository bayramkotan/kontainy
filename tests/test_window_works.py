"""The window, used: keys pressed, lists filled, buttons followed.

Every other GUI test asks whether a widget exists. These press it. In 0.1.8
Ctrl+K was dead under a box that says "Ctrl K", and 1270 tests were green.
"""

import pytest

from kontainy.core import catalog
from kontainy.core.labels import plain_label
from kontainy.core.readers import CHAINS
from kontainy.gui.glyphs import glyph


@pytest.fixture
def window(qt_app, monkeypatch):
    from kontainy.gui.main_window import MainWindow
    from kontainy.gui.pages.base import Page
    monkeypatch.setattr(MainWindow, "_probe_hosts", lambda *a, **k: None)
    for cls in Page.__subclasses__():
        monkeypatch.setattr(cls, "on_shown", lambda self: None)
    made = MainWindow()
    made.show()
    made.activateWindow()
    qt_app.processEvents()
    yield made
    made.close()
    made.deleteLater()
    qt_app.processEvents()


def _menu_actions(window) -> list:
    return [action for top in window.menuBar().actions() if top.menu()
            for action in top.menu().actions()
            if not action.shortcut().isEmpty()]


# --- keys --------------------------------------------------------------------
@pytest.mark.parametrize("keys", ["Ctrl+K", "Ctrl+N", "F5", "Ctrl+D",
                                  "Ctrl+,", "Alt+2"])
def test_a_shortcut_does_something_when_it_is_pressed(window, qt_app, keys):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    fired = []
    for action in _menu_actions(window):
        action.triggered.disconnect()
        action.triggered.connect(
            lambda _=False, a=action: fired.append(a.shortcut().toString()))
    combination = QKeySequence(keys)[0]
    QTest.keyClick(window, combination.key(),
                   combination.keyboardModifiers())
    qt_app.processEvents()
    assert fired == [keys]


def test_no_two_things_claim_the_same_key(window):
    """⚠️ Qt answers an ambiguous shortcut by running neither."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QShortcut
    everywhere = [a.shortcut().toString() for a in _menu_actions(window)]
    by_page = {}
    for shortcut in window.findChildren(QShortcut):
        key = shortcut.key().toString()
        if shortcut.context() == Qt.WidgetWithChildrenShortcut:
            by_page.setdefault(id(shortcut.parent()), []).append(key)
        else:
            everywhere.append(key)
    # A page's own keys may repeat on another page, never on itself, and
    # never one the window already answers.
    for keys in [everywhere] + [everywhere + own for own in by_page.values()]:
        assert sorted({k for k in keys if keys.count(k) > 1}) == []


# --- a list that answered ----------------------------------------------------
def test_a_successful_listing_reaches_the_end(window):
    """The last line of _fill named a variable that did not exist, so every
    listing that WORKED printed a traceback."""
    page = window.pages["containers"]
    page._fill([])
    assert page.refresh_btn.isEnabled()


# --- from the catalogue to the field -----------------------------------------
@pytest.mark.parametrize("key", [s.key for s in catalog.ALL_SETTINGS
                                 if s.file not in CHAINS])
def test_new_container_opens_on_the_field_for_each_flag(qt_app, key):
    """The button promises the field, so every key must have one."""
    from kontainy.gui.dialogs.create_container import CreateContainerDialog
    dialog = CreateContainerDialog([])
    assert dialog.show_setting(key), key
    assert dialog.tabs.currentWidget().isAncestorOf(dialog.field_for(key))
    dialog.deleteLater()


def test_a_run_flag_offers_one_way_forward(window):
    page = window.pages["catalog"]
    page.focus_key("memory-reservation")
    assert page.current.key == "memory-reservation"
    assert not page.open_create_btn.isHidden()
    assert page.apply_btn.isHidden() and page.editor_field.isHidden()


def test_the_editable_count_agrees_with_the_ticks(window):
    page = window.pages["catalog"]
    ticks = sum(1 for row in range(page.table.rowCount())
                if page.table.item(row, 0).text() == "\u2713")
    assert f"{ticks} editable" in page.count_label.text()


# --- what is drawn -----------------------------------------------------------
def test_a_page_caption_is_not_cut_beside_empty_space(window, qt_app):
    window.go("overview")
    window.resize(1280, 820)
    header = window.pages["overview"].page_header
    header.set_meta("1 of 7 installed \u00b7 Debian / Ubuntu / Mint")
    qt_app.processEvents()
    assert "\u2026" not in header.meta_label.text()


def test_tables_look_the_same_on_every_page(window, qt_app):
    from PySide6.QtWidgets import QTableWidget
    for name, page in window.pages.items():
        window.go(name)
        qt_app.processEvents()
        for table in page.findChildren(QTableWidget):
            if table.isVisible():
                assert not table.showGrid(), name
                assert not table.alternatingRowColors(), name


def test_an_arrow_is_a_file_qt_can_draw(qt_app, tmp_path):
    from PySide6.QtGui import QPixmap
    for name in ("down", "up", "check"):
        value = glyph(name, "#ffffff", tmp_path)
        assert not QPixmap(value[len('url("'):-len('")')]).isNull(), name


def test_a_missing_arrow_does_not_stop_the_window(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("")
    assert glyph("down", "#ffffff", blocked / "ui") == "none"


def test_a_tint_is_written_the_way_qt_reads_it():
    from kontainy.gui.styles import tint
    assert tint("#e8a33d", 0.2) == "rgba(232, 163, 61, 51)"


# --- labels ------------------------------------------------------------------
def test_an_action_carries_words_only():
    from kontainy.core.actions import Action
    made = Action("x", "\U0001f5d1  Remove", ["true"], "user", "")
    assert made.label == "Remove"
    assert plain_label("\u25b6  Start all (3)") == "Start all (3)"
    assert plain_label("\u25cf") == "\u25cf"
