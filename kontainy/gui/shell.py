"""kontainy — the window's shell: top bar, navigation, page furniture.

Why this file exists
--------------------
Everything here used to be written inline in `main_window.py` and
`pages/base.py`, and the screen it produced showed chrome everywhere and
content nowhere:

  · A native menubar above a window that already had Ctrl+K.
  · The app's own counters in the sidebar footer ("28 tools · 152
    settings · 19 diagnostic rules") and in the status bar ("catalogue
    152 · user scope 102 · gotchas 66"). Those are numbers about
    kontainy, not about the user's machines, and they sat where the
    machine's own state belongs.
  · Row verbs — Start, Stop, Restart, Remove — in the page toolbar, so
    seven equal buttons were permanently on screen and mostly disabled,
    with the destructive one painted the brightest colour of the lot.
  · An empty table that said nothing. The reason it was empty (the
    daemon was not running) existed only in the log, which is the single
    most practical failure the old screen had.

The pieces below are the answer to those four, and they are here rather
than in each page so that there is ONE of each. This project has paid
for second hand-written copies often enough: the `--connection (local)`
flag, the menu action list, the qt_app fixture.

Colours come from the active theme through `get_colors`, never from
constants in this file, so all thirteen themes keep working.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from ..core.appicon import app_icon


# ── the stylesheet for everything in this file ────────────────────────
def shell_qss(c: dict) -> str:
    """The shell's styling, derived from the active theme's palette.

    ⚠️ Built from `c`, not from literals. A second palette written here
    would be a second truth about what colour this application is, and
    it would be the one that never got updated when a theme changed.
    """
    mono = ('"JetBrains Mono", "Cascadia Mono", "SF Mono", "Menlo", '
            '"DejaVu Sans Mono", monospace')
    return f"""
QLabel {{ background: transparent; }}

QFrame#TopBar {{ background: {c['sidebar']}; border-bottom: 1px solid {c['border']}; }}
QLabel#AppMark {{ font-size: {c['fs_base'] + 1}px; font-weight: 700;
                  letter-spacing: 0.3px; color: {c['fg']}; }}

QPushButton#hostButton {{
    background: {c['input_bg']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 5px 12px; color: {c['fg']};
    text-align: left;
}}
QPushButton#hostButton:hover {{ border-color: {c['accent']}; }}

QLineEdit#ShellSearch {{
    background: {c['card']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 0px 10px; color: {c['fg']};
    min-height: 30px; max-height: 30px;
}}
QLineEdit#ShellSearch:focus {{ border-color: {c['accent']};
                               background: {c['input_bg']}; }}

QPushButton#TopTab {{
    background: transparent; border: 0; border-radius: 6px;
    color: {c['fg_muted']}; font-size: {c['fs_base'] + 1}px;
    font-weight: 600; padding: 7px 13px;
}}
QPushButton#TopTab:hover {{ background: {c['hover']}; color: {c['fg']}; }}
QPushButton#TopTab[active="true"] {{ background: {c['active']};
                                     color: {c['fg']}; }}

QPushButton#IconGhost {{
    background: transparent; border: 0; color: {c['fg_muted']};
    font-size: {c['fs_base'] + 2}px; padding: 0px;
}}
QPushButton#IconGhost:hover {{ background: {c['hover']}; border-radius: 6px;
                               color: {c['fg']}; }}

#sidebar QScrollBar:vertical {{ background: transparent; width: 6px; }}
#sidebar QScrollBar::handle:vertical {{ border-radius: 3px; }}

/* ── navigation ───────────────────────────────────────────── */
QPushButton#NavItem {{
    border: 0; border-left: 2px solid transparent;
    background: transparent; text-align: left; padding: 0px;
}}
QPushButton#NavItem:hover {{ background: {c['hover']}; }}
QPushButton#NavItem[active="true"] {{
    background: {c['hover']}; border-left: 2px solid {c['accent']};
}}
QLabel#NavText   {{ color: {c['fg_muted']}; font-size: {c['fs_base']}px; }}
QLabel#NavTextOn {{ color: {c['fg']}; font-size: {c['fs_base']}px;
                    font-weight: 600; }}
QLabel#NavCount  {{ color: {c['disabled_fg']}; font-size: {c['fs_small']}px;
                    font-family: {mono}; }}
