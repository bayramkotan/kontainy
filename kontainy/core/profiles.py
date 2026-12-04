"""
kontainy — switching machines in one click, and knowing which one you are on

K123. The servers were already there: added in the Servers window, stored in
`ssh_hosts`, switched with `ky host use`. What was missing is the word in
Bayram's own request — **hızla**. Reaching another machine meant opening a
window, finding the row, selecting it and closing the window, which is the
cost of a configuration screen, not of a switch.

This is the data layer behind the menu. Qt-free, so `ky host` and the window
read exactly the same list in exactly the same order.

Two things it is built around:

* ⚠️ **Opening the menu must never wait for the network.** An unreachable
  server takes `ConnectTimeout` seconds to say so, and probing four of them
  while the menu is opening is twenty seconds of a frozen window. Every dot
  comes from a cache; the probe happens afterwards, in the background, and
  the cache says how old its answer is.
* ⚠️ **Which machine you are on is never left to memory.** Running a
  command on the wrong host is the classic mistake of this whole business,
  and the way it happens is that nothing on screen disagrees with what you
  assumed. So the profile is in the status bar, and a remote one is
  coloured.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import hosts
from ..utils.config import config

#: How long a reachability answer is worth showing. Long enough that
#: flipping between two machines does not re-probe either, short enough
#: that a server you just brought up is not called dead for the afternoon.
FRESH_FOR = 120.0

#: Ctrl+1 … Ctrl+9. Ten or more profiles is a list, not a shortcut row.
MAX_SLOTS = 9

UP, DOWN, UNKNOWN = "up", "down", "unknown"

#: ● for a machine that answered, ○ for one that did not, · for one we
#: have not asked yet. Three glyphs rather than colour alone, because the
#: difference between "down" and "not asked" matters and colour-blind eyes
#: and a grey theme both lose it.
DOTS = {UP: "●", DOWN: "○", UNKNOWN: "·"}


@dataclass
class Profile:
    """One machine kontainy can work on."""

    name: str                 # "" means this machine
    label: str
    kind: str                 # "local" | "ssh"
    target: str = ""
    source: str = "saved"     # "saved" | "ssh-config" | "local"
    slot: int = 0             # 1..9, or 0 for no shortcut

    @property
    def is_local(self) -> bool:
        return self.kind == "local"

    def host(self):
        return hosts.named_host(self.name) or hosts.LOCAL


def profiles() -> list:
    """Every machine, this one first, in a stable order.

    Stable matters more than it sounds: the Ctrl+1..9 slots come from this
    order, and a list that reshuffles when a server goes down would move
    the shortcuts under the user's fingers. Saved servers keep the order
    they were added; `~/.ssh/config` aliases come after them, and only the
    ones not already saved, so a server does not appear twice under two
    names.
    """
    found = [Profile(name="", label="This machine", kind="local",
                     source="local", slot=1)]
    seen = set()
    for entry in hosts.remote_hosts():
        name = str(entry.get("name") or entry.get("target") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        found.append(Profile(name=name, label=name, kind="ssh",
                             target=str(entry.get("target") or ""),
                             source="saved"))
    for alias in hosts.ssh_config_hosts():
        if alias in seen:
            continue
        seen.add(alias)
        found.append(Profile(name=alias, label=alias, kind="ssh",
                             target=alias, source="ssh-config"))
    for position, profile in enumerate(found):
        profile.slot = position + 1 if position < MAX_SLOTS else 0
    return found


def active_name() -> str:
    return (config().get("active_host") or "").strip()


def active() -> Profile:
    name = active_name()
    for profile in profiles():
        if profile.name == name:
            return profile
    # The active host was removed, or is an ssh_config alias that has since
    # gone. Saying "this machine" would be a lie; the name is kept so the
    # status bar can show something wrong rather than something false.
    if name:
        return Profile(name=name, label=name, kind="ssh", target=name,
                       source="missing")
    return profiles()[0]


# --- reachability, cached ---------------------------------------------------------
def _cache() -> dict:
    found = config().get("host_reach") or {}
    return found if isinstance(found, dict) else {}


def state_of(name: str) -> tuple:
    """(state, age_seconds, reason) from the cache. Never touches the network."""
    if not name:
        return UP, 0.0, ""                   # this machine is always here
    entry = _cache().get(name)
    if not isinstance(entry, dict):
        return UNKNOWN, 0.0, ""
    age = max(0.0, time.time() - float(entry.get("at") or 0))
    state = str(entry.get("state") or UNKNOWN)
    if state not in (UP, DOWN):
        state = UNKNOWN
    return state, age, str(entry.get("reason") or "")


def is_stale(name: str) -> bool:
    state, age, _ = state_of(name)
    return state == UNKNOWN or age > FRESH_FOR


def remember_state(name: str, ok: bool, reason: str = "") -> None:
    if not name:
        return
    found = dict(_cache())
    found[name] = {"state": UP if ok else DOWN, "at": time.time(),
                   "reason": reason}
    config().set("host_reach", found)
    config().save()


def probe(name: str) -> tuple:
    """Ask one machine whether it answers, and cache what it said.

    ⚠️ This blocks for as long as ssh takes to give up, so it belongs in a
    worker — never on the path that opens a menu.
    """
    host = hosts.named_host(name)
    if host is None:
        remember_state(name, False, "kontainy no longer knows this server")
        return False, "kontainy no longer knows this server"
    ok, reason = host.reach()
    remember_state(name, ok, reason)
    return ok, reason


def probe_stale(names=None) -> dict:
    """Refresh the ones whose answer has gone stale. For a worker."""
    found = {}
    for profile in profiles():
        if profile.is_local:
            continue
        if names is not None and profile.name not in names:
            continue
        if not is_stale(profile.name):
            continue
        ok, reason = probe(profile.name)
        found[profile.name] = (ok, reason)
    return found


def dot(name: str) -> str:
    return DOTS[state_of(name)[0]]


def describe(profile: Profile) -> str:
    """One line for a tooltip: where it is, and what we last saw."""
    if profile.is_local:
        return "Everything runs here, with no ssh in between."
    state, age, reason = state_of(profile.name)
    where = f"ssh {profile.target}" if profile.target else "ssh"
    if state == UNKNOWN:
        return f"{where}\nNot checked yet."
    when = ("just now" if age < 60 else
            f"{int(age // 60)} min ago" if age < 3600 else
            f"{int(age // 3600)} h ago")
    if state == UP:
        return f"{where}\nAnswered {when}."
    return f"{where}\nDid not answer {when}.\n{reason}".rstrip()


# --- what each profile was last doing ---------------------------------------------
def _memory() -> dict:
    found = config().get("host_memory") or {}
    return found if isinstance(found, dict) else {}


def remember_page(name: str, page: str) -> None:
    """Where this profile was last looking.

    So switching back to a server lands where you left it rather than on
    the Overview — the same reason an editor reopens the file you were in.
    """
    if not page:
        return
    found = dict(_memory())
    entry = dict(found.get(name) or {})
    entry["page"] = page
    found[name] = entry
    config().set("host_memory", found)
    config().save()


def remembered_page(name: str) -> str:
    entry = _memory().get(name)
    return str(entry.get("page") or "") if isinstance(entry, dict) else ""


def switch(name: str) -> Profile:
    """Make this the machine kontainy works on."""
    config().set("active_host", name)
    config().save()
    return active()


__all__ = ["Profile", "FRESH_FOR", "MAX_SLOTS", "UP", "DOWN", "UNKNOWN",
           "DOTS", "profiles", "active", "active_name", "state_of",
           "is_stale", "remember_state", "probe", "probe_stale", "dot",
           "describe", "remember_page", "remembered_page", "switch"]
