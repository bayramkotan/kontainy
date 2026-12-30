"""The real window with a pretend engine. Skipped where Qt's web view is not
installed, which includes the test job; the builds open the real one with
--check-window instead."""

import json
import os
import subprocess
import sys

import pytest

SCRIPT = r'''
import copy, json, os, sys, time
from kontainy.gui import webenv
webenv.prepare()
from kontainy.gui import desk_window
from kontainy.core import edit
from PySide6.QtWidgets import QApplication

saved = []
class Pretend(desk_window.Desk):
    def start(self):
        out = super().start()
        for e in out["engines"]:
            e["here"] = e["id"] == "docker"
        return out
    def things(self, engine):
        return {"engine": engine, "here": True, "problems": [], "start": False,
                "places": ["default"], "things": [{
                    "id": "docker|default|web", "place": "default", "group": "",
                    "name": "<img src=x onerror=document.title='BAD'>", "on": True,
                    "state": "run", "say": "Running", "memory": "", "image": "nginx",
                    "since": "Up", "switch": True, "fix": "", "open": [], "earlier": []}]}
    def detail(self, thing):
        v = edit.blank(); v.update(saved[-1] if saved else {})
        return {"id": thing, "values": v, "image": "nginx", "refuse": "", "note": "",
                "lost": [], "networks": []}
    def preview(self, thing, old, new):
        n = edit.changed(old, new)
        return {"count": len(n), "live": True, "keys": n, "command": "x", "wrong": ""}
    def save(self, thing, new):
        saved.append(copy.deepcopy(new)); return {"live": True, "earlier": ""}
desk_window.Desk = Pretend

app = QApplication([])
window = desk_window.DeskWindow("test")
window.show()
def js(code):
    out, end = [], time.time() + 10
    window.page.runJavaScript(code, out.append)
    while not out and time.time() < end:
        app.processEvents(); time.sleep(.005)
    return out[0] if out else None
def until(code):
    end = time.time() + 25
    while time.time() < end:
        if js("!!(" + code + ")"): return True
        time.sleep(.05)
    return False
out = {"up": until("info && now && document.querySelector('#secs')")}
out["title"] = js("document.title"); out["images"] = js("document.images.length")
js("document.querySelector('[data-g=\"Memory and CPU\"]>button').click()")
js("(()=>{const i=document.querySelector('#s-memory');i.value='256m';i.dispatchEvent(new Event('input',{bubbles:true}))})()")
out["bar"] = until("!document.querySelector('#save').hidden && document.querySelector('#do')")
js("document.querySelector('#do').click()")
out["saved"] = until("base.memory==='256m' && document.querySelector('#save').hidden")
js("location.href='https://example.com'"); time.sleep(.5); js("1")
out["still"] = js("!!document.querySelector('#secs')")
out["memory"] = saved[-1]["memory"] if saved else None
print("RESULT" + json.dumps(out), flush=True)
os._exit(0)
'''


def test_the_window_shows_edits_and_saves(tmp_path):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    import PySide6
    if not getattr(PySide6, "__version__", None):
        pytest.skip("PySide6 is a stand-in here")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               XDG_CONFIG_HOME=str(tmp_path), XDG_DATA_HOME=str(tmp_path))
    done = subprocess.run([sys.executable, "-c", SCRIPT], env=env, text=True,
                          capture_output=True, timeout=120,
                          cwd=os.path.dirname(os.path.dirname(
                              os.path.abspath(__file__))))
    line = [x for x in done.stdout.splitlines() if x.startswith("RESULT")]
    assert line, done.stderr[-2000:]
    out = json.loads(line[0][6:])
    assert out["up"] and out["bar"] and out["saved"] and out["still"]
    assert out["memory"] == "256m"
    # A container's name is text, never markup.
    assert out["title"] == "kontainy" and out["images"] == 0
