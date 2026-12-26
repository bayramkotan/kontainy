"""kontainy — how the containers on this machine hang together.

A list says what exists. It cannot say that `web` stopped answering because
`api`, which it calls, ran out of memory — and that is the question people
open a container tool with. This module reads each container's own
configuration and works out the four things a map needs: which ports are
open on this machine, which container calls which, which network they share,
and where their data is kept.

Qt-free. It ends in plain coordinates, so the layout is tested without a
display and the page only has to draw what it is given.

⚠️ Two rules about what may appear here:

* **A connection is never guessed from a name alone.** One is drawn when
  Compose declares it, or when a container's settings hold an ADDRESS that
  names the other one (`postgres://db:5432`) and they share a network.
  `POSTGRES_USER=web` is not a connection to `web`.
* **An environment value never leaves this module.** They hold passwords.
  They are read for host names, and only the name of the container that was
  found is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ENGINES = ("docker", "podman")

RUNNING, FAILED, STOPPED = "running", "failed", "stopped"

#: Networks that mean "none was chosen". Containers on them cannot reach
#: each other by name, so sharing one is not a relationship.
DEFAULT_NETWORKS = {"bridge", "podman", "host", "none", "default"}

#: Host files mounted for the clock. True of half the images there are, and
#: not data anyone keeps.
_CLOCK = ("/etc/localtime", "/etc/timezone")

_HOST_KEY = re.compile(r"(HOST|HOSTS|HOSTNAME|ADDR|ADDRESS|SERVER|SERVERS|URL"
                       r"|URI|DSN|ENDPOINT|ENDPOINTS|BROKERS?)$", re.I)


@dataclass
class Node:
    """One container, as the map needs it."""

    key: tuple                      # (engine_id, target, name)
    engine: str
    name: str
    image: str = ""
    state: str = STOPPED            # running | failed | stopped
    status: str = ""                # the engine's own words
    exit_code: int = 0
    out_of_memory: bool = False
    unhealthy: bool = False
    memory_limit: int = 0           # bytes; 0 means no limit
    memory_swap: int = 0
    restart: str = ""
    project: str = ""
    service: str = ""
    networks: list = field(default_factory=list)
    aliases: set = field(default_factory=set)
    ports: list = field(default_factory=list)      # [(host port, "80/tcp")]
    mounts: list = field(default_factory=list)     # [(kind, name, inside)]
    uses: list = field(default_factory=list)       # keys of other nodes
    row: dict = field(default_factory=dict)        # the listing's own row

    @property
    def word(self) -> str:
        """The state in a word or two, for the corner of the box."""
        if self.out_of_memory:
            return "Out of memory"
        if self.state == FAILED:
            return "Failed"
        if self.state == STOPPED:
            return "Stopped"
        return "Unhealthy" if self.unhealthy else "Running"


@dataclass
class Graph:
    nodes: dict = field(default_factory=dict)       # key -> Node
    problems: list = field(default_factory=list)    # [(where, why)]
    installed: list = field(default_factory=list)
    answered: list = field(default_factory=list)

    def used_by(self, key) -> list:
        return [n for n in self.nodes.values() if key in n.uses]


# --- reading one container ---------------------------------------------------
def _short_image(image: str) -> str:
    """`docker.io/library/nginx:1.27` as `nginx 1.27`."""
    name = (image or "").split("@")[0].rsplit("/", 1)[-1]
    return name.replace(":", " ")


def _ports(info: dict) -> list:
    """Ports open on this machine, each once.

    From HostConfig as well as NetworkSettings: a stopped container has no
    live bindings, and its port is exactly what somebody wants to know when
    that address does not answer.
    """
    found = {}
    live = (info.get("NetworkSettings") or {}).get("Ports") or {}
    asked = (info.get("HostConfig") or {}).get("PortBindings") or {}
    for source in (live, asked):
        for inside, bindings in source.items():
            for binding in bindings or []:
                port = str((binding or {}).get("HostPort") or "")
                if port and port != "0":
                    found.setdefault(port, inside)
        if found:
            break
    return sorted(found.items(), key=lambda item: int(item[0])
                  if item[0].isdigit() else 0)


def _mounts(info: dict) -> list:
    out = []
    for mount in info.get("Mounts") or []:
        inside = mount.get("Destination") or ""
        if inside in _CLOCK:
            continue
        if (mount.get("Type") or "") == "volume":
            out.append(("volume", str(mount.get("Name") or ""), inside))
        elif (mount.get("Type") or "") == "bind":
            out.append(("folder", str(mount.get("Source") or ""), inside))
    return out


def _state(state: dict, listed: str) -> tuple:
    """(state, exit code, out of memory).

    ⚠️ 137 and 143 are what `docker stop` leaves behind, so on their own
    they are a container somebody stopped. With OOMKilled the same 137 is a
    container the kernel killed, and only the flag tells them apart.
    """
    word = str(state.get("Status") or listed or "").casefold()
    code = int(state.get("ExitCode") or 0)
    oom = bool(state.get("OOMKilled"))
    if word == "restarting":
        return FAILED, code, oom
    if word in ("running", "paused"):
        return RUNNING, 0, False
    if word == "dead" or oom:
        return FAILED, code, oom
    if word in ("exited", "stopped") and code not in (0, 130, 137, 143):
        return FAILED, code, False
    return STOPPED, code, False


def read_node(engine_id: str, engine: str, target: str, row: dict,
              info: dict) -> Node:
    """One Node from a listing row and, where there is one, its inspect."""
    name = str(row.get("Names") or "").split(",")[0].strip()
    config = info.get("Config") or {}
    host = info.get("HostConfig") or {}
    labels = config.get("Labels") or {}
    inner = info.get("State") or {}
    state, code, oom = _state(inner, str(row.get("State") or ""))
    networks = (info.get("NetworkSettings") or {}).get("Networks") or {}
    service = str(labels.get("com.docker.compose.service") or "")

    aliases = {name, service, str(config.get("Hostname") or "")}
    for net in networks.values():
        aliases.update((net or {}).get("Aliases") or [])

    health = inner.get("Health") or inner.get("Healthcheck") or {}
    return Node(
        key=(engine_id, target, name), engine=engine, name=name,
        image=_short_image(str(row.get("Image") or config.get("Image") or "")),
        state=state, status=str(row.get("Status") or ""), exit_code=code,
        out_of_memory=oom,
        unhealthy=str(health.get("Status") or "") == "unhealthy",
        memory_limit=int(host.get("Memory") or 0),
        memory_swap=int(host.get("MemorySwap") or 0),
        restart=str((host.get("RestartPolicy") or {}).get("Name") or ""),
        project=str(labels.get("com.docker.compose.project")
                    or labels.get("io.podman.compose.project") or ""),
        service=service, networks=sorted(networks),
        aliases={a for a in aliases if a},
        ports=_ports(info), mounts=_mounts(info), row=dict(row))


# --- who calls whom ----------------------------------------------------------
def hosts_in(key: str, value: str) -> set:
    """Host names that a setting's value addresses. Never the value itself."""
    found = set(re.findall(r"(?:://|@)(?:[^\s/@,]*@)?([A-Za-z0-9][\w.-]*)",
                           value))
    found.update(re.findall(r"(?:^|[\s,;=])([A-Za-z0-9][\w.-]*):\d{2,5}\b",
                            value))
    if _HOST_KEY.search(key):
        found.update(part for part in re.split(r"[\s,;]+", value)
                     if re.fullmatch(r"[A-Za-z0-9][\w.-]*", part))
    return found


