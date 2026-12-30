"""kontainy — changing any setting of a container that already exists

An engine can change five or six things on a living container. Everything
else (ports, volumes, environment…) is fixed when it is created, and the only
way is to make it again. This file reads what a container was made with into
plain values, builds the command that makes the same one again, and swaps the
two with a way back.

⚠️ The rule that matters: nothing the person did not touch may change. What
this file cannot carry over is NAMED by `read()` in `lost`, never dropped in
silence. The version before this one (`recreate_container`) quietly left out
labels, limits, health checks and capabilities.

No Qt. tests/test_edit.py covers the reading and building;
tests/test_edit_live.py runs both against a real engine when there is one.
"""

from __future__ import annotations

import json
import re
import shlex
import time
from dataclasses import dataclass, field

from ..utils.config import data_dir, log

TEXT, SWITCH, CHOICE, MEMORY, CPU, PAIRS, LIST = (
    "text", "switch", "choice", "memory", "cpu", "pairs", "list")
BOTH = ("docker", "podman")


@dataclass
class Knob:
    """One thing that can be set on a container."""

    key: str
    group: str
    title: str
    kind: str
    hint: str
    flag: str
    choices: tuple = ()
    engines: tuple = BOTH
    danger: bool = False
    joiner: str = "="           # for PAIRS: what stands between the two
    left: str = ""              # for PAIRS: what the two boxes are for
    right: str = ""


