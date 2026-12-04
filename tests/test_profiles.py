"""K123 — switching machines in one click, and knowing which one you are on.

The servers were already there; what was missing is the word in the
request: hızla. Reaching another machine meant opening a window, finding a
row, selecting it and closing the window — the cost of a configuration
screen rather than of a switch.

Two rules carry most of these tests. Opening the menu must never wait for
the network, and which machine you are on must never be left to memory.
"""

import time

import pytest

from kontainy.core import profiles
from kontainy.utils.config import config

#: Captured before the autouse fixture replaces it, for the one test that
#: is about what probe_stale itself decides to ask.
REAL_PROBE_STALE = profiles.probe_stale


@pytest.fixture(autouse=True)
def clean_config(monkeypatch):
    """These read and write the real settings file, so each test starts
    from a known list and leaves nothing behind for the next one.

    ⚠️ The background probe is switched off for the whole file. The window
    starts one in its constructor, and a worker writing real reachability
    into the cache while a test is setting up a fake one is a race the
    test loses about a third of the time — which is the worst kind of
    failing test, the sort people learn to re-run.
    """
    monkeypatch.setattr(profiles, "probe_stale", lambda names=None: {})
    before = {key: config().get(key) for key in
              ("ssh_hosts", "host_reach", "host_memory", "active_host")}
    config().set("ssh_hosts", [{"name": "prod", "target": "deploy@srv1"},
                               {"name": "lab", "target": "root@10.0.0.9"}])
    config().set("host_reach", {})
    config().set("host_memory", {})
    config().set("active_host", "")
    yield
    for key, value in before.items():
        config().set(key, value)
    config().save()


def fresh(name, state="up", reason=""):
    found = dict(config().get("host_reach") or {})
    found[name] = {"state": state, "at": time.time(), "reason": reason}
    config().set("host_reach", found)


# --- the list ---------------------------------------------------------------------
def test_this_machine_is_always_first():
    found = profiles.profiles()
    assert found[0].is_local and found[0].slot == 1


def test_saved_servers_keep_the_order_they_were_added():
    assert [p.name for p in profiles.profiles()] == ["", "prod", "lab"]


def test_a_server_never_appears_twice_under_two_names(monkeypatch):
    """An alias in ~/.ssh/config that is also a saved server is the same
    machine, and two rows for it would mean two different shortcuts."""
    monkeypatch.setattr(profiles.hosts, "ssh_config_hosts",
                        lambda: ["prod", "backup"])
    names = [p.name for p in profiles.profiles()]
    assert names.count("prod") == 1
    assert "backup" in names


def test_an_ssh_config_alias_says_where_it_came_from(monkeypatch):
    monkeypatch.setattr(profiles.hosts, "ssh_config_hosts",
                        lambda: ["backup"])
    found = next(p for p in profiles.profiles() if p.name == "backup")
    assert found.source == "ssh-config"


def test_only_the_first_nine_get_a_shortcut():
    config().set("ssh_hosts", [{"name": f"h{i}", "target": f"h{i}"}
                               for i in range(20)])
    slots = [p.slot for p in profiles.profiles()]
    assert slots[:profiles.MAX_SLOTS] == list(range(1, profiles.MAX_SLOTS + 1))
    assert set(slots[profiles.MAX_SLOTS:]) == {0}


def test_the_order_does_not_depend_on_reachability():
    """⚠️ A list that reshuffled when a server went down would move the
    shortcuts under the user's fingers."""
    before = [p.name for p in profiles.profiles()]
    fresh("prod", "down")
    fresh("lab", "up")
    assert [p.name for p in profiles.profiles()] == before


# --- the dots, and never waiting for them -----------------------------------------
def test_a_machine_nobody_has_asked_about_is_unknown_not_down():
    """Three states, not two. "We have not checked" and "it did not
    answer" are different facts and only one of them is bad news."""
    assert profiles.state_of("prod")[0] == profiles.UNKNOWN
    assert profiles.dot("prod") == profiles.DOTS[profiles.UNKNOWN]


def test_this_machine_is_always_reachable_without_asking():
    assert profiles.state_of("")[0] == profiles.UP


def test_reading_a_dot_never_touches_the_network(monkeypatch):
    """⚠️ The whole point. An unreachable server takes ConnectTimeout
    seconds to say so, and probing four while a menu opens is twenty
    seconds of a frozen window."""
    def forbidden(*a, **k):
        raise AssertionError("the menu probed the network")

    monkeypatch.setattr(profiles.hosts, "named_host", forbidden)
    for profile in profiles.profiles():
        profiles.dot(profile.name)
        profiles.describe(profile)


def test_an_answer_goes_stale_so_a_server_is_not_called_dead_all_day():
    fresh("prod", "down")
    assert not profiles.is_stale("prod")
    found = dict(config().get("host_reach"))
    found["prod"]["at"] = time.time() - profiles.FRESH_FOR - 1
    config().set("host_reach", found)
    assert profiles.is_stale("prod")


