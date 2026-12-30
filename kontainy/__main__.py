"""
kontainy — entry point

This module is what ``pip install kontainy`` wires its commands to, and it is
also what ``python -m kontainy`` runs.

⚠️ The package is deliberately named ``kontainy`` rather than ``src``. A
distribution that installs a top-level ``src`` package (or a bare ``main``
module) collides with every other project that does the same, and quietly
shadows anything the user imports by that name. The repository keeps the
package directory at the root for exactly this reason.

Three names install to the same entry point: ``kontainy``, the short ``ky``,
and ``kty`` kept from 0.0.1.

Usage:
    ky                  GUI
    ky --scan           the context chain, every engine, systemd unit states
    ky --doctor         run every diagnostic rule and print the findings
    ky --stats          catalogue, rule and Learn counts
    ky --shortcut       create or repair the desktop shortcut
    ky --update         install a newer release if there is one
    ky --classic        the earlier window, with every page
    ky --version        print the version and exit
"""

from __future__ import annotations

import os
import sys


def cli_scan() -> int:
    from kontainy.core import discovery

    print("=== Terminal target ===")
    target = discovery.resolve_cli_target()
    for layer, value, won in target.as_rows():
        print(f"  {'>>' if won else '  '} {layer:38} {value}")
    print(f"  EFFECTIVE: {target.winner}   ({target.winner_layer})\n")

    warn = discovery.docker_shim_warning()
    if warn:
        print(f"!! {warn}\n")

    print("=== Engines found ===")
    endpoints = discovery.discover(probe=True)
    if not endpoints:
        print("  (no socket found)")
    for endpoint in endpoints:
        mark = "*" if endpoint.is_cli_default else " "
        state = (endpoint.title if endpoint.reachable
                 else f"UNREACHABLE — {endpoint.error}")
        print(f" {mark} {endpoint.address}")
        print(f"     found via : {endpoint.source}")
        print(f"     state     : {state}")

    print("\n=== systemd units ===")
    for unit, user in [("podman.socket", True), ("podman.socket", False),
                       ("docker.socket", False), ("docker.service", False)]:
        scope = "--user" if user else "system"
        print(f"  {unit:16} {scope:8} "
              f"{discovery.systemd_unit_state(unit, user)}")
    return 0


def cli_doctor() -> int:
    from kontainy.rules import SEVERITY_ICONS, diagnose

    _env, findings = diagnose(probe=True)
    if not findings:
        print("✅ Nothing found.")
        return 0
    for finding in findings:
        print(f"\n{SEVERITY_ICONS.get(finding.severity, '')}  "
              f"[{finding.id}] {finding.rule.title}")
        for line in finding.explain().splitlines():
            print(f"    {line}")
        if finding.fix_command():
            print(f"    → {finding.fix_command()}")
    print(f"\n{len(findings)} findings.")
    return 0


def cli_stats() -> int:
    from kontainy.core.catalog import stats as catalog_stats
    from kontainy.learn.content import learn_stats
    from kontainy.rules import rule_stats

    print("=== Settings catalogue ===")
    for key, value in catalog_stats().items():
        print(f"  {key:22} {value}")
    print("\n=== Diagnostic rules ===")
    for key, value in rule_stats().items():
        print(f"  {key:22} {value}")
    print("\n=== Learn ===")
    for key, value in learn_stats().items():
        print(f"  {key:22} {value}")
    return 0


# The system libraries Qt needs for any window at all, by distribution.
# PySide6 bundles Qt itself but not these; a minimal install or a container
# image often lacks them, and the raw error is a bare "libEGL.so.1: cannot
# open shared object file". Found when the CI runner hit exactly that.
QT_SYSTEM_PACKAGES = {
    "debian": "sudo apt install libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3",
    "fedora": "sudo dnf install mesa-libEGL mesa-libGL libxkbcommon fontconfig dbus-libs",
    "arch": "sudo pacman -S --needed libglvnd libxkbcommon fontconfig dbus",
    "suse": "sudo zypper install libEGL1 libGL1 libxkbcommon0 fontconfig libdbus-1-3",
    "alpine": "sudo apk add mesa-egl mesa-gl libxkbcommon fontconfig dbus-libs",
}