K = Knob
KNOBS = [
    K("ports", "Ports", "Ports", PAIRS,
      "The number on this computer, then the one inside.", "-p",
      joiner=":", left="8080", right="80"),
    K("publishall", "Ports", "Open every port the image names", SWITCH,
      "Each gets a free number on this computer.", "-P"),
    K("volumes", "Saved data", "Saved data and shared folders", PAIRS,
      "A name keeps the data in the engine. A path shares that folder.",
      "-v", joiner=":", left="my-data or /home/me/folder", right="/data"),
    K("tmpfs", "Saved data", "Folders kept in memory", LIST,
      "Fast, and gone when it stops.", "--tmpfs"),
    K("env", "Environment", "Environment", PAIRS,
      "Values the program reads when it starts.", "-e",
      left="NAME", right="value"),
    K("memory", "Memory and CPU", "Memory limit", MEMORY,
      "The most it may use. Above this the system stops it.", "--memory"),
    K("cpus", "Memory and CPU", "CPU limit", CPU,
      "How many processor cores it may keep busy.", "--cpus"),
    K("memswap", "Memory and CPU", "Memory and swap together", MEMORY,
      "Twice the memory limit when empty. -1 allows any amount of swap.",
      "--memory-swap"),
    K("memreserve", "Memory and CPU", "Memory it keeps when others need it",
      MEMORY, "A promise, not a limit.", "--memory-reservation"),
    K("cpuset", "Memory and CPU", "Only these cores", TEXT,
      "For example 0-3 or 0,2.", "--cpuset-cpus"),
    K("cpushares", "Memory and CPU", "Share when the CPU is busy", TEXT,
      "1024 is one ordinary share.", "--cpu-shares"),
    K("pids", "Memory and CPU", "Most processes", TEXT,
      "Stops a runaway program from filling the machine.", "--pids-limit"),
    K("shm", "Memory and CPU", "Shared memory", MEMORY,
      "Browsers and some databases need more than 64m.", "--shm-size"),
    K("blkio", "Memory and CPU", "Disk priority", TEXT,
      "10 to 1000. Only on some disks.", "--blkio-weight"),
    K("gpus", "Memory and CPU", "Graphics cards", TEXT,
      "all, or how many. Needs the NVIDIA toolkit.", "--gpus",
      engines=("docker",)),
    K("ulimits", "Memory and CPU", "System limits", LIST,
      "For example nofile=1024:4096.", "--ulimit"),
    K("oomscore", "Memory and CPU", "Stopped first when memory runs out", TEXT,
      "-1000 (last) to 1000 (first).", "--oom-score-adj"),
    K("restart", "Start and stop", "Start again by itself", CHOICE,
      "What happens when it stops or the computer restarts.", "--restart",
      ("no", "on-failure", "unless-stopped", "always")),
    K("command", "Start and stop", "Command", TEXT,
      "What it runs. Empty means the image's own.", ""),
    K("entrypoint", "Start and stop", "Entry point", TEXT,
      "The program the command is handed to.", "--entrypoint"),
    K("workdir", "Start and stop", "Working folder", TEXT,
      "The folder it starts in.", "--workdir"),
    K("stoptimeout", "Start and stop", "Seconds to finish when stopped", TEXT,
      "10 when empty. Databases often need more.", "--stop-timeout"),
    K("stopsignal", "Start and stop", "Signal that stops it", TEXT,
      "SIGTERM when empty.", "--stop-signal"),
    K("init", "Start and stop", "Clean up finished processes", SWITCH,
      "Adds a tiny first process that does it.", "--init"),
    K("tty", "Start and stop", "Give it a terminal", SWITCH,
      "For programs that draw on the screen.", "--tty"),
    K("stdin", "Start and stop", "Keep its input open", SWITCH, "",
      "--interactive"),
    K("network", "Network", "Network", TEXT,
      "Containers on the same named network reach each other by name.",
      "--network"),
    K("networks", "Network", "Also on these networks", LIST, "",
      "network connect"),
    K("aliases", "Network", "Other names on the network", LIST,
      "Names the others can also call it by.", "--network-alias"),
    K("hostname", "Network", "What it calls itself", TEXT, "", "--hostname"),
    K("domain", "Network", "Domain name", TEXT, "", "--domainname",
      engines=("docker",)),
    K("ip", "Network", "Fixed address", TEXT,
      "Only on a network you made with its own address range.", "--ip"),
    K("mac", "Network", "Hardware address", TEXT, "", "--mac-address"),
    K("dns", "Network", "DNS servers", LIST,
      "Used instead of the ones this machine uses.", "--dns"),
    K("dnssearch", "Network", "Domains tried for short names", LIST, "",
      "--dns-search"),
    K("dnsopt", "Network", "DNS options", LIST, "", "--dns-option"),
    K("hosts", "Network", "Extra host names", LIST,
      "name:address, one on each line.", "--add-host"),
    K("links", "Network", "Links", LIST,
      "The old way to reach another container. A shared network is better.",
      "--link", engines=("docker",)),
    K("healthcmd", "Health", "Command that checks it", TEXT,
      "It is well while this succeeds. NONE turns off the image's own.",
      "--health-cmd"),
    K("healthevery", "Health", "Check every", TEXT, "30s when empty.",
      "--health-interval"),
    K("healthtimeout", "Health", "Give up on one check after", TEXT, "",
      "--health-timeout"),
    K("healthretries", "Health", "Failures before it is unwell", TEXT, "",
      "--health-retries"),
    K("healthstart", "Health", "Time to start before failures count", TEXT,
      "", "--health-start-period"),
    K("user", "Security", "Runs as", TEXT,
      "A name or number, like 1000:1000.", "--user"),
    K("groups", "Security", "Extra groups", LIST, "", "--group-add"),
    K("nnp", "Security", "Cannot gain new rights", SWITCH,
      "Programs inside cannot become root later.",
      "--security-opt no-new-privileges"),
    K("readonly", "Security", "Files cannot be changed", SWITCH,
      "Everything outside saved data becomes read-only.", "--read-only"),
    K("capadd", "Security", "Rights to add", LIST,
      "For example NET_ADMIN.", "--cap-add"),
    K("capdrop", "Security", "Rights to take away", LIST,
      "ALL is safest, but many images will not start with it.",
      "--cap-drop"),
    K("privileged", "Security", "Full access to this machine", SWITCH,
      "Almost never needed. It can then do anything.", "--privileged",
      danger=True),
    K("security", "Security", "Security options", LIST,
      "SELinux, AppArmor and seccomp.", "--security-opt"),
    K("userns", "Security", "User mapping", TEXT,
      "Who root inside is on this machine. Podman: keep-id, auto.",
      "--userns"),
    K("devices", "Devices", "Devices", LIST,
      "For example /dev/ttyUSB0:/dev/ttyUSB0.", "--device"),
    K("sysctls", "System", "Kernel settings", PAIRS, "", "--sysctl",
      left="net.core.somaxconn", right="1024"),
    K("pid", "System", "Processes it can see", TEXT,
      "host shows every process of this machine.", "--pid"),
    K("ipc", "System", "Shared memory with", TEXT, "", "--ipc"),
    K("uts", "System", "Host name shared with", TEXT, "", "--uts"),
    K("cgroupns", "System", "Control group view", TEXT, "", "--cgroupns"),
    K("cgroupparent", "System", "Control group parent", TEXT, "",
      "--cgroup-parent"),
    K("runtime", "System", "Runtime", TEXT, "", "--runtime",
      engines=("docker",)),
    K("logdriver", "Logs", "Where its logs go", TEXT,
      "json-file, local, journald, none…", "--log-driver"),
    K("logopts", "Logs", "Log options", PAIRS,
      "max-size=10m keeps the file from growing for ever.", "--log-opt",
      left="max-size", right="10m"),
    K("labels", "Labels", "Labels", PAIRS,
      "Notes other tools read, like Traefik.", "--label",
      left="name", right="value"),
]
BY_KEY = {k.key: k for k in KNOBS}
GROUPS = list(dict.fromkeys(k.group for k in KNOBS))

#: What an engine can change while the container runs.
LIVE = {
    "docker": {"memory", "memswap", "memreserve", "cpus", "cpuset",
               "cpushares", "pids", "restart", "blkio"},
    "podman": {"memory", "memswap", "memreserve", "cpus", "cpuset",
               "cpushares", "pids"},
}

