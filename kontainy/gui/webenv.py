"""kontainy — what Qt's web view needs in the environment, set in time"""

from __future__ import annotations

import os
import platform


def prepare() -> None:
    """Chromium's own needs, before anything of Qt's web engine is loaded."""
    if platform.system() != "Linux":
        return

    def on(path: str, value: str) -> bool:
        try:
            with open(path, encoding="ascii") as handle:
                return handle.read().strip() == value
        except OSError:
            return False

    # Its sandbox needs user namespaces. Where the system forbids them to
    # ordinary programs (Ubuntu since 24.04, some hardened kernels) or the
    # user is root, Chromium does not start at all with the sandbox on. The
    # page is ours and loads nothing, so it can do without.
    if getattr(os, "geteuid", lambda: 1)() == 0 \
            or on("/proc/sys/kernel/apparmor_restrict_unprivileged_userns",
                  "1") \
            or on("/proc/sys/kernel/unprivileged_userns_clone", "0"):
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
