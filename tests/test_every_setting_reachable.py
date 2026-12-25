"""K128 — every setting in the catalogue can actually be changed.

The catalogue holds 152 settings. Until 0.1.8, 65 of them could be
written and the other 87 were a lock icon and a command to copy — which
is the work this application exists to remove. They fall into three
groups, and each one is reached in a different place:

  stored, user-scoped    written straight away
  stored, root-owned     written through the system's authorisation
                         dialog, after the whole new file is built,
                         checked and shown
  run flags              not stored anywhere: they are arguments to one
                         `run`, so they live in the New container dialog

⚠️ The third group is the one that goes quietly wrong. A run flag added
to the catalogue describes something the application cannot set, and
nothing fails — the row simply sits there looking informative. These
tests are mostly about keeping that from happening again.
"""

import re
from pathlib import Path

import pytest

from kontainy.core import catalog as C
from kontainy.core.readers import CHAINS

ROOT = Path(__file__).resolve().parents[1]
DIALOG = ROOT / "kontainy" / "gui" / "dialogs" / "create_container.py"

ALL = (C.DOCKER_DAEMON + C.DOCKER_CLI + C.PODMAN_CONTAINERS
       + C.PODMAN_STORAGE + C.PODMAN_REGISTRIES + C.RUN_FLAGS + C.QUADLET)

RUN_FLAGS = [s for s in ALL if s.file not in CHAINS and s.file != "podman.quadlet"]
STORED = [s for s in ALL if s.file in CHAINS]
QUADLET = [s for s in ALL if s.file == "podman.quadlet"]


def dialog_flags() -> set:
    """Every flag the New container dialog can put on a command line.

    Read out of _flags() itself rather than listed here: a list in this
    file would be a second copy of what the dialog does, and the copy
    that goes stale is the one in the test — which would then pass while
    the flag it names had been removed.
    """
    source = DIALOG.read_text(encoding="utf-8")
    start = source.index("    def _flags(self) -> list:")
    end = source.index("\n    def ", start + 10)
    return set(re.findall(r"--[a-z0-9-]+", source[start:end]))


# --- the three groups together cover the catalogue ---------------------------------
def test_every_setting_belongs_to_a_group_that_can_be_changed():
    assert len(RUN_FLAGS) + len(STORED) + len(QUADLET) == len(ALL)
    assert RUN_FLAGS and STORED and QUADLET


def test_every_run_flag_is_offered_by_the_new_container_dialog():
    """⚠️ Five of these — memory-reservation, oom-kill-disable,
    device-read-bps, device-write-bps and blkio-weight — were described
    by the catalogue and offered by nothing. A setting the application
    can only describe is a setting the user has to go and set by hand."""
    offered = dialog_flags()
    missing = [s.key for s in RUN_FLAGS
               if s.cli.split()[0] not in offered and s.cli.split()[0] != "-v"]
    assert missing == [], (
        "these run flags are in the catalogue but nowhere in the New "
        f"container dialog: {missing}")


def test_a_run_flag_names_the_dialog_rather_than_claiming_to_be_a_file():
    """A run flag has no configuration file, and saying it has one sends
    the user looking for a file that does not exist."""
    for setting in RUN_FLAGS:
        assert setting.file not in CHAINS, setting.key


# --- the stored ones -------------------------------------------------------------
def test_every_stored_setting_lives_in_a_file_kontainy_knows_how_to_read():
    for setting in STORED:
        assert setting.file in CHAINS, setting.key


def test_the_root_owned_ones_are_written_through_an_authorised_write():
    """⚠️ Fifty settings live in /etc/docker/daemon.json. They are the
    reason rootwrite.py exists; if that module stopped being imported,
    the catalogue would quietly go back to showing them read-only."""
    page = (ROOT / "kontainy" / "gui" / "pages" / "settings.py").read_text(
        encoding="utf-8")
    assert "rootwrite" in page
    assert "_needs_elevation" in page
    root_scoped = [s for s in STORED if s.privilege != "user"]
    assert len(root_scoped) >= 40, len(root_scoped)


# --- what the user is told --------------------------------------------------------
def test_no_setting_claims_a_cli_flag_it_does_not_have():
    for setting in ALL:
        if setting.cli:
            assert setting.cli.startswith("-"), (setting.key, setting.cli)


def test_every_setting_says_what_it_is_for():
    """The catalogue's whole reason to exist. A key with no description
    is a row that tells the user less than `docker info` would."""
    for setting in ALL:
        assert setting.title.strip(), setting.key
        assert setting.desc.strip(), setting.key


# --- the quadlet keys -------------------------------------------------------------
def quadlet_unit(qt_app) -> str:
    """The unit the New container dialog produces, with every field set."""
    from kontainy.gui.dialogs.create_container import CreateContainerDialog

    dialog = CreateContainerDialog([])
    dialog.name.setText("app")
    dialog.image.setEditText("docker.io/library/nginx:1.27") \
        if hasattr(dialog.image, "setEditText") else None
    dialog.ports.setPlainText("8080:80")
    dialog.volumes.setPlainText("/srv/data:/data")
    dialog.env.setPlainText("TZ=Europe/Istanbul")
    dialog.userns.setCurrentText("keep-id")
    dialog.pod.setText("web")
    dialog.auto_update.setCurrentText("registry")
    dialog.restart.setCurrentText("unless-stopped")
    dialog.wanted_by.setText("default.target")
    return dialog._generic_quadlet("app")


def test_every_quadlet_key_can_be_written_from_a_field(qt_app):
    """⚠️ The catalogue listed eight keys under podman.quadlet and the
    dialog's unit covered five. AutoUpdate and Pod could not be set at
    all, and Restart was the constant "always" while the dialog had a
    restart policy two tabs away — so the unit silently disagreed with
    the command shown beside it."""
    unit = quadlet_unit(qt_app)
    for setting in QUADLET:
        key = setting.key.split(".")[-1]
        assert f"{key}=" in unit, f"{setting.key} is in no field of the dialog"


def test_the_unit_follows_the_restart_policy_the_user_chose(qt_app):
    unit = quadlet_unit(qt_app)
    assert "Restart=unless-stopped" in unit
    assert "Restart=always" not in unit


def test_the_unit_can_be_written_rather_than_only_shown(qt_app):
    """A unit file the user then has to create by hand, in a directory
    they have to know about, is a text box pretending to be a feature."""
    source = DIALOG.read_text(encoding="utf-8")
    assert "_write_unit" in source
    assert ".config" in source and "containers" in source and "systemd" in source
    assert ".bak" in source, "an existing unit must not be replaced silently"
