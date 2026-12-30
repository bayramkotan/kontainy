"""kontainy — the window

One page (kontainy/web) in one view, and a bridge the page asks through. All
decisions are in core/desk.py; this file moves questions to a worker thread
and answers back, and does the few things only a desktop program can: open a
browser, choose a folder, copy, follow the desktop's light or dark setting.

⚠️ The page may start containers, so it must stay OUR page. Three things
see to that: it is handed over as text rather than fetched, its policy runs
only the two scripts carrying this start's random key, and every attempt to
go somewhere else is refused.

⚠️ The view is a Chromium, and on some machines it cannot start (no graphics
driver, no sandbox, a missing library). `trouble` tells the caller, and the
earlier window opens instead. An empty white window is not an answer.
"""

from __future__ import annotations

import json
import os
import platform
import re
import secrets
import subprocess
import sys
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QFile, QObject, QRunnable, QThreadPool, QTimer, \
    QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMainWindow

from ..core.desk import CALLS, Desk, Sorry
from ..core.edit import Refused
from ..core.plainerror import plain
from ..utils.config import config, log

PROJECT = "https://github.com/bayramkotan/kontainy"
READY_MS = 20000


def build_page() -> str:
    """The page as one text, with this start's key on its two scripts."""
    folder = resources.files("kontainy.web")
    def text(name):
        return (folder / name).read_text(encoding="utf-8")
    channel = QFile(":/qtwebchannel/qwebchannel.js")
    if not channel.open(QFile.ReadOnly):
        raise RuntimeError("Qt's web channel script is missing")
    script = bytes(channel.readAll()).decode("utf-8")
    parts = {"NONCE": secrets.token_urlsafe(18), "CSS": text("app.css"),
             "CHANNEL": script, "JS": text("app.js")}
    return re.sub(r"@@(NONCE|CSS|CHANNEL|JS)@@", lambda m: parts[m[1]],
                  text("index.html"))


class _Task(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work = work

    def run(self):
        self.work()


class Bridge(QObject):
    """ask(id, method, json arguments) -> answer(id, "ok"|"no"|"step", json)"""

    answer = Signal(int, str, str)
    ready = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window_, self.desk = window, Desk()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(12)
        self._closed = False

    @Slot(int, str, str)
    def ask(self, turn: int, method: str, text: str) -> None:
        args = json.loads(text)
        if method.startswith("_"):
            does = getattr(self, "do" + method, None)
            try:
                if does is None:
                    raise Sorry("There is no such request.")
                self._say(turn, "ok", does(*args))
            except Exception as exc:                          # noqa: BLE001
                self._say(turn, "no", str(exc))
            return
        if method not in CALLS:
            self._say(turn, "no", "There is no such request.")
            return

        def work():
            try:
                extra = {"emit": lambda data: self._say(turn, "step", data)} \
                    if method == "form_start" else {}
                self._say(turn, "ok",
                          getattr(self.desk, method)(*args, **extra))
            except Sorry as exc:
                self._say(turn, "no", str(exc))
            except Refused as exc:
                self._say(turn, "no", plain(str(exc)))
            except Exception as exc:                          # noqa: BLE001
                log().exception("%s failed", method)
                self._say(turn, "no", f"Something went wrong inside "
                          f"kontainy: {exc}")
        self.pool.start(_Task(work))

    def _say(self, turn: int, kind: str, data) -> None:
        if not self._closed:
            if method_start(data):
                data.update(self.window_.look())
            self.answer.emit(turn, kind, json.dumps(data))

    def close(self) -> None:
        self._closed = True
        self.pool.clear()

    # --- what only a desktop program can do -----------------------------------
    def do_ready(self):
        self.ready.emit()

    def do_open(self, where: str):
        if where == "project":
            QDesktopServices.openUrl(QUrl(PROJECT))
        elif re.fullmatch(r"\d{1,5}", str(where)):
            QDesktopServices.openUrl(QUrl(f"http://localhost:{where}"))

    def do_copy(self, text: str):
        QGuiApplication.clipboard().setText(str(text))

    def do_folder(self):
        return QFileDialog.getExistingDirectory(self.window_,
                                                "Folder to share")

    def do_theme(self, name: str):
        if name in ("auto", "light", "dark"):
            config().load()
            config().set("theme", {"light": "light-kontainy",
                                   "dark": "dark-kontainy"}.get(name, name))
        return self.window_.look()

    def do_classic(self, page: str = ""):
        self.window_.open_classic(page)

    def do_update(self):
        from ..core import updater
        state = updater.check_for_update()
        return {"available": state["update_available"],
                "latest": state["latest"], "current": state["current"],
                "error": state["error"],
                "command": updater.upgrade_command()}


def method_start(data) -> bool:
    """The first answer also carries how the page should look."""
    return isinstance(data, dict) and "knobs" in data and "engines" in data


class _Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):   # noqa: N802
        return url.scheme() in ("data", "about", "") \
            and kind == QWebEnginePage.NavigationTypeTyped

    def javaScriptConsoleMessage(self, level, text, line, source):  # noqa
        log().warning("page, line %s: %s", line, text)