QLabel#SidebarSection {{
    color: {c['disabled_fg']}; font-size: {max(c['fs_tiny'] - 1, 9)}px;
    font-weight: 700; letter-spacing: 1.2px; padding: 16px 16px 6px 16px;
}}

/* ── page furniture ───────────────────────────────────────── */
QLabel#PageTitle {{ font-size: {c['fs_subheader'] + 5}px; font-weight: 600;
                    color: {c['fg']}; }}
QLabel#PageMeta  {{ color: {c['disabled_fg']}; font-size: {c['fs_small'] + 1}px; }}

QWidget#SelectionBar {{
    background: {c['hover']}; border: 1px solid {c['accent']};
    border-radius: 6px;
}}
QLabel#SelectionCount {{ color: {c['accent']}; font-weight: 600; }}

QLabel#EmptyGlyph {{ color: {c['border']}; font-size: {c['fs_header'] + 22}px; }}
QLabel#EmptyTitle {{ font-size: {c['fs_subheader'] + 1}px; font-weight: 600;
                     color: {c['fg']}; }}
QLabel#EmptyBody  {{ color: {c['fg_muted']}; font-size: {c['fs_base']}px; }}
QLabel#EmptyHint  {{ color: {c['disabled_fg']}; font-size: {c['fs_small'] + 1}px;
                     font-family: {mono}; }}
