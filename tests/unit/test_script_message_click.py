"""A Script's `click` on a Disguised control (a text with a click handler; ticket 03 of disguised-controls): the Backend posts
the click (`message:click`), and a click that changed nothing fails the step, unless the Script checks by itself. Run through
`script.run` on a fake app that reacts late (`fakeapp.LateApp`), then each Backend's `click` on a fake Windows."""
import pytest

from uiagent import actions as A
from uiagent import clickmsg as CM
from uiagent.explore import bridge as B
from uiagent.explore.backend import PywinautoBackend
from uiagent.explore.practice import Runner
from uiagent.model import Node

from .fakeapp import LateApp, btn, main_window, page
from .fakes import app as tree_of
from .test_clickmsg import CLICK, FORM, LABEL, Desktop, Wrapper
from .test_script_wakes import run


class StartPage(LateApp):
    """A start page whose text "Open ..." opens the project `late` seconds after a click (None: never). Its click is
    answered as a Backend does: the method used, `refuse`: an error with nothing sent."""

    def __init__(self, late=0.0, refuse=None, **kw):
        super().__init__(main=main_window(("text", "Open ..."), ("text", "No project"), btn("Help")), **kw)
        self.refuse, self.minimized = refuse, False
        if late is not None:
            self.rules[("Main", "Open ...")] = lambda a, *_: a.later(
                late, lambda a: page(main_window(("text", "Project 1"), btn("Help")))(a, a.main, None, None, None))
        self.rules[("Main", "Help")] = lambda *_: None

    def click(self, node, shown=None):
        if self.minimized:
            self.minimized = False
            self.main.root.add(Node(role="menubar", name="Back on the screen"))
            shown()
        if self.refuse:
            raise A.ActionError(self.refuse)
        self.act(node, "invoke")
        return "message:click" if node.role == "text" else "invoke"


OPEN, HELP = {"do": "click", "target": 'text "Open ..."'}, {"do": "click", "target": 'button "Help"'}
PROJECT = {"target": 'text "Project 1"'}


# ------------------------------------------------------------------ the step's verdict
@pytest.mark.parametrize("after", [[], [HELP], [{"do": "read", "target": "text", "as": "x"}]], ids=["last", "action next", "read next"])
@pytest.mark.parametrize("late", [0.0, 1.0, 4.0])
def test_a_click_that_changes_something_passes_when_it_does(late, after):
    app = StartPage(late)
    evs = run(app, OPEN, *after)
    assert all(e["ok"] for e in evs) and evs[0]["method"] == "message:click" and "no_reaction" not in evs[0], evs
    assert app.fired().count("Open ...") == 1
    if not after:
        assert app.t <= late + 1


@pytest.mark.parametrize("after", [[], [HELP], [{"do": "read", "target": "text", "as": "x"}]], ids=["last", "action next", "read next"])
def test_a_click_that_changes_nothing_fails_within_the_steps_timeout_and_says_so(after):
    app = StartPage(late=None)
    evs = run(app, {**OPEN, "timeout": 3}, *after)
    e = evs[-1]
    assert len(evs) == 1 and not e["ok"] and e["method"] == "message:click"
    assert "was sent" in e["found"] and "nothing changed" in e["found"] and "3 s" in e["found"], e
    assert "changes" in e["expected"] and app.fired() == ["Open ..."] and 3 <= app.t <= 4


def test_the_scripts_own_timeout_holds_for_a_step_without_one():
    app = StartPage(late=None)
    assert not run(app, OPEN, timeout=5)[-1]["ok"] and 5 <= app.t <= 6


@pytest.mark.parametrize("steps", [lambda c: [{**OPEN, "expect": [c]}], lambda c: [OPEN, {"do": "wait", **c}],
                                   lambda c: [OPEN, {"do": "expect", **c}]], ids=["its own expect", "wait next", "expect next"])
def test_the_scripts_own_check_decides_instead(steps):
    app = StartPage(late=None)
    evs = run(app, *steps({"target": 'button "Help"'}))             # nothing changed, and the author doesn't mind
    assert all(e["ok"] for e in evs) and app.t < 1
    evs = run(StartPage(late=2.5), *steps(PROJECT))
    assert all(e["ok"] for e in evs)
    evs = run(StartPage(late=None), *steps({**PROJECT, "timeout": 1}))
    assert not evs[-1]["ok"] and "Project 1" in evs[-1]["expected"]