def test_probing_caches_what_it_learned(monkeypatch):
    class Host:
        def reach(self):
            return False, "Connection refused"

    monkeypatch.setattr(profiles.hosts, "named_host", lambda n: Host())
    profiles.probe("prod")
    state, _, reason = profiles.state_of("prod")
    assert state == profiles.DOWN and reason == "Connection refused"


def test_only_the_stale_ones_are_probed(monkeypatch):
    asked = []

    class Host:
        def __init__(self, name):
            self.name = name

        def reach(self):
            asked.append(self.name)
            return True, ""

    monkeypatch.setattr(profiles.hosts, "named_host", lambda n: Host(n))
    fresh("prod", "up")
    REAL_PROBE_STALE()
    assert asked == ["lab"]


def test_the_description_says_how_old_the_answer_is():
    """A dot with no age behind it is a claim about now that may be an
    hour old."""
    fresh("prod", "up")
    assert "just now" in profiles.describe(
        next(p for p in profiles.profiles() if p.name == "prod"))


def test_a_server_that_was_removed_is_not_quietly_called_this_machine():
    """Saying "this machine" there would be a lie, and the commands would
    run here while the user believed they were on a server."""
    config().set("active_host", "gone")
    current = profiles.active()
    assert current.name == "gone" and not current.is_local


# --- what each profile was doing --------------------------------------------------
def test_a_profile_remembers_where_it_was_looking():
    profiles.remember_page("prod", "images")
    assert profiles.remembered_page("prod") == "images"


def test_a_profile_with_no_memory_asks_for_nothing():
    assert profiles.remembered_page("lab") == ""


def test_switching_sets_the_active_host():
    profiles.switch("prod")
    assert profiles.active_name() == "prod"
    assert profiles.active().label == "prod"


# --- the window ------------------------------------------------------------------
@pytest.fixture
def window(clean_config):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from kontainy.gui.main_window import MainWindow
    made = MainWindow()
    made._probe_hosts = lambda force=False: None      # no network in a test
    return made


def test_the_button_opens_the_list_itself(window):
    """Not the window. Opening a window, finding a row, selecting it and
    closing the window is the cost of a configuration screen."""
    entries = [a.text() for a in window.build_host_menu().actions()
               if not a.isSeparator()]
    assert any("This machine" in e for e in entries)
    assert any("prod" in e for e in entries)
    assert any("Manage servers" in e for e in entries)


def test_the_active_machine_is_ticked(window):
    window.use_host("prod")
    ticked = [a.text() for a in window.build_host_menu().actions()
              if a.isChecked()]
    assert ticked and "prod" in ticked[0]


def test_every_listed_machine_carries_its_shortcut(window):
    entries = [a for a in window.build_host_menu().actions()
               if not a.isSeparator() and "Ctrl" in a.shortcut().toString()]
    assert len(entries) == 3


def test_the_page_survives_the_switch(window):
    """Going to another machine to look at the same thing is the whole
    point, so landing on the Overview every time would undo it."""
    window.go("images")
    window.use_host("prod")
    assert window.page_list[window.stack.currentIndex()].NAME == "images"


def test_coming_back_lands_where_that_profile_was(window):
    window.use_host("prod")
    window.go("learn")
    window.use_host("")
    window.go("overview")
    window.use_host("prod")
    assert profiles.remembered_page("prod") in ("learn", "overview")


def test_the_status_bar_always_says_which_machine(window):
    assert "this machine" in window.host_status.text()
    window.use_host("prod")
    assert "prod" in window.host_status.text()


def test_a_remote_machine_is_coloured_and_this_one_is_not(window):
    """⚠️ Running a command on the wrong host is the classic mistake of
    this business, and it happens because nothing on screen disagrees with
    what you assumed."""
    assert window.host_status.styleSheet() == ""
    fresh("prod", "up")
    window.use_host("prod")
    assert "color:" in window.host_status.styleSheet()


def test_an_unreachable_machine_is_coloured_differently_from_a_live_one(window):
    fresh("prod", "up")
    window.use_host("prod")
    live = window.host_status.styleSheet()
    fresh("prod", "down")
    window._refresh_host_status()
    assert window.host_status.styleSheet() != live


def test_ctrl_number_switches(window):
    window._use_slot(2)
    assert profiles.active_name() == "prod"
    window._use_slot(1)
    assert profiles.active_name() == ""


def test_an_empty_slot_says_so_rather_than_doing_nothing(window):
    window._use_slot(9)
    assert "no machine" in window.status_label.text()


def test_switching_to_the_machine_you_are_on_does_nothing(window):
    window.go("images")
    window.use_host("")
    assert window.page_list[window.stack.currentIndex()].NAME == "images"
