"""kontainy — a new container, asked for in plain words

The full dialog has seven tabs because a container has that many settings.
Somebody who wants a database needs to answer about three of them, and
kontainy can work out the rest: a free port, a name nobody has, a password
nobody else knows, a place for the data to live.

This file holds those answers and turns them into the command. No Qt here:
gui/dialogs/quick_create.py draws the form and runs what comes out.

⚠️ No --cap-drop and no --security-opt. The full dialog used to start with
every capability dropped, and nginx, redis and most other images that begin
as root and change user could not start at all. The engine's own default is
what the image was written for.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import string
import time
from dataclasses import dataclass, field

from . import imageinfo, templates as tpl

#: Ports that speak something a browser does not.
NOT_WEB = {21, 22, 25, 53, 110, 143, 389, 465, 587, 1433, 1521, 1883, 3306,
           5432, 5672, 6379, 6443, 9042, 9092, 11211, 27017}
MEMORY = ["", "256m", "512m", "1g", "2g", "4g", "8g"]
SECRET_WORDS = {
    "POSTGRES_PASSWORD": "Password for the postgres user",
    "MARIADB_ROOT_PASSWORD": "Password for the root user",
    "MONGO_INITDB_ROOT_PASSWORD": "Password for the root user",
    "MINIO_ROOT_PASSWORD": "Password for minioadmin",
    "GF_SECURITY_ADMIN_PASSWORD": "Password for admin",
    "FTLCONF_webserver_api_password": "Password for the web page",
    "ADMIN_TOKEN": "Token for the admin page",
    "PASSWORD": "Password",
}


@dataclass
class Seen:
    """What the target already has, so that no answer collides with it."""

    images: list = field(default_factory=list)
    names: list = field(default_factory=list)
    ports: dict = field(default_factory=dict)        # "8080" -> who has it
    volumes: list = field(default_factory=list)
    local: bool = True
    trouble: str = ""


@dataclass
class Port:
    inside: str                      # "80"
    host: str                        # "8080"
    proto: str = "tcp"
    why: str = ""                    # said when it is not the usual number

    @property
    def web(self) -> bool:
        return (self.proto == "tcp" and self.inside.isdigit()
                and int(self.inside) not in NOT_WEB)


@dataclass
class Folder:
    inside: str
    options: str = ""                # ":ro,Z", as the template had it
    path: str = ""                   # chosen by the user; empty = not used


@dataclass
class Volume:
    name: str
    inside: str
    found: bool = False              # it was here before, with data in it


@dataclass
class Form:
    """Everything the short form asks, already answered."""

    image: str
    title: str
    about: str = ""
    name: str = ""
    ports: list = field(default_factory=list)
    secrets: dict = field(default_factory=dict)
    env: list = field(default_factory=list)          # ["KEY=value"]
    folders: list = field(default_factory=list)
    volumes: list = field(default_factory=list)
    keep: bool = True
    reboot: bool = True
    memory: str = ""
    command: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    template: str = ""
    known: bool = True               # False: nothing says which ports it has


# --- reading the target --------------------------------------------------------
def _row_ports(row: dict) -> list:
    """Host ports of one `ps` row. Docker writes a sentence, Podman a list."""
    value = row.get("Ports") or ""
    if isinstance(value, list):
        return [str(p.get("host_port") or p.get("hostPort") or "")
                for p in value if isinstance(p, dict)]
    found = []
    for first, last in re.findall(r":(\d+)(?:-(\d+))?->", str(value)):
        found += [str(n) for n in range(int(first), int(last or first) + 1)]
    return found


def is_local(target) -> bool:
    address = getattr(target, "address", "") or ""
    return not address.startswith(("ssh://", "tcp://", "http://", "https://"))


def look(provider, target) -> Seen:
    """Images, names, ports and volumes. Each part fails on its own."""
    seen = Seen(local=is_local(target))
    trouble = []
    try:
        listing = provider.objects(target)
        if listing.error:
            trouble.append(str(listing.error))
        for row in listing.rows or []:
            name = row.get("Names", "")
            name = name[0] if isinstance(name, list) and name else str(name)
            seen.names.append(name)
            for port in _row_ports(row):
                if port:
                    seen.ports[port] = name
    except Exception as exc:                                  # noqa: BLE001
        trouble.append(str(exc))
    for attr, work in (("images", imageinfo.local_images),
                       ("volumes", imageinfo.volumes)):
        try:
            setattr(seen, attr, work(provider, target))
        except Exception as exc:                              # noqa: BLE001
            trouble.append(str(exc))
    seen.volumes = [v["name"] for v in seen.volumes]
    seen.trouble = "; ".join(t for t in trouble if t)
    return seen


def answers(port: str) -> bool:
    """Whether something on this computer already listens there."""
    try:
        with socket.create_connection(("127.0.0.1", int(port)), 0.2):
            return True
    except (OSError, ValueError, OverflowError):
        return False


def free_port(wanted: str, seen: Seen, taken=(), listening=answers) -> tuple:
    """(port, why). The wanted one when it is free, else the next that is."""
    def owner(port: str) -> str:
        if port in seen.ports:
            return seen.ports[port] or "another container"
        if port in taken:
            return "this container"
        if seen.local and listening(port):
            return "another program"
        return ""
    holder = owner(wanted)
    if not holder:
        return wanted, ""
    number = int(wanted)
    if number < 1024:
        number += 8000
    for candidate in range(number + (number == int(wanted)), 65536):
        if not owner(str(candidate)):
            return str(candidate), f"{wanted} is in use by {holder}"
    return wanted, f"{wanted} is in use by {holder}"


def new_password(length: int = 20) -> str:
    letters = string.ascii_letters + string.digits
    return "".join(secrets.choice(letters) for _ in range(length))


# --- filling the form ----------------------------------------------------------
def machine_memory() -> int:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, ValueError, OSError):
        return 0


def _bytes(text: str) -> int:
    unit = {"m": 1024 ** 2, "g": 1024 ** 3}.get(text[-1:].lower(), 0)
    return int(text[:-1]) * unit if unit and text[:-1].isdigit() else 0


def offered() -> list:
    """The templates the short form can finish without anyone's help.

    One that needs the engine's own socket hands the container the whole
    engine; that is a decision for the full dialog, not a default.
    """
    return [t for t in tpl.TEMPLATES
            if not any(v.split(":")[0].endswith(".sock") for v in t.volumes)]


def from_template(template, seen: Seen, listening=answers) -> Form:
    name = imageinfo.suggest_name(template.id, seen.names)
    form = Form(image=template.image, title=template.name,
                about=template.description.split(". ")[0].rstrip(".") + ".",
                name=name, template=template.id,
                env=[f"{k}={v}" for k, v in template.env.items()],
                secrets={k: new_password() for k in template.env_required},
                command=list(template.command),
                flags=list(template.extra_flags),
                reboot=template.restart != "no")
    if template.health_cmd:
        form.flags += ["--health-cmd", template.health_cmd,
                       "--health-start-period", template.health_start_period]
    total = machine_memory()
    if template.memory in MEMORY and not (
            total and _bytes(template.memory) > total / 2):
        form.memory = template.memory
    numbers = {}
    for entry in template.ports:
        spec, _, proto = entry.partition("/")
        host, inside = spec.split(":")
        # The same number twice, once for tcp and once for udp, stays the
        # same number: that pair is one service.
        if host in numbers:
            chosen, why = numbers[host]
        else:
            chosen, why = numbers[host] = free_port(
                host, seen, [c for c, _ in numbers.values()], listening)
        form.ports.append(Port(inside, chosen, proto or "tcp", why))
    for entry in template.volumes:
        source, inside, *options = entry.split(":")
        if source.startswith("./"):
            # A single file nobody has written yet: the engine would make an
            # empty FOLDER with its name and the program would not start.
            # Without it the image uses the one it ships.
            last = source.rsplit("/", 1)[-1].removeprefix(".")
            if "." not in last and not last.endswith("file"):
                form.folders.append(Folder(
                    inside, ":" + options[0] if options else ""))
            continue
        # A second database must not open the first one's files.
        volume = source if name == template.id else f"{name}-{source}"
        form.volumes.append(Volume(volume, inside, volume in seen.volumes))
    return form


def full_reference(image: str, engine: str, local: list = ()) -> str:
    """`nginx` -> `docker.io/library/nginx` where the engine would ask.

    Podman asks which registry a short name means, and there is nobody to
    answer it when it is started from a window.
    """
    if engine != "podman" or image in local:
        return image
    first, slash, _rest = image.partition("/")
    if not slash:
        return f"docker.io/library/{image}"
    if "." in first or ":" in first or first == "localhost":
        return image
    return f"docker.io/{image}"


def from_image(facts, seen: Seen, listening=answers) -> Form:
    """An image that is here says which ports and folders it uses."""
    image = facts.reference
    name = imageinfo.suggest_name(image, seen.names)
    form = Form(image=image, title=image.split("/")[-1], name=name,
                known=facts.local)
    for entry in facts.ports:
        inside, _, proto = entry.partition("/")
        wanted = str(int(inside) + 8000) if int(inside) < 1024 else inside
        host, why = free_port(wanted, seen,
                              [p.host for p in form.ports], listening)
        form.ports.append(Port(inside, host, proto or "tcp", why))
    for line in imageinfo.suggest_volumes(facts, name):
        volume, inside = line.split(":", 1)
        form.volumes.append(Volume(volume, inside, volume in seen.volumes))
    return form


# --- checking and building -----------------------------------------------------
_ENV = re.compile(r"^[^=\s]+=")


def problems(form: Form, seen: Seen) -> list:
    """What would certainly go wrong, one sentence each."""
    out = []
    if not form.name:
        out.append("Give it a name.")
    elif not imageinfo.NAME_PATTERN.match(form.name):
        out.append("A name can hold letters, digits, dots, dashes and "
                   "underscores, and starts with a letter or a digit.")
    elif form.name in seen.names:
        out.append(f"There is already a container called {form.name}.")
    used = {}
    for port in form.ports:
        for text in (port.host, port.inside):
            if not text.isdigit() or not 0 < int(text) < 65536:
                out.append(f"“{text}” is not a port. Use a number from 1 to "
                           f"65535.")
                break
        else:
            if port.host in seen.ports:
                out.append(f"Port {port.host} is in use by "
                           f"{seen.ports[port.host] or 'another container'}.")
            elif (port.host, port.proto) in used:
                out.append(f"Port {port.host} is written twice.")
            used[(port.host, port.proto)] = True
    for key, value in form.secrets.items():
        if not value:
            out.append(f"{SECRET_WORDS.get(key, key)} cannot be empty.")
    for line in form.env:
        if not _ENV.match(line):
            out.append(f"“{line}” should look like NAME=value.")
    return out


def argv(form: Form, provider, target, local: list = ()) -> list:
    """The one command that does all of it."""
    from .providers.containers import _conn_args
    out = [provider.binary] + _conn_args(provider, target) + [
        "run", "-d", "--name", form.name]
    if form.reboot:
        out += ["--restart", "unless-stopped"]
    for port in form.ports:
        out += ["-p", f"{port.host}:{port.inside}"
                + ("" if port.proto == "tcp" else f"/{port.proto}")]
    for key, value in form.secrets.items():
        out += ["-e", f"{key}={value}"]
    for line in form.env:
        out += ["-e", line]
    if form.keep:
        for volume in form.volumes:
            out += ["-v", f"{volume.name}:{volume.inside}"]
    for folder in form.folders:
        if folder.path:
            out += ["-v", f"{folder.path}:{folder.inside}{folder.options}"]
    if form.memory:
        out += ["--memory", form.memory]
    out += form.flags
    out.append(full_reference(form.image, provider.id, local))
    return out + form.command


# --- while it runs, and after --------------------------------------------------
_LAYER = re.compile(r"^([0-9a-f]{12}): (.+)$")
_BLOB = re.compile(r"Copying (?:blob|config) (?:sha256:)?([0-9a-f]{8,})(.*)")


class Progress:
    """Reads the engine's own output and says how far it has come."""

    def __init__(self):
        self.layers = {}
        self.text = "Starting"

    def feed(self, line: str) -> str:
        line = line.strip()
        layer, blob = _LAYER.match(line), _BLOB.search(line)
        if layer:
            self.layers[layer[1]] = layer[2].startswith(
                ("Pull complete", "Already exists"))
        elif blob:
            self.layers[blob[1]] = "done" in blob[2] \
                or "exists" in blob[2]
        elif line.startswith(("Status:", "Writing manifest", "Digest:")):
            self.text = "Starting"
            return self.text
        elif not ("Pulling from" in line or "Trying to pull" in line
                  or "Unable to find image" in line):
            return self.text
        done = sum(self.layers.values())
        self.text = "Downloading the image" + (
            f", {done} of {len(self.layers)} parts" if self.layers else "")
        return self.text

    @property
    def share(self) -> float:
        return sum(self.layers.values()) / len(self.layers) \
            if self.layers else 0.0


