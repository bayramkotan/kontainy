"""
kontainy — the map

The first screen. Containers from every engine, drawn as what they are:
things that are connected. The ports open on this machine are on the left,
the containers in the middle inside the network they share, the data they
keep on the right, and the panel beside it says what is wrong with the
selected one, what that breaks, and offers the thing that fixes it.

core/topology.py decides everything about the picture, positions included.
This file draws it and runs what the user asks for; it draws no conclusions
of its own.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetricsF, QPainter, QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QInputDialog, QLabel, QMenu, QPushButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from ...core import stats, topology as T
from ...core.emptiness import describe, incomplete_note
from ...core.providers import by_id
from ...core.providers.base import actions_for_selection, verb_of
from ...utils.config import log
from ...utils.workers import CallableJob, run_job
from ..styles import network_colours
from ..oneclick import VERBS, OneClick, verb_for
from .base import Page
from .containers import engine_choices

#: Between two looks at every engine while the map is on screen. A look is
#: three commands for each context, so this is not a frame rate.
REFRESH_MS = 10_000


def _font(base: QFont, pixels: float, weight: str = "Normal") -> QFont:
    font = QFont(base)
    font.setPixelSize(int(pixels))
    font.setWeight(getattr(QFont, weight))
    return font


class _Item(QGraphicsItem):
    """A rectangle of the map that knows the page's colours."""

    def __init__(self, view, box: T.Box):
        super().__init__()
        self.view, self.box = view, box
        self.setPos(box.x, box.y)

    def boundingRect(self) -> QRectF:                 # noqa: N802
        return QRectF(-4, -4, self.box.w + 8, self.box.h + 8)

    def rect(self) -> QRectF:
        return QRectF(0, 0, self.box.w, self.box.h)

    def write(self, p, rect, text, pixels, colour, weight="Normal",
              right=False, keep_end=False):
        font = _font(self.view.font(), pixels, weight)
        p.setFont(font)
        p.setPen(QColor(colour))
        p.drawText(rect, (Qt.AlignRight if right else Qt.AlignLeft)
                   | Qt.AlignVCenter,
                   QFontMetricsF(font).elidedText(
                       text, Qt.ElideLeft if keep_end else Qt.ElideRight,
                       rect.width()))
        return QFontMetricsF(font).horizontalAdvance(text)


class GroupItem(_Item):
    """The network or project, and the two things people do to all of it."""

    def __init__(self, view, box):
        super().__init__(view, box)
        keys = view.members(box.key)
        # Containers that share nothing are not a thing to stop together.
        self.verbs = [] if len(keys) < 2 or box.title == T.ALONE else [
            verb for verb in ("stop", "start")
            if T.together(view.graph, keys, verb)]
        self.setAcceptHoverEvents(bool(self.verbs))

    def paint(self, p, _option, _widget=None):
        area, _line, ink = network_colours(self.view.c, self.box.key)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(area))
        p.drawRoundedRect(self.rect(), 10, 10)
        used = self.write(p, QRectF(18, 8, self.box.w * 0.6, 26),
                          self.box.title, 14, ink, "DemiBold")
        self.write(p, QRectF(18 + used + 12, 8, self.box.w * 0.35, 26),
                   self.box.note, 13, ink)
        for verb, area in self.buttons().items():
            self.write(p, area, f"{verb.capitalize()} all", 13, ink,
                       "DemiBold", right=True)

    def buttons(self) -> dict:
        """verb -> where it is written, for the verbs that fit this group."""
        out, right = {}, self.box.w - 14
        for verb in self.verbs:
            out[verb] = QRectF(right - 62, 6, 62, 30)
            right -= 78
        return out

    def _under(self, point) -> str:
        return next((verb for verb, area in self.buttons().items()
                     if area.adjusted(-6, 0, 6, 0).contains(point)), "")

    def hoverMoveEvent(self, event):                  # noqa: N802
        self.setCursor(Qt.PointingHandCursor if self._under(event.pos())
                       else Qt.ArrowCursor)

    def mousePressEvent(self, event):                 # noqa: N802
        if self._under(event.pos()):
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):               # noqa: N802
        verb = self._under(event.pos())
        if verb:
            self.view.group_verb.emit(self.box.key, verb)


