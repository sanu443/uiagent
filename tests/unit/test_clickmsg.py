"""A click on a Disguised control (a text with a click handler, vFlash's "Open ..."): posted to its own window, without the
mouse or the focus, on a fake Windows layer (ticket 01 of disguised-controls). At `Session.act` (ui_act), except where
a Script's Backend is the subject."""
import json

import comtypes
import pytest

from uiagent import actions as A
from uiagent import clickmsg as CM
from uiagent import session as SM
from uiagent.explore.backend import PywinautoBackend
from uiagent.session import Session

from .fakes import app

FORM, PANEL, LABEL, OTHER = 1, 2, 3, 50
DOWN, UP = 0x0201, 0x0202


class Desktop:
    """The Windows calls of a message click on three nested windows (form > panel > label) and whatever `over` covers the
    label with. `posted`: every message sent; `shown` / `raised`: windows shown or brought to the front."""

    def __init__(self):
        self.parents = {LABEL: PANEL, PANEL: FORM}
        self.rects = {LABEL: (10, 10, 110, 30)}
        self.titles = {FORM: "vFlash", OTHER: "Notes", LABEL: "Open ..."}
        self.disabled, self.hidden, self.dialog = set(), set(), 0
        self.iconic, self.over, self.raisable = False, 0, True
        self.posted, self.shown, self.raised, self.refuse = [], [], [], ()
        self.t = 0.0
        self.classes, self.at_item = {LABEL: "BUTTON"}, 0

    def root(self, hwnd):
        while hwnd in self.parents:
            hwnd = self.parents[hwnd]
        return hwnd

    def parent(self, hwnd):
        return self.parents.get(hwnd, 0)

    def enabled(self, hwnd):
        return hwnd not in self.disabled

    def visible(self, hwnd):
        return hwnd not in self.hidden

    def dialog_over(self, root):
        return self.dialog

    def name(self, hwnd):
        return self.titles.get(hwnd, "")

    def minimized(self, root):
        return self.iconic

    def show(self, root):
        self.shown.append(root)
        self.iconic = False

    def raise_(self, root):
        self.raised.append(root)
        if self.raisable:
            self.over = 0

    def rect(self, hwnd):
        return (-32000, -32000, -31900, -31980) if self.iconic else self.rects.get(hwnd)

    def element_rect(self, node):
        return self.rect(node.hwnd) if self.iconic else node.rect

    def centre(self, hwnd):
        l, t, r, b = self.rects[hwnd]
        return (r - l) // 2, (b - t) // 2, self.over or hwnd

    def winforms_class(self, hwnd):
        return self.classes.get(hwnd, "")

    def pid_of(self, hwnd):
        return 1 if hwnd != OTHER else 99

    def item_point(self, x, y):
        """The window at a point of the screen, and the point in that window's own coordinates."""
        return self.at_item, x - 10, y - 10

    def post(self, hwnd, msg, wparam, lparam):
        if msg in self.refuse:
            return False
        self.posted.append((hwnd, msg, wparam, lparam))
        return True

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


CLICK = [(LABEL, DOWN, 1, 10 << 16 | 50), (LABEL, UP, 0, 10 << 16 | 50)]       # the centre of a 100 x 20 client area


class Wrapper:
    """The control's accessibility actions: each press is noted, `broken` ones raise."""

    def __init__(self, log, broken=()):
        self.log, self.broken = log, broken

    def invoke(self):
        self.log.append("invoke")
        if "invoke" in self.broken:
            raise comtypes.COMError(-1, "refused", (None, None, None, 0, None))


@pytest.fixture
def win(monkeypatch):
    d = Desktop()
    d.pressed, d.mouse, d.broken = [], [], ()
    monkeypatch.setattr(CM, "Win32", lambda: d)
    monkeypatch.setattr(A, "W", lambda n: Wrapper(d.pressed, d.broken))
    monkeypatch.setattr(A, "_focus_window_of", lambda n: None)
    monkeypatch.setattr(A.inputs, "click_at", lambda x, y, **kw: d.mouse.append((x, y)))
    monkeypatch.setattr(A, "settle", lambda s: None)
    monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
    monkeypatch.setattr(SM.S, "check_answering", lambda pid: None)
    monkeypatch.delenv("UIAGENT_MAX_POLICY", raising=False)
    return d


