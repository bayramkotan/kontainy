"""What the window asks for, answered without a window or an engine."""

import json
import re
import threading
import time
from pathlib import Path

import pytest

from kontainy.core import desk, edit, inventory
from kontainy.core.plainerror import plain

WEB = Path(desk.__file__).parents[1] / "web"
JS = (WEB / "app.js").read_text("utf-8")


def test_everything_the_page_asks_for_exists():
    asked = set(re.findall(r"call\('(\w+)'", JS))
    core = {a for a in asked if not a.startswith("_")}
    assert core <= set(desk.CALLS), core - set(desk.CALLS)
    assert all(callable(getattr(desk.Desk, name)) for name in desk.CALLS)
    window = (WEB.parent / "gui" / "desk_window.py").read_text("utf-8")
    for name in asked - core:
        assert f"def do{name}(" in window, name


def test_the_page_brings_nothing_from_elsewhere():
    page = (WEB / "index.html").read_text("utf-8")
    everything = page + JS + (WEB / "app.css").read_text("utf-8")
    assert "default-src 'none'" in page
    assert not re.search(r"https?://", everything)
    assert "fetch(" not in JS and "eval(" not in JS
    assert not re.search(r"<script(?! nonce)", page)


def test_a_method_that_is_not_listed_is_not_a_request():
    assert not [n for n in desk.CALLS if n.startswith("_")]


def test_every_setting_the_page_shows_can_be_sent_as_json():
    for engine in desk.CONTAINERS:
        rows = desk.Desk().knobs(engine)
        assert len(rows) > 40
        assert {r["kind"] for r in rows} <= {
            "text", "switch", "choice", "memory", "cpu", "pairs", "list"}
        json.dumps(rows)


def test_two_changes_to_one_thing_wait_for_each_other():
    class Slow(desk.Desk):
        inside = most = 0

        @desk.alone
        def work(self, thing):
            Slow.inside += 1
            Slow.most = max(Slow.most, Slow.inside)
            time.sleep(.02)
            Slow.inside -= 1
    slow = Slow()
    many = [threading.Thread(target=slow.work, args=("a",)) for _ in "123"]
    [t.start() for t in many]
    [t.join() for t in many]
    assert Slow.most == 1


def test_unknown_things_are_refused():
    with pytest.raises(desk.Sorry):
        desk.Desk().things("nothing")
    with pytest.raises(desk.Sorry):
        desk.Desk().rename.__wrapped__(_OneEngine(), "x", "--rm")


class _OneEngine:
    def _engine(self, thing):
        return object(), "x"


def test_the_cause_is_said_not_the_summary():
    assert plain("Error response from daemon: Bind for 0.0.0.0:80 failed: "
                 "port is already allocated\nError: failed to start "
                 "containers: web").startswith("Port 80")
    assert "strange" in plain("Error response from daemon: strange thing\n"
                              "failed to start containers: web")


def test_a_podman_volume_in_use_is_not_called_unused(monkeypatch):
    """`podman ps` lists the path inside, so every volume looked unused."""
    source = type("S", (), {"provider": None, "target": None,
                            "engine_id": "podman", "usage_known": True})()
    listed = json.dumps([{"Id": "a1", "Names": ["db"], "Mounts": ["/data"]}])
    detail = json.dumps([{"Id": "a1", "Mounts": [
        {"Type": "volume", "Name": "dbdata", "Destination": "/data"}]}])
    monkeypatch.setattr(inventory, "_argv", lambda s, rest: rest)
    monkeypatch.setattr(inventory, "_run", lambda p, argv: (
        True, listed if argv[0] == "ps" else detail))
    found = inventory.containers_on(source)
    assert inventory.volume_users(found, "dbdata") == ["db"]

    monkeypatch.setattr(inventory, "_run", lambda p, argv: (
        argv[0] == "ps", listed if argv[0] == "ps" else "no"))
    inventory.containers_on(source)
    assert source.usage_known is False


def test_docker_is_asked_for_whole_volume_names(monkeypatch):
    asked = []
    source = type("S", (), {"provider": None, "target": None,
                            "engine_id": "docker", "usage_known": True})()
    monkeypatch.setattr(inventory, "_argv", lambda s, rest: rest)
    monkeypatch.setattr(inventory, "_run", lambda p, argv: (
        asked.append(argv) or (True, "")))
    inventory.containers_on(source)
    assert "--no-trunc" in asked[0]
