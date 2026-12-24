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

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)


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

QFrame#TopBar {{ background: {c['bg']}; border-bottom: 1px solid {c['border']}; }}
QLabel#AppMark {{ font-size: {c['fs_base'] + 1}px; font-weight: 700;
                  letter-spacing: 0.3px; color: {c['fg']}; }}
QLabel#AppDot  {{ font-size: {c['fs_base'] + 1}px; font-weight: 700;
                  color: {c['accent']}; }}

QPushButton#hostButton {{
    background: {c['input_bg']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 5px 12px; color: {c['fg']};
    text-align: left;
}}
QPushButton#hostButton:hover {{ border-color: {c['accent']}; }}

QLineEdit#ShellSearch {{
    background: {c['card']}; border: 1px solid {c['border']};
    border-radius: 6px; padding: 6px 10px; color: {c['fg']};
}}
QLineEdit#ShellSearch:focus {{ border-color: {c['accent']};
                               background: {c['input_bg']}; }}

QPushButton#IconGhost {{
    background: transparent; border: 0; color: {c['fg_muted']};
    font-size: {c['fs_base'] + 2}px; padding: 0px;
}}
QPushButton#IconGhost:hover {{ background: {c['hover']}; border-radius: 6px;
                               color: {c['fg']}; }}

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


# ── top bar ───────────────────────────────────────────────────────────
class TopBar(QFrame):
    """Identity, which machine, and the way in to everything else.

    The host button is passed in rather than built here: the window owns
    it, several tests reach for `window.host_button`, and moving a widget
    is not a reason to give it a second implementation.
    """

    search_typed = Signal(str)

    def __init__(self, app_name: str, host_button: QPushButton,
                 on_search, on_refresh, on_more=None):
        super().__init__()
        self.setObjectName("TopBar")
        self.setFixedHeight(48)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 12, 0)
        lay.setSpacing(10)

        dot = QLabel("▪")
        dot.setObjectName("AppDot")
        mark = QLabel(app_name)
        mark.setObjectName("AppMark")
        lay.addWidget(dot)
        lay.addWidget(mark)
        lay.addSpacing(6)
        lay.addWidget(host_button)
        lay.addStretch(1)

        self.search = QLineEdit()
        self.search.setObjectName("ShellSearch")
        self.search.setPlaceholderText(
            "Search containers, images, settings…        Ctrl K")
        self.search.setFixedWidth(400)
        self.search.setClearButtonEnabled(True)
        # Typing here is the same door as Ctrl+K, so it opens the palette
        # rather than filtering some page the user is not looking at.
        self.search.textEdited.connect(on_search)
        lay.addWidget(self.search)
        lay.addStretch(1)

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
        self.meta_label = QLabel(meta)
        self.meta_label.setObjectName("PageMeta")
        self.meta_label.setVisible(bool(meta))
        ll.addWidget(self.meta_label)
        lay.addWidget(left)
        lay.addStretch(1)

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
        btn.setObjectName("danger" if danger else "IconGhost")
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
            if name in ("EmptyBody", "EmptyTitle", "EmptyGlyph"):
                # Centred text that wraps at its own width becomes a
                # narrow ribbon down the middle of a 1400px window.
                made.setMinimumWidth(520)
                made.setMaximumWidth(680)
            lay.addWidget(made)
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
