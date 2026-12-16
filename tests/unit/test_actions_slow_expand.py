"""A menu whose UIA Expand call blocks longer than uiagent's call timeout still opens without input.

Found on Windows 11 Notepad (WinUI 3 `MenuBarItem`, 2026-12-16): ExpandCollapse.Expand returns only after about
2 s, when the flyout is open. uiagent stopped waiting at 1 s, took that for a failure and asked for the keyboard
policy, although the menu then opened on its own. A call still running is a slow provider, not a failure."""
import time

from uiagent import actions as A
from uiagent.model import Node


class SlowMenu:
    """A menu-bar item whose Expand blocks `delay` seconds, then reports expanded."""

    def __init__(self, delay):
        self.delay, self.state, self.calls = delay, 0, 0      # 0 collapsed, 1 expanded (UIA values)

    def expand(self):
        self.calls += 1
        time.sleep(self.delay)
        self.state = 1


def _patch(monkeypatch, menu):
    monkeypatch.setattr(A, "W", lambda n: menu)
    monkeypatch.setattr(A, "_expanded_now", lambda n: menu.state == 1)


def test_a_slow_expand_opens_the_drawn_menu_without_input(monkeypatch):
    menu = SlowMenu(1.6)
    _patch(monkeypatch, menu)
    n = Node(role="menuitem", name="File", patterns=("expand",), expand="collapsed")
    assert A.open_drawn_menu(n, "no-input") == "expand"
    assert menu.calls == 1                                    # never asked twice (a second Expand may toggle)


def _menubar_item():
    bar = Node(role="menubar", aid="MenuBar")
    item = Node(role="menuitem", name="File", patterns=("expand",), expand="collapsed", parent=bar)
    bar.children.append(item)
    return item


def test_a_script_step_opens_a_drawn_menu_bar_item_without_input(monkeypatch):
    """A Script's click/expand on a menu-bar item of an app with no native menu (WinUI, WPF) takes the same
    no-input path as the MCP Session (`open_drawn_menu`), not the keyboard one."""
    from uiagent import nativemenu
    from uiagent.explore.backend import PywinautoBackend
    seen = []
    monkeypatch.setattr(nativemenu, "has_menu", lambda hwnd: False)
    monkeypatch.setattr(A, "open_drawn_menu", lambda n, policy: seen.append((n.name, policy)) or "expand")
    b = object.__new__(PywinautoBackend)
    for action in ("invoke", "expand"):
        b.act(_menubar_item(), action)
    assert seen == [("File", "no-input"), ("File", "no-input")]


def test_a_script_step_leaves_a_native_menu_bar_item_alone(monkeypatch):
    from uiagent import nativemenu
    from uiagent.explore.backend import PywinautoBackend
    monkeypatch.setattr(nativemenu, "has_menu", lambda hwnd: True)
    monkeypatch.setattr(A, "open_drawn_menu", lambda n, policy: (_ for _ in ()).throw(AssertionError("drawn")))
    monkeypatch.setattr(A, "click", lambda n, **kw: "native")
    object.__new__(PywinautoBackend).act(_menubar_item(), "invoke")


def test_a_fast_expand_still_returns_at_once(monkeypatch):
    menu = SlowMenu(0.0)
    _patch(monkeypatch, menu)
    n = Node(role="menuitem", name="File", patterns=("expand",), expand="collapsed")
    t = time.time()
    assert A.open_submenu(n, "no-input") == "expand" and time.time() - t < 0.5