def _declared(info: dict) -> set:
    """Services Compose says this one depends on: `db:service_healthy:true`."""
    labels = (info.get("Config") or {}).get("Labels") or {}
    text = str(labels.get("com.docker.compose.depends_on") or "")
    return {part.split(":")[0].strip() for part in text.split(",")
            if part.strip()}


def connect(nodes: dict, infos: dict) -> None:
    """Fill in `uses` on every node."""
    for key, node in nodes.items():
        info = infos.get(key) or {}
        declared = _declared(info)
        host = info.get("HostConfig") or {}
        addressed = set()
        for setting in (info.get("Config") or {}).get("Env") or []:
            name, _, value = str(setting).partition("=")
            addressed |= hosts_in(name, value)
        joined = str(host.get("NetworkMode") or "")
        partner = joined.partition(":")[2] if joined.startswith(
            "container:") else ""
        linked = {str(link).strip("/").split(":")[0]
                  for link in host.get("Links") or []}

        for other_key, other in nodes.items():
            if other_key == key or other_key[:2] != key[:2]:
                continue
            shared = (set(node.networks) & set(other.networks)) \
                - DEFAULT_NETWORKS
            same_project = bool(node.project) and node.project == other.project
            if (same_project and other.service in declared) \
                    or other.name in linked or partner == other.name \
                    or (shared and addressed & other.aliases):
                node.uses.append(other_key)


