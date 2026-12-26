"""kontainy — a new container, the short way

Pick something, look over a form that is already filled in, press Start.
What each answer should be is decided in core/quickstart.py; this file asks
the questions, runs the one command and says in plain words how it went.

Everything the short form leaves out is behind "All settings", which opens
the full dialog with the same answers in it.
"""

from __future__ import annotations

import shlex

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPen, QTextOption
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from ...core import imageinfo, quickstart as Q
from ...core.elevate import run, run_streaming
from ...core.plainerror import plain
from ...utils.config import config, log
from ...utils.workers import CallableJob, StreamJob, run_job
from ..styles import get_colors

#: Item data roles, from Qt.UserRole up.
KIND, VALUE, ABOUT, SIDE = 256, 257, 258, 259


class _Rows(QStyledItemDelegate):
    """A name, what it is, and on the right whether it is already here."""

    def __init__(self, parent, colours):
        super().__init__(parent)
        self.c = colours

    def sizeHint(self, _option, index) -> QSize:      # noqa: N802
        return QSize(200, 34 if index.data(KIND) == "head" else 52)

    def paint(self, p, option, index) -> None:
        c, box = self.c, option.rect.adjusted(14, 0, -14, 0)
        font = QFont(option.font)
        p.save()
        if index.data(KIND) == "head":
            font.setPixelSize(13)
            p.setFont(font)
            p.setPen(QColor(c["fg_muted"]))
            p.drawText(box.adjusted(0, 6, 0, 0),
                       Qt.AlignLeft | Qt.AlignVCenter, index.data())
            p.restore()
            return
        lit = bool(option.state & QStyle.State_Selected)
        if lit or option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["active"] if lit else c["hover"]))
            p.drawRoundedRect(option.rect.adjusted(2, 1, -2, -1), 7, 7)
        side = index.data(SIDE) or ""
        font.setPixelSize(12)
        p.setFont(font)
        room = p.fontMetrics().horizontalAdvance(side) + 14 if side else 0
        p.setPen(QPen(QColor(c["fg_muted"])))
        p.drawText(box, Qt.AlignRight | Qt.AlignVCenter, side)
        left = QRect(box.left(), box.top() + 7, box.width() - room, 20)
        font.setPixelSize(15)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(c["fg"]))
        p.drawText(left, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(index.data(), Qt.ElideMiddle,
                                              left.width()))
        font.setPixelSize(13)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(c["fg_muted"]))
        left.translate(0, 19)
        p.drawText(left, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(index.data(ABOUT) or "",
                                              Qt.ElideRight, left.width()))
        p.restore()


