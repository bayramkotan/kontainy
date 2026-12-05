"""
Test configuration for kontainy.

PySide6 is deliberately NOT installed in CI: the suite runs in under a second
without it, and it covers DECISIONS — catalogue integrity, command
construction, config writing, the context chain, the tool registry — which is
where every bug found so far actually lived. Widgets are not tested.

The stub below must support SUBCLASSING, not just attribute access.

The first version returned instances, so `from PySide6.QtWidgets import
QWidget` gave back an object rather than a class, and the first test that
imported a GUI module died on `class Page(QWidget)` with
`TypeError: __mro_entries__ must return a tuple`. It passed locally, where
PySide6 is installed, and failed on the runner — the same shape of mistake
as the /run/podman permission crash: CI is a different machine, not a second
run.

Prefer keeping Qt-free data out of GUI modules entirely (see
kontainy/core/constants.py) so tests need not import widgets at all. This
stub is the safety net, not the plan.
"""

import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class _StubBase:
    """Stands in for any Qt class: subclassable, callable, tolerant."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        return _StubBase()

    def __call__(self, *args, **kwargs):
        return _StubBase()

    def __or__(self, other):
        return self

    def __ror__(self, other):
        return self


class _StubModule(types.ModuleType):
    """A module that invents a new Qt class for any name asked of it."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        # A fresh subclass per name, so `class Page(QWidget)` works.
        stub = type(name, (_StubBase,), {})
        setattr(self, name, stub)
        return stub


def _stub_pyside6():
    if "PySide6" in sys.modules:
        return
    # ⚠️ Importable is not the same as installed, and the product already
    # knows the difference — a failed uninstall leaves an empty PySide6/
    # directory that imports as a namespace package with no __version__
    # and no QtWidgets. Asked of bootstrap rather than decided again here,
    # so the suite and the app can never disagree about whether this
    # machine has Qt.
    from kontainy.bootstrap import qt_present
    if qt_present():
        return
    for name in [n for n in sys.modules
                 if n == "PySide6" or n.startswith("PySide6.")]:
        del sys.modules[name]

    package = _StubModule("PySide6")
    package.__version__ = "0.0.0-stub"
    package.__path__ = []
    for name in ("QtCore", "QtGui", "QtWidgets", "QtSvg", "QtSvgWidgets"):
        module = _StubModule(f"PySide6.{name}")
        sys.modules[f"PySide6.{name}"] = module
        setattr(package, name, module)
    sys.modules["PySide6"] = package


_stub_pyside6()


@pytest.fixture
def qt_app():
    """A real QApplication, or skip the test that asked for one.

    ⚠️ The stub above is a CLASS factory, so class-level attribute access
    does not reach its `__getattr__` — which is an instance method —
    and `QApplication.instance()` raises AttributeError rather than
    returning a stub. Three test files wrote that line, passed locally
    where PySide6 is installed, and produced 31 errors on the runner.
    The same shape of mistake the stub's own docstring warns about: CI is
    a different machine, not a second run.

    Kept here rather than copied into each file so there is one answer to
    "do we have real Qt", and so a file can hold Qt-free tests that keep
    running in CI beside widget tests that skip.
    """
    import PySide6
    if getattr(PySide6, "__version__", "") == "0.0.0-stub":
        pytest.skip("needs the real PySide6")
    from kontainy.bootstrap import qt_present
    if not qt_present():
        pytest.skip("PySide6 is only half installed here")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])

@pytest.fixture(scope="session", autouse=True)
def jobs_stopped_at_the_end():
    """Let every worker finish before the interpreter goes away.

    ⚠️ Without this the run ends with "QThread: Destroyed while
    thread is still running" — the exact crash kontainy/utils/workers.py
    was written to prevent, arriving after the last green line where it is
    easy to read as harmless noise. A job outliving the test that started
    it is also how a suite becomes order-dependent.

    Session-scoped on purpose: stop_all_jobs carries the product's
    25-second shutdown deadline, so per-test it would cost minutes across
    the widget tests. Paid once, at the end, it costs nothing.
    """
    yield
    from kontainy.utils.workers import stop_all_jobs
    stop_all_jobs()
