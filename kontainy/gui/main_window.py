"""
kontainy — Ana pencere

Yerleşim VenvStudio'nun `main_window.py::_setup_ui` düzenine uyar:
220px sabit kenar çubuğu (#sidebar), üstte emoji + uygulama adı, altında
sürüm etiketi, sonra SidebarButton'lar, en altta altbilgi.

Sayfalar QStackedWidget içinde durur ve `_switch_page(index)` ile
değiştirilir; nav_buttons listesi sayfa numarasıyla AYNI SIRADADIR —
VenvStudio'da Projects düğmesinin ekrandaki yeri ile listedeki yeri
ayrıştığı için oraya uzun bir not düşülmüş; burada ikisi bilerek aynı
tutulur.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QScrollArea,
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar,
    QPushButton, QStackedWidget, QStatusBar, QVBoxLayout, QWidget,
)

from ..core.catalog import stats as catalog_stats
from ..core.constants import APP_NAME, APP_TAGLINE, APP_VERSION
from ..learn.content import learn_stats
from ..core.registry import stats as registry_stats
from ..rules import rule_stats
from ..utils.config import config, log
from ..utils.workers import stop_all_jobs
from .pages.containers import ContainersPage, MachinesPage
from .pages.inventory import ImagesPage, VolumesPage
from .pages.diagnostics import DiagnosticsPage
from .pages.overview import OverviewPage
from .pages.learn import LearnPage
from .pages.logs import LogPage
from .pages.map import MapPage
from .pages.preferences import PreferencesPage
from .pages.settings import CatalogPage
from ..core.providers import PROVIDERS
from ..core.registry import OS_KIND
from .pages.platform import make_platform_page
from .pages.app_settings import AppSettingsPage
from .pages.tools import InstallPage
from .styles import get_colors, get_theme
from .window_menu import WindowMenuMixin
from .shell import NavItem, TopBar
from .widgets import LabelWrapPolicy, SidebarButton

# The sidebar is grouped. A flat list of pages stopped being readable once
# KVM, LXC and Kubernetes arrived, and "where is KVM" was the first thing
# anyone asked. None means a section header rather than a page.
def _platform(provider_id: str):
    """The page class for one provider, or None where it cannot exist.

    WSL is Windows-only and libvirt does not run on Windows; showing either
    where it can never work would only be clutter.
    """
    for provider in PROVIDERS:
        if provider.id == provider_id:
            # Native here, or a Linux tool that runs through WSL on Windows.
            if not provider.shown_here():
                return None
            return make_platform_page(provider)
    return None


# Grouped by technology, the way the user asked for it: every container and
# virtualisation technology gets its own entry, each with the same layout —
# an active-target dropdown on top and tabs underneath, like VenvStudio's
# Packages page. None marks a section header; entries that resolve to None
# for this operating system are dropped.
SIDEBAR = [
    ("OVERVIEW", None),
    (None, MapPage),
    (None, OverviewPage),
    (None, DiagnosticsPage),

    ("CONTAINERS", None),
    (None, _platform("docker")),
    (None, _platform("podman")),
    (None, ContainersPage),
    (None, ImagesPage),
    (None, VolumesPage),

    ("ORCHESTRATION", None),
    (None, _platform("kubernetes")),

    ("VIRTUALISATION", None),
    (None, MachinesPage),
    (None, _platform("libvirt")),
    (None, _platform("hyperv")),
    (None, _platform("vmware")),

    ("SYSTEM CONTAINERS", None),
    (None, _platform("incus")),
    (None, _platform("lxd")),

    ("SET UP", None),
    (None, InstallPage),
    (None, CatalogPage),
    (None, AppSettingsPage),
    (None, PreferencesPage),

    ("LEARN", None),
    (None, LearnPage),
    (None, LogPage),
]


def _drop_empty_sections(entries: list) -> list:
    """Remove unavailable pages, then any header left with nothing under it."""
    kept = [(h, cls) for h, cls in entries if h is not None or cls is not None]
    out = []
    for index, (header, cls) in enumerate(kept):
        if header is not None:
            following = kept[index + 1] if index + 1 < len(kept) else None
            if following is None or following[0] is not None:
                continue
        out.append((header, cls))
    return out


SIDEBAR = _drop_empty_sections(SIDEBAR)

PAGE_CLASSES = tuple(cls for _, cls in SIDEBAR if cls is not None)


class MainWindow(WindowMenuMixin, QMainWindow):
    def __init__(self, version: str = APP_VERSION):
        super().__init__()
        self.config = config()
        self._applying_theme = False
        self._shown = set()

        # Before any widget exists, so every label is created under it.
        self._label_policy = LabelWrapPolicy(self)
        QApplication.instance().installEventFilter(self._label_policy)

        # "Same as this computer" needs to know what the desktop looked like
        # before kontainy's own colours are on top of it, for desktops that
        # do not answer the question directly.
        app = QApplication.instance()
        if app.property("kontainyStartedDark") is None:
            app.setProperty("kontainyStartedDark",
                            app.palette().window().color().lightness() < 128)
        try:
            app.styleHints().colorSchemeChanged.connect(self._desktop_changed)
        except AttributeError:                      # Qt older than 6.5
            pass

        self._setup_window(version)
        # The title bar, the taskbar and alt-tab all showed a generic icon
        # because nothing ever set one — the same gap VenvStudio had.
        from ..core.appicon import claim_taskbar_identity, set_window_icon
        claim_taskbar_identity()
        set_window_icon(self)

        self._setup_ui()
        self._setup_menubar()
        # ⚠️ The menu bar is built but not shown. Every one of its actions
        # is reachable from Ctrl+K and from the top bar's ⋯ button, and
        # the palette's index is built by walking this very menu — so
        # deleting it would quietly empty the palette. A File menu above a
        # window that already answers Ctrl+K is the kind of furniture that
        # teaches people not to learn the faster way.
        self.menuBar().setVisible(False)
        self._keep_shortcuts_alive()
        self._connect_pages()
        self._apply_theme()

        self._probing = False
        self._install_host_shortcuts()
        self._refresh_host_button()

        start = self.config.get("start_page", "overview")
        index = next((i for i, p in enumerate(PAGE_CLASSES)
                      if p.NAME == start), 0)
        self._switch_page(index)

        # The dots are drawn from the cache above; this fills it in behind
        # the window, so a first run shows "not checked yet" rather than
        # holding the window shut for ConnectTimeout seconds per server.
        self._probe_hosts()

    def _keep_shortcuts_alive(self) -> None:
        """Give every menu shortcut to the window itself.

        ⚠️ Qt ignores the shortcuts of a menu bar that is not visible. When
        the bar was hidden, Ctrl+K, Ctrl+N, F5, Ctrl+D and the rest stopped
        answering, while the search box went on saying "Ctrl K". An action
        that also belongs to the window works whatever the bar does.
        """
        for menu_action in self.menuBar().actions():
            menu = menu_action.menu()
            for action in (menu.actions() if menu is not None else []):
                if not action.shortcut().isEmpty():
                    self.addAction(action)

    # --- palet kısayolu (VenvStudio'daki self._c ile aynı) -----------------
    def _c(self) -> dict:
        return get_colors(
            self.config.get("theme", "dark"),
            self.config.get("font_size", 13),
            self.config.get("font_primary_size", 22),
            self.config.get("font_tertiary_size", 11),
        )

    # --- pencere -----------------------------------------------------------
    def _setup_window(self, version: str) -> None:
        self.setWindowTitle(f"{APP_NAME} v{version}")
        self.setMinimumSize(980, 640)

        width = self.config.get("window_width", 1280)
        height = self.config.get("window_height", 820)
        saved_x = self.config.get("window_x", None)
        saved_y = self.config.get("window_y", None)

        target = None
        if saved_x is not None and saved_y is not None:
            for screen in QApplication.screens():
                if screen.geometry().contains(saved_x + width // 2,
                                              saved_y + height // 2):
                    target = screen
                    break
        if target is None:
            target = QApplication.primaryScreen()
        avail = target.availableGeometry()

        width = min(width, avail.width() - 40)
        height = min(height, avail.height() - 40)
        self.resize(width, height)

        if saved_x is not None and saved_y is not None:
            x = max(avail.x(), min(saved_x, avail.x() + avail.width() - width))
            y = max(avail.y(), min(saved_y, avail.y() + avail.height() - height))
        else:
            x = avail.x() + (avail.width() - width) // 2
            y = avail.y() + (avail.height() - height) // 2
        self.move(x, y)

    # --- yerleşim ----------------------------------------------------------
    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.host_button = QPushButton()
        self.host_button.setObjectName("hostButton")
        self.host_button.setCursor(Qt.PointingHandCursor)
        self.host_button.setToolTip(
            "Which machine kontainy manages. Every page follows this "
            "choice.")
        self.host_button.clicked.connect(self._choose_host)
        self.host_button.setText(self._host_label())

        self.top_bar = TopBar(APP_NAME, self.host_button,
                              self._search_typed, self._refresh_current,
                              self._show_more, self._toggle_sidebar)
        self.top_bar.tab_chosen.connect(self.go)
        self.top_bar.setToolTip(f"{APP_NAME} v{APP_VERSION} \u2014 {APP_TAGLINE}")
        outer.addWidget(self.top_bar)

        body = QWidget()
        main_layout = QHBoxLayout(body)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        outer.addWidget(body, 1)

        sidebar = self.sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(216)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(0, 8, 0, 8)
        sl.setSpacing(0)

        # ⚠️ The name, version, tagline and host button used to stack
        # here, four bands of furniture before the first navigation row.
        # Identity and which-machine belong in the top bar; the version
        # and tagline are its tooltip and the About dialog.
        self.stack = QStackedWidget()
        self.pages = {}
        self.page_list = []
        self.nav_buttons = []
        self.section_labels = []

        # The navigation scrolls on its own. With seven technologies the list
        # outgrew an 820-pixel-high window and the last entry was cut in half.
        nav_area = self.nav_area = QScrollArea()
        nav_area.setWidgetResizable(True)
        nav_area.setFrameShape(QFrame.NoFrame)
        nav_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_area.setStyleSheet("QScrollArea { background: transparent; }"
                               "QScrollArea > QWidget > QWidget"
                               " { background: transparent; }")
        nav_widget = QWidget()
        nav = QVBoxLayout(nav_widget)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(3)

        index = 0
        for section, page_class in SIDEBAR:
            if page_class is None:
                if self.nav_buttons:
                    nav.addSpacing(8)
                label = QLabel(section.upper())
                label.setObjectName("SidebarSection")
                nav.addWidget(label)
                self.section_labels.append(label)
                continue

            page = page_class()
            self.pages[page.NAME] = page
            self.page_list.append(page)
            # Every page sits in a scroll area. Qt's stacked widget takes the
            # widest page's minimum width for the whole window, so one crowded
            # toolbar used to push the entire application off a 1280-pixel
            # screen. Now a crowded page scrolls; the window always fits.
            holder = QScrollArea()
            holder.setWidgetResizable(True)
            holder.setFrameShape(QFrame.NoFrame)
            holder.setWidget(page)
            self.stack.addWidget(holder)
            page.busy.connect(self._set_busy)
            page.status.connect(self._set_status)

            # The page's own sentence becomes the tooltip. It used to be
            # printed under every page title as a paragraph nobody reads
            # twice; here it is there on the first visit and silent after.
            button = NavItem(page.TITLE)
            button.setToolTip(page.SUBTITLE)
            button.clicked.connect(
                lambda _checked=False, i=index: self._switch_page(i))
            nav.addWidget(button)
            self.nav_buttons.append(button)
            index += 1

        nav.addStretch()
        nav_area.setWidget(nav_widget)
        sl.addWidget(nav_area, 1)

        # ⚠️ The footer used to carry "28 tools · 152 settings · 19
        # diagnostic rules · 204/204 Learn topics". Those are numbers
        # about kontainy, not about the user's machines, and they sat
        # where a person looks to learn the state of their own setup.
        sidebar.setVisible(bool(self.config.get("sidebar_open", False)))
        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.stack, 1)

        bar = QStatusBar()
        self.status_label = QLabel("Ready")
        bar.addWidget(self.status_label, 1)
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(130)
        self.busy_bar.setVisible(False)
        bar.addPermanentWidget(self.busy_bar)
        # ⚠️ Which machine, always. The classic mistake of this business is
        # running a command on the wrong host, and it happens because
        # nothing on screen disagrees with what you assumed.
        self.host_status = QLabel()
        self.host_status.setProperty("noWrap", True)
        bar.addPermanentWidget(self.host_status)
        self.setStatusBar(bar)

    def _connect_pages(self) -> None:
        self.pages["overview"].open_page.connect(self.go)
        self.pages["diagnostics"].open_setting.connect(self._open_setting)
        self.pages["learn"].open_setting.connect(self._open_setting)
        self.pages["preferences"].theme_changed.connect(self.set_theme)
        self.pages["preferences"].restart_needed.connect(self._set_status)
        for name, page in self.pages.items():
            if name.startswith("platform-") or name == "install":
                page.open_setting.connect(self._open_setting)

    # --- gezinme -----------------------------------------------------------
    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.set_active(i == index)
            if i == index:
                self.nav_area.ensureWidgetVisible(button, 0, 24)
        page = self.page_list[index] if index < len(self.page_list) else None
        if page is not None:
            self.top_bar.mark(page.NAME)
            log().info("Page: %s", page.TITLE)
        if page is not None and page.NAME not in self._shown:
            self._shown.add(page.NAME)
            page.on_shown()
            log().debug("Sayfa açıldı: %s", page.NAME)

    def _toggle_sidebar(self) -> None:
        shown = self.sidebar.isHidden()
        self.sidebar.setVisible(shown)
        self.config.set("sidebar_open", shown)

    def _search_typed(self, text: str) -> None:
        """The top bar's field is the same door as Ctrl+K.

        It opens the palette with what has been typed so far, rather than
        filtering whichever page happens to be open: a box that searches
        something different depending on where you are is a box you have
        to think about before using.
        """
        if not text:
            return
        self.top_bar.search.clear()
        self.open_palette(text)

    def _show_more(self) -> None:
        """The menu bar's own menus, under the ⋯ button that replaced it."""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for action in self.menuBar().actions():
            menu.addAction(action)
        menu.exec(self.top_bar.more_btn.mapToGlobal(
            self.top_bar.more_btn.rect().bottomRight()))

    def _refresh_current(self) -> None:
        index = self.stack.currentIndex()
        if 0 <= index < len(self.page_list):
            self.page_list[index].refresh()

    def go(self, name: str) -> None:
        for i, page_class in enumerate(PAGE_CLASSES):
            if page_class.NAME == name:
                self._switch_page(i)
                return

    # --- Ctrl+K ------------------------------------------------------------
    def _menu_actions(self) -> list:
        """Every menu item, harvested from the menu bar itself.

        Walked rather than listed by hand, for the same reason the README
        test asks the parser: a hand-written list is correct on the day it
        is written and wrong on the day after the next menu item lands.
        """
        found = []
        for menu_action in self.menuBar().actions():
            menu = menu_action.menu()
            if menu is None:
                continue
            where = menu_action.text().replace("&", "")
            for action in menu.actions():
                label = action.text().replace("&", "").strip()
                if not label or action.isSeparator() or action.menu():
                    continue
                shortcut = action.shortcut().toString()
                found.append((label,
                              f"{where}{'   ' + shortcut if shortcut else ''}",
                              action.trigger))
        return found

    def _palette_index(self) -> list:
        """The searchable index.

        The catalogue and the Learn topics never change while kontainy
        runs, so they are built once; pages, menu items and the objects the
        pages are holding are rebuilt every time, because those do change.
        """
        from ..core import palette
        if not hasattr(self, "_palette_static"):
            self._palette_static = (palette.setting_entries()
                                    + palette.topic_entries())
        return (palette.page_entries(self.pages)
                + palette.action_entries(self._menu_actions())
                + palette.object_entries(self.pages)
                + self._palette_static)

    def open_palette(self, text: str = "") -> None:
        from .dialogs.command_palette import CommandPalette
        dialog = CommandPalette(self._palette_index(), self, text)
        dialog.chosen.connect(self._palette_chose)
        dialog.exec()

    def _palette_chose(self, entry) -> None:
        payload = entry.payload
        if "call" in payload:
            payload["call"]()
            return
        if "setting" in payload:
            self._open_setting(payload["setting"])
            return
        if "topic" in payload:
            index, position = payload["topic"]
            self.go("learn")
            self.pages["learn"].focus_topic(index, position)
            return
        if "page" in payload:
            self.go(payload["page"])
            page = self.pages.get(payload["page"])
            if payload.get("select") and hasattr(page, "select_named"):
                page.select_named(payload["select"])

    # --- machines (K123) ---------------------------------------------------
    def _host_label(self) -> str:
        from ..core import profiles
        current = profiles.active()
        if current.is_local:
            return "This machine"
        return f"{profiles.dot(current.name)}  {current.label}"

    def _refresh_host_button(self) -> None:
        from ..core import profiles
        self.host_button.setText(self._host_label())
        current = profiles.active()
        self.host_button.setToolTip(
            profiles.describe(current) +
            "\n\nClick to switch machines \u00b7 Ctrl+1\u20269")
        self._refresh_host_status()

    def _refresh_host_status(self) -> None:
        """Which machine, always, in the status bar.

        ⚠️ Running a command on the wrong host is the classic mistake of
        this whole business, and it happens because nothing on screen
        disagrees with what you assumed. A remote machine is coloured so
        the difference is seen rather than read.
        """
        from ..core import profiles
        current = profiles.active()
        if current.is_local:
            self.host_status.setText("this machine")
            self.host_status.setStyleSheet("")
            return
        state = profiles.state_of(current.name)[0]
        c = self._c()
        colour = {"up": c["success"],
                  "down": c["danger"]}.get(state, c["warning"])
        self.host_status.setText(
            f"{profiles.DOTS[state]}  {current.label}")
        self.host_status.setStyleSheet(
            f"color: {colour}; font-weight: bold;")

    def _choose_host(self) -> None:
        """The button opens the list itself. The window is for editing.

        Bayram's word was "hızla". Opening a window, finding a row,
        selecting it and closing the window is the cost of a configuration
        screen; this is the cost of a switch.
        """
        menu = self.build_host_menu()
        menu.exec(self.host_button.mapToGlobal(
            self.host_button.rect().bottomLeft()))

    def build_host_menu(self):
        """The machine list. Separated from showing it so its contents are
        checked without a display and a mouse."""
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu
        from ..core import profiles

        menu = QMenu(self)
        current = profiles.active_name()
        for profile in profiles.profiles():
            # ⚠️ The dot comes from the cache. Probing four servers while
            # the menu opens is twenty seconds of a frozen window.
            mark = "\u2713 " if profile.name == current else "   "
            dot = "" if profile.is_local else profiles.dot(profile.name) + " "
            entry = QAction(f"{mark}{dot}{profile.label}", menu)
            entry.setToolTip(profiles.describe(profile))
            if profile.slot:
                entry.setShortcut(f"Ctrl+{profile.slot}")
            entry.setCheckable(True)
            entry.setChecked(profile.name == current)
            entry.triggered.connect(
                lambda _c=False, n=profile.name: self.use_host(n))
            menu.addAction(entry)
            if profile.source == "ssh-config":
                entry.setStatusTip("From ~/.ssh/config")

        menu.addSeparator()
        manage = QAction("Manage servers\u2026", menu)
        manage.triggered.connect(self._manage_hosts)
        menu.addAction(manage)
        refresh = QAction("Re-check all", menu)
        refresh.triggered.connect(lambda: self._probe_hosts(force=True))
        menu.addAction(refresh)
        return menu

    def _manage_hosts(self) -> None:
        from .dialogs.hosts import HostsDialog
        before = (self.config.get("active_host") or "").strip()
        HostsDialog(self).exec()
        after = (self.config.get("active_host") or "").strip()
        if after != before:
            self.use_host(after)
        else:
            self._refresh_host_button()

    def use_host(self, name: str) -> None:
        """Switch machines, keeping the page you were on.

        Going to another machine to look at the same thing is the whole
        point, so landing on the Overview every time would undo it. Where
        this profile was last looking is remembered per profile; the page
        in front of you wins when it is the same session.
        """
        from ..core import profiles
        before = profiles.active_name()
        if name == before:
            return
        page = self.page_list[self.stack.currentIndex()] \
            if self.stack.currentIndex() < len(self.page_list) else None
        if page is not None:
            profiles.remember_page(before, page.NAME)

        profiles.switch(name)
        log().info("Working on %s", name or "this machine")
        self._refresh_host_button()
        self.status_label.setText(
            f"Now working on {name or 'this machine'} \u2014 refreshing")

        # Everything on screen describes the other machine now.
        self._shown.clear()
        wanted = page.NAME if page is not None else ""
        if wanted and wanted not in [c.NAME for c in PAGE_CLASSES]:
            wanted = ""
        if not wanted:
            wanted = profiles.remembered_page(name)
        if wanted:
            self.go(wanted)
        page = self.page_list[self.stack.currentIndex()] \
            if self.stack.currentIndex() < len(self.page_list) else None
        if page is not None:
            page.on_shown()
            self._shown.add(page.NAME)
        self._probe_hosts()

    def _probe_hosts(self, force: bool = False) -> None:
        """Refresh the dots in the background. Never on the opening path."""
        from ..core import profiles
        from ..utils.workers import CallableJob, run_job

        if getattr(self, "_probing", False):
            return
        self._probing = True

        def work():
            if force:
                for profile in profiles.profiles():
                    if not profile.is_local:
                        profiles.remember_state(profile.name, False, "")
            return profiles.probe_stale()

        def done(_found) -> None:
            self._probing = False
            self._refresh_host_button()

        def failed(_message) -> None:
            self._probing = False

        run_job(CallableJob(work), done, failed)

    def _install_host_shortcuts(self) -> None:
        """Ctrl+1..9 — the slots follow the menu's order, which is stable.

        A list that reshuffled when a server went down would move the
        shortcuts under the user's fingers, so the order never depends on
        reachability.
        """
        from PySide6.QtGui import QKeySequence, QShortcut
        from ..core import profiles

        for slot in range(1, profiles.MAX_SLOTS + 1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{slot}"), self)
            shortcut.activated.connect(
                lambda s=slot: self._use_slot(s))

    def _use_slot(self, slot: int) -> None:
        from ..core import profiles
        for profile in profiles.profiles():
            if profile.slot == slot:
                self.use_host(profile.name)
                return
        self.status_label.setText(f"There is no machine on Ctrl+{slot}.")

    def _open_setting(self, key: str) -> None:
        self.go("catalog")
        self.pages["catalog"].focus_key(key)

    # --- tema --------------------------------------------------------------
    def _apply_theme(self) -> None:
        if self._applying_theme:
            return
        self._applying_theme = True
        try:
            theme = self.config.get("theme", "dark")
            self.setStyleSheet(get_theme(
                theme,
                font_family=self.config.get("font_family", ""),
                font_size=self.config.get("font_size", 13),
                primary_family=self.config.get("font_primary_family", ""),
                primary_size=self.config.get("font_primary_size", 22),
                tertiary_family=self.config.get("font_tertiary_family", ""),
                tertiary_size=self.config.get("font_tertiary_size", 11),
            ))
            # Links inside rich text take the PALETTE's colour, which no
            # stylesheet reaches: they were pure blue on near-black.
            from PySide6.QtGui import QColor, QPalette
            palette = QApplication.instance().palette()
            accent = QColor(self._c()["accent"])
            palette.setColor(QPalette.Link, accent)
            palette.setColor(QPalette.LinkVisited, accent)
            QApplication.instance().setPalette(palette)
            from PySide6.QtGui import QIcon
            from .glyphs import glyph
            drawn = glyph("menu", self._c()["fg_muted"])
            if drawn != "none":
                self.top_bar.pages_btn.setIcon(QIcon(drawn[5:-2]))
            self._refresh_sidebar_styles()
            for page in self.pages.values():
                try:
                    page.apply_theme()
                except Exception as exc:                     # noqa: BLE001
                    log().warning("Sayfa teması uygulanamadı (%s): %s",
                                  page.NAME, exc)
        finally:
            self._applying_theme = False

    def _desktop_changed(self, *_scheme) -> None:
        if self.config.get("theme") == "auto":
            self._apply_theme()

    def set_theme(self, name: str) -> None:
        self.config.set("theme", name)
        self._apply_theme()

    def _refresh_sidebar_styles(self) -> None:
        """Left for the theme to do.

        This used to hand-colour the logo, version, tagline, footer,
        section labels and catalogue label, because none of them matched
        a QSS selector. They are either gone or carry an objectName the
        shell stylesheet reaches, so the only thing a theme change needs
        here is a repolish.
        """
        for button in self.nav_buttons:
            button.style().unpolish(button)
            button.style().polish(button)

    # --- durum çubuğu ------------------------------------------------------
    def _set_busy(self, busy: bool) -> None:
        self.busy_bar.setVisible(busy)

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def closeEvent(self, event) -> None:
        self.config.set("window_width", self.width())
        self.config.set("window_height", self.height())
        self.config.set("window_x", self.x())
        self.config.set("window_y", self.y())
        stop_all_jobs()
        super().closeEvent(event)