def act(monkeypatch, name="Open ...", policy=None, role="text", **attrs):
    attrs = {"hwnd": LABEL, "rect": (10, 10, 110, 30), "patterns": ("legacy",), **attrs}
    tree = app(("window", "vFlash", {"hwnd": FORM}, [("pane", "", {"hwnd": PANEL, "aid": "start"}, [(role, name, attrs)])]))
    monkeypatch.setattr(SM.S, "app_root", lambda pid: tree)
    s = Session(learn=False)
    s.pid = 1
    return s.act("click", f'{role} "{name}"', policy=policy)


def refused(win, monkeypatch, match, **kw):
    with pytest.raises(A.ActionError, match=match):
        act(monkeypatch, **kw)
    assert win.posted == [] and win.mouse == []


@pytest.mark.parametrize("policy", A.POLICIES)
def test_a_text_with_its_own_window_is_clicked_by_message_under_every_policy(win, monkeypatch, policy):
    r = act(monkeypatch, policy=policy)
    assert r["ok"] and r["method"] == "message:click"
    assert win.posted == CLICK
    assert win.mouse == [] and win.raised == [] and win.shown == []


# ------------------------------------------------------------------ order of attempts
def test_an_accessibility_action_that_works_sends_no_message(win, monkeypatch):
    assert act(monkeypatch, role="button", patterns=("invoke",))["method"] == "invoke"
    assert win.pressed == ["invoke"] and win.posted == []


@pytest.mark.parametrize("policy", A.POLICIES)
def test_an_accessibility_action_that_fails_is_followed_by_the_message_click_not_the_mouse(win, monkeypatch, policy):
    win.broken = ("invoke",)
    assert act(monkeypatch, role="button", patterns=("invoke",), policy=policy)["method"] == "message:click"
    assert win.pressed == ["invoke"] and win.posted == CLICK and win.mouse == []


def test_a_busy_accessibility_action_is_not_followed_by_a_message(win, monkeypatch):
    monkeypatch.setattr(A, "_call_with_timeout", lambda fn, timeout: (False, None))
    assert act(monkeypatch, role="button", patterns=("invoke",))["method"] == "invoke" + A.BUSY
    assert win.posted == []


def test_the_mouse_is_used_only_after_the_message_click_was_refused(win, monkeypatch):
    assert act(monkeypatch, hwnd=0, policy="mouse")["method"] == "input:mouse"
    assert win.mouse == [(60, 20)] and win.posted == []


def test_a_surveys_and_practices_click_on_a_text_sends_no_message(win):
    """They click through the Backend's `act`; only a Script's click uses `click` (test_script_message_click.py)."""
    n = app(("window", "vFlash", {"hwnd": FORM}, [("text", "Open ...", {"hwnd": LABEL, "rect": (10, 10, 110, 30)})]))
    with pytest.raises(A.ActionError, match="no UIA pattern"):
        PywinautoBackend(1).act(n.children[0].children[0], "invoke")
    assert win.posted == []


def test_other_actions_that_fall_back_to_a_click_send_no_message(win, monkeypatch):
    with pytest.raises(A.ActionError, match="no UIA pattern"):
        A.toggle(app(("text", "Open ...", {"hwnd": LABEL, "rect": (10, 10, 110, 30)})).children[0])
    assert win.posted == []


# ------------------------------------------------------------------ the window made ready
def test_a_minimized_window_is_shown_first(win, monkeypatch):
    win.iconic = True
    assert act(monkeypatch)["method"] == "message:click"
    assert win.shown == [FORM] and win.posted == CLICK


def test_a_window_is_looked_at_again_after_it_was_shown_and_before_the_click(win):
    node = app(("window", "vFlash", {"hwnd": FORM}, [("text", "Open ...", {"hwnd": LABEL, "rect": (10, 10, 110, 30)})]))
    seen = []
    for win.iconic in (True, False):
        CM.click(node.children[0].children[0], win, lambda: seen.append(list(win.posted)))
    assert seen == [[]] and win.posted == CLICK + CLICK


def test_a_covered_window_is_brought_to_the_front_first(win, monkeypatch):
    win.over = OTHER
    assert act(monkeypatch)["method"] == "message:click"
    assert win.raised == [FORM] and win.posted == CLICK


def test_a_window_shown_again_and_still_covered_is_brought_to_the_front(win, monkeypatch):
    win.iconic, win.over = True, OTHER
    assert act(monkeypatch)["method"] == "message:click"
    assert win.shown == [FORM] and win.raised == [FORM] and win.posted == CLICK