def state_of(provider, target, name: str) -> dict:
    from .providers.base import cli_text
    from .providers.containers import _conn_args
    ok, text = cli_text([provider.binary] + _conn_args(provider, target)
                        + ["inspect", name], timeout=10.0)
    if not ok:
        return {}
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return {}
    item = (data[0] if data else {}) if isinstance(data, list) else data
    state = dict(item.get("State") or {})
    state["Restarts"] = item.get("RestartCount") or 0
    state["Id"] = item.get("Id") or ""
    return state


def last_words(provider, target, name: str, lines: int = 12) -> str:
    from .elevate import run
    from .providers.containers import _conn_args
    result = run([provider.binary] + _conn_args(provider, target)
                 + ["logs", "--tail", str(lines), name],
                 timeout=10.0, record=False)
    return f"{result.stdout or ''}{result.stderr or ''}".strip()


def stayed_up(provider, target, name: str, wait: float = 3.0,
              sleep=time.sleep) -> tuple:
    """(True, "") when it is still running, else (False, its last words).

    `run -d` succeeds as soon as the process starts. A database without its
    password is gone a second later, and with a restart policy it comes back
    and goes again for ever, which every list shows as "Up 1 second".
    """
    sleep(wait)
    state = state_of(provider, target, name)
    status = str(state.get("Status", "")).lower()
    if status in ("exited", "dead", "restarting", "stopped") \
            or state.get("Restarts"):
        return False, last_words(provider, target, name)
    return True, ""