def test_another_click_that_shows_nothing_passes_as_before():
    evs = run(StartPage(), HELP, HELP)
    assert [e["ok"] for e in evs] == [True, True] and evs[0]["no_reaction"] and evs[0]["method"] == "invoke"


def test_an_app_that_works_on_the_click_is_no_failure():
    app = StartPage(late=None)
    app.rules[("Main", "Open ...")] = lambda a, *_: setattr(a, "answers", False)
    assert run(app, OPEN)[0]["ok"]


def test_the_window_being_shown_for_the_click_is_no_reaction():
    """A minimized window is shown first, so controls come back without the app having done anything."""
    for late in (None, 0.0, 1.0):
        app = StartPage(late)
        app.minimized = True
        assert run(app, {**OPEN, "timeout": 2})[0]["ok"] == (late is not None)


def test_a_refused_click_fails_the_step_with_its_reason():
    app = StartPage(refuse='was not clicked: the dialog "Save?" blocks its window')
    e = run(app, OPEN)[0]
    assert not e["ok"] and 'dialog "Save?"' in e["found"] and "method" not in e and app.fired() == []


def test_only_a_script_sends_it_not_practice():
    app = StartPage()
    app.click = None                                                # would raise if it were used
    Runner(app).run_step(OPEN)
    assert app.log[0]["action"] == "invoke"


# ------------------------------------------------------------------ the Backends
@pytest.fixture
def win(monkeypatch):
    d = Desktop()
    d.pressed = []
    monkeypatch.setattr(CM, "Win32", lambda: d)
    monkeypatch.setattr(A, "W", lambda n: Wrapper(d.pressed, ("invoke",) if n.name == "Broken" else ()))
    return d


def control(role="text", name="Open ...", **attrs):
    attrs = {"hwnd": LABEL, "rect": (10, 10, 110, 30), **attrs}
    return tree_of(("window", "vFlash", {"hwnd": FORM}, [(role, name, attrs)])).children[0].children[0]


class Bridge(B.BridgeBackend):
    """The bridge's Python side; `said`: the commands sent to the .NET process, which fails each action in `fails`."""

    def __init__(self, desktop, fails=()):
        self.pid, self.said, self.fails, self.desktop = 1, [], fails, desktop

    def call(self, **cmd):
        self.said.append((cmd["cmd"], cmd.get("action")))
        if cmd["cmd"] == "rect":
            return {"ok": True, "rect": [10, 10, 110, 30]}
        return {"ok": False, "error": "InvalidOperationException"} if cmd["action"] in self.fails else {"ok": True}


def test_both_backends_post_the_click_to_a_text(win):
    assert PywinautoBackend(1).click(control()) == "message:click" and win.posted == CLICK
    win.posted.clear()
    win.element_rect = None                                          # the native client's element: the bridge has none
    b = Bridge(win)
    assert b.click(control(element=7)) == "message:click" and win.posted == CLICK and b.said == [("rect", None)]


@pytest.mark.parametrize("name, posted", [("OK", []), ("Broken", CLICK)])
def test_an_accessibility_action_comes_first_on_both(win, name, posted):
    button = control("button", name, patterns=("invoke",), element=7)
    how = "message:click" if posted else "invoke"
    assert PywinautoBackend(1).click(button) == how and win.pressed == ["invoke"] and win.posted == posted
    win.posted.clear()
    b = Bridge(win, fails=("invoke",) if posted else ())
    assert b.click(button) == how and b.said[0] == ("act", "invoke") and win.posted == posted


def test_the_bridge_tries_what_the_native_client_would(win):
    b = Bridge(win)
    assert b.click(control("checkbox", "Box", patterns=("toggle",))) == "toggle"
    assert b.click(control("tabitem", "Tab", patterns=("select",))) == "select"
    assert win.posted == [] and b.said == [("act", "toggle"), ("act", "select")]


@pytest.mark.parametrize("make", [lambda w: PywinautoBackend(1), Bridge], ids=["native", "bridge"])
def test_a_refusal_names_its_reason_on_both(win, make):
    with pytest.raises(A.ActionError, match="no window of its own"):
        make(win).click(control(hwnd=0))
    win.disabled.add(FORM)
    win.dialog = 50
    with pytest.raises(Exception, match='dialog "Notes"'):
        make(win).click(control())
    assert win.posted == []


@pytest.mark.parametrize("make", [lambda w: PywinautoBackend(1), lambda w: Bridge(w, fails=("invoke",))], ids=["native", "bridge"])
def test_a_survey_never_sends_one(win, make):
    with pytest.raises(Exception):
        make(win).act(control(), "invoke")
    assert win.posted == []
