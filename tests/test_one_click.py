"""Start, stop and restart on one press, and the short dialog, on real Qt."""

import time

import pytest

from kontainy.core.actions import Action, USER
from kontainy.core.elevate import CommandResult
from kontainy.core.providers import by_id
from kontainy.core.providers.base import Target
from tests.test_topology import MB, item


def settle(app, until, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return False


def made(verb, name="web", **kw):
    return Action(f"{verb}-{name}", verb.capitalize(),
                  ["docker", verb, name], USER, "", **kw)


def test_only_the_three_harmless_verbs_skip_the_question(monkeypatch):
    from kontainy.gui.oneclick import verb_for
    from kontainy.utils.config import config
    monkeypatch.setitem(config()._data, "ask_before_verbs", False)
    assert verb_for(made("stop")) == "stop"
    assert verb_for(made("start")) == "start"
    for action in (made("remove"), made("rm"), made("recreate"),
                   made("stop", destructive=True), made("logs"),
                   Action("start-engine-docker", "Start Docker Desktop",
                          ["open"], USER, ""),
                   Action("stop-x", "Stop", ["x"], "root", "")):
        assert verb_for(action) == ""
    monkeypatch.setitem(config()._data, "ask_before_verbs", True)
    assert verb_for(made("stop")) == ""


def test_the_way_back_is_the_same_command_with_the_other_verb():
    from kontainy.gui.oneclick import swapped
    back = swapped(made("stop"), "start")
    assert back.command == ["docker", "start", "web"]
    assert back.id == "start-web"


@pytest.fixture
def page(qt_app, monkeypatch):
    from kontainy.core import topology as T
    from kontainy.gui.pages.map import MapPage
    ran, fails = [], []

    def execute(self):
        ran.append(self.display())
        return CommandResult(self.display(), 1 if fails else 0, "",
                             fails[0] if fails else "")
    monkeypatch.setattr(Action, "execute", execute)
    monkeypatch.setattr(MapPage, "_read", lambda self, quiet: None)
    monkeypatch.setattr(MapPage, "_where", lambda self, node: (
        by_id("docker"), Target("default")))
    made_ = MapPage()
    made_.apply_theme()
    made_.resize(1300, 800)
    made_.show()
    made_._fill((T.build([
        item("web", project="p", depends="api:x:x"), item("api", project="p"),
        item("off", project="p", state="exited")]), {}))
    made_.ran, made_.fails = ran, fails
    yield made_
    made_.close()
    made_.deleteLater()


def test_stop_runs_at_once_and_can_be_taken_back(page, qt_app):
    key = ("docker", "default", "web")
    page.view.select(key)
    page.inspector.verbs["stop"].click()
    assert page.view.working == {key: "Stopping"}
    assert settle(qt_app, lambda: page._doing is None)
    assert page.ran[0].endswith("stop web")
    assert page.notice().text.text() == "web has stopped"
    assert page.ran[0] in page.notice().command.toolTip()
    again = []
    page.run_verb = again.append
    page.notice().first.click()
    assert again == ["start"]


def test_a_failure_stays_and_says_why(page, qt_app):
    page.fails.append("Bind for 0.0.0.0:8080 failed: port is already "
                      "allocated")
    page.view.select(("docker", "default", "web"))
    page.run_verb("restart")
    assert settle(qt_app, lambda: page._doing is None)
    notice = page.notice()
    assert "Port 8080 is already in use" in notice.text.text()
    assert notice.first.text() == "Logs"
    assert not notice._timer.isActive()


def test_a_whole_project_stops_from_its_own_corner(page, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from kontainy.gui.pages.map import GroupItem
    group = next(i for i in page.view.scene().items()
                 if isinstance(i, GroupItem))
    assert set(group.buttons()) == {"start", "stop"}
    at = page.view.mapFromScene(group.mapToScene(
        group.buttons()["stop"].center()))
    QTest.mouseClick(page.view.viewport(), Qt.LeftButton, pos=at)
    assert settle(qt_app, lambda: page._doing is None)
    lines = page.ran[0].splitlines()
    assert [line.split()[-1] for line in lines] == ["web", "api"]
    # Undo leaves alone the one that was already stopped.
    keys = []
    page._group = lambda index, verb, only=None: keys.append((verb, only))
    page.notice().first.click()
    assert keys[0][0] == "start" and len(keys[0][1]) == 2


def test_space_is_start_and_stop(page, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    page.view.select(("docker", "default", "off"))
    QTest.keyClick(page.view, Qt.Key_Space)
    assert settle(qt_app, lambda: page._doing is None)
    assert page.ran[0].endswith("start off")


def test_delete_works_on_several_rows(qt_app, monkeypatch):
    """⚠️ "Remove selected (3)" was compared with "remove"."""
    from kontainy.gui.pages.containers import ContainersPage
    monkeypatch.setattr(ContainersPage, "refresh", lambda self: None)
    page = ContainersPage()
    ran = []
    monkeypatch.setattr(page, "selected_rows", lambda: [{"name": "a"},
                                                        {"name": "b"}])
    monkeypatch.setattr(page, "actions_for_rows", lambda rows: [Action(
        "selected-remove", "Remove selected (2)", [], USER, "")])
    monkeypatch.setattr(page, "run_action", ran.append)
    page._run_verb("remove")
    assert len(ran) == 1


# --- the short dialog -------------------------------------------------------------
@pytest.fixture
def dialog(qt_app, monkeypatch):
    from kontainy.core import quickstart as Q
    from kontainy.gui.dialogs import quick_create as D
    from kontainy.gui.pages.containers import EngineChoice
    monkeypatch.setattr(Q, "look", lambda p, t: Q.Seen(
        images=[{"reference": "mine:1", "size": "5 MB"}], names=["web"]))
    monkeypatch.setattr(Q, "answers", lambda port: False)
    monkeypatch.setattr(Q, "volume_users", lambda *a: [])
    monkeypatch.setattr(Q, "stayed_up", lambda *a: (True, ""))
    monkeypatch.setattr(Q, "clear_leftover", lambda *a: True)
    out = CommandResult("", 0, "abc")
    monkeypatch.setattr(D, "run_streaming", lambda argv, emit, **kw: out)
    made_ = D.QuickCreateDialog([EngineChoice(
        by_id("docker"), Target("default", "unix:///x"), "")])
    made_.out = out
    made_.show()
    assert settle(qt_app, lambda: made_._ready)
    yield made_
    made_.hide()
    made_.deleteLater()


def rows(dialog):
    return [dialog.list.item(i).text() for i in range(dialog.list.count())]


def test_typing_finds_a_ready_one_or_takes_the_name(dialog):
    assert "mine:1" in rows(dialog)
    dialog.search.setText("postg")
    assert dialog.list.currentItem().text() == "PostgreSQL 16"
    dialog.search.setText("ghcr.io/me/app:2")
    assert dialog.list.currentItem().text() == "ghcr.io/me/app:2"


def test_a_database_in_two_presses(dialog, qt_app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    dialog.search.setText("postgres")
    QTest.keyClick(dialog.search, Qt.Key_Return)
    assert settle(qt_app, lambda: dialog.stack.currentIndex() == 1)
    assert dialog.start_btn.isEnabled()
    told = []
    dialog.created.connect(told.append)
    dialog.start_btn.click()
    assert settle(qt_app, lambda: dialog._phase == "up")
    assert dialog.news.text() == "postgres is running"
    dialog.done_btn.click()
    assert told == ["postgres"]


def test_a_taken_name_holds_the_button(dialog, qt_app):
    dialog.pick("template", "nginx")
    assert settle(qt_app, lambda: dialog.stack.currentIndex() == 1)
    dialog.name.setText("web")
    dialog._changed()
    assert not dialog.start_btn.isEnabled()
    assert "called web" in dialog.wrong.text()
    dialog.name.setText("site")
    dialog._changed()
    assert dialog.start_btn.isEnabled() and dialog.wrong.isHidden()


def test_a_failure_goes_back_to_the_same_answers(dialog, qt_app):
    dialog.out.returncode = 125
    dialog.out.stdout = "Bind for 0.0.0.0:8080 failed: port is allocated"
    dialog.pick("template", "nginx")
    assert settle(qt_app, lambda: dialog.stack.currentIndex() == 1)
    dialog.name.setText("site")
    dialog._start()
    assert settle(qt_app, lambda: dialog._phase == "failed")
    assert "Port 8080 is already in use" in dialog.detail.text()
    dialog.done_btn.click()
    assert dialog.stack.currentIndex() == 1 and dialog.name.text() == "site"


def test_all_settings_starts_from_the_same_answers(dialog, qt_app):
    from kontainy.gui.dialogs.create_container import CreateContainerDialog
    dialog.pick("template", "redis")
    assert settle(qt_app, lambda: dialog.stack.currentIndex() == 1)
    full = CreateContainerDialog(dialog.choices)
    full.take_over(dialog._collect())
    import shlex
    there = shlex.split(full.command_text().replace("\\\n", " "))
    assert there[-3:] == ["redis-server", "--appendonly", "yes"]
    assert "redis:/data" in there and "--cap-drop=ALL" not in there
    full.close()


def test_the_full_dialog_fits_a_laptop(qt_app):
    """⚠️ It asked for 1134 pixels, so its button was off the screen."""
    from kontainy.gui.dialogs.create_container import CreateContainerDialog
    full = CreateContainerDialog([])
    assert full.minimumSizeHint().height() <= 700
    full.env.setPlainText("GREETING=hello world")
    assert "'GREETING=hello world'" in full.command_text()
    full.close()