# ------------------------------------------------------------------ refusals: nothing is sent
def test_refused_without_a_window_of_its_own(win, monkeypatch):
    refused(win, monkeypatch, "no window of its own", hwnd=0)


def test_refused_when_the_window_is_not_the_elements(win, monkeypatch):
    refused(win, monkeypatch, "does not match", rect=(10, 10, 60, 30))       # a part of the window drawn as its own element


def test_refused_when_the_window_is_gone(win, monkeypatch):
    win.rects.clear()
    refused(win, monkeypatch, "does not match")


def test_refused_when_still_covered_and_names_what_covers_it(win, monkeypatch):
    win.over, win.raisable = OTHER, False
    refused(win, monkeypatch, 'covered by "Notes"')


def test_refused_when_another_control_of_the_window_lies_over_it_and_the_window_stays_where_it_is(win, monkeypatch):
    win.over, win.parents[7], win.titles[7] = 7, LABEL, "Icon"
    refused(win, monkeypatch, 'covered by "Icon"')
    assert win.raised == []


def test_refused_when_it_is_not_shown(win, monkeypatch):
    win.hidden.add(LABEL)
    refused(win, monkeypatch, "not shown")


def test_refused_without_an_area(win, monkeypatch):
    win.rects[LABEL] = (10, 10, 10, 10)
    refused(win, monkeypatch, "no area", rect=(10, 10, 10, 10))


@pytest.mark.parametrize("policy", A.POLICIES)
def test_refused_behind_a_dialog_which_is_named_under_every_policy(win, monkeypatch, policy):
    win.disabled.add(FORM)
    win.dialog, win.titles[OTHER], win.iconic = OTHER, "Save changes?", True
    refused(win, monkeypatch, 'dialog "Save changes\\?"', policy=policy)
    assert win.shown == []                       # refused before the app's windows are touched


def test_refused_when_a_container_is_disabled(win, monkeypatch):
    win.disabled.add(PANEL)
    refused(win, monkeypatch, "disabled")


def test_refused_when_windows_does_not_let_the_message_through(win, monkeypatch):
    win.refuse = (DOWN,)                         # an app running as administrator
    refused(win, monkeypatch, "administrator")


def test_half_a_click_is_never_followed_by_the_mouse(win, monkeypatch):
    win.refuse = (UP,)
    with pytest.raises(A.ActionError, match="button up"):
        act(monkeypatch, policy="mouse")
    assert win.mouse == []


# ------------------------------------------------------------------ cap and safety gate
@pytest.mark.parametrize("cap", ["no-input", "headless"])
def test_it_is_allowed_on_a_pc_limited_to_no_input(win, monkeypatch, cap):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", cap)
    assert act(monkeypatch)["method"] == "message:click"


@pytest.mark.parametrize("name", ["Flash", "Erase", "Erase ..."])
def test_a_text_named_like_a_dangerous_action_still_asks_and_is_sent_once_approved(win, monkeypatch, tmp_path, name):
    from uiagent.explore import gate as G
    from uiagent.mcp_server import Server
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    monkeypatch.setenv("UIAGENT_APPROVALS", str(tmp_path / "approvals"))
    monkeypatch.setenv("UIAGENT_APP_MODEL", str(tmp_path / "model"))
    tree = app(("window", "vFlash", {"hwnd": FORM}, [("text", name, {"hwnd": LABEL, "rect": (10, 10, 110, 30)})]))
    monkeypatch.setattr(SM.S, "app_root", lambda pid: tree)
    s = Session(learn=False)
    s.pid = 1
    srv = Server(s)
    s.snap()
    for target in (f'text "{name}"', tree.children[0].children[0].ref):
        r = srv._tool("ui_act", {"action": "click", "target": target})
        assert r["isError"] and "approval" in r["content"][0]["text"]
        assert win.posted == []
    for req in G.requests(tmp_path / "approvals"):
        G.decide(tmp_path / "approvals", req["id"], True)
    r = srv._tool("ui_act", {"action": "click", "target": f'text "{name}"'})
    assert not r["isError"] and json.loads(r["content"][0]["text"])["method"] == "message:click"
    assert win.posted == CLICK