def qt_missing_message(exc: Exception) -> str:
    """Turn a failed Qt import into something a person can act on."""
    text = str(exc)
    if "No module named" in text:
        return (f"kontainy could not start its window: {text}\n\n"
                f"PySide6 is not installed in this environment:\n"
                f"    pip install PySide6\n\n"
                f"The command-line modes still work: ky --scan, ky --doctor, "
                f"ky --stats")
    from kontainy.core.registry import OS_FAMILY, OS_KIND, OS_LABEL
    lines = [f"kontainy could not start its window: {text}", "",
             "Qt is installed, but a system library it needs is missing."]
    if OS_KIND == "linux":
        command = QT_SYSTEM_PACKAGES.get(OS_FAMILY)
        if command:
            lines += [f"On {OS_LABEL}, install them with:", f"    {command}"]
        else:
            lines += ["Install your distribution's packages for EGL, OpenGL,",
                      "xkbcommon, fontconfig and D-Bus. For example:"]
            lines += [f"    {c}" for c in QT_SYSTEM_PACKAGES.values()]
    lines += ["", "The command-line modes still work: ky --scan, ky --doctor, "
                  "ky --stats"]
    return "\n".join(lines)


def cli_update() -> int:
    """Check PyPI and, if there is a newer release, install it.

    The upgrade goes to the installation that is running, never to whatever
    `pip` means on PATH — see kontainy.core.updater. Afterwards the desktop
    shortcut is repaired if the upgrade moved what it points at, because an
    upgrade that leaves a dead icon behind has not finished.
    """
    from kontainy.core import shortcut, updater

    state = updater.check_for_update()
    print(f"installed : {state['current']}  ({updater.install_kind()})")
    if state["error"]:
        print(f"PyPI      : could not be reached — {state['error']}")
        return 1
    print(f"on PyPI   : {state['latest']}")
    if not state["update_available"]:
        print("\nkontainy is up to date.")
        return 0

    print(f"\nUpgrading with: {updater.upgrade_command()}\n")
    ok, output = updater.perform_upgrade()
    if output:
        print(output)
    if not ok:
        return 1
    print(f"\nkontainy {state['latest']} is installed.")

    stale = shortcut.broken()
    if stale:
        try:
            shortcut.create()
            print(f"The desktop shortcut pointed at {stale}; repaired.")
        except OSError as exc:
            print(f"The desktop shortcut points at {stale} and could not be "
                  f"repaired: {exc}")
    return 0


def cli_shortcut() -> int:
    """Create or repair the desktop shortcut, without opening the window.

    ⚠️ This exists because the Tools menu cannot serve the one case that
    matters most: the shortcut is broken, so the window cannot be opened by
    clicking it, so the menu item that would repair it is out of reach. A
    shortcut left behind by a virtual environment that has since been
    deleted is exactly that case.
    """
    from kontainy.core import shortcut

    print(shortcut.describe())
    try:
        written = shortcut.create()
    except OSError as exc:
        print(f"\nCould not write the shortcut: {exc}", file=sys.stderr)
        return 1
    if not written:
        print("\nNothing was written. On Windows this usually means "
              "PowerShell refused to run; on Linux, that the desktop "
              "directory is not writable.", file=sys.stderr)
        return 1
    print()
    for path in written:
        print(f"  wrote {path}")
    return 0


def _cli(command) -> int:
    """Run a command-line mode, quietly stopping if the reader goes away.

    `ky --stats | head -3` closed the pipe after three lines, the next print
    raised BrokenPipeError, and a traceback landed in the terminal — and in
    the CI log, which pipes exactly that. A closed pipe is the reader saying
    it has enough; the Unix convention is to stop without a word.
    """
    import errno
    try:
        code = command()
        sys.stdout.flush()
        return code
    except OSError as exc:
        # POSIX reports a vanished reader as EPIPE (BrokenPipeError).
        # Windows usually reports it as EINVAL, "Invalid argument", when the
        # buffered output is flushed. Anything else is a real error.
        if not (isinstance(exc, BrokenPipeError)
                or exc.errno in (errno.EPIPE, errno.EINVAL)):
            raise
        # Point stdout at nothing so the interpreter's own flush at exit
        # does not raise the same error a second time.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 0