#: Labels that belong to the tool that made the container. Carried over, and
#: not shown as something to edit.
OWNED_LABELS = ("com.docker.compose.", "io.podman.compose.",
                "org.opencontainers.", "io.containers.autoupdate",
                "com.docker.", "desktop.docker.")
#: Podman writes these into every container's environment by itself.
PODMAN_ENV = {"container", "HOSTNAME", "HOME", "TERM", "PATH"} | {
    n for p in ("http_proxy", "https_proxy", "ftp_proxy", "no_proxy",
                "all_proxy") for n in (p, p.upper())}
KEPT = re.compile(r"^(.*)-before-(\d{14})$")


def blank() -> dict:
    return {k.key: False if k.kind == SWITCH else
            [] if k.kind in (PAIRS, LIST) else
            "no" if k.key == "restart" else "" for k in KNOBS}


@dataclass
class Made:
    """What one container was made with."""

    values: dict
    image: str = ""
    hidden: list = field(default_factory=list)   # labels carried, not shown
    extra: list = field(default_factory=list)    # flags carried, not shown
    lost: list = field(default_factory=list)     # what cannot be carried
    refuse: str = ""                             # why it must not be remade
    note: str = ""                               # worth knowing before saving
    running: bool = False


# --- small readers -------------------------------------------------------------
def amount(count) -> str:
    """Bytes as the engine takes them: 512m, 2g. Exact, or left in bytes."""
    count = int(count or 0)
    if count <= 0:
        return str(count) if count else ""
    for unit, size in (("g", 1024 ** 3), ("m", 1024 ** 2), ("k", 1024)):
        if count % size == 0:
            return f"{count // size}{unit}"
    return str(count)


def bytes_of(text: str) -> int:
    found = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*([bkmgt]?)(?:i?b)?\s*",
                         str(text or ""), re.I)
    if not found:
        return 0
    power = "bkmgt".index((found[2] or "b").lower())
    return int(float(found[1]) * 1024 ** power)


def span(nanoseconds) -> str:
    """Nanoseconds as `1m30s`, the way the flags take them."""
    left = int(nanoseconds or 0)
    if left <= 0:
        return ""
    if left % 1_000_000_000:
        return f"{left // 1_000_000}ms"
    seconds, out = left // 1_000_000_000, ""
    for unit, size in (("h", 3600), ("m", 60), ("s", 1)):
        if seconds >= size:
            out += f"{seconds // size}{unit}"
            seconds %= size
    return out


def _words(value) -> list:
    """A command from inspect: a list, or in older Podman one string."""
    if isinstance(value, str):
        return value.split() if value else []
    return [str(v) for v in value or []]


def _split(line: str) -> list:
    name, _, value = str(line).partition("=")
    return [name, value]


def _asked(config: dict, *flags) -> list:
    """Values given to these flags when a Podman container was created.

    Podman's inspect mixes its own defaults with what was asked for; the
    command line it keeps is the only thing that tells them apart.
    """
    argv, out = [str(a) for a in config.get("CreateCommand") or []], []
    for index, word in enumerate(argv):
        if word in flags and index + 1 < len(argv):
            out.append(argv[index + 1])
        else:
            out += [word[len(f) + 1:] for f in flags
                    if word.startswith(f + "=")]
    return out


