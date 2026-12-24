"""
kontainy — Sayfa tabanı

VenvStudio'nun sayfa düzenine uyar: QLabel#header başlık, QLabel#subheader
alt başlık, altta komut şeridi.

Düğme renkleri VenvStudio kuralına göre: varsayılan QPushButton VURGU
renklidir (dolu, kalın). Araç çubuğundaki sıradan düğmeler `#secondary`,
yıkıcı olanlar `#danger` objectName'i alır — yoksa her sayfa mavi düğme
tarlasına döner.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ...utils.config import config, history, log
from ..shell import EmptyState, PageHeader, SelectionBar


#: Characters a label may open with that are decoration rather than words.
_DECORATION = "\u2795\u2b07\u25b6\u25a0\u21bb\u23f8\u2714\u2716\u2699"


def plain_label(text: str) -> str:
    """A button's words, without the emoji somebody reached for.

    ⚠️ Nineteen pages opened with rows like "⬇  Pull…  ▶  Run…  🏷  Tag…
    🔎  Inspect  📜  History  💾  Save…  🗑  Remove  🧹  Prune…". The
    glyphs came from whatever was nearest in the emoji picker, so they
    shared no family, no weight and no metrics, and the row read as a
    jumble rather than as a set of choices. Stripped in ONE place: a
    per-page clean-up would have been nineteen chances to miss one, and
    the twentieth page would have arrived with emoji again.
    """
    out = text.strip()
    while out and (out[0] in _DECORATION or ord(out[0]) > 0x1F000
                   or 0x2600 <= ord(out[0]) <= 0x27BF):
        out = out[1:].lstrip()
    return out or text.strip()
from ..widgets import FlowLayout
from ..styles import _strip_bg, get_colors


class CommandStrip(QFrame):
    """Son çalıştırılan komutu gösterir ve kopyalatır.

    Arka planı `_strip_bg` ile panelin bir ton uzağına alınır — VenvStudio'nun
    B120'de çözdüğü şey: sabit bir koyu renk açık temalarda şeridi şerit
    olmaktan çıkarıyordu.
    """

    def __init__(self):
        super().__init__()
        self.setObjectName("CommandStrip")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 8, 0)

        self.label = QLabel("$ \u2014")
        self.label.setObjectName("CommandText")
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # Long commands wrap instead of widening the page. A single-line
        # label took the width of the whole command, and one PowerShell
        # pipeline on the Hyper-V page pushed its page to 2172 pixels. The
        # Copy button always copies the full command, wrapped or not.
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(120)
        row.addWidget(self.label, 1)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("secondary")
        self.copy_btn.setFixedWidth(96)
        self.copy_btn.clicked.connect(self._copy)
        row.addWidget(self.copy_btn)

        self._command = ""
        self._wanted = bool(config().get("show_command_strip", True))
        # ⚠️ An empty strip read "$ —" beside a Copy button that copied
        # nothing, on every page, always. A control that is present and
        # inert teaches people it is never worth looking at — and this
        # one carries the CLI equivalent, which is the thing kontainy is
        # for. It appears when there is a command and not before.
        self.setVisible(False)
        self.apply_theme()

    def apply_theme(self) -> None:
        c = get_colors(config().get("theme", "dark"),
                       config().get("font_size", 13),
                       config().get("font_primary_size", 22),
                       config().get("font_tertiary_size", 11))
        self.setStyleSheet(
            f"QFrame#CommandStrip {{ background-color: {_strip_bg(c['card'])};"
            f" border: 1px solid {c['border']}; border-radius: 8px; }}"
            f"QLabel#CommandText {{ font-family: monospace;"
            f" font-size: {c['fs_base'] + 1}px; color: {c['success']};"
            f" padding: 9px 12px; background: transparent; }}")

    def show_command(self, command: str, *, engine: str = "", note: str = "",
                     record: bool = True) -> None:
        self._command = command
        self.label.setText(f"$ {command}")
        self.setVisible(self._wanted and bool(command.strip()))
        if record:
            history().add(command, engine=engine, note=note)
        log().debug("CLI equivalent: %s", command)

    def _copy(self) -> None:
        if self._command:
            QGuiApplication.clipboard().setText(self._command)


class Page(QWidget):
    """Tüm sayfaların tabanı."""

    NAME = "page"
    TITLE = "Sayfa"
    ICON = "•"
    SUBTITLE = ""

    busy = Signal(bool)
    status = Signal(str)

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 16)
        outer.setSpacing(12)

        # ⚠️ Title, a wrapped paragraph and then a wrapping row of buttons
        # was three bands of furniture before any content, and on the
        # containers page the buttons alone took two rows. Now the title
        # and one line of context sit left, the page's own verbs right.
        # The paragraph became the navigation tooltip: read on the first
        # visit, silent on every one after.
        self.page_header = PageHeader(self.TITLE)
        self.header = self.page_header.title_label
        self.subheader = self.page_header.meta_label
        outer.addWidget(self.page_header)

        # Two slots, because a page has two kinds of control and the old
        # single toolbar mixed them: `header_actions` is for the few verbs
        # that belong to the PAGE (New, Refresh), and `toolbar` is the row
        # under it for filters and pickers. ⚠️ A page that puts ten
        # widgets in the header gets ten stacked rows on the right and its
        # own title pushed down the screen — which is exactly what the
        # containers page did the first time this was tried.
        self.header_actions = self.page_header.actions

        # Still a FlowLayout: a page with many controls wraps rather than
        # widening the window, which is what sent one Hyper-V page to
        # 2172 pixels.
        self.toolbar = FlowLayout()
        self.toolbar.setSpacing(8)
        outer.addLayout(self.toolbar)

        # The row verbs live here, visible only while a selection exists.
        self.selection_bar = SelectionBar()
        outer.addWidget(self.selection_bar)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)

        self.command_strip = CommandStrip()
        outer.addWidget(self.command_strip)

        self.build()

    # --- alt sınıfların yazacakları ---------------------------------------
    def build(self) -> None:
        """Gövdeyi kur. `self.body` düzenine widget eklenir."""

    def refresh(self) -> None:
        """Yenile'ye basıldığında çağrılır."""

    def on_shown(self) -> None:
        """Sayfaya ilk geçildiğinde bir kez çağrılır."""

    def apply_theme(self) -> None:
        """Tema değiştiğinde çağrılır; satır içi stiller burada tazelenir."""
        self.command_strip.apply_theme()

    # --- kolaylıklar -------------------------------------------------------
    def go_to(self, page: str) -> None:
        """Send the user to another page, from a button on this one.

        A page that explains what is wrong and then leaves the user to
        find the fix in the navigation has done half the job.
        """
        window = self.window()
        if hasattr(window, "go"):
            window.go(page)

    # ── an empty table, and why ────────────────────────────────────
    def table_area(self, table):
        """Wrap a table so the page can show a reason instead of a void.

        ⚠️ Done here rather than per page. An empty table with the reason
        in the log is the most common thing kontainy shows somebody, and
        nineteen pages would have been nineteen chances to leave one as a
        blank rectangle.
        """
        from PySide6.QtWidgets import QStackedWidget

        self._table_stack = QStackedWidget()
        self._table_stack.addWidget(table)
        self._empty_slot = QWidget()
        self._empty_lay = QVBoxLayout(self._empty_slot)
        self._empty_lay.setContentsMargins(0, 0, 0, 0)
        self._table_stack.addWidget(self._empty_slot)
        return self._table_stack

    def show_rows(self) -> None:
        stack = getattr(self, "_table_stack", None)
        if stack is not None:
            stack.setCurrentIndex(0)

    def show_emptiness(self, empty, on_action=None) -> None:
        """Put an core.emptiness.Emptiness on the page in place of the table."""
        stack = getattr(self, "_table_stack", None)
        if stack is None:
            return
        while self._empty_lay.count():
            item = self._empty_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._empty_lay.addWidget(EmptyState(
            empty.title, body=empty.body, hint=empty.hint,
            action=empty.action if on_action else "", on_action=on_action))
        stack.setCurrentIndex(1)

    def set_incomplete(self, note: str) -> None:
        """A warning line over a table that is showing rows but missing one.

        ⚠️ A table that looks complete while an engine is missing from it
        is worse than an empty one: nothing on screen disagrees with the
        assumption that this is everything, and somebody removes "the
        last image" that is one of four.
        """
        bar = getattr(self, "_incomplete", None)
        if bar is None:
            c = get_colors(config().get("theme", "dark"))
            bar = QLabel()
            bar.setWordWrap(True)
            bar.setStyleSheet(
                f"color:{c['warning']}; background:{c['hover']};"
                f"border:1px solid {c['warning']}; border-radius:6px;"
                "padding:7px 11px;")
            self._incomplete = bar
            self.body.insertWidget(0, bar)
        bar.setText(note)
        bar.setVisible(bool(note))

    # ── the detail panel opens on a selection, not before ──────────
    def attach_detail(self, splitter, detail, table, share=(5, 3)) -> None:
        """Give the detail pane room only while a row is selected.

        ⚠️ It used to hold a third of the window open on every table page
        whether or not anything was in it, so the table — the thing the
        page is for — got two thirds of the screen on a 900px laptop and
        the empty pane got the rest.
        """
        self._detail_split = splitter
        self._detail_share = share
        detail.setVisible(False)

        def follow():
            rows = table.selectionModel().selectedRows() \
                if table.selectionModel() else []
            wanted = bool(rows)
            if detail.isVisible() != wanted:
                detail.setVisible(wanted)
                if wanted:
                    total = max(splitter.height(), sum(share))
                    top = int(total * share[0] / sum(share))
                    splitter.setSizes([top, total - top])

        table.itemSelectionChanged.connect(follow)
        follow()

    def add_tool_button(self, text: str, slot, *, kind: str = "secondary",
                        width: int = None, header: bool = False) -> QPushButton:
        """A page control. kind: secondary | primary | danger.

        `header=True` puts it beside the page title, which is where the
        two or three verbs that belong to the whole page go. Everything
        else — filters, pickers, source choosers — stays in the row
        underneath, where there is width for it.
        """
        btn = QPushButton(plain_label(text))
        if kind != "primary":
            btn.setObjectName(kind)
        btn.setCursor(Qt.PointingHandCursor)
        if width:
            btn.setFixedWidth(width)
        # A checkable button answers `toggled`, not `clicked`, so it is
        # allowed to be made here without one and wired by the caller.
        if slot is not None:
            btn.clicked.connect(slot)
        if header:
            self.header_actions.addWidget(btn)
        else:
            self.toolbar.addWidget(btn)
        return btn

    def add_tool_stretch(self) -> None:
        self.toolbar.addStretch()

    def select_named(self, label: str) -> None:
        """Land on one row of this page's table, by its name.

        Written once here rather than on each table page: the pages that
        have a table all keep `search`, `filtered` and `table`, and a page
        without them should ignore this rather than raise. Ctrl+K takes you
        to a container by name, and arriving on the right page with the
        wrong row selected would make the jump pointless.

        The filter box is set to the name too, so the row is not merely
        selected but visible — on a machine with ninety containers the
        selection can otherwise sit three screens below the fold.
        """
        table = getattr(self, "table", None)
        if table is None or not hasattr(self, "filtered"):
            return
        box = getattr(self, "search", None)
        if box is not None and hasattr(box, "setText"):
            box.setText(label)
        for row, item in enumerate(getattr(self, "filtered", [])):
            if not isinstance(item, dict):
                continue
            if label in [str(value) for value in item.values()]:
                table.selectRow(row)
                table.setFocus()
                return

    def show_command(self, command: str, **kw) -> None:
        self.command_strip.show_command(command, **kw)

    def colors(self) -> dict:
        return get_colors(config().get("theme", "dark"),
                          config().get("font_size", 13),
                          config().get("font_primary_size", 22),
                          config().get("font_tertiary_size", 11))
