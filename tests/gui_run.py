# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
"""Drives the real tab bar with the stand-in app. Run it through virtual-display.sh."""
import importlib.util
import os
import subprocess
import sys
import traceback
from importlib.machinery import SourceFileLoader

if os.environ.get("PAT_VIRTUAL") != "1":
    sys.exit("Run tests/virtual-display.sh instead (it uses a throwaway home and screen).")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
loader = SourceFileLoader("tabs", os.path.join(ROOT, "proton-auth-tabs"))
tabs = importlib.util.module_from_spec(importlib.util.spec_from_loader("tabs", loader))
loader.exec_module(tabs)
Gtk, GLib, core = tabs.Gtk, tabs.GLib, tabs.core

APP = os.path.join(HERE, "fake-authenticator")
SHOTS = os.environ.get("PAT_SHOTS")
store = core.Store()
results = []


def check(name, ok):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, flush=True)


def shot(name):
    if SHOTS:
        subprocess.run(["import", "-window", "root", os.path.join(SHOTS, name + ".png")])


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def answer(accept, tick=False, text=None, seen=None, name=None):
    """Press a button in the next dialog that appears."""
    def poll():
        dialogs = [w for w in Gtk.Window.list_toplevels()
                   if isinstance(w, Gtk.Dialog) and w.get_visible()]
        if not dialogs:
            return True
        d = dialogs[0]
        ok = d.get_widget_for_response(Gtk.ResponseType.OK)
        info = {"title": d.get_title(), "ok_enabled": ok.get_sensitive()}
        if name:
            shot(name)
        for w in walk(d.get_content_area()):
            if tick and isinstance(w, Gtk.CheckButton):
                w.set_active(True)
            if text is not None and isinstance(w, Gtk.Entry):
                w.set_text(text)
        info["ok_after"] = ok.get_sensitive()
        if seen is not None:
            seen.append(info)
        d.response(Gtk.ResponseType.OK if accept else Gtk.ResponseType.CANCEL)
        return False
    GLib.timeout_add(600, poll)


def data_of(pid):
    with open(f"/proc/{pid}/environ", "rb") as f:
        env = dict(x.split(b"=", 1) for x in f.read().split(b"\0") if b"=" in x)
    return os.fsdecode(env.get(b"XDG_DATA_HOME", b""))


def steps(bar):
    yield 2500
    check("starts on Account 1 with default folders", bar.proc and data_of(bar.proc.pid) == "")
    check("fake window found", bar.app_window())
    first = bar.proc
    for _ in range(4):
        bar.plus.clicked()
        yield 1800
    check("5 tabs", len(store.tabs()) == 5 and len(bar.buttons) == 5)
    check("earlier process stopped", first.poll() is not None)
    check("one app copy running", len(core.other_copies(APP)) == 1)
    shot("five-tabs")
    keys = store.tabs()
    for key in [keys[0], keys[2], keys[4], keys[1], keys[3]]:
        old = bar.proc
        bar.buttons[key].set_active(True)
        yield 2200
        want = "" if key == core.FIRST else os.path.join(store.account_root(key), "data")
        check(f"switch to {store.label(key)}: right folder, old process gone",
              bar.proc and data_of(bar.proc.pid) == want and (old is bar.proc or old.poll() is not None)
              and store.current() == key)
    win = bar.app_window()
    geo, mine = bar.geometry(win), bar.get_position()
    check("app title bar hidden", bar.frame_top(win) == 0)
    check("bar sits above the app, same width",
          geo and mine[0] == geo[0] and bar.get_size()[0] == geo[2] and mine[1] < geo[1])

    answer(True, text="A very long work account name", name="rename-dialog")
    bar.rename(keys[1])
    check("rename saved", store.label(keys[1]) == "A very long work account name")
    yield 500

    seen = []
    answer(False, seen=seen, name="remove-dialog")
    bar.remove_tab(keys[3])
    check("Remove: button disabled until ticked, Cancel keeps data",
          seen and not seen[0]["ok_enabled"] and os.path.isdir(store.account_root(keys[3])))
    yield 500
    bar.remove_tab(core.FIRST)
    check("Account 1 cannot be removed", core.FIRST in bar.buttons)

    removed = store.account_root(bar.current)
    gone_key, old = bar.current, bar.proc
    answer(True, tick=True, seen=seen)
    bar.remove_tab(gone_key)
    yield 2200
    check("remove open tab: folder gone, back on Account 1",
          not os.path.exists(removed) and bar.current == core.FIRST and old.poll() is not None
          and data_of(bar.proc.pid) == "" and len(bar.buttons) == 4)

    other = subprocess.Popen([APP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield 1500
        seen = []
        old = bar.proc
        answer(True, seen=seen, name="already-running")
        answer_second = lambda: (other.terminate(), answer(True), False)[-1]
        GLib.timeout_add(900, answer_second)
        alive_during = []
        GLib.timeout_add(500, lambda: alive_during.append(other.poll() is None) and False)
        bar.buttons[keys[1]].set_active(True)
        yield 2500
        check("other copy: asked the user, never stopped it itself",
              seen and "already open" in seen[0]["title"] and alive_during == [True]
              and bar.current == keys[1] and old.poll() is not None)
    finally:
        other.kill()
        other.wait()

    for _ in range(9):
        bar.plus.clicked()
        yield 1500
    yield 1500
    adj = bar.scroller.get_hadjustment()
    check("title bar still hidden after many switches", bar.frame_top(bar.app_window()) == 0)
    check("13 tabs scroll with arrows", len(bar.buttons) == 13 and bar.back.get_visible()
          and adj.get_upper() > adj.get_page_size())
    a = bar.buttons[bar.current].get_allocation()
    check("open tab is in view", a.x >= adj.get_value() - 1
          and a.x + a.width <= adj.get_value() + adj.get_page_size() + 1)
    check("bar no wider than the app", bar.get_size()[0] == bar.geometry(bar.app_window())[2])
    shot("thirteen-tabs")
    bar.scroll_tabs(-50)
    yield 500
    check("scrolled back to the first tab", adj.get_value() == 0 and not bar.back.get_sensitive())
    bar.more.clicked()
    yield 500
    shot("menu")
    bar.menu.popdown()
    yield 600


bar = tabs.Bar(APP, store, None)
bar.connect("destroy", bar.quit)
script = steps(bar)


def advance():
    try:
        GLib.timeout_add(next(script), advance)
    except StopIteration:
        bar.destroy()
    except Exception:
        traceback.print_exc()
        results.append(False)
        bar.destroy()
    return False


def begin():
    bar.start()
    advance()
    return False


GLib.idle_add(begin)
GLib.timeout_add_seconds(150, lambda: (results.append(False), bar.destroy()))
Gtk.main()
check("closing the bar stops the app it started", not core.other_copies(APP))
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