class QuickCreateDialog(QDialog):
    """Pick, check, start. `created` carries the new container's name."""

    created = Signal(str)

    def __init__(self, choices: list, parent=None, image: str = "",
                 template: str = ""):
        super().__init__(parent)
        self.choices = [e for e in choices if e.reachable]
        self.seen = Q.Seen()
        self.form = None
        self._asked = None               # what was picked before `seen` came
        self._stopper = None
        self._cancelled = False
        self._ready = False
        self.output_text = ""
        self.setWindowTitle("New container")
        self.resize(640, 660)
        self.setMinimumSize(520, 420)
        self.c = get_colors(config().get("theme", "dark"),
                            config().get("font_size", 13),
                            config().get("font_primary_size", 22),
                            config().get("font_tertiary_size", 11))
        c = self.c
        self.setStyleSheet(
            f"QLabel {{ background: transparent; font-size: 14px; }}"
            f"#quickTitle {{ font-size: 22px; font-weight: 700; }}"
            f"#quickAsk {{ font-weight: 600; }}"
            f"#quickQuiet {{ color: {c['fg_muted']}; font-size: 13px; }}"
            f"#quickWrong {{ color: {c['danger']}; }}"
            f"#quickMono {{ font-family: monospace; font-size: 14px; }}"
            f"QPlainTextEdit {{ font-size: 14px; }}"
            f"#quickForm, #quickScroll {{ background: transparent;"
            f" border: 0; }}")
        self.stack = QStackedWidget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.stack)
        self.stack.addWidget(self._picker())
        self.stack.addWidget(self._questions())
        self.stack.addWidget(self._outcome())
        self._fill_list()
        self._look()
        if image or template:
            self.pick("template" if template else "image", template or image)

    # --- small pieces ------------------------------------------------------
    def _label(self, text="", name="", wrap=True) -> QLabel:
        made = QLabel(text)
        made.setObjectName(name)
        made.setWordWrap(wrap)
        made.setTextFormat(Qt.PlainText)
        made.setProperty("noWrap", not wrap)
        return made

    def _button(self, text, slot, quiet=True) -> QPushButton:
        made = QPushButton(text)
        if quiet:
            made.setObjectName("secondary")
        made.setCursor(Qt.PointingHandCursor)
        made.setAutoDefault(False)
        made.clicked.connect(slot)
        return made

    def _page(self) -> tuple:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(14)
        return page, lay

    # --- 1. what -----------------------------------------------------------
    def _picker(self) -> QWidget:
        page, lay = self._page()
        lay.addWidget(self._label("What do you want to run?", "quickTitle"))
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search, or type any image, like nginx:1.27")
        self.search.setMinimumHeight(38)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_list)
        self.search.returnPressed.connect(self._take_current)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setItemDelegate(_Rows(self.list, self.c))
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setStyleSheet(
            "QListWidget { background: transparent; border: 0; }")
        self.list.itemClicked.connect(self._take)
        self.list.itemActivated.connect(self._take)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.engine_box = QComboBox()
        for choice in self.choices:
            self.engine_box.addItem(choice.title.split("  (")[0], choice)
        self.engine_box.setToolTip("Which engine runs it")
        self.engine_box.setVisible(len(self.choices) > 1)
        self.engine_box.currentIndexChanged.connect(self._look)
        row.addWidget(self.engine_box)
        row.addStretch(1)
        row.addWidget(self._button("All settings", self._open_full))
        row.addWidget(self._button("Cancel", self.reject))
        lay.addLayout(row)
        return page

    def eventFilter(self, watched, event):            # noqa: N802
        """Up and Down walk the list while the search box has the cursor."""
        if watched is self.search and event.type() == event.Type.KeyPress \
                and event.key() in (Qt.Key_Down, Qt.Key_Up):
            step = 1 if event.key() == Qt.Key_Down else -1
            row = self.list.currentRow() + step
            while 0 <= row < self.list.count():
                if self.list.item(row).data(KIND) != "head":
                    self.list.setCurrentRow(row)
                    break
                row += step
            return True
        return super().eventFilter(watched, event)

    def _add(self, text, kind, value="", about="", side="") -> None:
        item = QListWidgetItem(text)
        for role, data in ((KIND, kind), (VALUE, value), (ABOUT, about),
                           (SIDE, side)):
            item.setData(role, data)
        item.setData(Qt.AccessibleTextRole, f"{text}. {about} {side}")
        if kind == "head":
            item.setFlags(Qt.NoItemFlags)
        self.list.addItem(item)

    def _fill_list(self, *_args) -> None:
        typed = self.search.text().strip()
        needle = typed.casefold()
        here = {i["reference"]: i for i in self.seen.images}
        self.list.clear()
        ready = [t for t in Q.offered() if needle in
                 f"{t.id} {t.name} {t.image} {t.category} {t.description}"
                 .casefold()]
        mine = [r for r in here if needle in r.casefold()]
        exact = typed in here or any(typed == t.image for t in ready)
        if ready:
            self._add("Ready to use", "head")
            # A name that starts with what was typed comes before one whose
            # description happens to mention it.
            for t in sorted(ready, key=lambda t: not (
                    needle and t.name.casefold().startswith(needle))):
                self._add(t.name, "template", t.id,
                          t.description.split(". ")[0].rstrip("."),
                          "Downloaded" if t.image in here or
                          t.image.replace("docker.io/library/", "") in here
                          or t.image.replace("docker.io/", "") in here
                          else "")
        if mine:
            self._add("Images on this machine", "head")
            for reference in mine:
                about = ", ".join(x for x in (
                    here[reference].get("size", ""),
                    here[reference].get("created", "")) if x)
                self._add(reference, "image", reference, about)
        if typed and not exact and " " not in typed:
            self._add("From the registry", "head")
            self._add(typed, "image", typed, "Download this image and use it")
        for row in range(self.list.count()):
            if self.list.item(row).data(KIND) != "head":
                self.list.setCurrentRow(row)
                break
        if not self.list.count():
            self._add("Nothing has that name", "head")

    def _take_current(self) -> None:
        if self.list.currentItem() is not None:
            self._take(self.list.currentItem())

    def _take(self, item) -> None:
        if item.data(KIND) in ("template", "image"):
            self.pick(item.data(KIND), item.data(VALUE))

    # --- reading the target ------------------------------------------------
    def _choice(self):
        return self.engine_box.currentData()

    def _look(self, *_args) -> None:
        choice = self._choice()
        self._ready = False
        if choice is None:
            return
        run_job(CallableJob(lambda: (choice, Q.look(choice.provider,
                                                    choice.target))),
                self._looked, self._look_failed)

    def _look_failed(self, message: str) -> None:
        log().warning("new container could not read the target: %s", message)
        self._looked((self._choice(), Q.Seen(trouble=message)))

    def _looked(self, found: tuple) -> None:
        choice, seen = found
        if choice is not self._choice():
            return                       # the engine was changed meanwhile
        self.seen, self._ready = seen, True
        if self._asked:
            self.pick(*self._asked)
        elif self.stack.currentIndex() == 0:
            self._fill_list()
        elif self.stack.currentIndex() == 1:
            self._changed()

    def pick(self, kind: str, value: str) -> None:
        """Fill the form for one choice, as soon as the target is known."""
        self._asked = (kind, value)
        if not self._ready:
            return
        self._asked = None
        seen, choice = self.seen, self._choice()
        provider, target = choice.provider, choice.target

        def prepare():
            if kind == "template":
                form = Q.from_template(Q.tpl.by_id(value), seen)
            else:
                form = Q.from_image(
                    imageinfo.read_facts(provider, target, value), seen)
            return Q.settle_volumes(form, seen, lambda name: Q.volume_users(
                provider, target, name))
        run_job(CallableJob(prepare), self._prepared, self._look_failed)

    def _prepared(self, form) -> None:
        self.form = form
        self._draw_form()
        self.stack.setCurrentIndex(1)
        self.start_btn.setFocus()

    # --- 2. the form -------------------------------------------------------
    def _questions(self) -> QWidget:
        page, lay = self._page()
        self.title = self._label("", "quickTitle")
        self.about = self._label("", "quickQuiet")
        head = QVBoxLayout()
        head.setSpacing(3)
        head.addWidget(self.title)
        head.addWidget(self.about)
        lay.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("quickScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        self.wrong = self._label("", "quickWrong")
        lay.addWidget(self.wrong)
        row = QHBoxLayout()
        row.addWidget(self._button("Back", self._to_picker))
        row.addWidget(self._button("All settings", self._open_full))
        row.addStretch(1)
        self.start_btn = self._button("Start", self._start, quiet=False)
        self.start_btn.setMinimumSize(130, 36)
        self.start_btn.setDefault(True)
        row.addWidget(self.start_btn)
        lay.addLayout(row)
        return page

    def _to_picker(self) -> None:
        self.stack.setCurrentIndex(0)
        self.search.setFocus()

    def _ask(self, words: str, *widgets, note: str = "") -> QLabel:
        """One question: what it is, the answer, and a line under it."""
        box = QVBoxLayout()
        box.setSpacing(6)
        ask = self._label(words, "quickAsk")
        box.addWidget(ask)
        for widget in widgets:
            box.addWidget(widget)
        hint = self._label(note, "quickQuiet")
        hint.setVisible(bool(note))
        box.addWidget(hint)
        self._lay.addLayout(box)
        return hint

    @staticmethod
    def _across(*widgets) -> QWidget:
        holder = QWidget()
        holder.setObjectName("quickForm")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for widget in widgets:
            row.addWidget(widget, 1 if getattr(widget, "grow", False) else 0)
        return holder

    def _field(self, text: str, grow=True, width=0, name="") -> QLineEdit:
        made = QLineEdit(text)
        made.setMinimumHeight(34)
        made.grow = grow
        if name:
            made.setAccessibleName(name)
        if width:
            made.setFixedWidth(width)
        made.textEdited.connect(self._changed)
        return made

    def _draw_form(self) -> None:
        form = self.form
        self.title.setText(form.title)
        self.about.setText(form.about)
        self.about.setVisible(bool(form.about))
        holder = QWidget()
        holder.setObjectName("quickForm")
        self._lay = QVBoxLayout(holder)
        self._lay.setContentsMargins(0, 4, 12, 4)
        self._lay.setSpacing(18)

        self.name = self._field(form.name, name="Name")
        self._ask("Name", self.name)

        self.port_fields = []
        rows = [self._port_row(port) for port in form.ports]
        if not form.known:
            rows.append(self._port_row(None))
        if rows:
            why = "; ".join(p.why for p in form.ports if p.why)
            if why:
                why += ", so the next free one is used."
            if not form.known:
                why = ("This image is not on this machine yet, so kontainy "
                       "cannot tell which port it uses. Its page on the "
                       "registry says so. Leave these empty if it has none.")
            web = any(p.web for p in form.ports) or not form.known
            self._ask("Open it at" if web else "Connect to it at", *rows,
                      note=why)

        self.secret_fields = {}
        reused = [v for v in form.volumes if v.found]
        for key, value in form.secrets.items():
            field = self._field(value, name=Q.SECRET_WORDS.get(key, key))
            self.secret_fields[key] = field
            copy = self._button("Copy", lambda _=False, f=field:
                                self._copy(f.text(), self.sender()))
            self._ask(Q.SECRET_WORDS.get(key, key),
                      self._across(field, copy),
                      note="Its earlier data is used, and that keeps the "
                           "password it was set up with." if reused else
                      "Made up for you. Copy it now, or write your own.")

        self.folder_fields = []
        for folder in form.folders:
            field = self._field("", name="Folder")
            field.setPlaceholderText("None")
            choose = self._button("Choose", lambda _=False, f=field:
                                  self._choose(f))
            self.folder_fields.append(field)
            self._ask("Folder to share with it",
                      self._across(field, choose),
                      note=f"Appears inside as {folder.inside}. You can "
                           f"leave this empty.")

        self.keep = QCheckBox("Keep its data when it is replaced")
        self.keep.setChecked(form.keep)
        self.keep.toggled.connect(self._changed)
        if form.volumes:
            names = ", ".join(v.name for v in form.volumes)
            box = QVBoxLayout()
            box.setSpacing(4)
            box.addWidget(self.keep)
            box.addWidget(self._label(
                (f"Uses the data already in {names}." if reused
                 else f"Saved in {names}."), "quickQuiet"))
            self._lay.addLayout(box)
        self.reboot = QCheckBox("Start it again when the computer restarts")
        self.reboot.setChecked(form.reboot)
        self._lay.addWidget(self.reboot)

        self.memory = QComboBox()
        for size in Q.MEMORY:
            self.memory.addItem(
                size.replace("m", " MB").replace("g", " GB")
                if size else "No limit", size)
        self.memory.setCurrentIndex(max(self.memory.findData(form.memory), 0))
        self.memory.setFixedWidth(150)
        self._ask("Most memory it may use", self.memory)

        self.env = QPlainTextEdit("\n".join(form.env))
        self.env.setPlaceholderText("NAME=value, one on each line")
        self.env.setFixedHeight(84)
        self.env.setTabChangesFocus(True)
        self.env.textChanged.connect(self._changed)
        if not form.template:
            self._ask("Settings the image asks for", self.env,
                      note="Only if its page says so.")
        self._lay.addStretch(1)
        self.scroll.setWidget(holder)
        self._changed()

    def _port_row(self, port) -> QWidget:
        here = "localhost:" if self.seen.local else "Port"
        host = self._field(port.host if port else "", False, 90,
                           "Port on this machine")
        row = [self._label(here, wrap=False), host]
        if port is None:
            inside = self._field("", False, 90, "Port inside the container")
            row += [self._label("goes to port", "quickQuiet", False), inside,
                    self._label("inside", "quickQuiet", False)]
            self.port_fields.append((host, inside, "tcp"))
        else:
            row.append(self._label(
                f"goes to port {port.inside} inside"
                + (" (UDP)" if port.proto == "udp" else ""),
                "quickQuiet", False))
            self.port_fields.append((host, port.inside, port.proto))
        gap = QWidget()
        gap.setObjectName("quickForm")
        gap.grow = True
        return self._across(*row, gap)

    def _choose(self, field) -> None:
        path = QFileDialog.getExistingDirectory(self, "Folder to share",
                                                field.text())
        if path:
            field.setText(path)
            self._changed()

    @staticmethod
    def _copy(text: str, button=None) -> None:
        QGuiApplication.clipboard().setText(text)
        if button is not None:
            button.setText("Copied")

    def _collect(self):
        """The answers, back in the Form they came from."""
        form = self.form
        form.name = self.name.text().strip()
        ports = []
        for host, inside, proto in self.port_fields:
            within = inside if isinstance(inside, str) \
                else inside.text().strip()
            # An emptied number means "not reachable from outside".
            if host.text().strip() or (not isinstance(inside, str)
                                       and within):
                ports.append(Q.Port(within, host.text().strip(), proto))
        form.ports = ports
        form.secrets = {k: f.text() for k, f in self.secret_fields.items()}
        for folder, field in zip(form.folders, self.folder_fields):
            folder.path = field.text().strip()
        form.keep = self.keep.isChecked()
        form.reboot = self.reboot.isChecked()
        form.memory = self.memory.currentData() or ""
        form.env = [line.strip() for line in
                    self.env.toPlainText().splitlines() if line.strip()]
        return form

    def _changed(self, *_args) -> None:
        found = Q.problems(self._collect(), self.seen)
        self.wrong.setText(found[0] if found else "")
        self.wrong.setVisible(bool(found))
        self.start_btn.setEnabled(not found)

    def command(self) -> list:
        choice = self._choice()
        return Q.argv(self._collect(), choice.provider, choice.target,
                      [i["reference"] for i in self.seen.images])

    # --- the full dialog ---------------------------------------------------
    def _open_full(self) -> None:
        from .create_container import CreateContainerDialog
        full = CreateContainerDialog(self.choices, self.parentWidget())
        full.engine_box.setCurrentIndex(self.engine_box.currentIndex())
        if self.stack.currentIndex() == 1:
            full.take_over(self._collect())
        full.created.connect(lambda _id: self.created.emit(
            full.name.text().strip()))
        self.hide()
        if full.exec():
            self.accept()
        else:
            self.show()

    # --- 3. how it went ----------------------------------------------------
    def _outcome(self) -> QWidget:
        page, lay = self._page()
        self.news = self._label("", "quickTitle")
        self.detail = self._label("", "")
        lay.addWidget(self.news)
        lay.addWidget(self.detail)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        self.results = QWidget()
        self.results.setObjectName("quickForm")
        self.results_lay = QVBoxLayout(self.results)
        self.results_lay.setContentsMargins(0, 6, 0, 0)
        self.results_lay.setSpacing(12)
        lay.addWidget(self.results)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setObjectName("quickMono")
        self.output.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.output.setWordWrapMode(QTextOption.WrapAnywhere)
        self.output.hide()
        lay.addWidget(self.output, 1)
        self.spare = QWidget()
        self.spare.setObjectName("quickForm")
        lay.addWidget(self.spare, 1)
        row = QHBoxLayout()
        self.details_btn = self._button("Show what the engine says",
                                        self._toggle_details)
        row.addWidget(self.details_btn)
        row.addStretch(1)
        self.second_btn = self._button("Cancel", self._second)
        row.addWidget(self.second_btn)
        self.done_btn = self._button("Done", self._first, quiet=False)
        self.done_btn.setMinimumSize(110, 36)
        row.addWidget(self.done_btn)
        lay.addLayout(row)
        self._phase = ""
        return page

    def _toggle_details(self) -> None:
        self._show_details(self.output.isHidden())

    def _show_details(self, shown: bool) -> None:
        self.output.setVisible(shown)
        self.spare.setVisible(not shown)
        self.details_btn.setText("Hide what the engine says" if shown
                                 else "Show what the engine says")

    def _set_phase(self, phase: str, news: str, detail: str,
                   second: str = "", first: str = "") -> None:
        self._phase = phase
        self.news.setText(news)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.bar.setVisible(phase in ("running", "checking"))
        for button, words in ((self.second_btn, second),
                              (self.done_btn, first)):
            button.setText(words)
            button.setVisible(bool(words))
            button.setEnabled(True)
        while self.results_lay.count():
            widget = self.results_lay.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _start(self) -> None:
        self._changed()
        if not self.start_btn.isEnabled():
            return
        argv = self.command()
        self._cancelled = False
        self._stopper = None
        self.progress = Q.Progress()
        self.output.setPlainText("$ " + shlex.join(argv) + "\n")
        self._show_details(False)
        self.bar.setRange(0, 0)
        self._set_phase("running", f"Starting {self.form.name}", "Starting",
                        second="Cancel")
        self.stack.setCurrentIndex(2)

        def started(stopper):
            self._stopper = stopper
            if self._cancelled:
                stopper.stop()
        run_job(StreamJob(lambda emit: run_streaming(
            argv, emit, note="create-container", timeout=3600.0,
            on_start=started)), self._ran, self._broke, self._line)

    def _line(self, line: str) -> None:
        self.output.appendPlainText(line)
        self.detail.setText(self.progress.feed(line))
        if self.progress.layers:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(self.progress.share * 100))

    def _broke(self, message: str) -> None:
        self.output_text = message
        self._fail(message)

    def _ran(self, result) -> None:
        self._stopper = None
        self.output_text = result.output
        choice, name = self._choice(), self.form.name
        if not result.ok:
            before = list(self.seen.names)
            run_job(CallableJob(lambda: Q.clear_leftover(
                choice.provider, choice.target, name, before)),
                self._cleared, self._clear_failed)
            return
        self.bar.setRange(0, 0)
        self._set_phase("checking", f"Starting {name}",
                        "Making sure it stays up")
        run_job(CallableJob(lambda: Q.stayed_up(
            choice.provider, choice.target, name)),
            self._checked, self._check_failed)

    def _clear_failed(self, _message: str) -> None:
        self._cleared(False)

    def _cleared(self, _removed) -> None:
        if self._cancelled:
            self.stack.setCurrentIndex(1)
            return
        self._fail(self.output_text)

    def _fail(self, text: str) -> None:
        self._set_phase("failed", f"{self.form.name} did not start",
                        plain(text), second="Close", first="Change it")

    def _check_failed(self, _message: str) -> None:
        self._checked((True, ""))

    def _checked(self, found: tuple) -> None:
        up, words = found
        form = self.form
        if not up:
            if words:
                self.output.appendPlainText("\n" + words)
            self._set_phase(
                "crashed", f"{form.name} started and stopped again",
                "The last thing it said is below. It usually names the "
                "setting that is missing or wrong." if words else
                "It said nothing before it stopped.",
                second="Keep it", first="Remove it and change")
            self._show_details(bool(words))
            return
        self._set_phase("up", f"{form.name} is running", "", first="Done")
        seen = set()
        for port in form.ports:
            if port.host in seen or not self.seen.local:
                continue
            seen.add(port.host)
            address = f"localhost:{port.host}"
            if port.web:
                button = self._button(
                    f"Open {address}", lambda _=False, a=address:
                    self._open(a), quiet=len(seen) > 1)
                button.setMinimumHeight(40)
                self.results_lay.addWidget(button)
            else:
                self._result("Connect to it at", address)
        if not (form.keep and any(v.found for v in form.volumes)):
            for key, value in form.secrets.items():
                self._result(Q.SECRET_WORDS.get(key, key), value)
        self.done_btn.setFocus()

    def _result(self, words: str, value: str) -> None:
        shown = self._label(value, "quickMono", False)
        shown.setTextInteractionFlags(Qt.TextSelectableByMouse)
        shown.grow = True
        copy = self._button("Copy", lambda _=False: self._copy(
            value, self.sender()))
        box = QWidget()
        box.setObjectName("quickForm")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self._label(words, "quickQuiet"))
        lay.addWidget(self._across(shown, copy))
        self.results_lay.addWidget(box)

    def _open(self, address: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(f"http://{address}"))

    # --- the two buttons at the bottom, by what has happened ---------------
    def _first(self) -> None:
        if self._phase == "failed":
            self._again()
        elif self._phase == "crashed":
            self._remove()
        else:
            self._leave()

    def _second(self) -> None:
        if self._phase == "running":
            self._cancelled = True
            self.detail.setText("Stopping")
            self.second_btn.setEnabled(False)
            if self._stopper is not None:
                self._stopper.stop()
        elif self._phase == "crashed":
            self._leave()
        else:
            super().reject()

    def _leave(self) -> None:
        self.created.emit(self.form.name)
        self.accept()

    def _again(self) -> None:
        """Back to the same answers, with the target read once more."""
        self.stack.setCurrentIndex(1)
        self._look()

    def _remove(self) -> None:
        choice, name = self._choice(), self.form.name
        from ...core.providers.containers import _conn_args
        argv = [choice.provider.binary] + _conn_args(
            choice.provider, choice.target) + ["rm", "-f", name]
        self.done_btn.setEnabled(False)
        run_job(CallableJob(lambda: run(argv, note="remove-container")),
                self._removed, self._broke)

    def _removed(self, result) -> None:
        self.done_btn.setEnabled(True)
        if result.ok:
            self._again()
        else:
            self._fail(result.output)

    def reject(self) -> None:
        """Escape. A container that exists by now is still announced."""
        if self._phase == "running" and self.stack.currentIndex() == 2:
            self._second()
        elif self.stack.currentIndex() == 2 and self._phase in (
                "checking", "up", "crashed"):
            self._leave()
        elif self.stack.currentIndex() == 1:
            self._to_picker()
        else:
            super().reject()
