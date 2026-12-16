"""Context menus without the mouse (uiagent/contextmenu.py) on fake trees with a fake Windows layer: a native Win32 popup is
read through its menu handle and fired by WM_COMMAND to the owner after it is closed; a popup that only shows in the
UIA tree (Office) is walked through UIA actions; a control that opens nothing says so, and the keyboard is tried
only when the caller allows it (ticket 03 of agent-authored-scripts)."""
import pytest

from uiagent import contextmenu as CM
from uiagent.nativemenu import Item

from .fakes import app


def named(root, name):
    return next(n for n in root.walk() if n.name == name)


def eclipse():
    return app(("window", "Eclipse", {"hwnd": 10}, [
        ("tree", "", {"hwnd": 11}, [("treeitem", "Probe1", {"patterns": ("select", "expand"), "expand": "collapsed"})]),
    ]))


class FakeWin:
    """Windows as the context menu sees it: posting WM_CONTEXTMENU to a control shows `menu` (a native popup with
    these {path: (id, enabled)} leaves) or nothing; Escape closes the popup; commands are recorded."""

    def __init__(self, menu=None, opens=True):
        self.menu, self.opens = menu or {}, opens
        self.open_popups, self.log, self.t = [], [], 0.0

    def pid_of(self, hwnd):
        return 42

    def root(self, hwnd):
        return 10

    def post_context_menu(self, hwnd):
        self.log.append(("WM_CONTEXTMENU", hwnd))
        if self.opens and self.menu:
            self.open_popups.append(900)
        return True

    def focus_window(self, hwnd):
        return 77                                               # the app thread's keyboard-focus window

    def post_apps_key(self, hwnd):
        self.log.append(("VK_APPS", hwnd))
        return True

    def popups(self, pid):
        return list(self.open_popups)

    def hmenu(self, popup):
        return 5000

    def resolve(self, owner, hmenu, path):
        self.log.append(("resolve", owner, path))
        if path not in self.menu:
            raise LookupError(f"no menu item {path!r}")
        item_id, enabled = self.menu[path]
        return Item(path.split(" > ")[-1], "", item_id, enabled, False, False)

    def close(self, popup):
        self.log.append(("ESC", popup))
        self.open_popups.remove(popup)

    def post_command(self, owner, item_id):
        assert not self.open_popups, "the command must go after the popup closed"
        self.log.append(("WM_COMMAND", owner, item_id))
        return True

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_a_native_popup_is_read_closed_and_its_item_fired_by_wm_command():
    root = eclipse()
    node = named(root, "Probe1")
    win = FakeWin({"New > Folder": (569, True)})
    acted = []
    method = CM.choose(node, "New > Folder", snapshot=lambda: root, act=lambda n, a: acted.append((n.name, a)),
                       win=win)
    assert acted == [("Probe1", "select")]                      # the menu is for the selected item
    assert win.log == [("WM_CONTEXTMENU", 11), ("resolve", 10, "New > Folder"), ("ESC", 900),
                       ("WM_COMMAND", 10, 569)]
    assert method == "context_menu:wm_contextmenu+native_menu:wm_command"


def test_a_disabled_or_missing_item_fires_nothing_and_leaves_no_menu_open():
    root = eclipse()
    node = named(root, "Probe1")
    win = FakeWin({"Paste": (12, False)})
    with pytest.raises(CM.ContextMenuError, match="disabled"):
        CM.choose(node, "Paste", snapshot=lambda: root, act=lambda n, a: None, win=win)
    with pytest.raises(LookupError, match="no menu item"):
        CM.choose(node, "Bogus", snapshot=lambda: root, act=lambda n, a: None, win=win)
    assert not win.open_popups and not [x for x in win.log if x[0] == "WM_COMMAND"]


def excel():
    """Excel's grid: its context menu is no Win32 popup; it shows in the UIA tree once opened."""
    state = {"open": False, "sub": False}

    def snap():
        items = []
        if state["open"]:
            items = [("menuitem", "Copy", {"patterns": ("invoke",)}),
                     ("menuitem", "Insert...", {"patterns": ("invoke",)}),
                     ("menuitem", "Sort", {"patterns": ("expand",), "expand": "collapsed"})]
            if state["sub"]:
                items.append(("menu", "Sort", {}, [("menuitem", "Sort Largest to Smallest", {"patterns": ("invoke",)})]))
        return app(("window", "Book1 - Excel", {"hwnd": 20}, [
            ("dataitem", "A1", {"hwnd": 0, "aid": "A1", "patterns": ("select", "value")}),
            ("pane", "", {"hwnd": 21}, []),
            ("menu", "Context Menu", {}, items),
        ]))
    return state, snap