def build(items: list) -> Graph:
    """A Graph from [(engine_id, engine, target, row, inspect)]."""
    graph, infos = Graph(), {}
    for engine_id, engine, target, row, info in items:
        node = read_node(engine_id, engine, target, row, info or {})
        if node.name:
            graph.nodes[node.key] = node
            infos[node.key] = info or {}
    connect(graph.nodes, infos)
    return graph


def _inspect(provider, target, names: list) -> dict:
    """name -> inspect, asked for all at once.

    A container removed between the listing and this makes the whole command
    fail while it still prints the others, so the answer is read either way.
    """
    from .providers.base import json_value
    from .providers.containers import connection_args
    found = {}
    base = [provider.binary] + connection_args(provider, target)
    for start in range(0, len(names), 40):
        _ok, text = provider._cli(base + ["inspect", "--type", "container"]
                                  + names[start:start + 40])
        for info in json_value(text, []) or []:
            if isinstance(info, dict):
                found[str(info.get("Name") or "").lstrip("/")] = info
    return found


def collect(engines=ENGINES) -> Graph:
    """Every container of every context and connection. Slow: off the UI."""
    from .providers import by_id
    items, problems, installed, answered = [], [], [], []
    for engine_id in engines:
        provider = by_id(engine_id)
        if provider is None or not provider.shown_here() \
                or not provider.available():
            continue
        installed.append(provider.name)
        for target in provider.targets():
            where = f"{provider.name} \u00b7 {target.name}"
            listing = provider.objects(target)
            if listing.error:
                problems.append((where, listing.error))
                continue
            answered.append(where)
            names = [str(r.get("Names") or "").split(",")[0].strip()
                     for r in listing.rows]
            infos = _inspect(provider, target, [n for n in names if n])
            for name, row in zip(names, listing.rows):
                items.append((engine_id, provider.name, target.name, row,
                              infos.get(name)))
    graph = build(items)
    graph.problems, graph.installed = problems, installed
    graph.answered = answered
    return graph


# --- what it means -----------------------------------------------------------
def size(count: int) -> str:
    """Bytes the way a limit is written: 512 MB, 1 GB, 1.5 GB."""
    megabytes = count / 1024 ** 2
    if megabytes >= 1024:
        return f"{megabytes / 1024:.1f}".rstrip("0").rstrip(".") + " GB"
    return f"{megabytes:.0f} MB"


def _and(names: list) -> str:
    return names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]


def reason(node: Node) -> str:
    """Why it is in the state it is in, in one sentence."""
    if node.out_of_memory:
        limit = f"its {size(node.memory_limit)} limit" if node.memory_limit \
            else "the memory this machine had left"
        return f"It reached {limit} and the system killed it."
    if node.state == FAILED:
        if node.status.casefold().startswith("restarting"):
            return (f"It keeps stopping and being started again. "
                    f"Last exit code {node.exit_code}.")
        return f"It stopped by itself with exit code {node.exit_code}."
    if node.state == STOPPED:
        return "It is stopped."
    if node.unhealthy:
        return "It is running, but its own health check is failing."
    return "It is running."


