"""Clicking a Disguised control of a real app without the mouse (uiagent/clickmsg.py; ticket 01 of disguised-controls): the
WinForms demo app with `-StartPage`, whose text "Open ..." has a click handler that UI Automation doesn't report. Each
test checks that the app reacted and that mouse, foreground window and the app's keyboard focus stayed.

    py -3 -m pytest tests/integration/test_disguised_click.py        # on this desktop: windows open and cover each other
    py -3 tests/integration/test_disguised_click.py [pytest args]    # the same on a hidden desktop of its own

On a hidden desktop nothing is ever in the foreground and the cursor is not its own, so there only the app's reaction
and its own focus are proven.
"""
import ctypes
import subprocess
import sys
import time
import uuid
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from uiagent import clickmsg as CM
from uiagent.actions import ActionError
from uiagent.session import Session

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo_app.ps1"
DESKTOP = "uiagent-disguised"
OPEN, STATUS = "text#openProject", "text#status"
pytestmark = pytest.mark.desktop
u32 = ctypes.WinDLL("user32")
u32.GetForegroundWindow.restype = ctypes.c_void_p


def start(title, *options):
    """A demo app (by default with a start page), attached in a new Session (`hwnd`: its window)."""
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(DEMO),
                             "-Title", title, *(options or ("-StartPage",))])
    s = Session(learn=False)
    s.proc, s.title = proc, title
    try:
        s.attach(window="^" + title + "$", timeout=40)
        s.hwnd = s.resolve(f'window "{title}"').hwnd           # a hidden desktop adds input indicator windows before it
    except BaseException:
        proc.kill()
        raise
    return s


@pytest.fixture
def page():
    s = start(f"uiagent start page {uuid.uuid4().hex[:6]}")
    yield s
    s.proc.kill()


@pytest.fixture
def cover(page):
    """A second window of the same size at the same place, over the first, from another process."""
    s = start(f"uiagent cover {uuid.uuid4().hex[:6]}")
    u32.SetWindowPos(s.hwnd, 0, 0, 0, 0, 0, 0x0013)
    yield s
    s.proc.kill()


def user_state(*sessions):
    """(cursor, foreground window, the active and focused window of each app's thread)."""
    from ctypes import wintypes as W

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("active", W.HWND), ("focus", W.HWND), ("capture", W.HWND),
                    ("menu", W.HWND), ("move", W.HWND), ("caret", W.HWND), ("rect", W.RECT)]
    p, out = W.POINT(), []
    u32.GetCursorPos(ctypes.byref(p))
    for s in sessions:
        i = Info(cbSize=ctypes.sizeof(Info))
        assert u32.GetGUIThreadInfo(u32.GetWindowThreadProcessId(W.HWND(s.hwnd), None), ctypes.byref(i))
        out.append((i.active, i.focus))
    return (p.x, p.y), u32.GetForegroundWindow(), out


def clicked(page, *others, **kw):
    """Click "Open ...": the app reacted once, and nothing of the user's changed."""
    before = user_state(page, *others)
    r = page.act("click", OPEN, expect=[{"target": STATUS, "name": "Opened 1"}], **kw)
    print(r, before)
    assert r["ok"] and r["method"] == "message:click", r
    assert user_state(page, *others) == before
    return r


def test_the_tree_calls_it_plain_text(page):
    n = page.resolve(OPEN)
    assert n.role == "text" and n.name == "Open ..." and n.hwnd and not n.legacy_action and "invoke" not in n.patterns


def test_visible(page):
    r = clicked(page)
    assert any("Opened 1" in c for c in r["changes"])


def covered_by(page):
    """The top-level window that is now at the middle of "Open ..."."""
    win = CM.Win32()
    return win.root(win.centre(page.resolve(OPEN).hwnd)[2])


def test_covered_by_another_app(page, cover):
    assert covered_by(page) == cover.hwnd
    clicked(page, cover)
    assert covered_by(page) == page.hwnd                          # it stays in front
    assert not u32.GetWindowLongW(page.hwnd, -20) & 0x8           # and is not topmost
    assert cover.expect([{"target": STATUS, "name": "Ready"}])["ok"]


def test_covered_by_a_window_that_stays_on_top_nothing_is_sent(page, cover):
    u32.SetWindowPos(cover.hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0013)      # topmost
    with pytest.raises(ActionError, match="covered by"):
        page.act("click", OPEN)
    for s in (page, cover):
        assert s.expect([{"target": STATUS, "name": "Ready"}])["ok"]


def test_minimized(page):
    u32.ShowWindow(page.hwnd, 7)                                  # SW_SHOWMINNOACTIVE
    assert u32.IsIconic(page.hwnd)
    clicked(page)
    assert not u32.IsIconic(page.hwnd)


def test_minimized_and_covered(page, cover):
    u32.ShowWindow(page.hwnd, 7)
    clicked(page, cover)


def test_minimized_while_maximized(page):
    u32.ShowWindow(page.hwnd, 3)
    u32.ShowWindow(page.hwnd, 7)
    r = page.act("click", OPEN, expect=[{"target": STATUS, "name": "Opened 1"}])
    assert r["ok"] and r["method"] == "message:click"
    assert u32.IsZoomed(page.hwnd)                                # shown as it was


def test_parked(page):
    page.park(True)
    try:
        clicked(page)
    finally:
        page.park(False)


