"""Changing a setting that lives in a root-owned file.

Fifty of the catalogue's hundred and fifty-two settings live in
`/etc/docker/daemon.json`, which this user does not own. kontainy used to
show those read-only with a command to copy, and copying a command into a
terminal is exactly the work the application exists to remove.

It is still true that kontainy must not quietly write to /etc. So this
module does the opposite of quietly: it builds the whole new file in the
user's own space first, shows what would change, and only then runs two
commands the user can read, through the desktop's own authorisation
dialog. Nothing is written until the system's password prompt has been
answered.

⚠️ The new content is computed from the CURRENT file and validated before
anything is elevated. A half-written or invalid `daemon.json` stops the
Docker daemon from starting at all, and a tool that can leave a machine in
that state while reporting success has done something much worse than
refusing. The order is: read, build, validate, back up, install — and any
step that fails leaves the original exactly where it was.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import elevate
from .writers import WriteRefused, coerce
from ..utils.config import log


#: Suffix for the copy kept beside the original before anything is changed.
BACKUP_SUFFIX = ".kontainy.bak"


@dataclass
class Plan:
    """Everything that is about to happen, before any of it happens."""

    path: Path
    key: str
    old: object = None
    new: object = None
    before: str = ""
    after: str = ""
    commands: list = field(default_factory=list)
    note: str = ""

    @property
    def changes(self) -> bool:
        return self.before != self.after

    def summary(self) -> str:
        shown_old = "not set" if self.old is None else json.dumps(self.old)
        return f"{self.key}: {shown_old} → {json.dumps(self.new)}"


def _nested_set(data: dict, dotted_key: str, value) -> object:
    parts = dotted_key.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise WriteRefused(
                f"{dotted_key}: '{part}' is not an object in this file")
    old = node.get(parts[-1])
    node[parts[-1]] = value
    return old


def plan(setting, path, raw_value: str) -> Plan:
    """Work out the new file, without touching anything.

    Reads the file as it is now, applies one key, and renders the result.
    Raises WriteRefused rather than guessing if the file on disk is not
    valid JSON — overwriting a file we could not parse would discard
    settings the user put there by hand.
    """
    path = Path(path)
    before = ""
    data = {}
    if path.is_file():
        before = path.read_text(encoding="utf-8")
        try:
            data = json.loads(before or "{}")
        except json.JSONDecodeError as exc:
            raise WriteRefused(
                f"{path} is not valid JSON, so kontainy will not rewrite "
                f"it: {exc}") from exc
    if not isinstance(data, dict):
        raise WriteRefused(f"{path} does not hold a JSON object")

    value = coerce(raw_value, setting.vtype)
    old = _nested_set(data, setting.key, value)
    after = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    # Built, then read back. A plan that cannot be parsed is a plan that
    # would stop the daemon, and it is caught here rather than on /etc.
    json.loads(after)

    made = Plan(path=path, key=setting.key, old=old, new=value,
                before=before, after=after)
    made.commands = [
        f"cp -a {path} {path}{BACKUP_SUFFIX}",
        f"install -m 0644 -o root -g root <new file> {path}",
    ]
    made.note = _restart_note(setting)
    return made


def _restart_note(setting) -> str:
    if not getattr(setting, "restart", False):
        return "Takes effect on the next command — no restart needed."
    if getattr(setting, "engine", "") == "docker":
        return ("The Docker daemon must restart before this takes effect. "
                "Containers keep running if live-restore is on; otherwise "
                "they stop with it.")
    return "The engine must restart before this takes effect."


def plan_many(changes: list, path) -> Plan:
    """One new file for several settings, so permission is asked once.

    `changes` is [(setting, text)]; text None takes the key out.
    """
    path = Path(path)
    handle, staged = tempfile.mkstemp(prefix="kontainy-", suffix=".json")
    os.close(handle)
    staged = Path(staged)
    try:
        before = path.read_text(encoding="utf-8") if path.is_file() else ""
        staged.write_text(before or "{}", encoding="utf-8")
        after = before
        for setting, text in changes:
            if text is None:
                data = json.loads(staged.read_text(encoding="utf-8") or "{}")
                node = data
                *parents, last = setting.key.split(".")
                for part in parents:
                    node = node.get(part) or {}
                node.pop(last, None)
                after = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            else:
                after = plan(setting, staged, text).after
            staged.write_text(after, encoding="utf-8")
        return Plan(path=path, key=", ".join(s.key for s, _ in changes),
                    before=before, after=after)
    finally:
        staged.unlink(missing_ok=True)


def apply_once(made: Plan, restart: str = "") -> tuple:
    """Back up, write and (when asked) restart, with one permission prompt."""
    if not made.changes:
        return True, "It already says this."
    handle, staged = tempfile.mkstemp(prefix="kontainy-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(made.after)
        os.chmod(staged, 0o644)
        # ⚠️ Fixed text with the paths as arguments, never pasted into it.
        # When the engine refuses to start with the new file, the old one
        # goes back and it is started again: a daemon left down takes every
        # container with it.
        script = (
            'set -e; mkdir -p "$(dirname "$2")"; had=""; '
            'if [ -f "$2" ]; then cp -a "$2" "$2$3"; had=1; fi; '
            'install -m 0644 -o root -g root "$1" "$2"; '
            'if [ -n "$4" ]; then '
            'if ! systemctl restart "$4"; then '
            'if [ -n "$had" ]; then cp -a "$2$3" "$2"; else rm -f "$2"; fi; '
            'systemctl reset-failed "$4" || true; '
            'systemctl restart "$4" || true; '
            'echo "The engine did not start with this, so the old settings '
            'were put back." >&2; exit 3; fi; fi')
        done = elevate.run_elevated(
            ["sh", "-c", script, "kontainy", staged, str(made.path),
             BACKUP_SUFFIX, restart], note=f"change {made.path}")
        if done.skipped:
            return False, ("There is no way to ask for administrator rights "
                           "on this system.")
        return done.ok, done.output.strip() if not done.ok else "Saved."
    finally:
        try:
            os.unlink(staged)
        except OSError:
            pass


def apply(made: Plan, *, on_line=None) -> tuple:
    """Carry out a plan, through the system's own authorisation dialog.

    Returns (ok, message). Writes the new content to a file this user owns
    first, so the elevated step is a plain copy of a file that already
    exists and has already been checked.
    """
    if not made.changes:
        return True, "Nothing to change — the file already says this."

    handle, staged = tempfile.mkstemp(prefix="kontainy-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(made.after)
        os.chmod(staged, 0o644)

        if made.path.is_file():
            backup = elevate.run_elevated(
                ["cp", "-a", str(made.path), f"{made.path}{BACKUP_SUFFIX}"],
                note=f"back up {made.path} before changing {made.key}")
            if backup.skipped:
                return False, ("No way to ask for administrator rights on "
                               "this system. The commands are shown above; "
                               "run them yourself.")
            if not backup.ok:
                return False, (f"Could not back up {made.path}: "
                               f"{backup.output.strip()}")

        written = elevate.run_elevated(
            ["install", "-m", "0644", "-o", "root", "-g", "root",
             staged, str(made.path)],
            note=f"write {made.key} to {made.path}")
        if written.skipped:
            return False, ("No way to ask for administrator rights on this "
                           "system. The commands are shown above; run them "
                           "yourself.")
        if not written.ok:
            # ⚠️ The backup is still beside the original and the original
            # is untouched: `install` replaces the file in one step or not
            # at all, so a failure here leaves a working daemon.json.
            return False, (f"Could not write {made.path}: "
                           f"{written.output.strip()}")

        log().info("wrote %s to %s with elevation", made.key, made.path)
        return True, (f"{made.summary()}  ·  a copy of the old file is "
                      f"at {made.path}{BACKUP_SUFFIX}")
    finally:
        try:
            os.unlink(staged)
        except OSError:
            pass


def available() -> bool:
    """Can this machine ask for administrator rights at all?"""
    return elevate.can_elevate() or elevate.is_root()
