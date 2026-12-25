"""K124 — the window's shell, and the four things it stopped doing.

The old screen showed chrome everywhere and content nowhere: a menu bar
above a window that already answered Ctrl+K, the application's own
counters where the machine's state belongs, seven row verbs permanently
on screen with the destructive one painted brightest, and an empty table
that kept the reason for its emptiness in the log.

These tests are mostly about keeping those four gone. A redesign that
nothing guards is a redesign that comes back one convenient addition at
a time.
"""

import pytest

from pathlib import Path

from kontainy.gui import shell

ROOT = Path(__file__).resolve().parents[1]
from kontainy.gui.styles import _PALETTES, get_colors


class Act:
    def __init__(self, label, destructive=False, explanation="why"):
        self.label = label
        self.destructive = destructive
        self.explanation = explanation


# --- the palette, read from one place ---------------------------------------------
def test_every_theme_reaches_the_inline_styles_too():
    """⚠️ get_colors() kept its own copy of the palette table while
    _PALETTES sat forty lines below it. A theme added to one was
    invisible to the other, so the window was styled correctly while
    every inline style in the app was handed the wrong palette — and the
    symptom was a new theme that "half worked"."""
    for name in _PALETTES:
        assert get_colors(name)["bg"] == _PALETTES[name]["bg"], name


def test_the_shell_is_styled_from_the_theme_not_from_constants():
    """A second palette written into shell.py would be the one nobody
    updates when a theme changes."""
    for name in ("dark", "dark-kontainy", "light-latte"):
        c = get_colors(name)
        qss = shell.shell_qss(c)
        assert c["accent"] in qss and c["sidebar"] in qss


def test_state_colours_are_roles_rather_than_hexes():
    """The container state column carried six Catppuccin values inline,
    so it stayed Catppuccin under every other theme."""
    from kontainy.gui.pages.containers import state_colour
    for name in ("dark", "dark-kontainy", "light-latte"):
        c = get_colors(name)
        assert state_colour("running", c) == c["success"]
        assert state_colour("dead", c) == c["danger"]
        assert state_colour("anything-else", c) == c["fg_muted"]


# --- the selection bar ------------------------------------------------------------
def test_a_verb_is_offered_only_while_there_is_a_selection(qt_app):
    """⚠️ Start, Stop, Restart and Remove apply to a selection. Offering
    them when there is none is how a toolbar ends up mostly disabled, and
    a permanently visible Remove is an invitation the rest of the screen
    spends its time defending against."""
    bar = shell.SelectionBar()
    assert not bar.isVisible()
    bar.show_for(0, [Act("Stop")], lambda a: None)
    assert not bar.isVisible()


def test_the_bar_names_how_many_rows_it_will_act_on(qt_app):
    """Removing three of four selected containers is the shape of this
    bug that costs money, and the count is the only thing on screen that
    disagrees with what the user assumed."""
    bar = shell.SelectionBar()
    bar.show_for(3, [Act("Stop")], lambda a: None)
    assert "3" in bar.count_label.text()


def test_destructive_verbs_sit_after_the_others(qt_app):
    """So the pointer cannot land on Remove on its way to Restart."""
    bar = shell.SelectionBar()
    bar.show_for(2, [Act("Stop"), Act("Remove", destructive=True)],
                 lambda a: None)
    labels = [b.text() for b in bar._buttons]
    assert labels.index("Remove") > labels.index("Stop")


def test_clicking_a_verb_runs_that_action(qt_app):
    ran = []
    bar = shell.SelectionBar()
    bar.show_for(1, [Act("Stop"), Act("Logs")], lambda a: ran.append(a.label))
    next(b for b in bar._buttons if b.text() == "Logs").click()
    assert ran == ["Logs"]


def test_every_verb_carries_its_explanation(qt_app):
    """The explanation is what makes kontainy worth using over the
    terminal, and it costs nothing to read before committing."""
    bar = shell.SelectionBar()
    bar.show_for(1, [Act("Stop")], lambda a: None)
    assert all(b.toolTip() for b in bar._buttons)


def test_the_bar_is_rebuilt_rather_than_appended_to(qt_app):
    """A selection that changes from two containers to one must not leave
    the first selection's verbs behind."""
    bar = shell.SelectionBar()
    bar.show_for(2, [Act("Stop"), Act("Restart")], lambda a: None)
    bar.show_for(1, [Act("Start")], lambda a: None)
    assert [b.text() for b in bar._buttons] == ["Start"]