class DeskWindow(QMainWindow):
    #: The page cannot be shown here; the text says why.
    trouble = Signal(str)

    def __init__(self, version: str = ""):
        super().__init__()
        self.setWindowTitle("kontainy")
        self.setMinimumSize(720, 480)
        from ..core.appicon import app_icon
        self.setWindowIcon(app_icon())
        self.classic = None
        self._up = False
        screen = QGuiApplication.primaryScreen()
        room = screen.availableGeometry() if screen else None
        size = config().get("desk_size") or [1220, 800]
        self.resize(min(size[0], room.width() - 40) if room else size[0],
                    min(size[1], room.height() - 40) if room else size[1])

        self.view = QWebEngineView(self)
        self.page = _Page(self.view)
        self.view.setPage(self.page)
        self.view.setContextMenuPolicy(self._no_menu())
        settings = self.page.settings()
        for name in ("LocalContentCanAccessRemoteUrls", "PluginsEnabled",
                     "JavascriptCanOpenWindows", "LocalStorageEnabled"):
            settings.setAttribute(
                getattr(QWebEngineSettings.WebAttribute, name), False)
        self.bridge = Bridge(self)
        self.channel = QWebChannel(self)
        self.channel.registerObject("bridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.page.setBackgroundColor(QColor(
            "#141518" if self.look()["shown"] == "dark" else "#eef0f2"))
        self.page.renderProcessTerminated.connect(self._died)
        self.bridge.ready.connect(self._ready)
        self.setCentralWidget(self.view)
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.timeout.connect(self._late)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._desktop_changed)
        self.page.setHtml(build_page(), QUrl("about:blank"))
        self._wait.start(READY_MS)

    @staticmethod
    def _no_menu():
        from PySide6.QtCore import Qt
        return Qt.NoContextMenu

    # --- look ------------------------------------------------------------------
    def look(self) -> dict:
        from .styles import get_colors
        chosen = str(config().get("theme", "auto"))
        shown = "light" if QColor(get_colors(chosen)["bg"]).lightness() \
            > 128 else "dark"
        return {"theme": "auto" if chosen == "auto" else shown,
                "shown": shown}

    def _desktop_changed(self, *_args) -> None:
        self.page.runJavaScript(f"theme({json.dumps(self.look())})")

    # --- whether it works at all -------------------------------------------------
    def _ready(self) -> None:
        self._up = True
        self._wait.stop()

    def _late(self) -> None:
        if not self._up:
            self.trouble.emit("the page did not start in time")

    def _died(self, status, code) -> None:
        log().warning("the page's process ended: %s %s", status, code)
        self.trouble.emit(f"the page's process ended ({code})")

    # --- the earlier window --------------------------------------------------------
    def open_classic(self, page: str = "") -> None:
        """The earlier window, as a program of its own.

        ⚠️ Not in this process. It gives the whole application its style
        sheet, and doing that while the web view is answering brought both
        windows down.
        """
        env = dict(os.environ, KY_CLASSIC="1", KY_PAGE=page)
        # Found from wherever this one was started, a source folder included.
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[2])]
            + [x for x in [env.get("PYTHONPATH")] if x])
        argv = [sys.executable] if getattr(sys, "frozen", False) \
            else [sys.executable, "-m", "kontainy"]
        quiet = {"creationflags": subprocess.CREATE_NO_WINDOW} \
            if platform.system() == "Windows" else \
            {"start_new_session": True}
        self.classic = subprocess.Popen(
            argv, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)

    def closeEvent(self, event):                      # noqa: N802
        config().load()          # the earlier window may have changed it
        config().set("desk_size", [self.width(), self.height()])
        self._wait.stop()
        self.bridge.close()
        self.bridge.pool.waitForDone(1500)
        super().closeEvent(event)