def test_the_agent_is_told_that_a_text_reading_like_a_command_may_be_clickable():
    from uiagent.mcp_server import INSTRUCTIONS, TOOLS
    for text in (INSTRUCTIONS, next(d for n, d, _ in TOOLS if n == "ui_act")):
        assert "Open ..." in text and "message:click" in text and "check what changed" in " ".join(text.split())


# ------------------------------------------------------------------ pressing WinForms controls without holding UIA up
DROP = 60                                        # an open drop-down of an app-drawn menu
FORMS = {"framework": "WinForm", "patterns": ("invoke", "legacy"), "pid": 1}


def test_a_winforms_button_is_pressed_by_message_so_that_a_dialog_it_opens_does_not_hold_uia_up(win, monkeypatch):
    r = act(monkeypatch, role="button", **FORMS)
    assert r["method"] == "bm_click" and win.posted == [(LABEL, 0xF5, 0, 0)] and win.pressed == []


@pytest.mark.parametrize("why", ["other framework", "no window", "own drawing", "behind a dialog", "refused"])
def test_any_other_button_is_invoked_as_before(win, monkeypatch, why):
    attrs = dict(FORMS)
    if why == "other framework":
        attrs["framework"] = "Win32"
    elif why == "no window":
        attrs["hwnd"] = 0
    elif why == "own drawing":
        win.classes = {}
    elif why == "behind a dialog":
        win.disabled.add(FORM)
    else:
        win.refuse = (0xF5,)
    assert act(monkeypatch, role="button", **attrs)["method"] == "invoke"
    assert win.pressed == ["invoke"] and win.posted == []


def test_a_winforms_button_whose_handler_blocks_the_app_is_busy(win, monkeypatch):
    monkeypatch.setattr(A._uia, "not_answering", lambda pid, wait=0.0: [FORM])
    r = act(monkeypatch, role="button", **FORMS)
    assert r["method"] == "bm_click" + A.BUSY and len(win.posted) == 1 and win.pressed == []


def test_a_scripts_click_on_a_winforms_button_is_the_same_press(win):
    n = app(("window", "vFlash", {"hwnd": FORM}, [("button", "Go", {"hwnd": LABEL, **FORMS})]))
    PywinautoBackend(1).act(n.children[0].children[0], "invoke")
    assert win.posted == [(LABEL, 0xF5, 0, 0)] and win.pressed == []


@pytest.mark.parametrize("disabled", [LABEL, PANEL])
def test_a_disabled_winforms_button_gets_no_message_that_it_would_ignore(win, disabled):
    """UIA's Invoke says that it is disabled; a posted press would do nothing and look done."""
    win.disabled.add(disabled)
    n = app(("window", "vFlash", {"hwnd": FORM}, [("button", "Go", {"hwnd": LABEL, **FORMS})]))
    PywinautoBackend(1).act(n.children[0].children[0], "invoke")
    assert win.posted == [] and win.pressed == ["invoke"]


def test_an_item_of_an_open_winforms_menu_is_clicked_in_its_drop_down(win, monkeypatch):
    win.at_item, win.classes[DROP], win.rects[DROP] = DROP, "drop-down", (0, 0, 200, 60)
    r = act(monkeypatch, role="menuitem", name="Open...", hwnd=0, **{**FORMS, "framework": ""})      # as UIA has them
    assert r["method"] == "message:menu_item" and win.pressed == []
    at = 10 << 16 | 50
    assert win.posted == [(DROP, 0x0200, 0, at), (DROP, DOWN, 1, at), (DROP, UP, 0, at)]


@pytest.mark.parametrize("why", ["closed", "another program's window", "not inside it", "the form itself"])
def test_a_menu_item_that_is_not_in_an_open_drop_down_is_invoked(win, monkeypatch, why):
    win.at_item, win.classes[DROP], win.rects[DROP] = DROP, "drop-down", (0, 0, 200, 60)
    if why == "closed":
        win.at_item = 0
    elif why == "another program's window":
        win.at_item, win.classes[OTHER], win.rects[OTHER] = OTHER, "drop-down", (0, 0, 200, 60)
    elif why == "not inside it":
        win.rects[DROP] = (0, 0, 60, 60)
    else:
        win.classes[DROP] = "Window"                 # the menu is closed, the form lies where it was
    assert act(monkeypatch, role="menuitem", name="Open...", hwnd=0, **FORMS)["method"] == "invoke"
    assert win.pressed == ["invoke"] and win.posted == []