def consequences(graph: Graph, node: Node) -> list:
    """What is lost while this one is down, or would be. Never a guess.

    Only what the map itself shows: an address that nothing answers on, and
    the containers known to call it.
    """
    out = []
    up = node.state == RUNNING
    callers = sorted(n.name for n in graph.used_by(node.key))
    if callers:
        verb = "uses" if len(callers) == 1 else "use"
        out.append(f"{_and(callers)} {verb} {node.name} and "
                   f"{'would lose' if up else 'cannot reach'} it.")
    if node.ports:
        shown = [f"localhost:{port}" for port, _ in node.ports[:3]]
        out.append(f"{_and(shown)} " + (
            "would stop answering." if up else
            "does not answer." if len(shown) == 1 else "do not answer."))
    return out or ["Nothing else on this map depends on it."]


def next_limit(node: Node) -> int:
    """Twice the limit it hit, or 0 when it had none to raise."""
    return node.memory_limit * 2 if node.memory_limit else 0


def raise_memory(provider, target, node: Node):
    """The one-press answer to an out-of-memory kill.

    ⚠️ The swap ceiling moves with it. Docker refuses a memory limit above
    the memory-plus-swap one, and that second number is set even for people
    who never typed it.
    """
    from .actions import Action, USER
    from .elevate import run
    from .providers.containers import connection_args
    limit = next_limit(node)
    base = [provider.binary] + connection_args(provider, target)
    update = base + ["update", "--memory", str(limit)]
    if node.memory_swap > 0:
        update += ["--memory-swap",
                   str(node.memory_swap - node.memory_limit + limit)]
    steps = [update + [node.name], base + ["start", node.name]]

    def execute() -> str:
        for step in steps:
            result = run(step, note=f"memory-{node.name}")
            if not result.ok:
                raise RuntimeError(result.output)
        return f"{node.name} started with a limit of {size(limit)}."

    return Action(
        id=f"memory-{node.name}", label=f"Raise to {size(limit)} and start",
        command=[], scope=USER,
        shell_text="\n".join(" ".join(step) for step in steps),
        explanation=(
            f"Gives {node.name} {size(limit)} instead of "
            f"{size(node.memory_limit)} and starts it. The container is not "
            f"recreated and nothing in it is lost. If it is managed by "
            f"Compose, change the limit in that file too, or the next "
            f"`up` puts the old one back."),
        func=execute)


# --- the layout --------------------------------------------------------------
NODE_W, NODE_H = 204, 72
COL, ROW = 268, 100
PAD, HEAD = 18, 42
PORT_W, PORT_H = 148, 32
LEFT, TOP = 28, 58
GROUP_X = LEFT + PORT_W + 60
STORE_W, STORE_H = 208, 48


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    title: str = ""
    note: str = ""
    key: object = None


@dataclass
class Wire:
    points: list                    # start, then triples of a cubic curve
    kind: str = "call"              # port | call | data
    broken: bool = False            # it should work and does not
    idle: bool = False              # nobody expects it to, just now
    group: int = 0
    ends: tuple = ()                # keys of the containers it touches


@dataclass
class Layout:
    width: float = 0
    height: float = 0
    groups: list = field(default_factory=list)
    nodes: dict = field(default_factory=dict)       # key -> Box
    ports: list = field(default_factory=list)
    stores: list = field(default_factory=list)
    wires: list = field(default_factory=list)
    group_of: dict = field(default_factory=dict)    # key -> index


#: The group of the containers that share no project and no network.
ALONE = "On their own"


def group_name(node: Node) -> tuple:
    """(title, sort order). A project, else a shared network, else neither."""
    if node.project:
        return node.project, 0
    own = [n for n in node.networks if n not in DEFAULT_NETWORKS]
    if own:
        return own[0], 1
    return ALONE, 2


def together(graph: Graph, keys: list, verb: str) -> list:
    """The containers of a group this verb fits, in the order it is safe in.

    What others need starts first and stops last.
    """
    up = verb == "stop"
    left = sorted(k for k in keys
                  if (graph.nodes[k].state == RUNNING) == up)
    order = []
    while left:
        ready = [k for k in left
                 if not any(u in left for u in graph.nodes[k].uses)] or left[:1]
        order += ready
        left = [k for k in left if k not in ready]
    return order[::-1] if up else order