class WireItem(QGraphicsItem):
    def __init__(self, view, wire: T.Wire):
        super().__init__()
        self.view, self.wire = view, wire
        self.path = QPainterPath(QPointF(*wire.points[0]))
        rest = wire.points[1:]
        for i in range(0, len(rest) - 2, 3):
            self.path.cubicTo(*(QPointF(*point) for point in rest[i:i + 3]))
        self.setZValue(1)

    def boundingRect(self) -> QRectF:                 # noqa: N802
        return self.path.boundingRect().adjusted(-4, -4, 4, 4)

    def paint(self, p, _option, _widget=None):
        c, wire = self.view.c, self.wire
        near = self.view.selected in wire.ends
        if wire.broken:
            colour = QColor(c["danger"])
        elif wire.kind == "data" or wire.idle:
            colour = QColor(c["fg_muted"])
        else:
            colour = QColor(network_colours(c, wire.group)[1])
        if not near:
            colour.setAlphaF(0.6)
        pen = QPen(colour, 3.4 if near else 2)
        pen.setCapStyle(Qt.RoundCap)
        if wire.broken:
            pen.setDashPattern([1.2, 3])
        elif wire.idle:
            pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path)


class PortItem(_Item):
    """An address on this machine. It opens, because that is what it is for."""

    def __init__(self, view, box, node):
        super().__init__(view, box)
        self.node = node
        self.up = node.state == T.RUNNING
        self.setZValue(2)
        if self.up:
            self.setCursor(Qt.PointingHandCursor)
        every = ", ".join(f"{port} to {inside}" for port, inside in node.ports)
        self.setToolTip(f"{every}\n" + ("Click to open it in the browser"
                                        if self.up else "Nothing answers here "
                                        f"while {node.name} is down"))

    def paint(self, p, _option, _widget=None):
        c = self.view.c
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(QColor(c["card"]))
        p.drawRoundedRect(self.rect(), 6, 6)
        room = self.box.w - (46 if self.box.note else 22)
        self.write(p, QRectF(11, 0, room, self.box.h), self.box.title, 13,
                   c["fg"] if self.up else c["fg_muted"], "Medium")
        if self.box.note:
            self.write(p, QRectF(self.box.w - 36, 0, 26, self.box.h),
                       self.box.note, 12, c["fg_muted"], right=True)

    def mousePressEvent(self, event):                 # noqa: N802
        event.accept()

    def mouseReleaseEvent(self, event):               # noqa: N802
        if self.up and self.rect().contains(event.pos()):
            self.view.port_clicked.emit(self.node.ports[0][0])


class StoreItem(_Item):
    def __init__(self, view, box):
        super().__init__(view, box)
        self.setZValue(2)
        kind = "Volume" if box.note == "volume" else "Folder on this machine"
        self.setToolTip(f"{kind}: {box.title}\nUsed by "
                        + ", ".join(key[2] for key in box.key))

    def paint(self, p, _option, _widget=None):
        c = self.view.c
        path = QPainterPath()
        w, h = self.box.w, self.box.h
        path.addRoundedRect(self.rect(), 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["active"]))
        p.drawPath(path)
        # A path is told apart by its end, a volume by its beginning.
        folder = self.box.note == "folder"
        self.write(p, QRectF(14, 6, w - 28, 20), self.box.title, 14, c["fg"],
                   "DemiBold", keep_end=folder)
        self.write(p, QRectF(14, h - 23, w - 28, 18),
                   "Folder" if folder else "Volume", 12, c["fg_muted"])


