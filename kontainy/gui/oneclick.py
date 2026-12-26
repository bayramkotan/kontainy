"""kontainy — start, stop and restart on the first press

These used to open a window, wait for "Run it", and wait again for "Close":
three presses for the thing people do most, all day. None of the three loses
anything, and each is undone by another of them, so they run at once and a
line at the bottom says what happened, shows the command that did it, and
offers the way back.

⚠️ Only these. Anything destructive, anything that needs root and anything
that recreates a container still shows its command and asks first.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, \
    QVBoxLayout

from ..core.actions import USER
from ..core.plainerror import plain
from ..core.providers.base import verb_of
from ..utils.config import config
from ..utils.workers import CallableJob, run_job
from .shell import ElidedLabel
from .styles import get_colors

#: verb -> (while it runs, when it is done, the verb that takes it back)
VERBS = {
    "start": ("Starting", "is running", "stop"),
    "stop": ("Stopping", "has stopped", "start"),
    "restart": ("Restarting", "was restarted", ""),
    "pause": ("Pausing", "is paused", "unpause"),
    "unpause": ("Resuming", "is running", "pause"),
}
SHOWN_MS = 7000


def verb_for(action) -> str:
    """The verb when this one may run on the first press, else ""."""
    if action.destructive or action.scope != USER or action.follow \
            or config().get("ask_before_verbs"):
        return ""
    if action.id.startswith("memory-"):
        return "start"
    verb = next((v for v in VERBS
                 if action.id.startswith((f"{v}-", f"selected-{v}"))), "")
    # "start-engine-docker" begins the same way and is not a container.
    if not verb or action.id.startswith(("start-engine", "stop-engine")):
        return ""
    said = verb_of(action.label)
    return verb if said == verb or said.startswith(verb) else ""


def swapped(action, verb: str):
    """The same command for the same single object with the other verb."""
    from dataclasses import replace
    if action.func is not None or len(action.command) < 2 \
            or action.command[-2] not in VERBS:
        return None
    return replace(action, id=f"{verb}-{action.command[-1]}",
                   label=verb.capitalize(),
                   command=action.command[:-2] + [verb, action.command[-1]])


class Notice(QFrame):
    """One line over the bottom of a page: what happened, and the way back."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setObjectName("Notice")
        self.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 11, 10, 11)
        row.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.text = QLabel()
        self.text.setObjectName("NoticeText")
        self.text.setTextFormat(Qt.PlainText)
        self.text.setWordWrap(True)
        self.command = ElidedLabel()
        self.command.setObjectName("NoticeCommand")
        words.addWidget(self.text)
        words.addWidget(self.command)
        row.addLayout(words, 1)
        self.first, self.second = QPushButton(), QPushButton()
        for button in (self.first, self.second):
            button.setObjectName("NoticeButton")
            button.setCursor(Qt.PointingHandCursor)
            row.addWidget(button)
        self.close_btn = QPushButton("\u2715")
        self.close_btn.setObjectName("NoticeButton")
        self.close_btn.setAccessibleName("Close this message")
        self.close_btn.clicked.connect(self.hide)
        row.addWidget(self.close_btn)
        self._does = [None, None]
        self.first.clicked.connect(self._press_first)
        self.second.clicked.connect(self._press_second)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._time_up)
        page.installEventFilter(self)
        self.hide()

    def _press_first(self) -> None:
        self._press(0)

    def _press_second(self) -> None:
        self._press(1)

    def _press(self, which: int) -> None:
        does = self._does[which]
        self.hide()
        if does is not None:
            does()

    def _time_up(self) -> None:
        # Someone reaching for a button should not have it vanish.
        if self.underMouse():
            self._timer.start(2000)
        else:
            self.hide()

    def say(self, text: str, command: str = "", *, bad: bool = False,
            buttons=(), stay: bool = False) -> None:
        c = get_colors(config().get("theme", "dark"))
        # The reverse of the page, so it cannot be mistaken for part of it.
        back, ink = (c["danger"], c["danger_fg"]) if bad \
            else (c["fg"], c["bg"])
        self.setStyleSheet(
            f"QFrame#Notice {{ background: {back}; border-radius: 9px; }}"
            f"#NoticeText {{ background: transparent; color: {ink};"
            f" font-size: 15px; font-weight: 600; }}"
            f"#NoticeCommand {{ background: transparent; color: {ink};"
            f" font-family: monospace; font-size: 12px; }}"
            f"QPushButton#NoticeButton {{ background: transparent;"
            f" border: 0; color: {ink}; font-size: 14px; font-weight: 700;"
            f" padding: 7px 10px; min-width: 0px; }}"
            f"QPushButton#NoticeButton:hover, QPushButton#NoticeButton:focus"
            f" {{ text-decoration: underline; }}")
        self.text.setText(text)
        self.command.setText(command.replace("\n", "  then  "))
        self.command.setVisible(bool(command))
        for index, button in enumerate((self.first, self.second)):
            words, does = buttons[index] if index < len(buttons) \
                else ("", None)
            self._does[index] = does
            button.setText(words)
            button.setVisible(bool(words))
        self.show()
        self.raise_()
        self.place()
        self._timer.stop()
        if not stay:
            self._timer.start(SHOWN_MS)

    def place(self) -> None:
        width = min(640, self.page.width() - 48)
        height = self.layout().heightForWidth(width) \
            if self.layout().hasHeightForWidth() \
            else self.sizeHint().height()
        self.setGeometry(24, self.page.height() - height - 24, width, height)

    def eventFilter(self, watched, event) -> bool:    # noqa: N802
        if watched is self.page and event.type() == QEvent.Resize \
                and self.isVisible():
            self.place()
        return False