# --- reading -------------------------------------------------------------------
def read(engine: str, info: dict, image: dict = None) -> Made:
    """Everything that was asked for when this container was made."""
    v = blank()
    config, host = info.get("Config") or {}, info.get("HostConfig") or {}
    base = (image or {}).get("Config") or {}
    podman = engine == "podman"
    full_id = str(info.get("Id") or "")
    made = Made(v, image=str(config.get("Image") or info.get("ImageName")
                             or info.get("Image") or ""),
                running=bool((info.get("State") or {}).get("Running")))

    # ports
    for inside, places in (host.get("PortBindings") or {}).items():
        port, _, proto = inside.partition("/")
        inner = port + ("" if proto in ("", "tcp") else f"/{proto}")
        for place in places or [{}]:
            address = str((place or {}).get("HostIp") or "")
            number = str((place or {}).get("HostPort") or "")
            if address in ("0.0.0.0", ""):
                address = ""
            elif ":" in address:
                address = f"[{address}]"
            v["ports"].append([
                (f"{address}:" if address else "")
                + ("" if number == "0" else number), inner])
    v["publishall"] = bool(host.get("PublishAllPorts"))

    # data
    # Podman's Binds repeat every default ("rprivate,rw,nodev…"); its own
    # command line has only what was asked for.
    written = _asked(config, "-v", "--volume") if podman \
        else [str(b) for b in host.get("Binds") or []]
    for mount in info.get("Mounts") or []:
        kind, inside = mount.get("Type"), str(mount.get("Destination") or "")
        if kind == "tmpfs":
            continue
        source = mount.get("Name") if kind == "volume" \
            else mount.get("Source") if kind == "bind" else None
        if not source:
            made.lost.append(f"the {kind} mount at {inside}")
            continue
        options = ""
        for spec in written:
            found = re.search(re.escape(f":{inside}") + r":([\w,]+)$", spec)
            if found:
                options = found[1]
        if not options and mount.get("RW") is False:
            options = "ro"
        if kind == "bind" and not options and mount.get("Propagation") \
                in ("shared", "slave", "rshared", "rslave"):
            options = mount["Propagation"]
        v["volumes"].append([str(source), inside
                             + (f":{options}" if options else "")])
    # ⚠️ The engine answers in a different order each time it is asked.
    v["volumes"].sort(key=lambda pair: pair[1])
    v["tmpfs"] = [path + (f":{opts}" if opts else "")
                  for path, opts in (host.get("Tmpfs") or {}).items()]
    if podman and v["tmpfs"]:
        v["tmpfs"] = _asked(config, "--tmpfs") or v["tmpfs"]

    # environment
    given = {str(e) for e in base.get("Env") or []}
    asked = {_split(e)[0] for e in _asked(config, "-e", "--env")}
    for line in config.get("Env") or []:
        name = _split(line)[0]
        if line in given or (podman and name in PODMAN_ENV
                             and name not in asked):
            continue
        v["env"].append(_split(line))

    # memory and cpu
    v["memory"] = amount(host.get("Memory"))
    swap, limit = int(host.get("MemorySwap") or 0), int(host.get("Memory") or 0)
    if swap and swap != limit * 2:
        v["memswap"] = amount(swap)
    v["memreserve"] = amount(host.get("MemoryReservation"))
    nano = int(host.get("NanoCpus") or 0)
    if not nano and host.get("CpuQuota", 0) and host.get("CpuPeriod"):
        if int(host["CpuQuota"]) > 0:
            nano = int(host["CpuQuota"] * 1e9 / host["CpuPeriod"])
    v["cpus"] = f"{nano / 1e9:g}" if nano else ""
    v["cpuset"] = str(host.get("CpusetCpus") or "")
    v["cpushares"] = str(host.get("CpuShares") or "") \
        if host.get("CpuShares") else ""
    pids = host.get("PidsLimit")
    if pids and int(pids) > 0 and not (podman and int(pids) == 2048
                                       and not _asked(config,
                                                      "--pids-limit")):
        v["pids"] = str(pids)
    shm = int(host.get("ShmSize") or 0)
    if shm and shm not in (67108864, 65536000):
        v["shm"] = amount(shm)
    v["blkio"] = str(host.get("BlkioWeight") or "") \
        if host.get("BlkioWeight") else ""
    for wish in host.get("DeviceRequests") or []:
        if any("gpu" in (c or []) for c in wish.get("Capabilities") or []):
            ids = wish.get("DeviceIDs") or []
            count = int(wish.get("Count") or 0)
            v["gpus"] = ("device=" + ",".join(ids)) if ids else \
                "all" if count < 0 else str(count)
        else:
            made.lost.append("a device request")
    if podman:
        v["ulimits"] = _asked(config, "--ulimit")
    else:
        v["ulimits"] = [f"{u.get('Name')}={u.get('Soft')}:{u.get('Hard')}"
                        for u in host.get("Ulimits") or []]
    v["oomscore"] = str(host.get("OomScoreAdj") or "") \
        if host.get("OomScoreAdj") else ""
    if podman and not _asked(config, "--oom-score-adj"):
        v["oomscore"] = ""

    # start and stop
    policy = host.get("RestartPolicy") or {}
    v["restart"] = str(policy.get("Name") or "no")
    if v["restart"] == "on-failure" and policy.get("MaximumRetryCount"):
        v["restart"] += f":{policy['MaximumRetryCount']}"
    entry, base_entry = (_words(config.get("Entrypoint")),
                         _words(base.get("Entrypoint")))
    command = _words(config.get("Cmd"))
    if entry != base_entry:
        # The flag takes one word; the rest of it goes in front of the command.
        v["entrypoint"] = entry[0] if entry else '""'
        command = entry[1:] + command
        v["command"] = shlex.join(command)
    elif command != _words(base.get("Cmd")):
        v["command"] = shlex.join(command)
    if config.get("WorkingDir") not in (None, "", base.get("WorkingDir")) \
            and not (podman and config.get("WorkingDir") == "/"
                     and not base.get("WorkingDir")):
        v["workdir"] = str(config["WorkingDir"])
    wait = config.get("StopTimeout")
    if wait is not None and not (podman and int(wait) == 10):
        v["stoptimeout"] = str(wait)
    signal = str(config.get("StopSignal") or "")
    if signal and signal != str(base.get("StopSignal") or "") \
            and signal not in ("SIGTERM", "15"):
        v["stopsignal"] = signal
    v["init"] = bool(host.get("Init"))
    v["tty"] = bool(config.get("Tty"))
    v["stdin"] = bool(config.get("OpenStdin"))

    # network
    mode = str(host.get("NetworkMode") or "")
    nets = (info.get("NetworkSettings") or {}).get("Networks") or {}
    if podman and mode in ("slirp4netns", "pasta", "bridge", "") \
            and len(nets) >= 1 and "podman" not in nets \
            and mode in ("bridge", ""):
        mode = next(iter(nets))
    v["network"] = "" if mode in ("default", "bridge", "podman") or (
        podman and mode in ("slirp4netns", "pasta")
        and not _asked(config, "--network", "--net")) else mode
    first = mode if mode in nets else ("bridge" if "bridge" in nets else
                                       "podman" if "podman" in nets else "")
    v["networks"] = [n for n in nets if n != first]
    name = str(info.get("Name") or "").lstrip("/")
    own = nets.get(first) or {}
    if v["network"] and first:
        # Podman lists the hostname among them, and repeats what it was given.
        v["aliases"] = [a for a in dict.fromkeys(own.get("Aliases") or [])
                        if a not in (name, config.get("Hostname"))
                        and not full_id.startswith(a)]
        v["ip"] = str((own.get("IPAMConfig") or {}).get("IPv4Address") or "")
        if podman and _asked(config, "--ip"):
            v["ip"] = _asked(config, "--ip")[0]
    v["mac"] = (_asked(config, "--mac-address") or [""])[0] if podman \
        else str(config.get("MacAddress") or "")
    if config.get("Hostname") and not full_id.startswith(
            str(config["Hostname"])) and mode != "host" \
            and not mode.startswith("container:"):
        v["hostname"] = str(config["Hostname"])
    v["domain"] = str(config.get("Domainname") or "")
    for key, name_ in (("dns", "Dns"), ("dnssearch", "DnsSearch"),
                       ("dnsopt", "DnsOptions"), ("hosts", "ExtraHosts"),
                       ("groups", "GroupAdd")):
        v[key] = [str(x) for x in host.get(name_) or []]
    for link in host.get("Links") or []:
        other, _, alias = str(link).strip("/").partition(":")
        v["links"].append(f"{other}:{alias.rsplit('/', 1)[-1]}")

    # health
    check = config.get("Healthcheck") or {}
    if check and check != (base.get("Healthcheck") or {}):
        test = [str(t) for t in check.get("Test") or []]
        if test[:1] == ["NONE"]:
            v["healthcmd"] = "NONE"
        elif test[:1] == ["CMD-SHELL"]:
            v["healthcmd"] = " ".join(test[1:])
        elif test[:1] == ["CMD"]:
            v["healthcmd"] = shlex.join(test[1:])
        v["healthevery"] = span(check.get("Interval"))
        v["healthtimeout"] = span(check.get("Timeout"))
        v["healthstart"] = span(check.get("StartPeriod"))
        v["healthretries"] = str(check.get("Retries") or "") \
            if check.get("Retries") else ""

    # security
    if config.get("User") not in (None, "", base.get("User")):
        v["user"] = str(config["User"])
    v["readonly"] = bool(host.get("ReadonlyRootfs"))
    v["privileged"] = bool(host.get("Privileged"))
    v["capadd"] = [str(c) for c in host.get("CapAdd") or []]
    v["capdrop"] = [str(c) for c in host.get("CapDrop") or []]
    if podman:
        # The effective list is what inspect shows; what was asked for is
        # `--cap-drop ALL`, which reads back as eleven separate names.
        v["capadd"] = _asked(config, "--cap-add")
        v["capdrop"] = _asked(config, "--cap-drop")
    options = [str(o) for o in host.get("SecurityOpt") or []]
    if podman:
        options = _asked(config, "--security-opt")
    for option in options:
        if option.startswith("no-new-privileges"):
            v["nnp"] = not option.endswith("false")
        elif option.startswith("seccomp={"):
            made.lost.append("its own seccomp profile")
        elif option == "label=disable" and v["privileged"]:
            continue
        else:
            v["security"].append(option)
    v["userns"] = (_asked(config, "--userns") or [""])[0] if podman \
        else str(host.get("UsernsMode") or "")

    # the rest
    if not v["privileged"] or not podman:
        for device in host.get("Devices") or []:
            path, inside = (str(device.get("PathOnHost") or ""),
                            str(device.get("PathInContainer") or ""))
            rights = str(device.get("CgroupPermissions") or "")
            v["devices"].append(f"{path}:{inside}" + (
                f":{rights}" if rights not in ("", "rwm") else ""))
    v["sysctls"] = [[str(a), str(b)]
                    for a, b in (host.get("Sysctls") or {}).items()]
    if podman and not v["sysctls"]:
        v["sysctls"] = [_split(s) for s in _asked(config, "--sysctl")]
    if host.get("CgroupnsMode") == "host" and not podman:
        # Cannot be told apart from the daemon's own default: carried over,
        # but not shown as something somebody chose.
        made.extra += ["--cgroupns", "host"]
    for key, name_ in (("pid", "PidMode"), ("ipc", "IpcMode"),
                       ("uts", "UTSMode")):
        value = str(host.get(name_) or "")
        if value and value not in ("private", "shareable", "default"):
            v[key] = value
    if podman:
        for key, flag in (("ipc", "--ipc"), ("uts", "--uts"),
                          ("cgroupns", "--cgroupns"), ("pid", "--pid")):
            v[key] = (_asked(config, flag) or [""])[0]
    v["cgroupparent"] = str(host.get("CgroupParent") or "")
    if podman:
        v["cgroupparent"] = (_asked(config, "--cgroup-parent") or [""])[0]
    if host.get("Runtime") not in (None, "", "runc", "crun", "oci"):
        v["runtime"] = str(host["Runtime"])
    logs = host.get("LogConfig") or {}
    if podman:
        v["logdriver"] = (_asked(config, "--log-driver") or [""])[0]
        v["logopts"] = [_split(o) for o in _asked(config, "--log-opt")]
    else:
        v["logopts"] = [[str(a), str(b)]
                        for a, b in (logs.get("Config") or {}).items()]
        if logs.get("Type") not in (None, "", "json-file") or v["logopts"]:
            v["logdriver"] = str(logs.get("Type") or "")

    # labels
    same = base.get("Labels") or {}
    labels = config.get("Labels") or {}
    for key, value in labels.items():
        if same.get(key) == value:
            continue
        pair = [str(key), str(value)]
        (made.hidden if str(key).startswith(OWNED_LABELS)
         else v["labels"]).append(pair)

    for name_ in ("DeviceCgroupRules", "StorageOpt", "BlkioWeightDevice",
                  "BlkioDeviceReadBps", "BlkioDeviceWriteBps",
                  "BlkioDeviceReadIOps", "BlkioDeviceWriteIOps",
                  "CpuRealtimePeriod", "CpuRealtimeRuntime", "CpusetMems",
                  "OomKillDisable"):
        if host.get(name_):
            made.lost.append(re.sub(r"(?<=[a-z])(?=[A-Z])", " ",
                                    name_).lower())

    # who else looks after it
    if labels.get("PODMAN_SYSTEMD_UNIT"):
        made.refuse = (f"systemd makes this one from its own file "
                       f"({labels['PODMAN_SYSTEMD_UNIT']}). Change it there, "
                       f"or systemd will put the old settings back.")
    elif info.get("Pod"):
        made.refuse = ("It is part of a pod, and the pod holds its network "
                       "and ports. Podman cannot take one out and put it "
                       "back with other settings.")
    elif host.get("AutoRemove"):
        made.refuse = ("It was made with --rm, so it is deleted the moment "
                       "it stops. There would be nothing to go back to.")
    elif labels.get("com.docker.compose.project"):
        path = str(labels.get("com.docker.compose.project.config_files")
                   or "its Compose file")
        made.note = (f"Compose made this one. The next “compose up” goes back "
                     f"to what is written in {path}.")
    return made