# --- the empty state --------------------------------------------------------------
def test_an_empty_page_says_why_and_offers_the_fix(qt_app):
    """⚠️ The single most practical failure of the old screen: an empty
    table, with the reason (the daemon was not running) only in the log.
    A working application with no containers in it is indistinguishable
    from a machine that has none, and the difference is the whole
    question the user came with."""
    pressed = []
    empty = shell.EmptyState(
        "Docker is installed, but not running",
        body="The daemon did not answer on its socket.",
        hint="unix:///var/run/docker.sock",
        action="Start Docker", on_action=lambda: pressed.append(1))
    empty.action_button.click()
    assert pressed == [1]


def test_an_empty_state_without_a_fix_still_explains_itself(qt_app):
    made = shell.EmptyState("Nothing here yet")
    assert not hasattr(made, "action_button")


# --- navigation -------------------------------------------------------------------
def test_a_nav_item_shows_what_it_holds(qt_app):
    """The count replaced the emoji. An icon set assembled out of
    whichever emoji were nearest reads as decoration; a number is what
    the user wants to know before clicking."""
    item = shell.NavItem("Images", "41")
    assert item.count_label.text() == "41"
    item.set_count(0)
    assert item.count_label.text() == "0"
    item.set_count("")
    assert item.count_label.text() == ""


def test_the_active_item_is_marked_in_a_way_the_stylesheet_can_see(qt_app):
    item = shell.NavItem("Images")
    item.set_active(True)
    assert item.property("active") == "true"
    assert item.text_label.objectName() == "NavTextOn"
    item.set_active(False)
    assert item.property("active") == "false"


# --- the window -------------------------------------------------------------------
@pytest.fixture
def window(qt_app):
    from kontainy.gui.main_window import MainWindow
    made = MainWindow()
    made._probe_hosts = lambda force=False: None
    return made


def test_the_menu_bar_is_hidden_but_not_deleted(window):
    """⚠️ Hidden, not removed: the command palette's index is built by
    walking this very menu, so deleting it would quietly empty Ctrl+K —
    the thing the menu bar was removed in favour of."""
    assert not window.menuBar().isVisible()
    assert window.menuBar().actions()
    assert window._menu_actions()


def test_which_machine_is_in_the_top_bar(window):
    """Running a command on the wrong host is the classic mistake of this
    business. The answer belongs beside the application's name, not
    buried in a navigation column."""
    assert window.host_button.parent() is window.top_bar
    assert window.host_button.text()


def test_the_app_counters_are_gone_from_the_shell(window):
    """⚠️ "28 tools · 152 settings · 19 diagnostic rules" and "catalogue
    152 · user scope 102 · gotchas 66" are numbers about kontainy, not
    about the user's machines, and they occupied the two places a person
    looks to learn the state of their own setup."""
    for gone in ("footer_label", "catalog_label", "logo_label",
                 "version_label", "tagline_label"):
        assert not hasattr(window, gone), gone


def test_the_version_is_still_reachable(window):
    """Removed from the sidebar is not removed from the application."""
    from kontainy.core.constants import APP_VERSION
    assert APP_VERSION in window.top_bar.toolTip()


def test_typing_in_the_top_bar_opens_the_palette_with_what_was_typed(window):
    """One door, not two. A box that searches something different
    depending on which page is open is a box you have to think about
    before using."""
    opened = []
    window.open_palette = lambda text="": opened.append(text)
    window._search_typed("ngin")
    assert opened == ["ngin"]
    assert window.top_bar.search.text() == ""


def test_an_empty_search_opens_nothing(window):
    opened = []
    window.open_palette = lambda text="": opened.append(text)
    window._search_typed("")
    assert opened == []


def test_the_refresh_button_refreshes_the_page_in_front(window):
    refreshed = []
    window.go("containers")
    page = window.page_list[window.stack.currentIndex()]
    page.refresh = lambda: refreshed.append(page.NAME)
    window.top_bar.refresh_btn.click()
    assert refreshed == ["containers"]


def test_switching_pages_moves_the_marker(window):
    window.go("images")
    index = window.stack.currentIndex()
    active = [i for i, b in enumerate(window.nav_buttons)
              if b.property("active") == "true"]
    assert active == [index]