def main() -> int:
    # Before anything else: an unhandled error must land in a crash report
    # rather than vanish with the window or the thread that raised it.
    from kontainy.utils import logs
    logs.install_hooks()
    logs.clean_old_crashes()

    args = [a for a in sys.argv[1:] if a not in ("--classic",
                                                 "--check-window")]
    # The original flags keep working for scripts written against 0.0.x.
    for flag, command in (("--scan", cli_scan), ("--doctor", cli_doctor),
                          ("--stats", cli_stats),
                          ("--shortcut", cli_shortcut),
                          ("--update", cli_update)):
        if flag in args:
            return _cli(command)
    if args:
        from kontainy import cli
        code = _cli(lambda: cli.main(args))
        if code != -1:                  # -1: "ky gui" asked for the window
            return code
    return gui_main()


def gui_main() -> int:
    """Open the window. Also the entry point of kontainy-gui, which Windows
    starts without a console window."""
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        print(qt_missing_message(exc), file=sys.stderr)
        return 1

    from kontainy.core.constants import APP_NAME, APP_VERSION
    from kontainy.utils import logs

    # Before Qt starts: it reports a missing platform plugin by aborting,
    # so there is no exception to catch and explain afterwards.
    from kontainy.core.qtcheck import preflight
    trouble = preflight()
    if trouble and not os.environ.get("KY_SKIP_QT_CHECK"):
        print(trouble, file=sys.stderr)
        return 1

    logs.install_qt_handler()          # Qt's warnings into kontainy's log
    import platform as _platform
    import time as _time
    started = _time.perf_counter()
    logs.banner(f"{APP_NAME} {APP_VERSION}", "welcome",
                [f"{_platform.system()} {_platform.machine()} \u00b7 "
                 f"Python {sys.version.split()[0]}",
                 f"Log: {logs.log_path()}"], record=False)
    log = logs.setup()
    log.info("Starting the window\u2026")

    desk = None if "--classic" in sys.argv or os.environ.get("KY_CLASSIC") \
        else _load_desk(log)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    window = None
    if desk is not None:
        try:
            window = desk(version=APP_VERSION)
        except Exception:                                     # noqa: BLE001
            log.exception("The new window could not be built")
    if window is not None:
        def fall_back(why):
            # A white rectangle is not an answer: whatever stopped the page,
            # the earlier window does the same work without it.
            log.warning("Opening the earlier window instead: %s", why)
            window.open_classic()
            window.close()
        if "--check-window" in sys.argv:
            # For the builds: does the page come up in THIS bundle? A bundle
            # can start, print its version, and still show nothing.
            window.bridge.ready.connect(lambda: app.exit(0))
            window.trouble.connect(lambda why: (print(why, file=sys.stderr),
                                                app.exit(3)))
            window.show()
            return app.exec()
        window.trouble.connect(fall_back)
        window.show()
        log.info("Window shown in %.0f ms",
                 (_time.perf_counter() - started) * 1000)
        return app.exec()

    if "--check-window" in sys.argv:
        print("the new window cannot be opened here", file=sys.stderr)
        return 3
    from kontainy.gui.main_window import MainWindow
    with logs.timer("Window built"):
        window = MainWindow(version=APP_VERSION)
    window.show()
    page = os.environ.get("KY_PAGE", "")
    for name in (page, f"platform-{page}"):
        if page and name in window.pages:
            window.go(name)
    log.info("Ready in %.0f ms \u2014 %d pages",
             (_time.perf_counter() - started) * 1000, len(window.pages))
    return app.exec()


def _load_desk(log):
    """The window's class, or None where Qt's web view cannot be used.

    ⚠️ Before QApplication exists: Qt refuses to load it afterwards.
    """
    try:
        from kontainy.gui import webenv
        webenv.prepare()
        from kontainy.gui.desk_window import DeskWindow
        return DeskWindow
    except ImportError as exc:
        log.warning("Qt's web view cannot be used here, so the earlier "
                    "window opens: %s", exc)
        return None


if __name__ == "__main__":
    sys.exit(main())