# --- building ------------------------------------------------------------------
def problems(values: dict) -> list:
    """What the engine would certainly refuse, one sentence each."""
    out = []
    for host, inside in values["ports"]:
        number = host.rsplit(":", 1)[-1] if host else ""
        port = inside.partition("/")[0]
        for text in (number, port):
            for part in text.split("-") if text else [""]:
                if text and not (part.isdigit() and 0 < int(part) < 65536):
                    out.append(f"“{text}” is not a port.")
                    break
        if not port:
            out.append(f"Port {number} has nowhere to go. Write the port "
                       f"inside.")
    for source, inside in values["volumes"]:
        if not inside.startswith("/") and not re.match(r"^[A-Za-z]:", inside):
            out.append(f"“{inside or source}” needs a full path inside, "
                       f"like /data.")
    for name, _value in values["env"]:
        if not name or "=" in name or " " in name:
            out.append(f"“{name}” is not a name for a value.")
    for key in ("memory", "memreserve", "shm"):
        text = values[key]
        if text and not bytes_of(text):
            out.append(f"“{text}” is not an amount. Write 512m or 2g.")
        elif key == "memory" and text and bytes_of(text) < 6 * 1024 ** 2:
            out.append("The engine needs at least 6m of memory.")
    for key, name in (("cpus", "a number of cores"),
                      ("healthretries", "a number")):
        try:
            float(values[key] or 0)
        except ValueError:
            out.append(f"“{values[key]}” is not {name}.")
    try:
        shlex.split(values["command"])
    except ValueError:
        out.append("The command has a quote that is never closed.")
    return out


