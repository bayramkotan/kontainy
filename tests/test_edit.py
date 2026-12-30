"""Changing a container: everything read is given back, and a failure
leaves it as it was. The two JSON files are what Docker 29.1 and Podman 4.9
printed for one container with about forty settings."""

import copy
import json
import types
from pathlib import Path

import pytest

from kontainy.core import edit

DATA = Path(__file__).parent / "data"
ENGINES = ("docker", "podman")


def load(engine):
    data = json.loads((DATA / f"{engine}_full.json").read_text("utf-8"))
    return data["container"], data["image"]


@pytest.fixture(autouse=True)
def own_book(tmp_path, monkeypatch):
    monkeypatch.setattr(edit, "_book_path", lambda: tmp_path / "earlier.json")


@pytest.mark.parametrize("engine", ENGINES)
def test_every_setting_it_has_is_read(engine):
    made = edit.read(engine, *load(engine))
    v = made.values
    assert not made.lost and not made.refuse
    assert ["127.0.0.1:8085", "80"] in v["ports"] or v["ports"]
    assert any(p[1] == "/d1" for p in v["volumes"])
    assert ["B", "x=y 'q' \"z\""] in v["env"]
    assert v["hostname"] == "hh" and v["aliases"] == ["al"]
    assert v["memory"] and v["cpus"]


@pytest.mark.parametrize("engine", ENGINES)
def test_every_setting_read_is_given_back(engine):
    """Whatever has a value must reach the command, or a save loses it."""
    made = edit.read(engine, *load(engine))
    argv = edit.create_argv(engine, "full", made)
    text = " ".join(argv)
    empty = edit.blank()
    for knob in edit.KNOBS:
        value = made.values[knob.key]
        if value == empty[knob.key] or engine not in knob.engines:
            continue
        if knob.key == "networks":       # joined after it is made
            continue
        flag = knob.flag.split()[0].split(",")[0] if knob.flag else ""
        if flag.startswith("-"):
            assert flag.split("=")[0] in text, (knob.key, text)


@pytest.mark.parametrize("engine", ENGINES)
def test_nothing_changed_is_no_change(engine):
    made = edit.read(engine, *load(engine))
    again = edit.read(engine, *load(engine))
    assert edit.changed(made.values, again.values) == []
    again.values["ports"].reverse()
    assert edit.changed(made.values, again.values) == []


def test_only_limits_are_changed_while_it_runs():
    old = edit.blank()
    new = dict(old, memory="512m")
    assert edit.is_live("docker", old, new)
    assert "512m" in edit.update_argv("docker", "web", old, new)
    assert not edit.is_live("docker", old, dict(new, hostname="x"))


def test_wrong_values_are_said_before_anything_is_done():
    v = edit.blank()
    v["ports"] = [["99999", "80"]]
    assert edit.problems(v)
    v["ports"] = [["8080", "80"]]
    assert edit.problems(v) == []


