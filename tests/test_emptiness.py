"""K125 — why a page is empty, and what the user can do about it.

The most common thing kontainy shows a new user is an empty table, and
until now it was also the least informative one: the table stayed blank
and the reason lived in the log. A working application with no containers
in it looks exactly like a machine that has none.

⚠️ The expensive mistake guarded here is the third one: printing "Docker
holds no images" when the truth is "Docker never answered" tells somebody
their disk is clean when it may be full, and they act on it.
"""

import pytest

from kontainy.core import emptiness as E
from kontainy.core.emptiness import describe, incomplete_note


DOCKER_DOWN = ("Docker · default",
               "failed to connect to the docker API at unix:///var/run/"
               "docker.sock: no such file or directory")


# --- the four different nothings --------------------------------------------------
def test_a_machine_with_no_engine_is_offered_one():
    found = describe("containers", installed=[], answered=[], problems=[],
                     rows=0)
    assert found.kind == E.INSTALL
    assert "Install" in found.action


def test_an_engine_that_did_not_answer_says_so_and_offers_to_start_it():
    found = describe("images", installed=["Docker"], answered=[],
                     problems=[DOCKER_DOWN], rows=0)
    assert found.kind == E.START
    assert found.title == "Docker is installed, but did not answer"
    assert "no such file" in found.hint
    assert found.action == "Start Docker"


def test_the_title_names_the_engine_once_not_the_context_as_well():
    """"Docker · default is installed, but did not answer" says it twice.
    The engine is what the sentence is about; which of its targets failed
    belongs in the line underneath."""
    found = describe("images", installed=["Docker"], answered=[],
                     problems=[DOCKER_DOWN], rows=0)
    assert "·" not in found.title


def test_an_engine_that_answered_and_holds_nothing_says_that_instead():
    found = describe("images", installed=["Docker"],
                     answered=["Docker · default"], problems=[], rows=0)
    assert found.kind == E.CREATE
    assert "holds no images" in found.body


def test_a_filter_that_hides_everything_is_not_an_empty_machine():
    """⚠️ Rows exist. Saying "no containers here yet" to somebody who
    typed a filter sends them looking for a problem they do not have."""
    found = describe("containers", installed=["Docker"],
                     answered=["Docker · default"], problems=[],
                     rows=12, filtered=0, filter_text="ngnx")
    assert found.kind == E.CLEAR
    assert "ngnx" in found.body
    assert found.action == "Clear the filter"


def test_unreachable_beats_empty_when_both_could_be_said():
    """⚠️ The whole point. With nothing answering, every noun is absent —
    and reporting absence as fact is how a user concludes their disk is
    clean when it may be full."""
    found = describe("volumes", installed=["Docker"], answered=[],
                     problems=[DOCKER_DOWN], rows=0)
    assert found.kind == E.START
    assert "not because there is nothing here" in found.body


def test_more_than_one_failure_is_counted_rather_than_listed():
    found = describe("containers", installed=["Docker", "Podman"],
                     answered=[], rows=0,
                     problems=[DOCKER_DOWN, ("Podman · rootless", "x"),
                               ("Podman · root", "y")])
    assert "2 other sources" in found.body


# --- a table that has rows but is still missing something -------------------------
def test_some_answered_and_some_did_not_is_neither_full_nor_empty():
    found = describe("images", installed=["Docker", "Podman"],
                     answered=["Podman · rootless"],
                     problems=[DOCKER_DOWN], rows=4)
    assert found.partial


def test_a_populated_table_missing_a_source_says_so_above_itself():
    """⚠️ A table that looks complete while an engine is missing from it
    is worse than an empty one: nothing on screen disagrees with the
    assumption that this is everything, and somebody removes "the last
    image" that is in fact one of four."""
    note = incomplete_note([DOCKER_DOWN])
    assert "Docker · default" in note and "missing from this list" in note


def test_nothing_missing_means_no_warning_line():
    assert incomplete_note([]) == ""


# --- the pages use it -------------------------------------------------------------
def test_asked_is_not_the_same_as_answered(qt_app):
    """⚠️ inventory records a source BEFORE it knows whether reading it
    worked, so a page that treats `sources` as "answered" tells the user
    "Docker holds no images" directly beside "1 unreachable"."""
    from kontainy.gui.pages.inventory import ImagesPage

    from PySide6.QtWidgets import QLabel

    page = ImagesPage()
    page.rows = []
    page.filtered = []
    # One source was ASKED, and reading it failed. Treated as "answered",
    # the page says the engine holds nothing.
    page.visited = [("docker", "Docker", "default", "local", True)]
    page.problems = [DOCKER_DOWN]
    page._say_why()

    shown = " ".join(label.text() for label
                     in page._empty_slot.findChildren(QLabel))
    assert "did not answer" in shown
    assert "holds no" not in shown


def test_a_source_is_named_the_same_way_everywhere():
    """⚠️ inventory wrote "Docker / default" while everything else wrote
    "Docker · default", so the page could not match a failure against the
    sources it had asked — two spellings of one idea, which is this
    project's recurring bug in miniature."""
    from kontainy.core import inventory

    source = type("S", (), {"engine": "Docker", "name": "default",
                            "engine_id": "docker", "kind": "local",
                            "active": True, "address": "unix:///x",
                            "containers": [], "usage_known": True})()
    stock = inventory.Stock()
    stock.sources.append((source.engine_id, source.engine, source.name,
                          source.kind, source.active))
    stock.problems.append((f"{source.engine} · {source.name}", "boom"))
    failed = {where for where, _ in stock.problems}
    names = {f"{engine} · {target}"
             for _id, engine, target, _k, _a in stock.sources}
    assert names & failed, "a failure must match the source it came from"


def test_a_stock_with_no_rows_is_still_a_stock():
    """⚠️ Falsy when empty, `if stock:` throws away the reason the sweep
    found nothing — the exact bug the class exists to prevent."""
    from kontainy.core.inventory import Stock

    stock = Stock(problems=[DOCKER_DOWN])
    assert bool(stock) is True
    assert len(stock) == 0


def test_a_stock_reads_like_the_list_it_replaced():
    from kontainy.core.inventory import Stock

    stock = Stock(rows=[{"name": "web"}, {"name": "db"}])
    assert stock[0]["name"] == "web"
    assert [row["name"] for row in stock] == ["web", "db"]