def flags(engine: str, values: dict, hidden: list = ()) -> tuple:
    """(flags, words after the image)."""
    out, after = [], []
    simple = {k.key: k.flag for k in KNOBS
              if k.kind in (TEXT, MEMORY, CPU, CHOICE)}
    for skipped in ("command", "entrypoint", "restart", "network", "aliases",
                    "healthcmd"):
        simple.pop(skipped, None)
    for host, inside in values["ports"]:
        # `127.0.0.1::80` asks for any free number on that one address.
        out += ["-p", f"{host}:{inside}" if host else inside]
    for knob in KNOBS:
        value = values[knob.key]
        if engine not in knob.engines or not value:
            continue
        if knob.key in simple:
            out += [knob.flag, str(value)]
        elif knob.kind == SWITCH:
            out += knob.flag.split()
        elif knob.key == "restart" and value != "no":
            out += ["--restart", value]
        elif knob.key == "network":
            out += ["--network", value]
        elif knob.key == "aliases" and values["network"]:
            for alias in value:
                out += ["--network-alias", alias]
        elif knob.key in ("volumes", "env", "sysctls", "logopts", "labels"):
            for left, right in value:
                out += [knob.flag, f"{left}{knob.joiner}{right}"
                        if left or knob.key != "volumes" else right]
        elif knob.kind == LIST and knob.key not in ("networks", "aliases"):
            for item in value:
                out += [knob.flag, item]
    if values["healthcmd"] == "NONE":
        out.append("--no-healthcheck")
    elif values["healthcmd"]:
        out += ["--health-cmd", values["healthcmd"]]
    for left, right in hidden:
        out += ["--label", f"{left}={right}"]
    if values["entrypoint"]:
        entry = values["entrypoint"]
        out += ["--entrypoint", "" if entry == '""' else entry]
    if values["command"]:
        after = shlex.split(values["command"])
    return out, after


