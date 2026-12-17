"""`Session.act` (ui_act) waits within its timeout for a disabled control or native menu item to become enabled, sends the action
once, and says "still disabled" with the time when it doesn't (ticket 02 of wait-for-the-app). On a fake clock: the app
changes at fake times, a read and a sleep take fake time."""
import pytest

from uiagent import _uia, nativemenu
from uiagent import actions as A
from uiagent import session as SM
from uiagent.nativemenu import Item
from uiagent.session import Session

from .fakes import app

READ = 0.1


class LateApp:
    """A window with a button "Go" and a menu item Tools > Run, both enabled from `ready` on; `gone` (from, to): the
    button isn't there. Reads, presses and posted menu commands are noted with their fake times."""

    def __init__(self, monkeypatch, ready=float("inf"), hwnd=0, gone=None, hangs_from=float("inf")):
        self.t, self.ready, self.hwnd, self.gone, self.hangs_from = 100.0, 100.0 + ready, hwnd, gone, 100.0 + hangs_from
        self.reads, self.pressed, self.fired, self.said = 0, [], [], "Ready"
        me = self

        class Clock:
            time = monotonic = perf_counter = staticmethod(lambda: me.t)

            @staticmethod
            def sleep(s):
                me.t += max(s, 0.001)

        class Wrapper:
            def invoke(self):
                me.pressed.append(round(me.t - 100, 2))
                me.said = "Went"

        class User32:
            @staticmethod
            def PostMessageW(hwnd, msg, wparam, lparam):
                me.fired.append(round(me.t - 100, 2))
                me.said = "Ran"
                return 1

        def answering(pid, *_):
            if me.t >= me.hangs_from:
                raise _uia.NotAnswering("app.exe (pid 1) does not answer")
        monkeypatch.setattr(SM, "time", Clock)
        monkeypatch.setattr(A, "W", lambda n: Wrapper())
        monkeypatch.setattr(A, "settle", lambda s: None)
        monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
        monkeypatch.setattr(A, "focus", lambda n: "focus")
        monkeypatch.setattr(A, "close_window", lambda n: "window:close")
        monkeypatch.setattr(SM.S, "app_root", self.tree)
        monkeypatch.setattr(SM.S, "check_answering", answering)
        monkeypatch.setattr(SM.S, "window_enabled", lambda h: me.t >= me.ready, raising=False)
        monkeypatch.setattr(nativemenu, "has_menu", lambda h: h == 1)
        monkeypatch.setattr(nativemenu, "resolve", self.menu)
        monkeypatch.setattr(nativemenu, "user32", User32)

    def tree(self, pid):
        self.reads += 1
        on = self.t >= self.ready
        kids = [("text", "Loaded" if on else "Loading"), ("text", self.said),
                ("button", "Go", {"enabled": on, "patterns": ("invoke",), "hwnd": self.hwnd})]
        if self.gone and self.gone[0] <= self.t - 100 < self.gone[1]:
            kids.pop()
        self.t += READ
        return app(("window", "Main", {"hwnd": 1}, kids))

    def menu(self, hwnd, path):
        if path != "Tools > Run":
            raise nativemenu.MenuError(f"no menu item {path!r}; available: ['Run']")
        return Item("Run", "", 7, self.t >= self.ready, False, False)


def session():
    s = Session(learn=False)
    s.pid = 1
    return s


GO = 'button "Go"'


@pytest.mark.parametrize("changes", [True, False])
def test_a_button_enabled_late_is_pressed_once_when_it_can_be(monkeypatch, changes):
    late = LateApp(monkeypatch, ready=1.5)
    r = session().act("click", GO, changes=changes)
    assert r["ok"] and len(late.pressed) == 1 and 1.5 <= late.pressed[0] < 2.1


def test_by_ref_without_a_change_report_too(monkeypatch):
    late = LateApp(monkeypatch, ready=1.5)
    s = session()
    ref = s.resolve(GO).ref
    assert s.act("click", ref, changes=False)["ok"] and len(late.pressed) == 1


@pytest.mark.parametrize("action, target, value", [("click", GO, None), ("menu", None, "Tools > Run")])
def test_the_change_report_tells_what_the_action_did_not_what_came_before(monkeypatch, action, target, value):
    LateApp(monkeypatch, ready=1.5)
    changes = session().act(action, target, value)["changes"]
    assert any("Went" in c or "Ran" in c for c in changes) and not any("Loaded" in c for c in changes), changes


def test_a_control_with_a_window_is_pressed_as_soon_as_windows_says_it_is_enabled(monkeypatch):
    late = LateApp(monkeypatch, ready=1.4, hwnd=5)
    session().act("click", GO)
    assert late.pressed[0] <= 1.4 + 0.02 + READ + 0.01
    assert late.reads <= 7                       # the app isn't read more often for it


def test_a_button_that_stays_disabled_fails_with_how_long_it_was(monkeypatch):
    late = LateApp(monkeypatch)
    with pytest.raises(A.ActionError, match=r'button "Go".* was found but is still disabled after [23]\.\d s') as e:
        session().act("click", GO, timeout=3)
    assert late.pressed == [] and 3 <= late.t - 100 < 3.6
    assert "keyboard" not in str(e.value) and "mouse" not in str(e.value)


def test_a_button_enabled_at_once_is_read_no_more_than_before(monkeypatch):
    late = LateApp(monkeypatch, ready=0)
    session().act("click", GO)
    assert late.reads == 2 and late.pressed == [READ]


def test_a_disabled_button_that_is_replaced_meanwhile_is_waited_for(monkeypatch):
    late = LateApp(monkeypatch, ready=2, gone=(0.5, 1.5))
    assert session().act("click", GO)["ok"] and len(late.pressed) == 1


def test_focus_and_close_do_not_wait_for_a_disabled_control(monkeypatch):
    late = LateApp(monkeypatch)
    for action in ("focus", "close"):
        assert session().act(action, GO, changes=False)["ok"]
    assert late.t - 100 < 0.5


def test_a_menu_item_enabled_late_is_fired_once_when_it_can_be(monkeypatch):
    late = LateApp(monkeypatch, ready=1.5)
    assert session().act("menu", None, "Tools > Run")["ok"]
    assert len(late.fired) == 1 and 1.5 <= late.fired[0] < 2


def test_a_menu_item_that_stays_disabled_fails_with_how_long_it_was(monkeypatch):
    late = LateApp(monkeypatch)
    with pytest.raises(LookupError, match=r"'Run'.* was found but is still disabled after [23]\.\d s"):
        session().act("menu", None, "Tools > Run", timeout=3)
    assert late.fired == [] and 3 <= late.t - 100 < 3.6


def test_a_missing_menu_item_fails_at_once_with_the_items_there_are(monkeypatch):
    late = LateApp(monkeypatch)
    with pytest.raises(LookupError, match="available"):
        session().act("menu", None, "Tools > Bogus")
    assert late.t - 100 < 0.5 and late.fired == []


@pytest.mark.parametrize("action, target, value", [("click", GO, None), ("menu", None, "Tools > Run")])
def test_an_app_that_hangs_during_the_wait_is_refused_with_nothing_sent(monkeypatch, action, target, value):
    late = LateApp(monkeypatch, ready=4, hangs_from=1)
    with pytest.raises(_uia.NotAnswering):
        session().act(action, target, value, timeout=3)
    assert late.pressed == [] and late.fired == []
