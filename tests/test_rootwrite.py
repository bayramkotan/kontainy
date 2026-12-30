"""K126 — changing a setting that lives in a file this user does not own.

Fifty of the catalogue's hundred and fifty-two settings live in
`/etc/docker/daemon.json`. kontainy used to show those read-only with a
command to copy, which is the work the application exists to remove.

It is still true that it must not quietly write to /etc. So it does the
opposite of quietly: it builds the whole new file first, parses it back,
shows the two commands, and only then asks the system for permission.

⚠️ The tests that matter most here are the refusals. An invalid or
half-written daemon.json stops the Docker daemon from starting at all,
and a tool that can leave a machine in that state while reporting success
has done something much worse than refusing to act.
"""

import json

import pytest

from kontainy.core import rootwrite
from kontainy.core.writers import WriteRefused


class Setting:
    """Just the fields a plan reads."""

    def __init__(self, key="data-root", vtype="str", restart=True,
                 engine="docker"):
        self.key = key
        self.vtype = vtype
        self.restart = restart
        self.engine = engine


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


# --- building the new file --------------------------------------------------------
def test_the_existing_file_is_kept_and_one_key_changed(tmp_path):
    """⚠️ Not a rewrite from the catalogue's defaults. Everything the user
    put in that file by hand stays exactly where it was."""
    path = write(tmp_path / "daemon.json", json.dumps(
        {"log-driver": "journald", "data-root": "/var/lib/docker"}, indent=2))
    plan = rootwrite.plan(Setting(), path, "/mnt/nvme/docker")
    after = json.loads(plan.after)
    assert after["data-root"] == "/mnt/nvme/docker"
    assert after["log-driver"] == "journald"


def test_a_missing_file_is_created_rather_than_refused(tmp_path):
    plan = rootwrite.plan(Setting(), tmp_path / "daemon.json", "/srv/docker")
    assert json.loads(plan.after) == {"data-root": "/srv/docker"}
    assert plan.old is None


def test_a_dotted_key_lands_in_its_own_object(tmp_path):
    path = write(tmp_path / "daemon.json", "{}")
    plan = rootwrite.plan(Setting("log-opts.max-size"), path, "50m")
    assert json.loads(plan.after) == {"log-opts": {"max-size": "50m"}}


def test_the_value_is_typed_rather_than_stored_as_text(tmp_path):
    """`"iptables": "false"` is a string, and Docker reads it as true."""
    path = write(tmp_path / "daemon.json", "{}")
    plan = rootwrite.plan(Setting("iptables", vtype="bool"), path, "false")
    assert json.loads(plan.after)["iptables"] is False


def test_writing_what_is_already_there_is_not_a_change(tmp_path):
    path = write(tmp_path / "daemon.json",
                 json.dumps({"data-root": "/srv/docker"}, indent=2) + "\n")
    plan = rootwrite.plan(Setting(), path, "/srv/docker")
    assert not plan.changes


# --- the refusals -----------------------------------------------------------------
def test_a_file_that_is_not_valid_json_is_never_overwritten(tmp_path):
    """⚠️ Rewriting a file we could not parse would silently discard every
    setting the user put there by hand — and they would find out when the
    daemon came back up without them."""
    path = write(tmp_path / "daemon.json", '{"data-root": "/var/lib/docker"')
    with pytest.raises(WriteRefused) as caught:
        rootwrite.plan(Setting(), path, "/srv/docker")
    assert "not valid JSON" in str(caught.value)


def test_a_file_holding_something_other_than_an_object_is_refused(tmp_path):
    path = write(tmp_path / "daemon.json", "[1, 2, 3]")
    with pytest.raises(WriteRefused):
        rootwrite.plan(Setting(), path, "/srv/docker")


def test_a_key_whose_parent_is_not_an_object_is_refused(tmp_path):
    path = write(tmp_path / "daemon.json", json.dumps({"log-opts": "nope"}))
    with pytest.raises(WriteRefused):
        rootwrite.plan(Setting("log-opts.max-size"), path, "50m")


def test_the_new_file_is_parsed_back_before_anything_is_elevated(tmp_path):
    """The plan is built, rendered, and read again. A plan that cannot be
    parsed is a plan that would stop the daemon, and it is caught here
    rather than on /etc."""
    path = write(tmp_path / "daemon.json", "{}")
    plan = rootwrite.plan(Setting(), path, "/srv/docker")
    json.loads(plan.after)          # must not raise


# --- what the user is shown before anything happens -------------------------------
def test_both_commands_are_named_before_they_run(tmp_path):
    """Nothing happens that the user has not read first."""
    path = write(tmp_path / "daemon.json", "{}")
    plan = rootwrite.plan(Setting(), path, "/srv/docker")
    joined = " ".join(plan.commands)
    assert "cp -a" in joined and str(path) in joined
    assert "install -m 0644" in joined


def test_the_old_file_is_copied_before_the_new_one_lands(tmp_path):
    path = write(tmp_path / "daemon.json", "{}")
    plan = rootwrite.plan(Setting(), path, "/srv/docker")
    assert plan.commands[0].startswith("cp -a")
    assert rootwrite.BACKUP_SUFFIX in plan.commands[0]


