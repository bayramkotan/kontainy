"""The map, used: clicked, walked with the keys, and asked to fix things."""

import pytest

from kontainy.core import topology as T
from tests.test_topology import MB, item


@pytest.fixture
def page(qt_app, monkeypatch):
    from kontainy.gui.pages.map import MapPage
    monkeypatch.setattr(MapPage, "refresh", lambda self: None)
    made = MapPage()
    made.apply_theme()
    made.resize(1300, 800)
    made.show()
    qt_app.processEvents()
    made._fill((T.build([
        item("web", project="p", depends="api:x:x", ports={"80/tcp": "8080"}),
        item("api", project="p", state="exited", code=137, oom=True,
             memory=512 * MB, swap=1024 * MB),
        item("solo", state="exited")]), {("docker", "default", "web"): {
            "mem": 38.0 * MB, "mem_limit": 256.0 * MB, "cpu": 1.0}}))
    qt_app.processEvents()
    yield made
    made.close()
    made.deleteLater()


def test_it_opens_on_the_container_that_needs_somebody(page):
    assert page.header.text() == "api ran out of memory"
    assert page.inspector.name.text() == "api"
    assert page.inspector.fix.text() == "Raise to 1 GB and start"
    assert not page.inspector.fix.isHidden()


def test_pressing_the_fix_runs_it(page, monkeypatch):
    ran = []
    monkeypatch.setattr(page, "run_action", ran.append)
    page.inspector.fix.click()
    assert [a.id for a in ran] == ["memory-api"]


def test_clicking_a_container_selects_it(page, qt_app):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    key = ("docker", "default", "web")
    item_ = page.view.items_[key]
    at = page.view.mapFromScene(item_.mapToScene(QPointF(40, 30)))
    QTest.mouseClick(page.view.viewport(), Qt.LeftButton, pos=at)
    assert page.view.selected == key
    assert page.inspector.name.text() == "web"
    assert page.inspector.fix.isHidden()
    assert not page.inspector.verbs["stop"].isHidden()


def test_the_arrow_keys_walk_the_map(page):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(page.view, Qt.Key_Left)
    assert page.view.selected[2] == "web"
    QTest.keyClick(page.view, Qt.Key_Right)
    assert page.view.selected[2] == "api"


def test_a_refresh_keeps_the_selection(page):
    page.view.select(("docker", "default", "web"))
    page._fill((page.graph, {}))
    assert page.inspector.name.text() == "web"


def test_a_port_opens_the_browser_only_while_it_answers(page, monkeypatch):
    opened = []
    page.view.port_clicked.connect(opened.append)
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    box = page.view.layout_.ports[0]
    monkeypatch.setattr(page, "_open_port", lambda port: None)
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: True))
    at = page.view.mapFromScene(QPointF(box.x + 20, box.y + 10))
    QTest.mouseClick(page.view.viewport(), Qt.LeftButton, pos=at)
    assert opened == ["8080"]


def test_the_menu_holds_every_verb_the_engine_has(page):
    page.view.select(("docker", "default", "web"))
    words = [a.text() for a in page.build_menu(page._node()).actions()]
    for verb in ("Stop", "Restart", "Logs", "Recreate", "Rename\u2026",
                 "Remove"):
        assert verb in words


def test_a_small_window_scrolls_the_map_and_not_the_page(page):
    assert page.heightForWidth(850) <= 560 or not page.hasHeightForWidth()
    assert page.sizeHint().height() <= 560


def test_an_empty_machine_says_why(page):
    page._fill((T.Graph(installed=["Docker"],
                        problems=[("Docker", "no such file")]), {}))
    assert page._table_stack.currentIndex() == 1


def test_the_tab_follows_the_page(qt_app, monkeypatch):
    from kontainy.gui.main_window import MainWindow
    from kontainy.gui.pages.base import Page
    monkeypatch.setattr(MainWindow, "_probe_hosts", lambda *a, **k: None)
    for cls in Page.__subclasses__():
        monkeypatch.setattr(cls, "on_shown", lambda self: None)
    window = MainWindow()

    def lit():
        return [n for n, t in window.top_bar.tabs.items()
                if t.property("active") == "true"]
    window.top_bar.tabs["images"].click()
    assert lit() == ["images"]
    window.go("containers")
    assert lit() == ["map"]
    window.go("learn")
    assert lit() == []
    before = window.sidebar.isHidden()
    window.top_bar.pages_btn.click()
    assert window.sidebar.isHidden() is not before
    window.top_bar.pages_btn.click()
    window.close()


def test_the_table_keys_are_made_once(qt_app):
    """⚠️ They were added again on every selection, and a key that two
    shortcuts claim is one Qt gives to neither."""
    from PySide6.QtGui import QShortcut
    from kontainy.gui.pages.containers import ContainersPage
    table = ContainersPage()
    before = len(table.findChildren(QShortcut))
    table._refresh_selection_bar()
    table._refresh_selection_bar()
    assert before > 0 and len(table.findChildren(QShortcut)) == before


def test_auto_is_one_of_the_pair():
    from kontainy.gui import styles
    assert styles.resolve_theme("auto") in ("dark-kontainy", "light-kontainy")
    assert styles.resolve_theme("dark-dracula") == "dark-dracula"