def _columns(keys: list, nodes: dict) -> dict:
    """Column of each node: callers left, what they call to the right."""
    inside = set(keys)

    def depth(key, seen=()) -> int:
        callers = [k for k in keys if key in nodes[k].uses
                   and k not in seen and k != key]
        return max((depth(k, seen + (key,)) + 1 for k in callers), default=0)

    if not any(u in inside for k in keys for u in nodes[k].uses):
        # Unrelated containers have no order to show. Two abreast uses the
        # width; one long column would only make the page scroll.
        return {key: i % 2 for i, key in enumerate(keys)}
    if len(keys) > 24:              # depth is exponential on a dense graph
        level = {k: 0 for k in keys}
        for _ in range(3):
            for k in keys:
                for u in nodes[k].uses:
                    if u in inside and level[u] <= level[k] < 2:
                        level[u] = level[k] + 1
        return level
    return {key: min(depth(key), 2) for key in keys}


def _curve(a: tuple, b: tuple) -> list:
    bend = max(abs(b[0] - a[0]) / 2, 24)
    return [a, (a[0] + bend, a[1]), (b[0] - bend, b[1]), b]


def _line(points: list) -> list:
    """Straight pieces written as curves, so there is one kind of wire."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out += [a, b, b]
    return out


def arrange(graph: Graph) -> Layout:
    """Coordinates for everything on the map. Same input, same picture."""
    out = Layout()
    nodes = graph.nodes
    many = len({k[:2] for k in nodes}) > 1
    grouped = {}
    for key, node in nodes.items():
        title, order = group_name(node)
        grouped.setdefault((order, key[0], key[1], title), []).append(key)

    y = TOP
    for index, ((_o, engine_id, target, title), keys) in enumerate(
            sorted(grouped.items())):
        keys.sort(key=lambda k: (not nodes[k].ports, nodes[k].name))
        columns = _columns(keys, nodes)
        taken, rows = {}, {}
        for key in sorted(keys, key=lambda k: columns[k]):
            col = columns[key]
            callers = [rows[k] for k in keys
                       if k in rows and key in nodes[k].uses]
            row = min(callers, default=0)
            while (col, row) in taken:
                row += 1
            taken[(col, row)], rows[key] = key, row
        height = HEAD + (max(rows.values()) + 1) * ROW
        width = PAD * 2 + max(columns.values()) * COL + NODE_W
        note = nodes[keys[0]].engine
        if many and target not in ("default", "(local)", ""):
            note += f", {target}"
        out.groups.append(Box(GROUP_X, y, width, height, title, note, index))
        for key in keys:
            out.nodes[key] = Box(GROUP_X + PAD + columns[key] * COL,
                                 y + HEAD + rows[key] * ROW,
                                 NODE_W, NODE_H, nodes[key].name, key=key)
            out.group_of[key] = index
        y += height + 28

    width = max((g.w for g in out.groups), default=0)
    for group in out.groups:
        group.w = width
    out.height = y
    lanes = _Lanes()
    _place_ports(out, nodes, lanes)
    _place_stores(out, nodes, GROUP_X + width + 72, lanes)
    _wire_calls(out, nodes)
    return out


class _Lanes:
    """Room for several wires in the gap under one row.

    Two wires given the same line are one wire to whoever looks at them,
    and the map then says that the wrong port leads to the wrong container.
    """

    def __init__(self):
        self.used = {}

    def next(self, box: Box) -> float:
        bottom = box.y + NODE_H
        count = self.used.get(bottom, 0)
        self.used[bottom] = count + 1
        return bottom + 6 + 5 * (count % 4)


def _place_ports(out: Layout, nodes: dict, lanes: _Lanes) -> None:
    wanted = []
    for key, box in out.nodes.items():
        if nodes[key].ports:
            # The first column is reached straight across. Anything further
            # in is reached along the gap under its row, so a wire never
            # passes behind a container it has nothing to do with.
            near = box.x < GROUP_X + PAD + 1
            wanted.append((box.y + NODE_H / 2 + (0 if near else 38),
                           box.x, near, key))
    last = 0
    for at, _x, near, key in sorted(wanted, key=lambda w: w[:2]):
        node, box = nodes[key], out.nodes[key]
        middle = max(at, last + PORT_H + 6)
        last = middle
        note = f"+{len(node.ports) - 1}" if len(node.ports) > 1 else ""
        out.ports.append(Box(LEFT, middle - PORT_H / 2, PORT_W, PORT_H,
                             f"localhost:{node.ports[0][0]}", note, key))
        start = (LEFT + PORT_W, middle)
        if near:
            points = _curve(start, (box.x, box.y + NODE_H / 2))
        else:
            lane = lanes.next(box)
            turn = (GROUP_X, lane)
            points = _curve(start, turn) + _line(
                [turn, (box.x + 26, lane), (box.x + 26, box.y + NODE_H)])[1:]
        out.wires.append(Wire(points, "port", node.state == FAILED,
                              node.state == STOPPED, out.group_of[key],
                              (key,)))


def _place_stores(out: Layout, nodes: dict, x: float,
                  lanes: _Lanes) -> None:
    users = {}
    for key in out.nodes:
        for kind, name, _inside in nodes[key].mounts:
            held = users.setdefault((key[:2], kind, name), [])
            if key not in held:
                held.append(key)
    wanted = sorted(
        (sum(out.nodes[k].y for k in keys) / len(keys), str(what), what, keys)
        for what, keys in users.items())
    last = TOP - STORE_H
    # Several folders on one container would each claim its row; spread
    # evenly from the first instead of pushing the whole column down.
    for middle, _s, (_where, kind, name), keys in wanted:
        top = max(middle + (NODE_H - STORE_H) / 2, last + STORE_H + 10)
        last = top
        title = name
        if kind == "volume" and re.fullmatch(r"[0-9a-f]{64}", name):
            title = "unnamed volume"
        out.stores.append(Box(x, top, STORE_W, STORE_H, title, kind,
                              tuple(keys)))
        for key in keys:
            box = out.nodes[key]
            end = (x, top + STORE_H / 2)
            edge = box.x + NODE_W
            last_column = not any(
                other.y == box.y and other.x > box.x
                and out.group_of[k] == out.group_of[key]
                for k, other in out.nodes.items())
            if last_column:
                points = _curve((edge, box.y + NODE_H / 2), end)
            else:
                gap = lanes.next(box)
                turn = out.groups[0].x + out.groups[0].w
                points = _line([(edge - 26, box.y + NODE_H),
                                (edge - 26, gap), (turn, gap)]) \
                    + _curve((turn, gap), end)[1:]
            out.wires.append(Wire(points, "data", False,
                                  nodes[key].state != RUNNING,
                                  out.group_of[key], (key,)))
    if out.stores:
        out.width = x + STORE_W + LEFT
        out.height = max(out.height, last + STORE_H + 28)
    else:
        out.width = x - 72 + LEFT


def _wire_calls(out: Layout, nodes: dict) -> None:
    for key, node in nodes.items():
        a = out.nodes[key]
        for other in node.uses:
            b = out.nodes[other]
            called = nodes[other].state
            broken = FAILED in (node.state, called) or \
                (node.state == RUNNING and called == STOPPED)
            idle = node.state == STOPPED and not broken
            if b.x > a.x:
                points = _curve((a.x + a.w, a.y + a.h / 2),
                                (b.x, b.y + b.h / 2))
            elif b.x < a.x:
                points = [(a.x, a.y + a.h / 2),
                          (a.x - 34, a.y + a.h / 2),
                          (b.x + b.w + 34, b.y + b.h / 2),
                          (b.x + b.w, b.y + b.h / 2)]
            else:
                right = a.x + a.w
                points = [(right, a.y + a.h / 2), (right + 40, a.y + a.h / 2),
                          (right + 40, b.y + b.h / 2),
                          (right, b.y + b.h / 2)]
            out.wires.append(Wire(points, "call", broken, idle,
                                  out.group_of[key], (key, other)))