"""


class ElidedLabel(QLabel):
    """One line that shortens itself instead of widening the window.

    ⚠️ A QLabel asks for as much width as its text wants. With wrapping
    off it asked for 9022 pixels for a long socket path and took the page
    with it; with wrapping on, a four-word line broke into two and the
    header grew a row. Neither is what a one-line caption should do: it
    should say as much as fits and end in an ellipsis.

    The full text is always on the tooltip, so nothing is lost — which is
    the difference between eliding and truncating.
    """

    def __init__(self, text: str = ""):
        super().__init__(text)
        self._full = text
        self.setWordWrap(False)
        self.setToolTip(text)
        # Ignored width: the label never asks the layout for room, so it
        # cannot be the widget that decides how wide a page is.
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text: str) -> None:        # noqa: N802 (Qt's name)
        self._full = text or ""
        self.setToolTip(self._full if self._full else "")
        super().setText(self._full)
        self._shorten()

    def resizeEvent(self, event):                # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._shorten()

    def showEvent(self, event):                  # noqa: N802 (Qt's name)
        # ⚠️ A label built before its page is laid out has the default
        # 640px width, so the first paint showed the full text and only
        # the first resize shortened it — a caption that flickered from
        # long to short as the window opened.
        super().showEvent(event)
        self._shorten()

    def _shorten(self) -> None:
        if not self._full:
            return
        metrics = QFontMetrics(self.font())
        room = max(self.width() - 2, 0)
        if not room:
            return
        super().setText(metrics.elidedText(self._full, Qt.ElideRight, room))


# ── top bar ───────────────────────────────────────────────────────────
class TopBar(QFrame):
    """Identity, which machine, and the way in to everything else.

    The host button is passed in rather than built here: the window owns
    it, several tests reach for `window.host_button`, and moving a widget
    is not a reason to give it a second implementation.
    """

    search_typed = Signal(str)

    #: The pages people come for. Everything else is one press away, in
    #: the list the first button opens and in Ctrl+K.
    TABS = (("map", "Map"), ("images", "Images"), ("volumes", "Volumes"),
            ("catalog", "Settings"))
    #: Pages that are another view of a tab, so the bar does not claim you
    #: have left it.
    SAME_AS = {"containers": "map"}

    tab_chosen = Signal(str)

    def __init__(self, app_name: str, host_button: QPushButton,
                 on_search, on_refresh, on_more=None, on_pages=None):
        super().__init__()
        self.setObjectName("TopBar")
        self.setFixedHeight(48)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(8)

        self.pages_btn = QPushButton()
        self.pages_btn.setObjectName("IconGhost")
        self.pages_btn.setFixedSize(34, 34)
        self.pages_btn.setAccessibleName("All pages")
        self.pages_btn.setToolTip("Show or hide the list of every page")
        if on_pages is not None:
            self.pages_btn.clicked.connect(on_pages)
        lay.addWidget(self.pages_btn)

        dot = QLabel()
        dot.setFixedSize(22, 22)
        icon = app_icon()
        if not icon.isNull():
            dot.setPixmap(icon.pixmap(QSize(22, 22), self.devicePixelRatioF()))
        mark = QLabel(app_name)
        mark.setObjectName("AppMark")
        lay.addWidget(dot)
        lay.addWidget(mark)
        lay.addSpacing(10)
        self.tabs = {}
        for name, words in self.TABS:
            tab = QPushButton(words)
            tab.setObjectName("TopTab")
            tab.setCursor(Qt.PointingHandCursor)
            tab.clicked.connect(
                lambda _=False, n=name: self.tab_chosen.emit(n))
            self.tabs[name] = tab
            lay.addWidget(tab)
        lay.addSpacing(10)

        self.search = QLineEdit()
        self.search.setObjectName("ShellSearch")
        self.search.setPlaceholderText(
            "Search everything, Ctrl K")
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(460)
        self.search.setClearButtonEnabled(True)
        # Typing here is the same door as Ctrl+K, so it opens the palette
        # rather than filtering some page the user is not looking at.
        self.search.textEdited.connect(on_search)
        lay.addWidget(self.search, 3)
        lay.addStretch(1)
        lay.addWidget(host_button)

        self.refresh_btn = QPushButton("↻")
        self.refresh_btn.setObjectName("IconGhost")
        self.refresh_btn.setFixedSize(30, 30)
        self.refresh_btn.setToolTip("Refresh this page")
        self.refresh_btn.clicked.connect(on_refresh)
        lay.addWidget(self.refresh_btn)

        self.more_btn = QPushButton("\u22ef")
        self.more_btn.setObjectName("IconGhost")
        self.more_btn.setFixedSize(30, 30)
        self.more_btn.setToolTip("Everything the menu bar used to hold")
        if on_more is not None:
            self.more_btn.clicked.connect(on_more)
        lay.addWidget(self.more_btn)


    def mark(self, page: str) -> None:
        """Underline the tab this page belongs to, or none of them."""
        page = self.SAME_AS.get(page, page)
        for name, tab in self.tabs.items():
            tab.setProperty("active", "true" if name == page else "false")
            tab.style().unpolish(tab)
            tab.style().polish(tab)


# ── navigation ────────────────────────────────────────────────────────
class NavItem(QPushButton):
    """One row of the sidebar: what it is, and how many there are.

    The count replaces the emoji the old sidebar carried. An icon set
    assembled out of whatever emoji were nearest reads as decoration at
    best; a number is the thing the user actually wants to know before
    clicking.
    """

    def __init__(self, title: str, count: str = ""):
        super().__init__("")
        self.setObjectName("NavItem")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(32)
        self.setProperty("active", "false")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(8)
        self.text_label = QLabel(title)
        self.text_label.setObjectName("NavText")
        lay.addWidget(self.text_label)
        lay.addStretch(1)
        self.count_label = QLabel(count)
        self.count_label.setObjectName("NavCount")
        lay.addWidget(self.count_label)

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.text_label.setObjectName("NavTextOn" if active else "NavText")
        for widget in (self, self.text_label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def set_count(self, count) -> None:
        self.count_label.setText("" if count in (None, "") else str(count))


# ── page furniture ────────────────────────────────────────────────────
class PageHeader(QWidget):
    """Title and one line of context on the left, this page's verbs right.

    The old header stacked a 22px title, a wrapped paragraph of prose and
    then a wrapping row of buttons — three bands of furniture before any
    content. The paragraph is kept as the navigation tooltip, where it is
    read once rather than every visit.
    """

    def __init__(self, title: str, meta: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        ll.addWidget(self.title_label)
        self.meta_label = ElidedLabel(meta)
        self.meta_label.setObjectName("PageMeta")
        self.meta_label.setVisible(bool(meta))
        ll.addWidget(self.meta_label)
        # The left side takes the slack itself. Beside a stretch it was as
        # wide as the TITLE, and the caption under it was cut to that.
        lay.addWidget(left, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def set_meta(self, text: str) -> None:
        self.meta_label.setText(text)
        self.meta_label.setVisible(bool(text))


class SelectionBar(QWidget):
    """The row verbs, present only while there is a selection to apply them to.

    ⚠️ This is why Start/Stop/Restart/Remove left the toolbar. A verb that
    applies to a selection cannot be honestly offered when there is none,
    and a permanently visible Remove button is an invitation the rest of
    the screen spends its time defending against.
    """

    cleared = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("SelectionBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(40)
        self.setVisible(False)

        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(12, 0, 8, 0)
        self._lay.setSpacing(6)
        self.count_label = QLabel()
        self.count_label.setObjectName("SelectionCount")
        self._lay.addWidget(self.count_label)
        self._lay.addSpacing(6)
        self._buttons = []
        self._lay.addStretch(1)

        close = QPushButton("✕")
        close.setObjectName("IconGhost")
        close.setFixedSize(28, 28)
        close.setToolTip("Clear the selection")
        close.clicked.connect(self.cleared.emit)
        self._lay.addWidget(close)

    def show_for(self, count: int, actions: list, run) -> None:
        """Rebuild for this selection. `actions` are core.actions.Action."""
        for btn in self._buttons:
            self._lay.removeWidget(btn)
            btn.hide()        # deleteLater leaves it drawn for a moment
            btn.deleteLater()
        self._buttons = []
        if count <= 0 or not actions:
            self.setVisible(False)
            return

        self.count_label.setText(f"{count} selected")
        # Destructive verbs go last, after the stretch, so the pointer
        # cannot land on Remove on its way to Restart.
        plain = [a for a in actions if not getattr(a, "destructive", False)]
        harmful = [a for a in actions if getattr(a, "destructive", False)]
        for index, action in enumerate(plain):
            self._lay.insertWidget(2 + index, self._button(action, run))
        for action in harmful:
            self._lay.insertWidget(self._lay.count() - 1,
                                   self._button(action, run, danger=True))
        self.setVisible(True)

    def _button(self, action, run, danger=False):
        btn = QPushButton(action.label)
        btn.setObjectName("danger" if danger else "secondary")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(getattr(action, "explanation", "") or "")
        btn.clicked.connect(lambda _checked=False, a=action: run(a))
        btn.setMinimumHeight(26)
        self._buttons.append(btn)
        return btn


class EmptyState(QWidget):
    """Why there is nothing here, and the one thing that would change it.

    ⚠️ The old screen left an empty table and put the reason in the log.
    Someone whose Docker daemon is not running saw a working application
    with no containers in it, which is indistinguishable from a machine
    that has none — and the difference is the entire question they came
    to the page with.
    """

    def __init__(self, title: str, body: str = "", hint: str = "",
                 action: str = "", on_action=None, glyph: str = "◍"):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 56, 40, 40)
        lay.setSpacing(0)
        lay.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

        for text, name, gap in ((glyph, "EmptyGlyph", 14),
                                (title, "EmptyTitle", 8),
                                (body, "EmptyBody", 18)):
            if not text:
                continue
            made = QLabel(text)
            made.setObjectName(name)
            made.setAlignment(Qt.AlignCenter)
            made.setWordWrap(name == "EmptyBody")
            if name == "EmptyBody":
                # Centred text that wraps at its own width becomes a
                # narrow ribbon down the middle of a 1400px window.
                made.setMinimumWidth(520)
                made.setMaximumWidth(680)
            else:
                made.setProperty("noWrap", True)
            # ⚠️ Aligned one by one. A maximum width without an alignment
            # pins the widget to the LEFT of the space it was given, so the
            # sentence sat 170px left of the button it belongs to.
            #
            # Centred by stretches, not by an alignment flag: an aligned
            # widget is given the height of its size hint, and a sentence
            # that wrapped to two lines lost half of each.
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(made, 100)
            row.addStretch(1)
            lay.addLayout(row)
            lay.addSpacing(gap)

        if action and on_action is not None:
            btn = QPushButton(action)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumWidth(150)
            btn.clicked.connect(on_action)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addStretch(1)
            hl.addWidget(btn)
            hl.addStretch(1)
            lay.addWidget(holder)
            lay.addSpacing(20)
            self.action_button = btn

        if hint:
            made = QLabel(hint)
            made.setObjectName("EmptyHint")
            made.setAlignment(Qt.AlignCenter)
            made.setWordWrap(True)
            lay.addWidget(made)

        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