def test_behind_a_modal_dialog_nothing_is_sent_and_the_dialog_is_named(page):
    r = page.act("click", "text#aboutText")
    assert r["method"] == "message:click" and "About demo" in r["opened"], r
    before = user_state(page)
    with pytest.raises(ActionError, match='dialog "About demo"') as e:
        page.act("click", OPEN, timeout=1)
    print(e.value)
    assert user_state(page) == before
    page.act("click", 'window "About demo" >> button "OK"')
    assert page.expect([{"target": STATUS, "name": "About closed"}])["ok"]      # no click came through later
    assert page.act("click", OPEN, expect=[{"target": STATUS, "name": "Opened 1"}])["ok"]


def test_a_caption_takes_the_click_and_nothing_changes(page):
    before = user_state(page)
    r = page.act("click", "text#recent")
    assert r["method"] == "message:click" and r["changes"][0].startswith("message click sent, nothing changed")
    assert "after watching it for 2." in r["changes"][0]
    assert user_state(page) == before


def test_what_proved_clickable_is_marked_also_in_a_new_session_and_the_caption_is_not(page, monkeypatch, tmp_path):
    monkeypatch.setenv("UIAGENT_MAP_DIR", str(tmp_path))
    first, title = Session(learn=True), page.title
    first.attach(pid=page.pid)
    assert "{clickable}" not in first.snapshot()
    first.act("click", "text#recent")
    r = first.act("click", OPEN)
    assert r["method"] == "message:click" and any("Opened 1" in c for c in r["changes"]), r
    again = Session(learn=True)
    again.attach(pid=page.pid)
    marked = [x.strip() for x in again.snapshot().splitlines() if "{clickable}" in x]
    print(marked, again.gui_map(title), sep="\n")
    assert len(marked) == 1 and marked[0].endswith('text "Open ..." #openProject {clickable}')
    assert again.gui_map(title).count("{clickable}") == 1
    r = again.act("click", marked[0].split("] ", 1)[1], expect=[{"target": STATUS, "name": "Opened 2"}])
    assert r["ok"] and again.resolve(OPEN).role == "text"


def test_an_item_of_a_menu_bar_the_app_draws_itself(page):
    cursor, foreground, _ = user_state(page)
    r = page.act("click", 'menubar#drawnMenu > menuitem "File"')
    assert "input:" not in r["method"], r
    r = page.act("click", 'menuitem "Open project"', expect=[{"target": STATUS, "name": "Opened from the menu bar"}])
    print(r)
    assert r["ok"] and "input:" not in r["method"], r
    assert user_state(page)[:2] == (cursor, foreground)


@pytest.mark.parametrize("where", ["button#aboutButton", 'menuitem "About..."'])
def test_a_modal_dialog_opened_by_a_button_or_a_menu_item_is_listed_and_can_be_answered(page, where):
    """With UIA's Invoke the app can't be read until the dialog is closed (uiagent/clickmsg.py, `press`)."""
    if "menuitem" in where:
        page.act("click", 'menubar#drawnMenu > menuitem "File"')
    t = time.perf_counter()
    r = page.act("click", where)
    seconds = time.perf_counter() - t
    print(round(seconds, 2), r)
    assert 'button "OK"' in r["opened"]["About demo"] and "busy" not in r
    assert seconds < 3
    assert page.act("click", 'window "About demo" >> button "OK"')["method"] == "bm_click"
    assert page.expect([{"target": STATUS, "name": "About closed"}])["ok"]


def script_on(page, client, *steps):
    """The step events of a Script with these steps, run through the native UIA client or the .NET bridge."""
    from uiagent import script
    from uiagent.explore.backend import PywinautoBackend
    from uiagent.explore.bridge import BridgeBackend
    b = (PywinautoBackend if client == "native" else BridgeBackend)(page.pid)
    try:
        evs = [e for e in script.run({"title": "t", "steps": list(steps)}, {}, b) if e["type"] == "step"]
    finally:
        if client == "bridge":
            b.close()
    print(client, *evs, sep="\n")
    return evs


@pytest.mark.parametrize("client", ["native", "bridge"])
def test_a_script_clicks_the_text_and_fails_on_the_caption(page, client):
    """Ticket 03: the window minimized first, so it is shown for the click; then the app's answer is checked, or not."""
    u32.ShowWindow(page.hwnd, 6)            # SW_MINIMIZE: gives the foreground to another window, so noted after it
    before = user_state(page)[:2]
    evs = script_on(page, client, {"do": "click", "target": OPEN}, {"do": "read", "target": STATUS, "as": "status"},
                    {"do": "click", "target": OPEN, "expect": [{"target": STATUS, "name": "Opened 2"}]})
    assert all(e["ok"] for e in evs) and evs[0]["method"] == "message:click" and evs[1]["output"] == {"status": "Opened 1"}
    u32.ShowWindow(page.hwnd, 6)
    evs = script_on(page, client, {"do": "click", "target": "text#recent", "timeout": 2})
    assert not evs[0]["ok"] and "nothing changed within 2 s" in evs[0]["found"] and evs[0]["method"] == "message:click"
    assert user_state(page)[:2] == before


def test_a_minimized_window_shown_for_a_click_on_the_caption_is_no_change(page):
    u32.ShowWindow(page.hwnd, 6)
    r = page.act("click", "text#recent")
    assert r["changes"][-1].startswith("message click sent, nothing changed"), r


if __name__ == "__main__":
    from tests.integration.conftest import on_hidden_desktop
    sys.exit(on_hidden_desktop(__file__, DESKTOP))
