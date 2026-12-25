"""
kontainy — Menu bar

Ported from VenvStudio's ``window_menu.py`` structure: File, View, Tools,
Help — in that order, with the same shortcut conventions (Ctrl+Q to quit,
F5 to refresh) and the same emoji-prefixed action labels.

The View menu lists every theme registered in ``styles.THEME_OPTIONS`` rather
than only Dark/Light, because kontainy ships all thirteen and a two-entry
theme menu would hide eleven of them.
"""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices
from PySide6.QtWidgets import QMenu, QMessageBox

from ..core.constants import APP_NAME, APP_REPO, APP_VERSION
from ..utils.config import config, config_dir, data_dir, log
from .styles import THEME_OPTIONS


class WindowMenuMixin:
    """Mixin for MainWindow: builds and owns the menu bar."""

    def _setup_menubar(self) -> None:
        menubar = self.menuBar()

        # ── File ──────────────────────────────────────────────────────────
        file_menu = menubar.addMenu("&File")

        new_container = QAction("&New Container\u2026", self)
        new_container.setShortcut("Ctrl+N")
        new_container.setStatusTip(
            "Create a container with the full set of run flags")
        new_container.triggered.connect(self._menu_new_container)
        file_menu.addAction(new_container)

        from_template = QAction("New from &Template\u2026", self)
        from_template.setShortcut("Ctrl+Shift+N")
        from_template.setStatusTip(
            "Ready-made definitions \u2014 no hunting for example code")
        from_template.triggered.connect(self._menu_from_template)
        file_menu.addAction(from_template)

        file_menu.addSeparator()

        rescan = QAction("&Rescan Engines", self)
        rescan.setShortcut("Ctrl+R")
        rescan.setStatusTip("Probe every Docker and Podman socket again")
        rescan.triggered.connect(lambda: self._menu_refresh("overview"))
        file_menu.addAction(rescan)

        doctor = QAction("Run &Diagnostics", self)
        doctor.setShortcut("Ctrl+D")
        doctor.setStatusTip("Run every diagnostic rule against this system")
        doctor.triggered.connect(lambda: self._menu_refresh("diagnostics"))
        file_menu.addAction(doctor)

        file_menu.addSeparator()

        export_history = QAction("Export Command History\u2026", self)
        export_history.setStatusTip(
            "Write every command kontainy has shown you to a shell script")
        export_history.triggered.connect(self._export_history)
        file_menu.addAction(export_history)

        file_menu.addSeparator()

        quit_action = QAction("Quit", self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        # ── View ──────────────────────────────────────────────────────────
        view_menu = menubar.addMenu("&View")

        # First item on purpose: it is the one that replaces hunting
        # through nineteen pages for a setting whose name you already know.
        palette = QAction("&Go to Anything\u2026", self)
        palette.setShortcut("Ctrl+K")
        palette.setStatusTip("Jump to any page, setting, container or "
                             "Learn topic by typing a few letters")
        palette.triggered.connect(self.open_palette)
        view_menu.addAction(palette)
        view_menu.addSeparator()

        refresh = QAction("Refresh Current Page", self)
        refresh.setShortcut("F5")
        refresh.triggered.connect(self._menu_refresh_current)
        view_menu.addAction(refresh)
        view_menu.addSeparator()

        theme_menu = QMenu("Theme", self)
        self._theme_group = QActionGroup(self)
        self._theme_group.setExclusive(True)
        current_theme = config().get("theme", "dark")
        for name, label in THEME_OPTIONS:
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(name == current_theme)
            action.triggered.connect(lambda _=False, n=name: self.set_theme(n))
            self._theme_group.addAction(action)
            theme_menu.addAction(action)
        view_menu.addMenu(theme_menu)
        view_menu.addSeparator()

        strip = QAction("Show Command Strip", self)
        strip.setCheckable(True)
        strip.setChecked(bool(config().get("show_command_strip", True)))
        strip.setStatusTip(
            "Show the terminal equivalent of each action at the bottom")
        strip.triggered.connect(self._toggle_command_strip)
        view_menu.addAction(strip)
        self._strip_action = strip

        view_menu.addSeparator()

        # Page navigation belongs in View, not Tools. Built from the sidebar
        # itself, so the menu can never list a page that does not exist on
        # this operating system, or miss one that does.
        # ⚠️ Alt, not Ctrl. Ctrl+1…9 switches machines, and a key that two
        # things claim is one Qt gives to neither.
        shortcuts = ["Alt+1", "Alt+2", "Alt+3", "Alt+4", "Alt+5",
                     "Alt+6", "Alt+7", "Alt+8", "Alt+9", "Alt+0"]
        for index, (name, page) in enumerate(self.pages.items()):
            # The navigation dropped its emoji; this menu feeds the
            # command palette, so leaving them here would put them
            # back in Ctrl+K — the same names, spelled two ways.
            action = QAction(page.TITLE, self)
            if index < len(shortcuts):
                action.setShortcut(shortcuts[index])
            if name == "preferences":
                action.setShortcut("Ctrl+,")
            action.setStatusTip(page.SUBTITLE[:120])
            action.triggered.connect(lambda _=False, n=name: self.go(n))
            view_menu.addAction(action)

        # ── Tools ─────────────────────────────────────────────────────────
        tools_menu = menubar.addMenu("&Tools")

        open_logs = QAction("Open Data Folder", self)
        open_logs.setStatusTip(str(data_dir()))
        open_logs.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        tools_menu.addAction(open_logs)

        open_config = QAction("Open Config Folder", self)
        open_config.setStatusTip(str(config_dir()))
        open_config.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(config_dir()))))
        tools_menu.addAction(open_config)

        tools_menu.addSeparator()

        shortcut_action = QAction("Create Desktop Shortcut", self)
        shortcut_action.setStatusTip(
            "An icon you can click, instead of a command you have to "
            "remember")
        shortcut_action.triggered.connect(self._create_shortcut)
        tools_menu.addAction(shortcut_action)

        tools_menu.addSeparator()

        ext_apps = QAction("External Applications\u2026", self)
        ext_apps.setStatusTip(
            "Docker Desktop, Podman Desktop, Virtual Machine Manager, Lens, "
            "k9s, Cockpit \u2014 installed, running, installable")
        ext_apps.triggered.connect(self._open_external_apps)
        tools_menu.addAction(ext_apps)

        vmm = QAction("Virtual Machine Manager\u2026", self)
        vmm.setStatusTip("KVM, QEMU, libvirt and virt-manager")
        vmm.triggered.connect(
            lambda: self.go("platform-libvirt")
            if "platform-libvirt" in self.pages else self._open_external_apps())
        tools_menu.addAction(vmm)



        # ── Help ──────────────────────────────────────────────────────────
        # Same shape as VenvStudio's Help menu: About, Check for Updates,
        # then the three links people go looking for. kontainy keeps its
        # documentation links as well, in a submenu so the top level stays
        # the same length.
        help_menu = menubar.addMenu("&Help")

        about = QAction(f"About {APP_NAME}", self)   # U+FE0F: draw it as an emoji, as VenvStudio does
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

        updates = QAction("Check for Updates", self)
        updates.triggered.connect(self._check_for_updates)
        help_menu.addAction(updates)

        help_menu.addSeparator()

        for label, url in (
            ("GitHub Repository", APP_REPO),
            ("PyPI Page", "https://pypi.org/project/kontainy/"),
            ("Report a Bug", f"{APP_REPO}/issues"),
        ):
            action = QAction(label, self)
            action.triggered.connect(
                lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            help_menu.addAction(action)

        help_menu.addSeparator()

        docs_menu = help_menu.addMenu("Documentation")
        for label, url in (
            ("Docker Engine docs", "https://docs.docker.com/engine/"),
            ("Podman docs", "https://docs.podman.io/"),
            ("Quadlet reference",
             "https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html"),
            ("Kubernetes docs", "https://kubernetes.io/docs/home/"),
            ("libvirt docs", "https://libvirt.org/docs.html"),
        ):
            action = QAction(f"{label}", self)
            action.triggered.connect(
                lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            docs_menu.addAction(action)

    # --- handlers ----------------------------------------------------------
    def _menu_new_container(self) -> None:
        self.go("containers")
        self.pages["containers"]._new_container()

    def _menu_from_template(self) -> None:
        self.go("containers")
        self.pages["containers"]._from_template()

    def _menu_refresh(self, page_name: str) -> None:
        self.go(page_name)
        page = self.pages.get(page_name)
        if page is not None:
            page.refresh()

    def _menu_refresh_current(self) -> None:
        page = self.stack.currentWidget()
        if page is not None:
            page.refresh()

    def _toggle_command_strip(self, checked: bool) -> None:
        config().set("show_command_strip", bool(checked))
        for page in self.pages.values():
            page.command_strip.setVisible(bool(checked))

    def _export_history(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        from ..utils.config import history

        path, _ = QFileDialog.getSaveFileName(
            self, "Export command history", "kontainy-commands.sh",
            "Shell script (*.sh);;All files (*)")
        if not path:
            return
        lines = ["#!/usr/bin/env bash",
                 f"# Command history exported from {APP_NAME} v{APP_VERSION}",
                 "# These are the commands kontainy showed you, in order.",
                 "# Review before running any of them.", ""]
        for entry in history().entries():
            note = f"  # {entry['note']}" if entry.get("note") else ""
            lines.append(f"# {entry.get('at', '')}{note}")
            lines.append(entry.get("command", ""))
            lines.append("")
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines))
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self._set_status(f"Command history exported to {path}")

    def _create_shortcut(self) -> None:
        """Ask, show exactly what will be written, then write it."""
        from PySide6.QtWidgets import QMessageBox
        from ..core import shortcut

        box = QMessageBox(self)
        box.setWindowTitle("Create Desktop Shortcut")
        box.setText("Create a shortcut for kontainy?")
        box.setInformativeText(shortcut.describe())
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Ok)
        if box.exec() != QMessageBox.Ok:
            return

        try:
            written = shortcut.create()
        except OSError as exc:                       # noqa: BLE001
            QMessageBox.warning(self, "Create Desktop Shortcut",
                                f"Could not write the shortcut: {exc}")
            return
        if not written:
            QMessageBox.warning(
                self, "Create Desktop Shortcut",
                "Nothing was written. On Windows this usually means "
                "PowerShell refused to run; on Linux, that the desktop "
                "directory is not writable.")
            return
        log().info("Shortcut written: %s", ", ".join(str(p) for p in written))
        QMessageBox.information(
            self, "Create Desktop Shortcut",
            "Written:\n\n" + "\n".join(str(path) for path in written))

    def _open_external_apps(self) -> None:
        self.go("install")
        self.pages["install"].show_group("Desktop applications")

    def _show_about(self) -> None:
        from .dialogs.about import show_about
        show_about(self)

    def _check_for_updates(self) -> None:
        """Ask PyPI whether there is a newer release.

        VenvStudio does this on the GUI thread behind a progress dialog,
        which freezes the window for as long as the network takes. kontainy
        runs every slow thing in a worker, so this one goes there too and
        the window stays alive.
        """
        from ..core.updater import check_for_update
        from ..utils.workers import CallableJob, run_job
        self.statusBar().showMessage("Asking PyPI for the latest version\u2026")
        run_job(CallableJob(check_for_update), self._updates_answer,
                lambda message: self._updates_answer({"error": message}))

    def _updates_answer(self, result: dict) -> None:
        from PySide6.QtWidgets import QMessageBox
        from ..core.constants import APP_VERSION
        from ..core.updater import PROJECT_PAGE, upgrade_command
        self.statusBar().clearMessage()
        if result.get("error"):
            QMessageBox.warning(
                self, "Check for Updates",
                f"<p>Could not reach PyPI.</p><p>{result['error']}</p>"
                f"<p>You are running <b>v{APP_VERSION}</b>.</p>")
            return
        if not result.get("update_available"):
            QMessageBox.information(
                self, "Check for Updates",
                f"<p>You are running the latest version: "
                f"<b>v{APP_VERSION}</b>.</p>")
            return
        box = QMessageBox(self)
        box.setWindowTitle("Check for Updates")
        box.setText(f"<p><b>kontainy v{result['latest']}</b> is available. "
                    f"You have <b>v{APP_VERSION}</b>.</p>"
                    f"<p>It will be installed with:<br>"
                    f"<code>{upgrade_command()}</code></p>")
        # The command is shown, not hidden behind the button: it names the
        # installation that will change, and on a system-wide install it
        # starts with sudo, which is not something to run unannounced.
        install = box.addButton("Install now", QMessageBox.AcceptRole)
        page = box.addButton("Project page", QMessageBox.ActionRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(result.get("url") or PROJECT_PAGE))
            return
        if box.clickedButton() is install:
            self._install_update(result.get("latest", ""))

    def _install_update(self, latest: str) -> None:
        """Run the upgrade in a worker, then say what has to happen next.

        kontainy cannot replace the code it is executing, so the new version
        takes effect on the next start. Saying so is the difference between
        "it did nothing" and "it worked".
        """
        from PySide6.QtWidgets import QMessageBox
        from ..core.updater import perform_upgrade
        from ..utils.workers import CallableJob, run_job

        self.statusBar().showMessage(f"Installing kontainy {latest}…")

        def done(outcome) -> None:
            ok, output = outcome
            self.statusBar().clearMessage()
            if not ok:
                QMessageBox.warning(self, "Check for Updates",
                                    f"<p>The upgrade did not finish.</p>"
                                    f"<pre>{output[-2000:]}</pre>")
                return
            from ..core import shortcut
            stale = shortcut.broken()
            if stale:
                try:
                    shortcut.create()
                except OSError:
                    pass
            QMessageBox.information(
                self, "Check for Updates",
                f"<p>kontainy <b>{latest}</b> is installed.</p>"
                f"<p>Close and reopen kontainy to run it — a program cannot "
                f"replace the code it is executing.</p>")

        run_job(CallableJob(perform_upgrade), done,
                lambda message: done((False, message)))
