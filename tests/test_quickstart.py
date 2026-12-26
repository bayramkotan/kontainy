"""The short way to a new container: what it fills in, and what it runs."""

import pytest

from kontainy.core import quickstart as Q, templates as tpl
from kontainy.core.imageinfo import ImageFacts
from kontainy.core.plainerror import plain
from kontainy.core.providers.base import Target
from kontainy.core.providers.containers import DockerProvider, PodmanProvider

HERE = Target("default", "unix:///var/run/docker.sock")


def quiet(_port):
    return False


def form_for(name, seen=None):
    return Q.from_template(tpl.by_id(name), seen or Q.Seen(), quiet)


# --- filling it in ----------------------------------------------------------------
def test_a_database_needs_no_typing_at_all():
    form = form_for("postgres")
    assert Q.problems(form, Q.Seen()) == []
    assert len(form.secrets["POSTGRES_PASSWORD"]) == 20
    assert form.secrets != form_for("postgres").secrets


@pytest.mark.parametrize("template", Q.offered(), ids=lambda t: t.id)
def test_every_ready_one_is_complete(template):
    form = form_for(template.id)
    assert Q.problems(form, Q.Seen()) == []
    argv = Q.argv(form, DockerProvider(), HERE)
    assert "CHANGE_ME" not in " ".join(argv)
    # The image comes after every flag and before the command it is given.
    after = argv[argv.index(template.image) + 1:]
    assert after == template.command
    assert not any(a.startswith("./") for a in argv)


@pytest.mark.parametrize("template", tpl.TEMPLATES, ids=lambda t: t.id)
def test_no_template_puts_a_command_before_the_image(template):
    """⚠️ redis, minio and traefik did: `-- redis-server … redis:7`, and
    Docker took "redis-server" for the image."""
    assert "--" not in template.extra_flags
    words = template.run_command("docker").replace("\\\n", " ").split()
    at = words.index(template.image)
    assert words[at + 1:] == template.command


def test_the_engines_own_permissions_are_left_alone():
    argv = " ".join(Q.argv(form_for("nginx"), DockerProvider(), HERE))
    assert "--cap-drop" not in argv and "--read-only" not in argv


def test_a_taken_port_moves_and_says_who_has_it():
    seen = Q.Seen(ports={"5432": "db"})
    port = form_for("postgres", seen).ports[0]
    assert (port.host, port.inside) == ("5433", "5432")
    assert port.why == "5432 is in use by db"


def test_a_port_held_by_an_ordinary_program_counts_too():
    assert Q.free_port("8080", Q.Seen(), listening=lambda p: p == "8080") \
        == ("8081", "8080 is in use by another program")
    # On another machine, what listens HERE says nothing.
    assert Q.free_port("8080", Q.Seen(local=False),
                       listening=lambda p: True)[0] == "8080"


def test_one_service_on_tcp_and_udp_keeps_one_number():
    ports = form_for("pihole").ports
    assert [p.host for p in ports if p.inside == "53"] == ["5353", "5353"]


def test_a_second_database_does_not_open_the_first_ones_files():
    form = form_for("postgres", Q.Seen(names=["postgres"]))
    assert form.name == "postgres-2"
    assert form.volumes[0].name == "postgres-2-pgdata"


def test_data_in_use_is_left_alone_and_data_left_behind_comes_back():
    seen = Q.Seen(volumes=["pgdata"])
    busy = Q.settle_volumes(form_for("postgres", seen), seen,
                            lambda name: ["shop-db"])
    assert busy.volumes[0].name == "postgres-pgdata"
    free = Q.settle_volumes(form_for("postgres", seen), seen, lambda name: [])
    assert free.volumes[0].name == "pgdata" and free.volumes[0].found


def test_a_file_nobody_has_written_is_not_mounted():
    """The engine would make a folder with its name and caddy would stop."""
    form = form_for("caddy")
    assert form.folders == []
    assert "Caddyfile" not in " ".join(Q.argv(form, DockerProvider(), HERE))


def test_a_folder_is_shared_only_when_one_is_chosen():
    form = form_for("nginx")
    assert "/usr/share/nginx/html" not in " ".join(
        Q.argv(form, DockerProvider(), HERE))
    form.folders[0].path = "/home/me/my site"
    assert "/home/me/my site:/usr/share/nginx/html:ro,Z" in Q.argv(
        form, DockerProvider(), HERE)


def test_an_image_that_is_here_fills_the_form():
    facts = ImageFacts(reference="ghcr.io/me/app:2", local=True,
                       ports=["80/tcp"], volumes=["/data"])
    form = Q.from_image(facts, Q.Seen(), quiet)
    assert (form.name, form.ports[0].host, form.volumes[0].name) == (
        "app", "8080", "app-data")
    assert form.known


def test_podman_is_not_left_asking_which_registry():
    assert Q.full_reference("nginx:1", "podman") == \
        "docker.io/library/nginx:1"
    assert Q.full_reference("me/app", "podman") == "docker.io/me/app"
    for full in ("quay.io/a/b", "localhost/x:1", "host:5000/x"):
        assert Q.full_reference(full, "podman") == full
    assert Q.full_reference("nginx", "docker") == "nginx"
    assert Q.full_reference("mine:1", "podman", ["mine:1"]) == "mine:1"


def test_wrong_answers_are_named():
    seen = Q.Seen(names=["web"], ports={"8080": "web"})
    form = Q.Form("nginx", "nginx", name="web",
                  ports=[Q.Port("80", "8080"), Q.Port("81", "nope")],
                  secrets={"PASSWORD": ""}, env=["TZ"])
    text = "\n".join(Q.problems(form, seen))
    for part in ("already a container called web", "8080 is in use by web",
                 "“nope” is not a port", "Password cannot be empty",
                 "“TZ” should look like"):
        assert part in text


