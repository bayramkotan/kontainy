"""kontainy — everything the window can ask for, as plain data

The window is a page; it calls these methods by name and gets JSON back. No
Qt and no HTML here, so every one of them can be tested, and used from
somewhere else, without a window.

A thing (container, pod, machine) is named by its id: "docker|default|web".
Names coming from the page are looked up in what the engine listed; they are
never pasted into a command line, and nothing here runs a shell.
"""

from __future__ import annotations

import functools
import json
import re
import shlex
import threading
import time

from . import edit, inventory, quickstart, topology
from .plainerror import plain
from .providers import PROVIDERS, by_id
from .providers.base import Target, summarise_error, verb_of
from .providers.containers import connection_args

CONTAINERS = ("docker", "podman")
NAMES = {"libvirt": "KVM"}
WORDS = {"docker": "Containers", "podman": "Containers",
         "kubernetes": "Pods", "libvirt": "Machines", "hyperv": "Machines",
         "vmware": "Machines", "incus": "Instances", "lxd": "Instances"}
#: What "on" and "off" are called by each tool.
ON, OFF = ("start",), ("stop", "shut-down")
UP = ("running", "poweredon", "up", "active")


class Sorry(Exception):
    """Something to say to the person, as it stands."""


def _name(row: dict, provider) -> str:
    value = row.get(provider.object_key) or row.get("name") or \
        row.get("Names") or ""
    return str(value).split(",")[0].strip()


def _size(count) -> str:
    try:
        count = float(count)
    except (TypeError, ValueError):
        return ""
    if not count > 0:
        return ""
    return topology.size(int(count)) if count >= 2 ** 20 else "under 1 MB"


def alone(method):
    """One change at a time on one thing: a second waits for the first.

    Two of them at once would rename the container under each other.
    """
    @functools.wraps(method)
    def held(self, thing, *args):
        with self._lock:
            lock = self._held.setdefault(thing, threading.RLock())
        with lock:
            return method(self, thing, *args)
    return held