class OneClick:
    """Mixin for a page whose rows can be started and stopped.

    The page gives `one_click(action, name)`; `after_one_click()` is called
    when it is over, whichever way it went.
    """

    _doing = None

    def notice(self) -> Notice:
        if getattr(self, "_notice", None) is None:
            self._notice = Notice(self)
        return self._notice

    def one_click(self, action, name: str, undo=None, look=None) -> bool:
        """Run it now. False when this one has to be asked about first.

        `undo` is called with the verb that takes it back; `look` opens the
        logs, for when it did not work.
        """
        verb = verb_for(action)
        if not verb:
            return False
        if self._doing is not None:
            self.notice().say("Still busy with the last one. Try again in a "
                              "moment.")
            return True
        self._doing = (action, name, verb, undo, look)
        self.notice().say(f"{VERBS[verb][0]} {name}", action.display(),
                          stay=True)
        run_job(CallableJob(action.execute), self._one_done, self._one_broke)
        return True

    def _one_broke(self, message: str) -> None:
        self._one_over(False, message)

    def _one_done(self, result) -> None:
        self._one_over(result.ok, "" if result.ok else result.output)

    def _one_over(self, ok: bool, output: str) -> None:
        action, name, verb, undo, look = self._doing
        self._doing = None
        _now, done, back = VERBS[verb]
        if ok:
            # Raising a memory limit is not undone by stopping it.
            wayback = back if undo and not action.id.startswith("memory-") \
                else ""
            self.notice().say(
                f"{name} {done}" if " containers" not in name else
                f"{name} {done}".replace(" is ", " are ")
                .replace(" has ", " have ").replace(" was ", " were "),
                action.display(),
                buttons=[("Undo", lambda: undo(back))] if wayback else ())
        else:
            words = {"start": "did not start", "stop": "did not stop"}.get(
                verb, f"could not {verb}")
            buttons = [("Copy error", lambda: QGuiApplication.clipboard()
                        .setText(output))]
            if look is not None:
                buttons.insert(0, ("Logs", look))
            self.notice().say(f"{name} {words}. {plain(output)}",
                              action.display(), bad=True, buttons=buttons,
                              stay=True)
        self.after_one_click()

    def after_one_click(self) -> None:
        self.refresh()