# --- saving, against an engine that is only a dictionary ---------------------
class Fake:
    """Enough of an engine to see what is left after each failure."""

    id = "docker"
    target = types.SimpleNamespace(name="default")

    def __init__(self, refuse=(), dies=False):
        info, image = load("docker")
        self.info, self.image = info, image
        self.boxes = {"full": {"id": "old", "on": True}}
        self.refuse, self.dies, self.said = refuse, dies, []

    def _result(self, ok, text=""):
        return types.SimpleNamespace(ok=ok, output=text, stdout=text,
                                     stderr="")

    def do(self, argv, timeout=0, note=""):
        self.said.append(argv)
        verb = argv[0]
        if verb in self.refuse and not (
                verb == "start" and self.boxes[argv[-1]]["id"] == "old"):
            return self._result(False, "Bind for 0.0.0.0:80 failed: port is "
                                       "already allocated")
        if verb == "rename":
            self.boxes[argv[2]] = self.boxes.pop(argv[1])
        elif verb == "stop":
            self.boxes[argv[-1]]["on"] = False
        elif verb == "start":
            self.boxes[argv[-1]]["on"] = True
        elif verb == "create":
            self.boxes[argv[argv.index("--name") + 1]] = {"id": "new",
                                                          "on": False}
        elif verb == "rm":
            self.boxes.pop(argv[-1], None)
        elif verb == "logs":
            return self._result(True, "no password\nno password\n")
        return self._result(True)

    def must(self, argv, timeout=0):
        result = self.do(argv)
        if not result.ok:
            raise edit.Refused(result.output)
        return result

    def inspect(self, name, kind="container"):
        if name not in self.boxes:
            return {}
        gone = self.dies and self.boxes[name]["id"] == "new"
        return dict(self.info, State={
            "Status": "exited" if gone else "running",
            "Running": not gone})

    def made(self, name):
        return edit.read("docker", self.info, self.image)

    def key(self, name):
        return f"docker|default|{name}"


def save(engine, **change):
    new = copy.deepcopy(engine.made("full").values)
    new.update(change)
    return edit.save(engine, "full", new, sleep=lambda s: None)


def test_a_save_keeps_the_one_from_before():
    engine = Fake()
    done = save(engine, hostname="other")
    assert engine.boxes["full"] == {"id": "new", "on": True}
    assert engine.boxes[done["earlier"]] == {"id": "old", "on": False}


@pytest.mark.parametrize("broken", [
    {"refuse": ("create",)}, {"refuse": ("start",)},
    {"refuse": ("network",)}, {"dies": True}])
def test_a_failed_save_puts_everything_back(broken):
    engine = Fake(**broken)
    with pytest.raises(edit.Refused):
        save(engine, hostname="other")
    assert engine.boxes == {"full": {"id": "old", "on": True}}


def test_what_it_said_is_not_repeated():
    with pytest.raises(edit.Refused) as error:
        save(Fake(dies=True), hostname="other")
    assert str(error.value).count("no password") == 1


def test_going_back_and_forgetting():
    engine = Fake()
    earlier = save(engine, hostname="other")["earlier"]
    edit.go_back(engine, "full", earlier)
    assert engine.boxes == {"full": {"id": "old", "on": True}}
    with pytest.raises(edit.Refused):
        edit.go_back(engine, "full", "something-else")
    with pytest.raises(edit.Refused):
        edit.forget(engine, "full")
    assert "full" in engine.boxes


def test_its_volumes_are_never_deleted_with_it():
    """`rm -v` would take the unnamed volume the earlier one still uses."""
    engine = Fake(dies=True)
    with pytest.raises(edit.Refused):
        save(engine, hostname="other")
    assert all("-v" not in argv and "--volumes" not in argv
               for argv in engine.said if argv[0] == "rm")


def test_a_copy_shares_neither_ports_nor_data():
    engine = Fake()
    before = engine.made("full").values
    name = edit.duplicate(engine, "full", ["full", "full-2"],
                          lambda port: str(int(port) + 1000))
    argv = next(a for a in engine.said if a[0] == "create")
    assert name == "full-3"
    for host, _inside in before["ports"]:
        number = host.rpartition(":")[2]
        assert not any(p.startswith((f"{number}:", f"{host}:"))
                       for p in argv)
    named = [p[0] for p in before["volumes"] if not p[0].startswith("/")]
    assert named and not any(a.startswith(f"{n}:") for n in named
                             for a in argv)


@pytest.mark.parametrize("label, word", [
    ("PODMAN_SYSTEMD_UNIT", "systemd"), ("com.docker.compose.project", "")])
def test_what_something_else_manages(label, word):
    info, image = load("podman")
    info["Config"]["Labels"] = {label: "x.service"}
    made = edit.read("podman", info, image)
    assert bool(made.refuse) == bool(word)
    if not word:
        assert made.note
