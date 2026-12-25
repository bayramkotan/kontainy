"""The map's conclusions, checked against containers whose wiring is known.

Everything here runs without Qt, so it runs on every machine CI has. The
page only draws what this decides.
"""

import pytest

from kontainy.core import topology as T

MB = 1024 ** 2


def item(name, *, state="running", code=0, oom=False, engine="docker",
         target="default", image="x:1", nets=("bridge",), project="",
         depends="", env=(), ports=None, mounts=(), memory=0, swap=0,
         status="", network_mode="", links=(), health="", aliases=()):
    bindings = {inside: [{"HostIp": "", "HostPort": port}]
                for inside, port in (ports or {}).items()}
    labels = {"com.docker.compose.project": project,
              "com.docker.compose.service": name,
              "com.docker.compose.depends_on": depends} if project else {}
    inner = {"Status": state, "ExitCode": code, "OOMKilled": oom}
    if health:
        inner["Health"] = {"Status": health}
    row = {"Names": name, "Image": image, "State": state, "Status": status}
    info = {
        "Name": "/" + name, "State": inner,
        "Config": {"Env": list(env), "Labels": labels, "Image": image},
        "HostConfig": {"Memory": memory, "MemorySwap": swap,
                       "PortBindings": bindings, "NetworkMode": network_mode,
                       "Links": list(links),
                       "RestartPolicy": {"Name": "always"}},
        "NetworkSettings": {
            "Ports": bindings if state == "running" else {},
            "Networks": {n: {"Aliases": list(aliases)} for n in nets}},
        "Mounts": list(mounts)}
    return engine, engine.capitalize(), target, row, info


def graph(*items):
    return T.build(list(items))


def one(g, name):
    return next(n for n in g.nodes.values() if n.name == name)


def uses(g, name):
    return sorted(key[2] for key in one(g, name).uses)


# --- who calls whom ----------------------------------------------------------
def test_compose_dependencies_are_connections():
    g = graph(item("web", project="shop", depends="api:service_started:true",
                   nets=["shop"]),
              item("api", project="shop", nets=["shop"],
                   depends="db:service_healthy:true,redis:service_started:x"),
              item("db", project="shop", nets=["shop"]),
              item("redis", project="shop", nets=["shop"]))
    assert uses(g, "web") == ["api"]
    assert uses(g, "api") == ["db", "redis"]
    assert [n.name for n in g.used_by(one(g, "db").key)] == ["api"]


@pytest.mark.parametrize("setting", [
    "DATABASE_URL=postgres://user:secret@db:5432/app",
    "REDIS=db:6379", "DB_HOST=db", "KAFKA_BROKERS=other,db",
    "URLS=http://x.example/ http://db/health"])
def test_an_address_in_a_setting_is_a_connection(setting):
    g = graph(item("app", nets=["n"], env=[setting]), item("db", nets=["n"]))
    assert uses(g, "app") == ["db"]


@pytest.mark.parametrize("setting", [
    "POSTGRES_USER=db", "POSTGRES_DB=db", "NOTE=the db is nice",
    "PATH=/usr/bin:/db", "DATABASE_URL=postgres://db:pw@elsewhere:5432/db"])
def test_a_name_that_is_not_an_address_is_not_a_connection(setting):
    g = graph(item("app", nets=["n"], env=[setting]), item("db", nets=["n"]))
    assert uses(g, "app") == []


def test_an_address_needs_a_network_in_common():
    apart = graph(item("app", nets=["a"], env=["DB_HOST=db"]),
                  item("db", nets=["b"]))
    default = graph(item("app", env=["DB_HOST=db"]), item("db"))
    assert uses(apart, "app") == uses(default, "app") == []


def test_the_same_name_on_another_engine_is_another_container():
    g = graph(item("app", nets=["n"], env=["DB_HOST=db"]),
              item("db", nets=["n"], engine="podman", target="(local)"))
    assert uses(g, "app") == []


def test_a_shared_network_stack_and_a_link_are_connections():
    g = graph(item("vpn"), item("torrent", network_mode="container:vpn"),
              item("old", links=["/vpn:/old/gateway"]))
    assert uses(g, "torrent") == uses(g, "old") == ["vpn"]


def test_no_setting_value_is_kept_anywhere():
    """⚠️ They hold passwords."""
    g = graph(item("app", nets=["n"],
                   env=["DATABASE_URL=postgres://u:hunter2@db:5432/x"]),
              item("db", nets=["n"]))
    assert "hunter2" not in repr(g)


# --- what state means --------------------------------------------------------
@pytest.mark.parametrize("state,code,oom,expected", [
    ("running", 0, False, T.RUNNING), ("exited", 0, False, T.STOPPED),
    ("exited", 137, False, T.STOPPED), ("exited", 143, False, T.STOPPED),
    ("exited", 137, True, T.FAILED), ("exited", 1, False, T.FAILED),
    ("restarting", 1, False, T.FAILED), ("dead", 0, False, T.FAILED),
    ("created", 0, False, T.STOPPED)])
def test_stopped_and_failed_are_told_apart(state, code, oom, expected):
    """`docker stop` leaves 137 behind too. Only the kernel's own flag says
    which of the two it was."""
    g = graph(item("x", state=state, code=code, oom=oom))
    assert one(g, "x").state == expected