def test_a_menu_that_only_shows_in_the_uia_tree_is_walked_through_uia_actions():
    state, snap = excel()
    root = snap()
    cell = named(root, "A1")
    cell.parent.hwnd = 21
    win = FakeWin(opens=False)                                   # Excel ignores WM_CONTEXTMENU ...
    orig = win.post_apps_key
    win.post_apps_key = lambda h: (state.update(open=True), orig(h))[1]     # ... but the Apps key opens it
    acted = []

    def act(n, a):
        acted.append((n.name, a))
        if n.name == "Sort" and a == "expand":
            state["sub"] = True
    method = CM.choose(cell, "Sort > Sort Largest to Smallest", snapshot=snap, act=act, win=win)
    assert acted == [("A1", "select"), ("Sort", "expand"), ("Sort Largest to Smallest", "invoke")]
    assert win.log[:2] == [("WM_CONTEXTMENU", 21), ("VK_APPS", 77)]   # the key goes to the focus window
    assert method == "context_menu:vk_apps+uia"


def test_nothing_opens_says_so_and_the_keyboard_is_only_tried_when_allowed():
    root = eclipse()
    node = named(root, "Probe1")
    win = FakeWin({"New > Folder": (569, True)}, opens=False)
    with pytest.raises(CM.ContextMenuError, match="ignores WM_CONTEXTMENU and the Apps key.*keyboard"):
        CM.choose(node, "New > Folder", snapshot=lambda: root, act=lambda n, a: None, win=win)

    keyed = []

    def shift_f10():
        keyed.append(True)
        win.open_popups.append(901)
    method = CM.choose(node, "New > Folder", snapshot=lambda: root, act=lambda n, a: None, win=win,
                       open_keyboard=shift_f10)
    assert keyed and method == "context_menu:keys:shift+f10+native_menu:wm_command"
    assert ("WM_COMMAND", 10, 569) in win.log


def test_a_control_with_no_window_handle_is_refused():
    root = app(("window", "", {}, [("button", "Go", {"patterns": ("invoke",)})]))
    with pytest.raises(CM.ContextMenuError, match="window handle"):
        CM.choose(named(root, "Go"), "X", snapshot=lambda: root, act=lambda n, a: None,
                  win=FakeWin())


def test_a_script_step_opens_a_context_menu_through_the_backend():
    from uiagent import script as SC

    from .fakeapp import FakeApp, btn, dialog
    fake = FakeApp(main=("window", "Eclipse", {}, [("tree", "", {}, [
                       ("treeitem", "Probe1", {"patterns": ("select",)})])]),
                   dialogs={"New Folder": dialog("New Folder", btn("Finish"))},
                   context_menus={("Probe1", "New > Folder"): "New Folder"})
    script = {"title": "Add a folder", "steps": [
        {"do": "context_menu", "target": 'treeitem "Probe1"', "value": "New > Folder"},
        {"do": "wait", "target": 'window "New Folder"'}]}
    assert SC.steps_text(script)[0] == "Right-click Probe1 and choose New > Folder"
    evs = list(SC.run(script, {}, fake))
    assert [e["ok"] for e in evs if e["type"] == "step"] == [True, True]
    assert {"context_menu": "New > Folder", "target": "Probe1"} in fake.log

    bad = dict(script, steps=[dict(script["steps"][0], value="New > Bogus")])
    [failed] = [e for e in SC.run(bad, {}, fake) if e["type"] == "step"]
    assert failed["ok"] is False and "New > Bogus" in failed["expected"] and "no menu item" in failed["found"]
    with pytest.raises(ValueError, match="context_menu step needs"):
        SC.normalize({"title": "x", "steps": [{"do": "context_menu", "target": 'treeitem "Probe1"'}]})


def test_the_safety_gate_judges_a_context_menu_by_the_item_chosen(tmp_path):
    from uiagent.explore import gate as G
    g = G.Gate("ask", tmp_path)
    g.check("ui_act", "context_menu", "Probe1", "New > Folder")          # opens a dialog: fine
    with pytest.raises(G.NeedsApproval):
        g.check("ui_act", "context_menu", "Probe1", "Delete")


@pytest.mark.parametrize("selected", [True, False])
def test_a_control_that_cannot_be_selected_gets_its_menu_only_when_it_is_the_selection(selected):
    """Eclipse's Welcome tab: Select raises COMError 'Member not found'. The menu is for the selection, so firing it
    while something else is selected could act on that."""
    class COMError(Exception):
        pass

    def act(node, action):
        raise COMError(-2147352573, "Member not found.")
    root = eclipse()
    node = named(root, "Probe1")
    node.selected = selected
    win = FakeWin({"Close": (7, True)})
    if selected:
        assert "wm_command" in CM.choose(node, "Close", snapshot=lambda: root, act=act, win=win)
    else:
        with pytest.raises(CM.ContextMenuError, match="could not be selected"):
            CM.choose(node, "Close", snapshot=lambda: root, act=act, win=win)
        assert not win.log