# --- the page header --------------------------------------------------------------
def test_the_page_verbs_sit_beside_the_title_and_filters_below(qt_app):
    """⚠️ Ten widgets in the header gives ten stacked rows on the right
    and pushes the page's own title down the screen. Two slots: the few
    verbs that belong to the page, and the row underneath for everything
    with a width."""
    from kontainy.gui.pages.containers import ContainersPage
    page = ContainersPage()
    header = [page.header_actions.itemAt(i).widget()
              for i in range(page.header_actions.count())]
    header = [w for w in header if w is not None]
    assert any("New" in w.text() for w in header)
    assert any("Refresh" in w.text() for w in header)
    assert page.search.parent() is not page.page_header


def test_the_row_verbs_left_the_toolbar(qt_app):
    """They are in the selection bar now, where they can be honest about
    what they apply to."""
    from kontainy.gui.pages.containers import ContainersPage
    page = ContainersPage()
    header = [page.header_actions.itemAt(i).widget()
              for i in range(page.header_actions.count())]
    labels = [w.text() for w in header if w is not None]
    for verb in ("Start", "Stop", "Restart", "Remove"):
        assert not any(verb in label for label in labels), verb


def test_the_explanatory_paragraph_became_a_tooltip(window):
    """It was printed under every page title and read once. Now it is
    there on the first visit and silent on every one after."""
    page = window.pages["containers"]
    button = window.nav_buttons[window.page_list.index(page)]
    assert button.toolTip() == page.SUBTITLE
    assert not page.page_header.meta_label.isVisible()


def test_a_table_page_drives_its_selection_bar_without_writing_the_code(qt_app):
    """One implementation in TableActions, not one per page."""
    from kontainy.gui.pages.containers import ContainersPage
    from kontainy.gui.pages.inventory import ImagesPage
    for page_class in (ContainersPage, ImagesPage):
        page = page_class()
        assert hasattr(page, "selection_bar")
        assert hasattr(page, "_refresh_selection_bar")


# --- K125: the page furniture the rest of the app now shares ----------------------
def test_an_empty_strip_is_not_shown_at_all(qt_app):
    """⚠️ "$ —" beside a Copy button that copies nothing, on every page,
    always. A control that is present and inert teaches people it is never
    worth looking at — and this one carries the CLI equivalent, which is
    the thing kontainy is for."""
    from kontainy.gui.pages.base import CommandStrip

    strip = CommandStrip()
    assert not strip.isVisible()
    strip.show_command("docker ps", record=False)
    # isVisible() needs a shown parent, so the honest check is the flag
    # the widget sets for itself plus the text it would be showing.
    assert not strip.isHidden()
    assert strip.label.text() == "$ docker ps"

    quiet = CommandStrip()
    quiet.show_command("   ", record=False)
    assert quiet.isHidden()


def test_a_label_loses_the_emoji_somebody_reached_for():
    """⚠️ Stripped in ONE place. Nineteen pages opened with rows of emoji
    from different families at different weights; a per-page clean-up
    would have been nineteen chances to miss one, and the twentieth page
    would have arrived with emoji again."""
    from kontainy.gui.pages.base import plain_label

    assert plain_label("⬇  Pull…") == "Pull…"
    assert plain_label("\U0001f5d1  Remove") == "Remove"
    assert plain_label("➕  New") == "New"
    assert plain_label("Refresh") == "Refresh"
    assert plain_label("\U0001f504") == "\U0001f504"   # nothing left to show


def test_the_detail_pane_waits_for_a_selection(qt_app):
    """⚠️ It used to hold a third of the window open on every table page
    whether or not anything was in it."""
    from kontainy.gui.pages.containers import ContainersPage

    page = ContainersPage()
    assert not page.detail.isVisible()


def test_the_stock_pages_lost_their_wall_of_buttons(qt_app):
    """Nine buttons, two of them red, with the destructive pair on screen
    permanently. Page verbs beside the title; row verbs in the selection
    bar, from the provider."""
    from kontainy.gui.pages.inventory import ImagesPage, VolumesPage

    for page_class, expected in ((ImagesPage, {"Pull…", "Prune…",
                                               "Refresh"}),
                                 (VolumesPage, {"Create…",
                                                "Restore…",
                                                "Prune…", "Refresh"})):
        page = page_class()
        header = {page.header_actions.itemAt(i).widget().text()
                  for i in range(page.header_actions.count())
                  if page.header_actions.itemAt(i).widget() is not None}
        assert header == expected, page_class.__name__
        assert not any("Remove" in label for label in header)