def create_argv(engine: str, name: str, made: Made, verb="create") -> list:
    given, after = flags(engine, made.values, made.hidden)
    if not made.values["cgroupns"]:
        given += made.extra
    return [verb, "--name", name] + given + [made.image] + after


def changed(old: dict, new: dict) -> list:
    def same(a, b):
        return sorted(a) == sorted(b) if isinstance(a, list) else a == b
    return [k.key for k in KNOBS if not same(old[k.key], new[k.key])]


def is_live(engine: str, old: dict, new: dict) -> bool:
    """Whether the engine can do all of it without making it again.

    ⚠️ Taking a limit AWAY cannot be done live: Docker reads `--memory 0` as
    "not mentioned", answers with success and leaves the limit in place.
    """
    keys = changed(old, new)
    return bool(keys) and all(
        k in LIVE.get(engine, ()) and (new[k] or k == "restart")
        for k in keys)


def update_argv(engine: str, name: str, old: dict, new: dict) -> list:
    out = ["update"]
    for key in changed(old, new):
        out += [BY_KEY[key].flag, str(new[key])]
    if "memory" in changed(old, new) and "--memory-swap" not in out \
            and engine == "docker":
        # Raising the limit above the swap limit is refused, and the swap
        # limit was set to twice the old one without anybody asking.
        out += ["--memory-swap", new["memswap"] or
                str(bytes_of(new["memory"]) * 2)]
    return out + [name]


# --- doing it ------------------------------------------------------------------
class Refused(Exception):
    """It was not done, and this is why. The container is as it was."""


def _book_path():
    return data_dir() / "earlier.json"