def test_ports_are_read_from_both_engines():
    assert Q._row_ports({"Ports": "0.0.0.0:8080->80/tcp, [::]:8080->80/tcp, "
                                  "0.0.0.0:9000-9001->9000-9001/tcp"}) == [
        "8080", "8080", "9000", "9001"]
    assert Q._row_ports({"Ports": [{"host_port": 8085}]}) == ["8085"]
    assert Q._row_ports({"Ports": None}) == []


# --- while it runs ----------------------------------------------------------------
def test_the_download_is_counted():
    bar = Q.Progress()
    bar.feed("16-alpine: Pulling from library/postgres")
    bar.feed("0a9a5dfd008f: Pulling fs layer")
    bar.feed("1b9a5dfd008f: Pulling fs layer")
    assert bar.feed("0a9a5dfd008f: Pull complete") == \
        "Downloading the image, 1 of 2 parts"
    assert bar.share == 0.5
    assert bar.feed("Status: Downloaded newer image") == "Starting"


@pytest.mark.parametrize("state, up", [
    ({"Status": "running"}, True), ({"Status": "exited"}, False),
    ({"Status": "restarting"}, False),
    ({"Status": "running", "Restarts": 2}, False)])
def test_a_container_that_dies_at_once_did_not_start(monkeypatch, state, up):
    monkeypatch.setattr(Q, "state_of", lambda *a: state)
    monkeypatch.setattr(Q, "last_words", lambda *a: "PASSWORD is not set")
    assert Q.stayed_up(None, HERE, "db", sleep=lambda s: None) == (
        (True, "") if up else (False, "PASSWORD is not set"))


def test_only_our_own_leftover_is_removed(monkeypatch):
    from kontainy.core import elevate
    ran = []

    class Ok:
        ok = True
    monkeypatch.setattr(elevate, "run",
                        lambda argv, **kw: ran.append(argv) or Ok())
    monkeypatch.setattr(Q, "state_of",
                        lambda *a: {"Status": "created", "Id": "abc"})
    assert not Q.clear_leftover(PodmanProvider(), HERE, "web", ["web"])
    assert Q.clear_leftover(PodmanProvider(), HERE, "web", [])
    assert ran[0][-2:] == ["rm", "abc"]
    monkeypatch.setattr(Q, "state_of",
                        lambda *a: {"Status": "running", "Id": "abc"})
    assert not Q.clear_leftover(PodmanProvider(), HERE, "web", [])


# --- saying it plainly ------------------------------------------------------------
@pytest.mark.parametrize("text, words", [
    ("docker: Error response from daemon: driver failed programming external "
     "connectivity on endpoint web (4f): Bind for 0.0.0.0:8080 failed: port "
     "is already allocated.", "Port 8080 is already in use"),
    ("Error: cannot listen on the TCP port: listen tcp4 :8099: bind: address "
     "already in use", "Port 8099 is already in use"),
    ('docker: Error response from daemon: Conflict. The container name "/web" '
     'is already in use by container "9f"', "a container called web"),
    ("docker: Error response from daemon: pull access denied for nope, "
     "repository does not exist", "No such image"),
    ("Error response from daemon: manifest for nginx:99 not found: manifest "
     "unknown", "That version"),
    ("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is "
     "the docker daemon running?", "not running"),
    ("write /var/lib: no space left on device", "disk is full"),
    ("docker: Error response from daemon: something new.\n\n"
     "Run 'docker run --help' for more information", "Something new."),
    ("", "without a word")])
def test_errors_say_what_to_do(text, words):
    assert words in plain(text)


def test_passwords_are_not_kept(tmp_path):
    from kontainy.utils.config import CommandHistory
    path = tmp_path / "h.jsonl"
    history = CommandHistory(path)
    history.add("docker run -e POSTGRES_PASSWORD=hunter2 -e TZ=UTC "
                "-e 'API_KEY=a b' postgres")
    text = path.read_text(encoding="utf-8")
    assert "hunter2" not in text and "POSTGRES_PASSWORD=***" in text
    assert "TZ=UTC" in text


# --- a project, in an order that works --------------------------------------------
def test_what_others_need_starts_first_and_stops_last():
    from kontainy.core import topology as T
    from tests.test_topology import item

    def names(state, verb):
        graph = T.build([
            item("web", project="p", state=state, depends="api:x:x"),
            item("api", project="p", state=state, depends="db:x:x"),
            item("db", project="p", state=state)])
        return [k[2] for k in T.together(graph, list(graph.nodes), verb)]
    assert names("exited", "start") == ["db", "api", "web"]
    assert names("running", "stop") == ["web", "api", "db"]
    assert names("running", "start") == []


# --- the release ------------------------------------------------------------------
def test_no_mac_to_be_had_does_not_stop_the_others():
    """v0.1.9: GitHub had no Apple silicon runner and nothing was built."""
    yaml = pytest.importorskip("yaml")
    from tests.test_workflow import WORKFLOW
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert "macos" not in str(jobs["tests"]["strategy"])
    for name in ("build-windows", "build-linux-appimage", "publish-pypi"):
        assert jobs[name]["needs"] == ["tests"]
        assert "macos" not in jobs[name]["runs-on"]
    for name in ("build-macos", "build-macos-arm"):
        assert "tests-macos" in jobs[name]["needs"]