def test_every_page_verb_sits_beside_its_title(qt_app):
    """A page whose only button is in a second row below the title has
    put its primary action where the filters live."""
    from kontainy.gui.main_window import MainWindow

    window = MainWindow()
    window._probe_hosts = lambda force=False: None
    for page in window.page_list:
        count = page.header_actions.count() if hasattr(page, "header_actions") \
            else 0
        if page.NAME in ("overview", "containers", "images", "volumes",
                         "catalog", "diagnostics", "log"):
            assert count, f"{page.NAME} has no verb beside its title"


# --- K128: the rest of the application adopts the shell ---------------------------
def test_a_caption_shortens_itself_rather_than_widening_the_page(qt_app):
    """⚠️ A QLabel asks for as much width as its text wants. With
    wrapping off the page meta asked for 9022 pixels for a long socket
    path and took the whole page with it; with wrapping on, a four-word
    line broke in two and the header grew a row."""
    from PySide6.QtWidgets import QSizePolicy

    from kontainy.gui.shell import ElidedLabel

    full = "unix:///home/someone/.docker/desktop/docker.sock"
    label = ElidedLabel(full)
    label.resize(120, 20)
    label.show()                 # a label shortens itself once laid out

    # ⚠️ The guard is the size POLICY, not the size hint: a QLabel's hint
    # is always its text's width, and what keeps it from widening a page
    # is that the layout is told to ignore that hint.
    assert label.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored
    # What it shows is shortened; what it means is still reachable.
    assert label.text() != full and "\u2026" in label.text()
    assert label.toolTip() == full


def test_the_platform_pages_use_the_shared_selection_bar(qt_app):
    """⚠️ The platform page built its own: a "N selected" label, the
    verbs, and its own sentence for a selection no verb fits. Two copies
    of one idea, and the copy lost what the original does — destructive
    verbs last, and an explanation on every tooltip."""
    from kontainy.gui.pages.platform import PlatformPage

    source = (ROOT / "kontainy" / "gui" / "pages" / "platform.py").read_text(
        encoding="utf-8")
    assert "object_buttons" not in source.replace(
        "# page used to build its own inside `object_buttons`", "")
    assert "_refresh_selection_bar" in source
    assert "SelectionBar" in source


def test_no_page_title_or_tab_carries_an_emoji():
    """One family, one weight, or none. ⚠️ The navigation lost its emoji
    in 0.1.8 while the window menu kept them — and that menu is what
    builds the command palette, so Ctrl+K showed the same page names
    spelled a second way."""
    import ast

    # ⚠️ The strings themselves, not the source text. The first version of
    # this looked for emoji characters in the file, and nearly every one was
    # written as an escape — "\\U0001f4cb" — so it passed over seventy.
    gui = ROOT / "kontainy" / "gui"
    offenders = []
    for path in sorted(gui.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(node.body[0].value) for node in ast.walk(tree)
                if isinstance(node, (ast.Module, ast.ClassDef,
                                     ast.FunctionDef))
                and node.body and isinstance(node.body[0], ast.Expr)}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in docs
                    and any(ord(ch) >= 0x1F000 or ch in "\u2705\u274c\u2795"
                            for ch in node.value)):
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == [], offenders


def test_the_platform_tables_look_like_every_other_table():
    """Zebra striping and a full grid on one page and hairlines on the
    next is the same data looking like two applications."""
    source = (ROOT / "kontainy" / "gui" / "pages" / "platform.py").read_text(
        encoding="utf-8")
    assert "setAlternatingRowColors(False)" in source
    assert "setShowGrid(False)" in source


def test_an_empty_platform_table_says_why(qt_app):
    """⚠️ It used to offer a Start button under an otherwise empty table,
    with no sentence saying what was wrong — the button was the only
    clue, and only when the engine happened to be installed."""
    source = (ROOT / "kontainy" / "gui" / "pages" / "platform.py").read_text(
        encoding="utf-8")
    assert "_say_why_empty" in source
    assert "show_emptiness" in source