def test_the_summary_says_what_changes(tmp_path):
    path = write(tmp_path / "daemon.json",
                 json.dumps({"data-root": "/var/lib/docker"}))
    plan = rootwrite.plan(Setting(), path, "/mnt/nvme/docker")
    assert "/var/lib/docker" in plan.summary()
    assert "/mnt/nvme/docker" in plan.summary()


def test_a_setting_that_needs_a_restart_says_so(tmp_path):
    path = write(tmp_path / "daemon.json", "{}")
    assert "restart" in rootwrite.plan(
        Setting(restart=True), path, "/srv/docker").note.lower()
    assert "no restart" in rootwrite.plan(
        Setting(restart=False), path, "/srv/docker").note.lower()


# --- carrying it out --------------------------------------------------------------
def test_nothing_is_run_when_nothing_would_change(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(rootwrite.elevate, "run_elevated",
                        lambda *a, **k: ran.append(a) or None)
    path = write(tmp_path / "daemon.json",
                 json.dumps({"data-root": "/srv/docker"}, indent=2) + "\n")
    ok, message = rootwrite.apply(rootwrite.plan(Setting(), path,
                                                 "/srv/docker"))
    assert ok and ran == []


def test_a_machine_that_cannot_ask_for_rights_says_so_rather_than_failing(
        tmp_path, monkeypatch):
    """⚠️ Not every desktop has pkexec. Telling the user the commands are
    there to run by hand is honest; reporting success is not."""
    class Skipped:
        skipped = "no elevation helper"
        ok = False

        @property
        def output(self):
            return ""

    monkeypatch.setattr(rootwrite.elevate, "run_elevated",
                        lambda *a, **k: Skipped())
    path = write(tmp_path / "daemon.json", "{}")
    ok, message = rootwrite.apply(rootwrite.plan(Setting(), path, "/srv/x"))
    assert not ok and "administrator rights" in message


def test_a_failed_backup_stops_before_the_file_is_touched(tmp_path,
                                                          monkeypatch):
    calls = []

    class Result:
        skipped = ""

        def __init__(self, ok):
            self.ok = ok

        @property
        def output(self):
            return "cp: permission denied"

    def fake(command, **kwargs):
        calls.append(command[0])
        return Result(ok=False)

    monkeypatch.setattr(rootwrite.elevate, "run_elevated", fake)
    path = write(tmp_path / "daemon.json", "{}")
    ok, message = rootwrite.apply(rootwrite.plan(Setting(), path, "/srv/x"))
    assert not ok
    assert calls == ["cp"], "install must not run once the backup failed"


def test_the_staged_file_is_cleaned_up_afterwards(tmp_path, monkeypatch):
    staged = []

    class Result:
        skipped = ""
        ok = True

        @property
        def output(self):
            return ""

    def fake(command, **kwargs):
        if command[0] == "install":
            staged.append(command[-2])
        return Result()

    monkeypatch.setattr(rootwrite.elevate, "run_elevated", fake)
    path = write(tmp_path / "daemon.json", "{}")
    ok, _ = rootwrite.apply(rootwrite.plan(Setting(), path, "/srv/x"))
    assert ok and staged
    import os
    assert not os.path.exists(staged[0])


# --- the catalogue agrees ---------------------------------------------------------
def test_every_root_scoped_setting_is_now_editable(qt_app, monkeypatch):
    """⚠️ 65 of 152 were editable; the other 87 were a lock icon and a
    command to copy. Fifty of those live in a root-owned file, and this is
    the release that opens them."""
    from kontainy.gui.pages.settings import CatalogPage

    monkeypatch.setattr(rootwrite, "available", lambda: True)
    page = CatalogPage()
    root_keys = [s for s in page.items if s.privilege != "user"]
    assert root_keys, "the catalogue should hold root-scoped settings"
    # Every one of them that lives in a configuration file is reachable
    # now, and the mark in the table says how it will be written.
    from kontainy.core.readers import CHAINS

    stored = [s for s in root_keys if s.file in CHAINS]
    assert stored, "root-scoped settings should live in known files"
    assert all(page._needs_elevation(s) for s in stored)
    mark, tip = page._editable_mark(stored[0])
    assert mark == "\u2713" and "password" in tip


# --- several at once, with one permission prompt -----------------------------
def test_several_changes_make_one_file(tmp_path):
    from kontainy.core import catalog, rootwrite
    known = {s.key: s for s in catalog.ALL_SETTINGS if s.engine == "docker"}
    path = tmp_path / "daemon.json"
    path.write_text('{"debug": true, "keep": 1}', encoding="utf-8")
    made = rootwrite.plan_many(
        [(known["live-restore"], "true"), (known["debug"], None)], path)
    data = json.loads(made.after)
    assert data == {"keep": 1, "live-restore": True}
    assert json.loads(path.read_text("utf-8"))["debug"] is True