def clear_leftover(provider, target, name: str, before: list) -> bool:
    """Remove what a failed `run` left behind, and nothing else.

    ⚠️ A port that turns out to be taken stops the START; the container has
    been created by then and keeps the name, so trying again fails on that
    instead. Only one that was not there before and has never run is removed.
    """
    if name in before:
        return False
    state = state_of(provider, target, name)
    if str(state.get("Status", "")).lower() not in ("created", "configured",
                                                    "initialized") \
            or not state.get("Id"):
        return False
    from .elevate import run
    from .providers.containers import _conn_args
    return run([provider.binary] + _conn_args(provider, target)
               + ["rm", state["Id"]], timeout=20.0, record=False).ok


# --- volumes that are already there ---------------------------------------------
def volume_users(provider, target, volume: str) -> list:
    from .providers.base import cli_text
    from .providers.containers import _conn_args
    ok, text = cli_text([provider.binary] + _conn_args(provider, target)
                        + ["ps", "-a", "--filter", f"volume={volume}",
                           "--format", "{{.Names}}"], timeout=10.0)
    return [line.strip() for line in (text or "").splitlines()
            if line.strip()] if ok else []


def settle_volumes(form: Form, seen: Seen, users) -> Form:
    """Give a volume another name when a container is still using it.

    ⚠️ Two databases on one volume destroy it. One nobody uses is the
    opposite case, a container that was removed and is being made again, and
    its data is exactly what the person wants back.
    """
    for volume in form.volumes:
        if not volume.found or not users(volume.name):
            continue
        base, number = f"{form.name}-{volume.name}", 1
        name = base
        while name in seen.volumes:
            number += 1
            name = f"{base}-{number}"
        volume.name, volume.found = name, False
    return form