class NodeItem(_Item):
    def __init__(self, view, box, node):
        super().__init__(view, box)
        self.node = node
        self.setZValue(3)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{node.name}\n{node.status or node.word}")

    def paint(self, p, _option, _widget=None):
        c, node, view = self.view.c, self.node, self.view
        _area, line, _ink = network_colours(c, view.layout_.group_of[node.key])
        failed, stopped = node.state == T.FAILED, node.state == T.STOPPED
        if view.selected == node.key:
            p.setPen(QPen(QColor(c["fg"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self.rect().adjusted(-3, -3, 3, 3), 10, 10)
        if failed:
            fill, edge, ink, quiet = (c["danger"], c["danger"],
                                      c["danger_fg"], c["danger_fg"])
        elif stopped:
            fill, edge, ink, quiet = (None, c["fg_muted"], c["fg"],
                                      c["fg_muted"])
        else:
            fill, edge, ink, quiet = c["card"], line, c["fg"], c["fg_muted"]
        if node.unhealthy:
            edge = c["warning"]
        p.setPen(QPen(QColor(edge), 1.6))
        p.setBrush(QColor(fill) if fill else Qt.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(0.8, 0.8, -0.8, -0.8), 8, 8)

        w = self.box.w
        entry = view.usage(node)
        used = entry.get("mem", float("nan"))
        now = node.word
        if node.state == T.RUNNING and not node.unhealthy:
            now = T.size(used) if used == used else ""
        now = view.working.get(node.key, now)
        font = _font(view.font(), 13, "DemiBold")
        wide = QFontMetricsF(font).horizontalAdvance(now) + 2
        self.write(p, QRectF(14, 9, w - 34 - wide, 26), node.name, 17, ink,
                   "Bold")
        self.write(p, QRectF(w - 14 - wide, 9, wide, 26), now, 13,
                   c["warning"] if node.unhealthy else ink, "DemiBold",
                   right=True)
        self.write(p, QRectF(14, 35, w - 28, 20), node.image, 13, quiet)

        limit = entry.get("mem_limit", float("nan"))
        if node.state == T.RUNNING and node.memory_limit and used == used \
                and limit == limit and limit:
            share = min(used / node.memory_limit, 1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["active"]))
            p.drawRoundedRect(QRectF(14, 60, w - 28, 4), 2, 2)
            p.setBrush(QColor(c["danger"] if share >= 0.9 else line))
            p.drawRoundedRect(QRectF(14, 60, max((w - 28) * share, 4), 4),
                              2, 2)

    def mousePressEvent(self, event):                 # noqa: N802
        self.view.select(self.node.key)
        event.accept()

    def mouseDoubleClickEvent(self, event):           # noqa: N802
        self.view.opened.emit(self.node.key)

    def contextMenuEvent(self, event):                # noqa: N802
        self.view.select(self.node.key)
        self.view.menu_wanted.emit(event.screenPos())


class MapView(QGraphicsView):
    """The drawing. Arrow keys move the selection, Enter opens the logs and
    Space starts or stops what is selected."""

    picked = Signal(object)
    opened = Signal(object)
    port_clicked = Signal(str)
    menu_wanted = Signal(object)
    group_verb = Signal(int, str)
    toggled = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setFrameShape(QFrame.NoFrame)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setAccessibleName("Map of containers, their ports and their data")
        self.setMinimumWidth(320)
        self.graph, self.layout_ = T.Graph(), T.Layout()
        self.selected = None
        self.snapshot = {}
        self.items_ = {}
        self.working = {}               # key -> "Stopping", while it does
        self.c = {}

    def members(self, group: int) -> list:
        return [k for k, g in self.layout_.group_of.items() if g == group]

    def sizeHint(self) -> QSize:                      # noqa: N802
        # Small on purpose. It scrolls by itself, and asking for the height
        # of its contents made the whole page scroll around it as well.
        return QSize(600, 200)

    def usage(self, node) -> dict:
        return self.snapshot.get(node.key, {})

    def show_graph(self, graph: T.Graph) -> None:
        self.graph, self.layout_ = graph, T.arrange(graph)
        if self.selected not in graph.nodes:
            self.selected = None
        self.redraw()

    def redraw(self) -> None:
        scene, plan = self.scene(), self.layout_
        scene.clear()
        self.items_ = {}
        scene.setSceneRect(0, 0, max(plan.width, 1), max(plan.height, 1))
        self.setStyleSheet(f"QGraphicsView {{ background: {self.c['bg']}; "
                           f"border: 0; }}")
        for box in plan.groups:
            scene.addItem(GroupItem(self, box))
        for wire in plan.wires:
            scene.addItem(WireItem(self, wire))
        for box in plan.ports:
            scene.addItem(PortItem(self, box, self.graph.nodes[box.key]))
        for box in plan.stores:
            scene.addItem(StoreItem(self, box))
        for key, box in plan.nodes.items():
            item = NodeItem(self, box, self.graph.nodes[key])
            self.items_[key] = item
            scene.addItem(item)
        heads = [(T.LEFT, "Open on this machine", plan.ports),
                 (T.GROUP_X, "Containers and their networks", plan.nodes)]
        if plan.stores:
            heads.append((plan.stores[0].x, "Saved data", plan.stores))
        for x, words, there in heads:
            if there:
                text = scene.addSimpleText(
                    words, _font(self.font(), 14, "DemiBold"))
                text.setBrush(QColor(self.c["fg"]))
                text.setPos(x, 20)
        self._fit()

    def _fit(self) -> None:
        """Shrink a wide map a little; past that, scroll instead.

        Text that has to be read cannot shrink without end, and a map that
        is enlarged to fill a big window is only a blurrier small one.
        """
        room = self.viewport().width() - 2
        scale = max(min(room / max(self.layout_.width, 1), 1.0), 0.8)
        self.resetTransform()
        self.scale(scale, scale)

    def resizeEvent(self, event) -> None:             # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def select(self, key) -> None:
        self.selected = key if key in self.graph.nodes else None
        self.viewport().update()
        if self.selected is not None:
            self.ensureVisible(self.items_[key], 24, 24)
        self.picked.emit(self.selected)

    def mousePressEvent(self, event) -> None:         # noqa: N802
        self.setFocus()
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:           # noqa: N802
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
                Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(event.key())
        boxes = self.layout_.nodes
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.selected:
            self.opened.emit(self.selected)
            return
        if event.key() == Qt.Key_Space and self.selected:
            self.toggled.emit()
            return
        if step is None or not boxes:
            super().keyPressEvent(event)
            return
        here = boxes.get(self.selected)
        if here is None:
            self.select(next(iter(boxes)))
            return

        def distance(box):
            along = (box.x - here.x) * step[0] + (box.y - here.y) * step[1]
            across = abs(box.x - here.x) * abs(step[1]) \
                + abs(box.y - here.y) * abs(step[0])
            return along + across * 3 if along > 0 else None
        ranked = sorted((d, key) for key, box in boxes.items()
                        if (d := distance(box)) is not None)
        if ranked:
            self.select(ranked[0][1])


class Inspector(QScrollArea):
    """The selected container: what is wrong, what it breaks, what fixes it."""

    WIDTH = 336

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setObjectName("mapInspector")
        self.setFixedWidth(self.WIDTH)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("mapInspectorBody")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(26, 24, 26, 24)
        lay.setSpacing(16)

        self.name = self._label("mapName")
        self.why = self._label("mapQuiet", wrap=True)
        top = QVBoxLayout()
        top.setSpacing(5)
        top.addWidget(self.name)
        top.addWidget(self.why)
        lay.addLayout(top)

        self.fix = QPushButton()
        self.fix.setMinimumHeight(44)
        self.fix.setCursor(Qt.PointingHandCursor)
        lay.addWidget(self.fix)

        self.effect_title = self._label("mapHead")
        self.effect = self._label("mapText", wrap=True)
        effect = QVBoxLayout()
        effect.setSpacing(6)
        effect.addWidget(self.effect_title)
        effect.addWidget(self.effect)
        lay.addLayout(effect)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.verbs = {}
        for verb, words in (("logs", "Logs"), ("restart", "Restart"),
                            ("stop", "Stop")):
            button = QPushButton(words)
            button.setObjectName("secondary")
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip({"logs": "Enter", "stop": "Space"}.get(verb, ""))
            button.clicked.connect(
                lambda _=False, v=verb: self.page.run_verb(v))
            self.verbs[verb] = button
            row.addWidget(button, 1)
        lay.addLayout(row)

        self.facts = QVBoxLayout()
        self.facts.setSpacing(11)
        lay.addLayout(self.facts)
        self.more = QPushButton("More actions")
        self.more.setObjectName("secondary")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.clicked.connect(lambda: self.page.show_menu(
            self.more.mapToGlobal(self.more.rect().bottomLeft())))
        lay.addWidget(self.more)
        lay.addStretch(1)
        self.setWidget(inner)
        self._fix_action = None
        self.fix.clicked.connect(
            lambda: self._fix_action and self.page.run_action(
                self._fix_action))

    def sizeHint(self) -> QSize:                      # noqa: N802
        return QSize(self.WIDTH, 200)

    @staticmethod
    def _label(name: str, wrap: bool = False) -> QLabel:
        made = QLabel()
        made.setObjectName(name)
        made.setWordWrap(wrap)
        made.setTextFormat(Qt.PlainText)
        made.setProperty("noWrap", not wrap)
        return made

    def _fact(self, words: str, value: str) -> None:
        holder = QWidget()
        holder.setObjectName("mapFactRow")
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        left = self._label("mapQuiet")
        left.setText(words)
        right = self._label("mapFact", wrap=True)
        right.setText(value)
        right.setAlignment(Qt.AlignRight | Qt.AlignTop)
        right.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(left, 0, Qt.AlignTop)
        row.addWidget(right, 1)
        self.facts.addWidget(holder)

    def show_node(self, graph: T.Graph, node: T.Node, entry: dict,
                  fix) -> None:
        self.name.setText(node.name)
        self.why.setText(T.reason(node))
        self._fix_action = fix
        self.fix.setVisible(fix is not None)
        if fix is not None:
            self.fix.setText(fix.label)
        up = node.state == T.RUNNING
        self.effect_title.setText("If it stops" if up else "What this breaks")
        self.effect.setText("\n".join(T.consequences(graph, node)))
        self.verbs["restart"].setVisible(up)
        self.verbs["stop"].setVisible(up)

        while self.facts.count():
            widget = self.facts.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        names = graph.nodes
        callers = sorted(n.name for n in graph.used_by(node.key))
        self._fact("Runs in", node.engine)
        self._fact("Image", node.image or "Unknown")
        if up:
            used = entry.get("mem", float("nan"))
            if used == used:
                self._fact("Memory now", T.size(used))
            cpu = entry.get("cpu", float("nan"))
            if cpu == cpu:
                self._fact("Processor now", f"{cpu:.1f}%")
        self._fact("Memory limit", T.size(node.memory_limit)
                   if node.memory_limit else "None")
        if node.ports:
            self._fact("Ports", "\n".join(
                f"{port} to {inside}" for port, inside in node.ports))
        if callers:
            self._fact("Used by", ", ".join(callers))
        if node.uses:
            self._fact("Uses", ", ".join(sorted(names[k].name
                                                for k in node.uses)))
        self._fact("After a reboot", {
            "always": "Starts again",
            "unless-stopped": "Starts again unless you stopped it",
            "on-failure": "Only after a failure"}.get(node.restart,
                                                      "Stays stopped"))


class MapPage(OneClick, Page):
    NAME = "map"
    TITLE = "Map"
    SUBTITLE = ("Every container on this machine, what it is connected to, "
                "and what stops working when it does.")

    def build(self) -> None:
        self.graph = T.Graph()
        self._loading = False
        self._read_once = False

        self.layout().setContentsMargins(0, 0, 0, 0)
        self.layout().setSpacing(0)
        self.page_header.layout().setContentsMargins(28, 18, 26, 8)
        self.add_tool_button("List", lambda: self.go_to("containers"),
                             header=True).setToolTip(
            "The same containers as a table, to sort, filter and select "
            "several at once")
        self.refresh_btn = self.add_tool_button("Refresh", self.refresh,
                                                header=True)
        self.add_tool_button("New container", self._new_container,
                             kind="primary", header=True)

        self.view = MapView()
        self.view.c = self.colors()
        self.view.picked.connect(self._picked)
        self.view.opened.connect(lambda _key: self.run_verb("logs"))
        self.view.port_clicked.connect(self._open_port)
        self.view.menu_wanted.connect(self.show_menu)
        self.view.group_verb.connect(self._group)
        self.view.toggled.connect(self._toggle)
        self._look_again = False
        self._wanted = None             # one just created, not read yet
        self._started = None            # the one just started, to see it stay
        self.inspector = Inspector(self)
        self.inspector.hide()

        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.view, 1)
        row.addWidget(self.inspector)
        stack = self.table_area(holder)
        assert isinstance(stack, QStackedWidget)
        self.body.setSpacing(0)
        self.body.addWidget(stack, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._tick)

    # --- reading -----------------------------------------------------------
    def on_shown(self) -> None:
        self.refresh()

    def showEvent(self, event) -> None:               # noqa: N802
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:               # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        if self._read_once and self.isVisible():
            self._read(quiet=True)

    def refresh(self) -> None:
        self._read(quiet=False)

    @staticmethod
    def _look() -> tuple:
        """(graph, memory and CPU by container), off the UI thread."""
        graph = T.collect()
        sources = []
        for engine_id, target_name in sorted({k[:2] for k in graph.nodes}):
            provider = by_id(engine_id)
            target = next((t for t in provider.targets()
                           if t.name == target_name), None)
            sources.append((provider, target, engine_id, any(
                n.state == T.RUNNING for k, n in graph.nodes.items()
                if k[:2] == (engine_id, target_name))))
        return graph, stats.collect(sources, log_error=log().debug)

    def _read(self, quiet: bool) -> None:
        if self._loading:
            # What is being read may be from before the change.
            self._look_again = self._look_again or not quiet
            return
        self._loading = True
        if not quiet:
            self.refresh_btn.setEnabled(False)
            self.busy.emit(True)
        run_job(CallableJob(self._look), self._fill, self._failed)

    def _done(self) -> None:
        self._loading = False
        self._read_once = True
        self.refresh_btn.setEnabled(True)
        self.busy.emit(False)

    def _failed(self, message: str) -> None:
        self._done()
        self._fill((T.Graph(problems=[("Reading the engines", message)]), {}))

    def _fill(self, looked: tuple) -> None:
        self._done()
        if self._look_again:
            self._look_again = False
            self._read(quiet=True)
        elif self._doing is None:
            self.view.working = {}
        self.graph, self.view.snapshot = looked
        graph = self.graph
        nodes = list(graph.nodes.values())
        self.view.show_graph(graph)
        self.set_incomplete(incomplete_note(graph.problems) if nodes else "")
        if not nodes:
            self.header.setText("Map")
            self.page_header.set_meta("")
            empty = describe("containers", installed=graph.installed,
                             answered=graph.answered, problems=graph.problems,
                             rows=0, filtered=0, filter_text="")
            self.show_emptiness(empty, self._way_out(empty))
            return
        self.show_rows()

        broken = [n for n in nodes if n.state == T.FAILED]
        sick = [n for n in nodes if n.unhealthy and n.state == T.RUNNING]
        if len(broken) == 1:
            title = broken[0].name + (" ran out of memory"
                                      if broken[0].out_of_memory
                                      else " stopped with an error")
        elif broken:
            title = f"{len(broken)} containers have failed"
        elif sick:
            title = f"{sick[0].name} is unhealthy" if len(sick) == 1 else \
                f"{len(sick)} containers are unhealthy"
        else:
            title = "No container has failed"
        running = sum(1 for n in nodes if n.state == T.RUNNING)
        stopped = sum(1 for n in nodes if n.state == T.STOPPED)
        self.header.setText(title)
        meta = f"{running} running"
        if stopped:
            meta += f", {stopped} stopped"
        self.page_header.set_meta(meta)
        self.status.emit(meta)

        self._see_it_stay()
        # Open on the one that needs somebody, the first time only: moving
        # the selection under a person who is reading is worse than being
        # ten seconds late.
        if self._wanted and any(k[2] == self._wanted for k in graph.nodes):
            wanted, self._wanted = self._wanted, None
            self.select_named(wanted)
        elif self.view.selected is None and (broken or sick):
            self.view.select((broken or sick)[0].key)
        else:
            self._picked(self.view.selected)

    def _way_out(self, empty):
        from ...core import emptiness as E
        if empty.kind == E.INSTALL:
            return lambda: self.go_to("install")
        if empty.kind == E.START:
            return lambda: self.go_to(
                "platform-podman" if self.graph.installed == ["Podman"]
                else "platform-docker")
        if empty.kind == E.CREATE:
            empty.action = "New container"
            return self._new_container
        return None

    # --- the selected one --------------------------------------------------
    def _node(self):
        return self.graph.nodes.get(self.view.selected)

    def _where(self, node) -> tuple:
        provider = by_id(node.key[0])
        target = next((t for t in provider.targets()
                       if t.name == node.key[1]), None) if provider else None
        return provider, target

    def _picked(self, _key) -> None:
        node = self._node()
        self.inspector.setVisible(node is not None)
        if node is not None:
            self.inspector.show_node(self.graph, node, self.view.usage(node),
                                     self._fix_for(node))

    def _fix_for(self, node):
        """The one button at the top, or None when nothing is wrong."""
        if node.state == T.RUNNING:
            return None
        if node.out_of_memory and node.memory_limit:
            return T.raise_memory(by_id(node.key[0]), _Named(node.key[1]),
                                  node)
        return next((a for a in self._actions(node)
                     if verb_of(a.label) == "start"), None)

    def _actions(self, node) -> list:
        """The provider's own list; the target is only needed by its name."""
        provider = by_id(node.key[0])
        if provider is None:
            return []
        return provider.object_actions(_Named(node.key[1]), node.row)

    def select_named(self, label: str) -> None:
        """Where Ctrl+K lands."""
        for key in self.graph.nodes:
            if key[2] == label:
                self.view.select(key)
                return

    def run_verb(self, verb: str) -> None:
        node = self._node()
        for made in self._actions(node) if node else []:
            if verb_of(made.label) == verb:
                self.run_action(made)
                return

    def show_menu(self, where) -> None:
        node = self._node()
        if node is None:
            return
        menu = self.build_menu(node)
        menu.exec(where)

    def build_menu(self, node) -> QMenu:
        menu = QMenu(self)
        made = self._actions(node)
        for action in [a for a in made if not a.destructive]:
            menu.addAction(action.label).triggered.connect(
                lambda _=False, a=action: self.run_action(a))
        menu.addSeparator()
        for action in [a for a in made if a.destructive]:
            menu.addAction(action.label).triggered.connect(
                lambda _=False, a=action: self.run_action(a))
        return menu

    # --- doing things ------------------------------------------------------
    def run_action(self, action) -> None:
        from ..dialogs.logs_viewer import LogsDialog
        from ..dialogs.run_command import RunCommandDialog
        node = self._node()
        if node is None:
            return
        provider, target = self._where(node)
        if action.follow:
            LogsDialog(provider.prepare(action), self).exec()
            return
        # Two verbs need an answer, or a plan, before there is a command.
        if action.id.startswith("rename-"):
            name, ok = QInputDialog.getText(self, f"Rename {node.name}",
                                            "New name:", text=node.name)
            name = name.strip()
            if not ok or not name or name == node.name:
                return
            action = provider.rename_container(target, node.name, name)
        elif action.id.startswith("recreate-"):
            action = provider.recreate_container(target, node.name)
        action = provider.prepare(action)
        key = node.key
        verb = verb_for(action)
        if verb and self._doing is None:
            self._mark([key], verb)
        if self.one_click(action, node.name,
                          undo=lambda back: self._again(key, back),
                          look=lambda: self._again(key, "logs")):
            return
        RunCommandDialog(action, self).exec()
        self.refresh()

    def _again(self, key, verb: str) -> None:
        self.view.select(key)
        self.run_verb(verb)

    def _toggle(self) -> None:
        node = self._node()
        if node is not None:
            self.run_verb("stop" if node.state == T.RUNNING else "start")

    def _mark(self, keys: list, verb: str) -> None:
        """Say it on the card itself, at once."""
        self.view.working = {key: VERBS[verb][0] for key in keys}
        self.view.viewport().update()
        self._started = keys if verb in ("start", "restart") else None

    def _group(self, index: int, verb: str, only=None) -> None:
        """Start or stop a whole project, in an order that works."""
        keys = T.together(self.graph, self.view.members(index), verb)
        if only is not None:
            keys = [k for k in keys if k in only]
        if not keys:
            return
        provider = by_id(keys[0][0])
        action = actions_for_selection(
            provider, _Named(keys[0][1]),
            [self.graph.nodes[k].row for k in keys], verb)
        if action is None:
            return
        if self._doing is None and verb_for(action):
            self._mark(keys, verb)
        title = self.view.layout_.groups[index].title
        # Undo touches these and no others: one that was already stopped
        # before "Stop all" stays that way.
        if not self.one_click(
                provider.prepare(action), f"{title}, {len(keys)} containers"
                if len(keys) > 1 else self.graph.nodes[keys[0]].name,
                undo=lambda back: self._group(index, back, keys)):
            from ..dialogs.run_command import RunCommandDialog
            RunCommandDialog(provider.prepare(action), self).exec()
            self.refresh()

    def after_one_click(self) -> None:
        self._look_again = self._loading
        self._read(quiet=True)
        if self._started:
            QTimer.singleShot(2500, self._tick)

    def _see_it_stay(self) -> None:
        """A start that "worked" and was over a second later did not work."""
        keys, down = self._started or [], None
        if self._doing is None:
            down = next((self.graph.nodes[k] for k in keys
                         if k in self.graph.nodes
                         and self.graph.nodes[k].state == T.FAILED), None)
        if down is None:
            return
        self._started = None
        self.notice().say(
            f"{down.name} started and stopped again. {T.reason(down)}",
            bad=True, stay=True,
            buttons=[("Logs", lambda: self._again(down.key, "logs"))])

    def _open_port(self, port: str) -> None:
        QDesktopServices.openUrl(QUrl(f"http://localhost:{port}"))
        self.status.emit(f"Opened localhost:{port}")

    def _new_container(self) -> None:
        choices = engine_choices(("docker", "podman"))
        if not choices:
            self.status.emit("No container engine answered.")
            return
        from ..dialogs.quick_create import QuickCreateDialog
        dialog = QuickCreateDialog(choices, self)
        dialog.created.connect(self._made)
        dialog.exec()

    def _made(self, name: str) -> None:
        """Show the new one as soon as the map has it."""
        self._wanted = name
        self.refresh()

    # --- looks -------------------------------------------------------------
    def apply_theme(self) -> None:
        super().apply_theme()
        c = self.view.c = self.colors()
        self.inspector.setStyleSheet(
            f"#mapInspector {{ background: {c['card']};"
            f" border-left: 1px solid {c['border']}; }}"
            f"#mapFactRow {{ background: transparent; }}"
            f"#mapInspectorBody {{ background: {c['card']}; }}"
            f"QLabel {{ background: transparent; font-size: 14px; }}"
            f"#mapName {{ font-size: 26px; font-weight: 700; }}"
            f"#mapHead {{ font-size: 15px; font-weight: 600; }}"
            f"#mapQuiet {{ color: {c['fg_muted']}; }}"
            f"#mapFact {{ font-weight: 600; }}")
        self.view.redraw()


class _Named:
    """A target as far as a command needs one: its name.

    Asking the engine for its list of contexts again, only to find the one
    whose name is already known, is a command run on every click.
    """

    def __init__(self, name: str):
        self.name, self.address = name, ""