def _book() -> dict:
    try:
        return json.loads(_book_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember(key: str, entry) -> None:
    book = _book()
    if entry is None:
        book.pop(key, None)
    else:
        book[key] = entry
    try:
        _book_path().write_text(json.dumps(book), encoding="utf-8")
    except OSError as exc:
        log().warning("could not note the earlier container: %s", exc)


class Engine:
    """Runs commands against one provider and target."""

    def __init__(self, provider, target):
        from .providers.containers import connection_args
        self.provider, self.target = provider, target
        self.id = provider.id
        self.base = [provider.binary] + connection_args(provider, target)

    def _wrap(self, argv: list) -> list:
        host = self.provider.host()
        return host.wrap(self.base + argv) if host else self.base + argv

    def do(self, argv: list, timeout: float = 120.0, note="container"):
        from .elevate import run
        return run(self._wrap(argv), timeout=timeout, note=note)

    def must(self, argv: list, timeout: float = 120.0):
        result = self.do(argv, timeout)
        if not result.ok:
            raise Refused(result.output)
        return result

    def ask(self, argv: list, timeout: float = 15.0) -> tuple:
        from .providers.base import cli_text
        return cli_text(self._wrap(argv), timeout=timeout)

    def inspect(self, name: str, kind: str = "container") -> dict:
        ok, text = self.ask(["inspect", "--type", kind, name])
        try:
            data = json.loads(text) if ok else []
        except ValueError:
            data = []
        return data[0] if data else {}

    def made(self, name: str) -> Made:
        info = self.inspect(name)
        if not info:
            raise Refused("That container is gone.")
        return read(self.id, info,
                    self.inspect(str(info.get("Image") or ""), "image"))

    def key(self, name: str) -> str:
        return "|".join((self.id, self.target.name if self.target else "",
                         name))


def _still_up(engine: Engine, name: str, wait: float, sleep) -> str:
    """"" when it is still running, else the last things it said."""
    sleep(wait)
    info = engine.inspect(name)
    state = info.get("State") or {}
    if state.get("Status") == "running" and not state.get("Restarting") \
            and not info.get("RestartCount"):
        return ""
    result = engine.do(["logs", "--tail", "8", name], 15.0)
    lines = f"{result.stdout or ''}\n{result.stderr or ''}".splitlines()
    # It was started more than once, so it says the same thing each time.
    said = "\n".join(dict.fromkeys(x.strip() for x in lines if x.strip()))
    return said or "It stopped without saying why."


def save(engine: Engine, name: str, new: dict, wait: float = 3.0,
         sleep=time.sleep) -> dict:
    """Give a container these settings. Raises Refused, with it unharmed.

    Returns {"live": bool, "earlier": name of the one kept, or ""}.
    """
    made = engine.made(name)
    old = made.values
    keys = changed(old, new)
    if not keys:
        return {"live": True, "earlier": ""}
    wrong = problems(new)
    if wrong:
        raise Refused(wrong[0])
    if is_live(engine.id, old, new):
        engine.must(update_argv(engine.id, name, old, new))
        return {"live": True, "earlier": ""}
    if made.refuse:
        raise Refused(made.refuse)

    earlier = f"{name}-before-{time.strftime('%Y%m%d%H%M%S')}"
    fresh = Made(new, image=made.image, hidden=made.hidden, extra=made.extra)
    argv = create_argv(engine.id, name, fresh)
    if made.running:
        engine.must(["stop", name], timeout=120.0
                    + float(old["stoptimeout"] or 0))
    try:
        engine.must(["rename", name, earlier])
    except Refused:
        if made.running:
            engine.do(["start", name])
        raise
    # An earlier one that starts by itself after a reboot would take the
    # port of the one that replaced it.
    if old["restart"] != "no":
        engine.do(["update", "--restart", "no", earlier])
    _remember(engine.key(earlier), {"restart": old["restart"],
                                    "running": made.running})
    try:
        engine.must(argv, timeout=600.0)
        for network in new["networks"]:
            engine.must(["network", "connect", network, name])
        if made.running:
            engine.must(["start", name])
            said = _still_up(engine, name, wait, sleep)
            if said:
                raise Refused(f"With these settings it stopped again. The "
                              f"last thing it said:\n{said}")
    except Exception:
        _swap_back(engine, name, earlier)
        raise
    return {"live": False, "earlier": earlier}


def _swap_back(engine: Engine, name: str, earlier: str) -> None:
    kept = _book().get(engine.key(earlier)) or {}
    # ⚠️ Without -v: volumes the engine named itself belong to the earlier
    # one as well, and this would delete the data it is being brought back
    # for.
    engine.do(["rm", "-f", name])
    engine.must(["rename", earlier, name])
    if kept.get("restart", "no") != "no":
        engine.do(["update", "--restart", kept["restart"], name])
    if kept.get("running", True):
        engine.must(["start", name])
    _remember(engine.key(earlier), None)


def go_back(engine: Engine, name: str, earlier: str) -> None:
    """Undo: the one from before takes its name back."""
    found = KEPT.match(earlier)
    if not found or found[1] != name or not engine.inspect(earlier):
        raise Refused("The earlier container is no longer there.")
    _swap_back(engine, name, earlier)


def forget(engine: Engine, earlier: str) -> None:
    """Delete one that was kept. Its named volumes stay."""
    if not KEPT.match(earlier):
        raise Refused("That is not an earlier version.")
    engine.must(["rm", earlier])
    _remember(engine.key(earlier), None)


def duplicate(engine: Engine, name: str, taken: list, free) -> str:
    """The same container under another name, stopped, safe to start.

    ⚠️ Ports and volumes are given new names. Two databases on one volume
    destroy it, and two containers cannot have one port.
    """
    made = engine.made(name)
    if made.refuse:
        raise Refused(made.refuse)
    number, other = 2, f"{name}-2"
    while other in taken:
        number += 1
        other = f"{name}-{number}"
    v = made.values
    for pair in v["ports"]:
        address, colon, host = pair[0].rpartition(":")
        if host.isdigit():
            pair[0] = f"{address}{colon}{free(host)}"
    for pair in v["volumes"]:
        if not pair[0].startswith(("/", "~", ".")) \
                and not re.match(r"^[A-Za-z]:[\\/]", pair[0]):
            pair[0] = f"{other}-{pair[0][:12]}" \
                if re.fullmatch(r"[0-9a-f]{64}", pair[0]) \
                else f"{other}-{pair[0]}"
    v["ip"] = v["mac"] = ""
    v["hostname"] = "" if v["hostname"] == name else v["hostname"]
    v["aliases"] = []
    # A copy that says it belongs to a Compose project is one Compose will
    # remove or restart as its own.
    engine.must(create_argv(engine.id, other,
                            Made(v, image=made.image, extra=made.extra)), timeout=600.0)
    for network in v["networks"]:
        engine.do(["network", "connect", network, other])
    return other