class Desk:
    def __init__(self):
        self._held = {}
        self._lock = threading.Lock()
        self._memory = {}               # (engine, target) -> {name: bytes}
        self._measuring = set()
        self._graphs = {}

    # --- finding things --------------------------------------------------------
    def _provider(self, engine: str):
        provider = by_id(engine)
        if provider is None:
            raise Sorry("There is no such platform.")
        return provider

    def _targets(self, provider) -> list:
        return provider.targets()

    def _where(self, thing: str) -> tuple:
        engine, target, name = thing.split("|", 2)
        provider = self._provider(engine)
        found = next((t for t in self._targets(provider)
                      if t.name == target), None)
        if found is None:
            raise Sorry("That connection is no longer there.")
        return provider, found, name

    def _engine(self, thing: str) -> tuple:
        provider, target, name = self._where(thing)
        if provider.id not in CONTAINERS:
            raise Sorry("Only Docker and Podman containers can be changed "
                        "here so far.")
        return edit.Engine(provider, target), name

    def _row(self, provider, target, name: str) -> dict:
        listing = provider.objects(target)
        if listing.error:
            raise Sorry(plain(listing.error))
        for row in listing.rows:
            if _name(row, provider) == name:
                return row
        raise Sorry("It is no longer there.")

    # --- the list --------------------------------------------------------------
    def start(self) -> dict:
        from .constants import APP_VERSION
        return {"version": APP_VERSION, "engines": [
            {"id": p.id, "name": NAMES.get(p.id, p.name),
             "word": WORDS[p.id], "here": p.available()}
            for p in PROVIDERS if p.shown_here()],
            "knobs": {e: self.knobs(e) for e in CONTAINERS}}

    def knobs(self, engine: str) -> list:
        return [{"key": k.key, "group": k.group, "title": k.title,
                 "kind": k.kind, "hint": k.hint, "flag": k.flag,
                 "choices": list(k.choices), "danger": k.danger,
                 "joiner": k.joiner, "left": k.left, "right": k.right}
                for k in edit.KNOBS if engine in k.engines]

    def things(self, engine: str) -> dict:
        """Everything on one platform, with why it cannot be read if so."""
        provider = self._provider(engine)
        out = {"engine": engine, "here": provider.available(), "things": [],
               "problems": [], "start": False, "places": []}
        if not out["here"]:
            return out
        if engine in CONTAINERS:
            self._containers(provider, out)
        else:
            self._others(provider, out)
        answered = len(out["places"]) - len(out["problems"])
        if out["problems"] and answered <= 0:
            out["start"] = provider.start_engine() is not None
        return out

    def _containers(self, provider, out: dict) -> None:
        graph = topology.collect((provider.id,))
        with self._lock:
            self._graphs[provider.id] = graph
        out["places"] = [w.partition(" · ")[2] for w in graph.answered] + \
            [w.partition(" · ")[2] for w, _ in graph.problems]
        out["problems"] = [{"place": where.partition(" · ")[2],
                            "say": plain(text), "raw": text}
                           for where, text in graph.problems]
        earlier = {}
        for key, node in graph.nodes.items():
            kept = edit.KEPT.match(node.name)
            if kept and (key[0], key[1], kept[1]) in graph.nodes:
                earlier.setdefault((key[0], key[1], kept[1]), []).append(
                    node.name)
        hidden = {(k[0], k[1], n) for k, names in earlier.items()
                  for n in names}
        for target in sorted({k[1] for k in graph.nodes}):
            self._measure(provider, target)
        for key, node in graph.nodes.items():
            if key in hidden:
                continue
            memory = self._memory.get(key[:2], {}).get(node.name)
            up, bad = node.state == topology.RUNNING, \
                node.state == topology.FAILED
            word = "Running" if up else "Stopped"
            if up and node.unhealthy:
                word, bad = "Its health check is failing", True
            elif bad:
                word = topology.reason(node)
            fix = bad and node.out_of_memory and \
                topology.next_limit(node) or 0
            out["things"].append({
                "id": "|".join(key), "name": node.name, "place": key[1],
                "group": node.project or "", "on": up,
                "state": "bad" if bad else "run" if up else "off",
                "say": word, "memory": _size(memory) if up else "",
                "image": node.image, "since": node.status,
                "switch": True, "fix": topology.size(fix) if fix else "",
                "open": [p for p, inside in node.ports if self._web(inside)],
                "earlier": sorted(earlier.get(key, []), reverse=True)})

    @staticmethod
    def _web(inside: str) -> bool:
        port, _, proto = inside.partition("/")
        return port.isdigit() and proto in ("", "tcp") \
            and int(port) not in quickstart.NOT_WEB

    def _others(self, provider, out: dict) -> None:
        targets = self._targets(provider)
        chosen = [t for t in targets if t.active] or targets[:1] or [None]
        out["places"] = [t.name if t else "" for t in chosen]
        for target in chosen:
            listing = provider.objects(target)
            if listing.error:
                out["problems"].append({
                    "place": target.name if target else "",
                    "say": summarise_error(listing.error).replace(
                        "installed, ", "").capitalize() + ".",
                    "raw": listing.error})
                continue
            for row in listing.rows:
                name = _name(row, provider)
                word = str(row.get("state") or row.get("status")
                           or row.get("phase") or row.get("State") or "")
                verbs = [verb_of(a.label) for a in
                         provider.object_actions(target, row)]
                up = word.casefold().replace(" ", "").startswith(UP)
                bad = word.casefold() in ("failed", "crashed", "error",
                                          "unknown", "crashloopbackoff")
                out["things"].append({
                    "id": f"{provider.id}|{target.name if target else ''}|"
                          f"{name}", "name": name,
                    "place": target.name if target else "",
                    "group": str(row.get("namespace") or ""), "on": up,
                    "state": "bad" if bad else "run" if up else "off",
                    "say": word.capitalize() or "Unknown", "memory": "",
                    "image": str(row.get("image") or row.get("os") or ""),
                    "since": "", "open": [], "fix": "", "earlier": [],
                    "switch": any(v in verbs for v in ON + OFF)})

    def _measure(self, provider, target: str) -> None:
        """Memory in use, asked for beside the list so it never waits.

        `docker stats` takes two seconds; the list takes a tenth of one.
        """
        key = (provider.id, target)
        with self._lock:
            if key in self._measuring:
                return
            self._measuring.add(key)

        def work():
            from . import stats
            try:
                where = next((t for t in provider.targets()
                              if t.name == target), None)
                found, _error = stats.read(provider, where, provider.id)
                self._memory[key] = {n: e.get("mem") for n, e in
                                     (found or {}).items()}
            except Exception:                                 # noqa: BLE001
                pass
            finally:
                time.sleep(4)
                self._measuring.discard(key)
        threading.Thread(target=work, daemon=True).start()

    # --- one container ---------------------------------------------------------
    def detail(self, thing: str) -> dict:
        provider, target, name = self._where(thing)
        if provider.id not in CONTAINERS:
            return self._plain_detail(provider, target, name)
        engine = edit.Engine(provider, target)
        made = engine.made(name)
        ok, text = engine.ask(["network", "ls", "--format", "{{.Name}}"])
        return {"id": thing, "values": made.values, "image": made.image,
                "refuse": made.refuse, "note": made.note, "lost": made.lost,
                "networks": [n for n in text.split() if n != "none"]
                if ok else []}

    def _plain_detail(self, provider, target, name: str) -> dict:
        row = self._row(provider, target, name)
        titles = {}
        listing = provider.objects(target)
        for column in listing.columns:
            titles[column.key] = column.title
        return {"id": f"{provider.id}|{target.name}|{name}",
                "facts": [[titles.get(k, k), str(v)] for k, v in row.items()
                          if v not in ("", None) and k in titles],
                "actions": [{"verb": verb_of(a.label), "label": a.label,
                             "why": a.explanation, "command": a.display(),
                             "danger": a.destructive}
                            for a in provider.object_actions(target, row)
                            if a.command or a.func]}

    @alone
    def do(self, thing: str, verb: str) -> dict:
        """One of the provider's own actions, by the name it was shown as."""
        provider, target, name = self._where(thing)
        row = self._row(provider, target, name)
        for action in provider.object_actions(target, row):
            if verb_of(action.label) == verb:
                action = provider.prepare(action)
                result = action.execute()
                if not result.ok:
                    raise Sorry(plain(result.output))
                return {"command": action.display(),
                        "output": result.stdout or ""}
        raise Sorry("That cannot be done to it right now.")

    @alone
    def switch(self, thing: str, on: bool) -> dict:
        """On or off, whatever the tool calls it, and whether it lasted."""
        provider, target, name = self._where(thing)
        if provider.id in CONTAINERS:
            engine = edit.Engine(provider, target)
            argv = ["start" if on else "stop", name]
            result = engine.do(argv)
            if not result.ok:
                raise Sorry(plain(result.output))
            if on:
                said = edit._still_up(engine, name, 1.5, time.sleep)
                if said:
                    raise Sorry(f"{name} started and stopped again. It said: "
                                f"{said.splitlines()[-1][:300]}")
            return {"command": shlex.join(engine.base + argv)}
        row = self._row(provider, target, name)
        verbs = [verb_of(a.label)
                 for a in provider.object_actions(target, row)]
        for verb in ON if on else OFF:
            if verb in verbs:
                return self.do(thing, verb)
        raise Sorry("It cannot be turned on or off from here.")

    @alone
    def restart(self, thing: str) -> dict:
        engine, name = self._engine(thing)
        result = engine.do(["restart", name])
        if not result.ok:
            raise Sorry(plain(result.output))
        return {"command": shlex.join(engine.base + ["restart", name])}

    def many(self, things: list, on: bool) -> dict:
        """A whole project, what others need first (or last, for stopping)."""
        keys = [tuple(t.split("|", 2)) for t in things]
        graph = self._graphs.get(keys[0][0]) if keys else None
        if graph and all(k in graph.nodes for k in keys):
            keys = topology.together(graph, keys, "start" if on else "stop")
        done, failed = [], []
        for key in keys:
            try:
                provider, target, name = self._where("|".join(key))
                if provider.id in CONTAINERS:
                    engine = edit.Engine(provider, target)
                    result = engine.do(["start" if on else "stop", name])
                    if not result.ok:
                        raise Sorry(plain(result.output))
                else:
                    self.switch("|".join(key), on)
                done.append("|".join(key))
            except (Sorry, edit.Refused) as exc:
                failed.append(f"{key[2]}: {exc}")
        if failed and not done:
            raise Sorry(failed[0])
        return {"done": done, "failed": failed}

    # --- changing one ----------------------------------------------------------
    def preview(self, thing: str, old: dict, new: dict) -> dict:
        """What saving would do, said before anything is done."""
        engine, name = self._engine(thing)
        keys = edit.changed(old, new)
        live = edit.is_live(engine.id, old, new)
        if live:
            argv = edit.update_argv(engine.id, name, old, new)
        else:
            changed = edit.blank()
            for key in keys:
                changed[key] = new[key]
            given, after = edit.flags(engine.id, changed)
            argv = ["run", "-d", "--name", name] + given + ["…"] + after
        wrong = edit.problems(new) if keys else []
        return {"count": len(keys), "live": live, "keys": keys,
                "command": shlex.join([engine.provider.binary] + argv)
                .replace("'…'", "…"), "wrong": wrong[0] if wrong else ""}

    @alone
    def save(self, thing: str, new: dict) -> dict:
        engine, name = self._engine(thing)
        try:
            return edit.save(engine, name, new)
        except edit.Refused as exc:
            text = str(exc)
            raise Sorry(text if text.startswith((
                "With these", "It ", "systemd", "“", "The ", "Port"))
                else plain(text)) from exc

    @alone
    def fix_memory(self, thing: str) -> dict:
        """It ran out: twice the limit, and start it."""
        engine, name = self._engine(thing)
        values = engine.made(name).values
        limit = edit.bytes_of(values["memory"])
        if not limit:
            raise Sorry("It has no memory limit to raise.")
        new = json.loads(json.dumps(values))
        new["memory"] = edit.amount(limit * 2)
        new["memswap"] = ""
        engine.must(edit.update_argv(engine.id, name, values, new))
        self.switch(thing, True)
        return {"memory": topology.size(limit * 2)}

    @alone
    def go_back(self, thing: str, earlier: str) -> dict:
        engine, name = self._engine(thing)
        edit.go_back(engine, name, earlier)
        return {}

    @alone
    def forget(self, thing: str, earlier: list) -> dict:
        engine, _name_ = self._engine(thing)
        for one in earlier:
            edit.forget(engine, one)
        return {}

    @alone
    def duplicate(self, thing: str) -> dict:
        engine, name = self._engine(thing)
        seen = quickstart.look(engine.provider, engine.target)
        made = edit.duplicate(
            engine, name, seen.names,
            lambda port: quickstart.free_port(port, seen)[0])
        return {"id": "|".join((engine.id, engine.target.name, made)),
                "name": made}

    @alone
    def rename(self, thing: str, name: str) -> dict:
        engine, old = self._engine(thing)
        if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$", name):
            raise Sorry("A name can hold letters, digits, dots, dashes and "
                        "underscores.")
        result = engine.do(["rename", old, name])
        if not result.ok:
            raise Sorry(plain(result.output))
        return {"id": "|".join((engine.id, engine.target.name, name))}

    @alone
    def remove(self, thing: str) -> dict:
        engine, name = self._engine(thing)
        result = engine.do(["rm", "-f", name])
        if not result.ok:
            raise Sorry(plain(result.output))
        return {"command": shlex.join(engine.base + ["rm", "-f", name])}

    # --- looking inside --------------------------------------------------------
    def logs(self, thing: str, lines: int = 400) -> dict:
        provider, target, name = self._where(thing)
        if provider.id in CONTAINERS:
            engine = edit.Engine(provider, target)
            from .elevate import run
            result = run(engine._wrap(["logs", "--tail", str(int(lines)),
                                       "--timestamps", name]),
                         timeout=15.0, record=False)
            text = f"{result.stdout or ''}{result.stderr or ''}"
            rows = sorted(line for line in text.splitlines() if line.strip()) \
                if result.stdout and result.stderr else text.splitlines()
            return {"lines": rows[-int(lines):]}
        row = self._row(provider, target, name)
        for action in provider.object_actions(target, row):
            if verb_of(action.label) == "logs":
                result = provider.prepare(action).execute()
                return {"lines": (result.output or "").splitlines()}
        raise Sorry("This one keeps no log kontainy can read.")

    def terminal(self, thing: str) -> dict:
        """A terminal window, inside the container."""
        from .terminal import open_inside
        engine, name = self._engine(thing)
        shells = ("command -v bash >/dev/null 2>&1 && exec bash || exec sh")
        try:
            open_inside(engine._wrap(["exec", "-it", name, "sh", "-c",
                                      shells]))
        except (RuntimeError, OSError) as exc:
            raise Sorry(str(exc)) from exc
        return {}

    def start_engine(self, engine: str) -> dict:
        provider = self._provider(engine)
        action = provider.start_engine()
        if action is None:
            raise Sorry("kontainy does not know how to start it here.")
        result = provider.prepare(action).execute()
        if not result.ok:
            raise Sorry(plain(result.output or result.skipped))
        time.sleep(1.5)
        return {"command": action.display()}

    # --- images, volumes, networks ---------------------------------------------
    def store(self, engine: str, kind: str) -> dict:
        rows, problems = [], []
        for source in inventory.sources((engine,)):
            source.containers = inventory.containers_on(source)
            reader = {"images": inventory.images_on,
                      "volumes": inventory.volumes_on,
                      "networks": self._networks_on}[kind]
            found, error = reader(source)
            if error:
                problems.append(plain(error))
                continue
            for row in found:
                name = row.get("reference") or row.get("name") or ""
                rows.append({
                    "name": name, "place": source.name,
                    "about": ", ".join(x for x in (
                        row.get("size"), row.get("about"),
                        row.get("created")) if x),
                    "used": row.get("used_by") or [],
                    "fixed": bool(row.get("fixed")),
                    "known": source.usage_known})
        return {"rows": rows, "problems": problems}

    def _networks_on(self, source) -> tuple:
        provider, target = source.provider, source.target
        base = [provider.binary] + connection_args(provider, target)
        ok, text = provider._cli(base + ["network", "ls", "--format",
                                         "{{.Name}}"])
        if not ok:
            return [], text
        names = text.split()
        ok, text = provider._cli(base + ["network", "inspect"] + names)
        try:
            found = json.loads(text) if ok else []
        except ValueError:
            found = []
        info = {str(n.get("Name") or n.get("name")): n for n in found}
        users = {}
        graph = self._graphs.get(provider.id)
        for key, node in (graph.nodes.items() if graph else ()):
            if key[1] == target.name:
                for net in node.networks:
                    users.setdefault(net, []).append(node.name)
        rows = []
        for name in names:
            net = info.get(name) or {}
            config = ((net.get("IPAM") or {}).get("Config") or []) \
                + (net.get("subnets") or [])
            rows.append({
                "name": name, "used_by": users.get(name, []),
                "about": ", ".join([str(net.get("Driver")
                                        or net.get("driver") or "")]
                                   + [str(c.get("Subnet") or c.get("subnet"))
                                      for c in config if c]).strip(", "),
                "fixed": name in ("bridge", "host", "none", "podman")})
        return rows, ""

    def store_remove(self, engine: str, kind: str, items: list) -> dict:
        """Remove by name. The engine itself refuses what is in use."""
        words = {"images": ["rmi"], "volumes": ["volume", "rm"],
                 "networks": ["network", "rm"]}[kind]
        done, failed = [], []
        for item in items:
            _provider, target, name = self._where(
                f"{engine}|{item['place']}|{item['name']}")
            result = edit.Engine(self._provider(engine), target).do(
                words + [name], note=f"remove-{kind}")
            (done if result.ok else failed).append(
                name if result.ok else f"{name}: {plain(result.output)}")
        if failed and not done:
            raise Sorry(failed[0])
        return {"done": done, "failed": failed}

    def store_add(self, engine: str, place: str, kind: str,
                  name: str) -> dict:
        _provider, target, _ = self._where(f"{engine}|{place}|x")
        words = {"volumes": ["volume", "create"],
                 "networks": ["network", "create"],
                 "images": ["pull"]}[kind]
        if not re.match(r"^[a-zA-Z0-9][\w./:@-]*$", name):
            raise Sorry("Use letters, digits, dots, dashes and underscores.")
        if kind == "images":
            name = quickstart.full_reference(name, engine)
        result = edit.Engine(self._provider(engine), target).do(
            words + [name], timeout=3600.0)
        if not result.ok:
            raise Sorry(plain(result.output))
        return {"name": name}

    # --- the engine's own settings ---------------------------------------------
    def engine_settings(self, engine: str) -> dict:
        from . import catalog
        from .readers import CHAINS, StateReader
        reader, rows = StateReader(), []
        for s in catalog.ALL_SETTINGS:
            if s.engine != engine or s.file not in CHAINS:
                continue
            state = reader.state(s)
            value = state.declared if state.has_declared else None
            rows.append({
                "key": s.key, "title": s.title, "hint": s.desc,
                "warn": s.gotcha or "", "group":
                    catalog.SURFACE_TITLES.get(s.surface, s.surface),
                "kind": {"bool": "switch3", "choice": "choice"}.get(
                    s.vtype, "text"), "vtype": s.vtype,
                "choices": [str(c) for c in s.choices or []],
                "default": "" if s.default is None else
                    self._written(s.default),
                "value": None if value is None else self._written(value),
                "danger": s.danger >= 2, "restart": bool(s.restart),
                "root": self._layer(reader, s)[1],
                "file": str(self._layer(reader, s)[0] or "")})
        return {"rows": rows}

    @staticmethod
    def _written(value) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (list, dict)):
            if isinstance(value, list) and all(
                    isinstance(v, (str, int)) for v in value):
                return ", ".join(str(v) for v in value)
            return json.dumps(value, ensure_ascii=False)
        return str(value)

    @staticmethod
    def _layer(reader, setting) -> tuple:
        """(path, needs root) of the file a change goes to."""
        layer = reader.writable_layer(setting.file)
        if layer is not None:
            return layer.path, False
        layers = reader.chain(setting.file)
        if layers and str(layers[-1].path).endswith(".json"):
            return layers[-1].path, True
        return None, True

    def engine_save(self, engine: str, changes: dict,
                    restart: bool = False) -> dict:
        """Write several settings. {key: text, or None to take it out}."""
        from . import catalog, rootwrite, writers
        from .readers import StateReader
        from .writers import WriteRefused
        reader, rooted, wrote = StateReader(), {}, []
        known = {s.key: s for s in catalog.ALL_SETTINGS
                 if s.engine == engine}
        try:
            for key, text in changes.items():
                setting = known[key]
                path, root = self._layer(reader, setting)
                if path is None:
                    raise Sorry(f"{setting.title} is in a file kontainy "
                                f"cannot change.")
                if root:
                    rooted.setdefault(str(path), []).append((setting, text))
                    continue
                layer = reader.writable_layer(setting.file)
                if text is None:
                    if str(path).endswith(".json"):
                        writers.delete_json_key(path, key)
                    else:
                        writers.comment_out_toml_key(path, key)
                else:
                    writers.write_setting(setting, layer, text)
                wrote.append(str(path))
            for path, group in rooted.items():
                made = rootwrite.plan_many(group, path)
                ok, said = rootwrite.apply_once(
                    made, "docker" if restart and engine == "docker" else "")
                if not ok:
                    raise Sorry(said or "It was not saved.")
                wrote.append(path)
        except WriteRefused as exc:
            raise Sorry(str(exc)) from exc
        except ValueError as exc:
            raise Sorry(f"That is not a value it can take: {exc}") from exc
        return {"files": sorted(set(wrote))}

    # --- something new ---------------------------------------------------------
    def shop(self) -> dict:
        """What can be run, and where."""
        places = []
        for engine in CONTAINERS:
            provider = by_id(engine)
            if provider is None or not provider.shown_here() \
                    or not provider.available():
                continue
            for target in provider.targets():
                ok, _ = provider._cli([provider.binary] + connection_args(
                    provider, target) + ["ps", "-q"], timeout=6.0)
                if ok:
                    places.append({"engine": engine, "place": target.name,
                                   "name": provider.name + (
                                       "" if len(provider.targets()) == 1
                                       else f", {target.name}")})
        return {"places": places, "ready": [
            {"id": t.id, "name": t.name, "image": t.image,
             "about": t.description.split(". ")[0].rstrip(".")}
            for t in quickstart.offered()]}

    def form(self, engine: str, place: str, kind: str, value: str) -> dict:
        from . import imageinfo
        provider, target, _ = self._where(f"{engine}|{place}|x")
        seen = quickstart.look(provider, target)
        if kind == "ready":
            made = quickstart.from_template(
                quickstart.tpl.by_id(value), seen)
        else:
            made = quickstart.from_image(
                imageinfo.read_facts(provider, target, value), seen)
        made = quickstart.settle_volumes(
            made, seen, lambda name: quickstart.volume_users(
                provider, target, name))
        return {"form": _form_out(made), "local": seen.local,
                "words": quickstart.SECRET_WORDS}

    def form_check(self, engine: str, place: str, form: dict) -> dict:
        provider, target, _ = self._where(f"{engine}|{place}|x")
        found = quickstart.problems(_form_in(form),
                                    quickstart.look(provider, target))
        return {"wrong": found[0] if found else ""}

    def form_start(self, engine: str, place: str, form: dict,
                   emit=lambda *_: None) -> dict:
        """Create and start it, telling `emit` how far it has come."""
        from .elevate import run_streaming
        provider, target, _ = self._where(f"{engine}|{place}|x")
        made = _form_in(form)
        seen = quickstart.look(provider, target)
        wrong = quickstart.problems(made, seen)
        if wrong:
            raise Sorry(wrong[0])
        argv = quickstart.argv(made, provider, target,
                               [i["reference"] for i in seen.images])
        progress = quickstart.Progress()

        def line(text):
            emit({"say": progress.feed(text), "share": progress.share})
        result = run_streaming(argv, line, note="create-container",
                               timeout=3600.0)
        if not result.ok:
            quickstart.clear_leftover(provider, target, made.name, seen.names)
            raise Sorry(plain(result.output))
        emit({"say": "Making sure it stays up", "share": 1})
        up, said = quickstart.stayed_up(provider, target, made.name)
        return {"id": "|".join((engine, place, made.name)), "up": up,
                "said": said, "local": seen.local,
                "open": [p.host for p in made.ports if p.web],
                "reach": [p.host for p in made.ports if not p.web]}


def _form_out(form) -> dict:
    from dataclasses import asdict
    return asdict(form)


def _form_in(data: dict):
    q = quickstart
    data = dict(data)
    data["ports"] = [q.Port(**{k: p[k] for k in ("inside", "host", "proto")})
                     for p in data["ports"]]
    data["folders"] = [q.Folder(**f) for f in data["folders"]]
    data["volumes"] = [q.Volume(**v) for v in data["volumes"]]
    return q.Form(**data)


#: What the page may call. Anything else is refused.
CALLS = ("start", "things", "detail", "do", "switch", "restart", "many",
         "preview", "save", "fix_memory", "go_back", "forget", "duplicate",
         "rename", "remove", "logs", "terminal", "start_engine", "store",
         "store_remove", "store_add", "engine_settings", "engine_save",
         "shop", "form", "form_check", "form_start")

__all__ = ["Desk", "Sorry", "CALLS", "Target"]