def test_a_stopped_container_still_shows_its_port():
    """NetworkSettings is empty then, and that address is exactly what
    somebody is wondering about."""
    g = graph(item("x", state="exited", ports={"80/tcp": "8080"}))
    assert one(g, "x").ports == [("8080", "80/tcp")]


def test_the_consequences_name_the_callers_and_the_addresses():
    down = graph(item("web", project="p", depends="api:x:x"),
                 item("api", project="p", state="exited", code=137, oom=True,
                      ports={"9090/tcp": "9090"}, memory=512 * MB))
    said = " ".join(T.consequences(down, one(down, "api")))
    assert "web uses api and cannot reach it." in said
    assert "localhost:9090 does not answer." in said
    assert "512 MB limit" in T.reason(one(down, "api"))
    up = graph(item("web", project="p", depends="api:x:x"),
               item("api", project="p", ports={"9090/tcp": "9090"}))
    assert "would" in " ".join(T.consequences(up, one(up, "api")))


def test_the_memory_fix_moves_the_swap_ceiling_too():
    """Docker refuses a limit above the memory-plus-swap one."""
    from kontainy.core.providers import by_id

    class Target:
        name = "default"
    node = one(graph(item("api", state="exited", code=137, oom=True,
                          memory=512 * MB, swap=1024 * MB)), "api")
    made = T.raise_memory(by_id("docker"), Target(), node)
    update, start = made.shell_text.splitlines()
    assert f"--memory {1024 * MB} " in update
    assert f"--memory-swap {1536 * MB} " in update
    assert start.endswith("start api")
    assert made.label == "Raise to 1 GB and start"


# --- the picture -------------------------------------------------------------
def _busy():
    volume = {"Type": "volume", "Name": "data", "Destination": "/d"}
    return graph(
        item("web", project="p", depends="api:x:x", ports={"80/tcp": "80"}),
        item("api", project="p", depends="db:x:x,redis:x:x",
             ports={"9/tcp": "90"}, state="exited", code=1),
        item("db", project="p", mounts=[volume], ports={"5/tcp": "54"}),
        item("redis", project="p", ports={"6/tcp": "63"}, mounts=[volume]),
        *[item(f"solo{i}", ports={"1/tcp": str(7000 + i)}) for i in range(7)],
        item("wiki", engine="podman", target="(local)", mounts=[volume]))


def _overlap(a, b):
    return a.x < b.x + b.w and b.x < a.x + a.w and \
        a.y < b.y + b.h and b.y < a.y + a.h


def test_nothing_is_drawn_on_top_of_anything_else():
    plan = T.arrange(_busy())
    for boxes in (list(plan.nodes.values()), plan.ports, plan.stores,
                  plan.groups):
        for i, a in enumerate(boxes):
            assert not any(_overlap(a, b) for b in boxes[i + 1:]), a.title


def test_every_container_is_inside_its_own_group():
    plan = T.arrange(_busy())
    for key, box in plan.nodes.items():
        group = plan.groups[plan.group_of[key]]
        assert group.x <= box.x and box.x + box.w <= group.x + group.w
        assert group.y <= box.y and box.y + box.h <= group.y + group.h
    assert plan.width >= max(b.x + b.w for b in plan.stores)
    assert plan.height >= max(b.y + b.h for b in plan.groups)


def test_a_caller_is_left_of_what_it_calls():
    g = _busy()
    plan = T.arrange(g)
    at = {key[2]: box.x for key, box in plan.nodes.items()}
    assert at["web"] < at["api"] < at["db"] == at["redis"]


def test_a_volume_of_the_same_name_on_two_engines_is_two_volumes():
    assert len(T.arrange(_busy()).stores) == 2


def test_only_what_should_work_and_does_not_is_marked_broken():
    plan = T.arrange(graph(
        item("a", project="p", depends="b:x:x"),
        item("b", project="p", state="exited", code=1),
        item("off", state="exited", ports={"1/tcp": "1"})))
    call = next(w for w in plan.wires if w.kind == "call")
    port = next(w for w in plan.wires if w.kind == "port")
    assert call.broken and not port.broken and port.idle


def test_containers_that_call_each_other_do_not_hang_it():
    loop = [item(f"n{i}", project="p", depends=f"n{(i + 1) % 30}:x:x")
            for i in range(30)]
    assert len(T.arrange(graph(*loop)).nodes) == 30
    assert len(T.arrange(graph(*loop[:3])).nodes) == 3


def test_an_empty_machine_is_an_empty_map():
    plan = T.arrange(T.Graph())
    assert plan.nodes == {} and plan.wires == []


# --- the settings file -------------------------------------------------------
def test_old_defaults_move_once_and_choices_stay(tmp_path):
    import json
    from kontainy.utils.config import Config
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"theme": "dark-kontainy",
                                "start_page": "overview"}), encoding="utf-8")
    first = Config(path)
    assert (first.get("theme"), first.get("start_page")) == ("auto", "map")
    first.set("theme", "dark-kontainy")
    assert Config(path).get("theme") == "dark-kontainy"
    path.write_text(json.dumps({"theme": "dark-dracula"}), encoding="utf-8")
    assert Config(path).get("theme") == "dark-dracula"
