"""`Session.act` (ui_act) with a change report answers at the first visible change, or says how long it watched without one
(ticket 03 of wait-for-the-app). On a fake clock: a read and a sleep take fake time, the app reacts at fake times."""
import pytest

from uiagent import _uia
from uiagent import actions as A
from uiagent import nativemenu, recipe, windowlist
from uiagent import session as SM
from uiagent.guimap import GuiMap
from uiagent.model import Node
from uiagent.session import Session

from .fakes import app

READ = 0.1
START = 100.0
GO = 'button "Go"'
DIALOG = 'window "About"'


class COMError(Exception):
    pass


class Reacting:
    """A window with a button "Go", a disabled box that is checked and a text. What a press does, in seconds after it:
    `dialog` opens the window "About", `text` changes the text (Windows' window list doesn't show it), `focus` gives the
    button the focus, `unreadable` (from, to) fails the reads. `flicker`: the window's title never stays the same in
    Windows' list, the tree stays as it is."""

    def __init__(self, monkeypatch, dialog=None, text=None, focus=None, unreadable=None, flicker=False):
        self.dialog, self.text, self.focus, self.unreadable, self.flicker = dialog, text, focus, unreadable, flicker
        self.t, self.pressed, self.reads, self.listed, self.settled = START, [], [], 0, []
        me = self

        class Clock:
            time = monotonic = perf_counter = staticmethod(lambda: me.t)

            @staticmethod
            def sleep(s):
                me.t += max(s, 0.001)

        def click(node, **kw):
            me.pressed.append(me.t)
            return "invoke"

        def settle(s):
            me.settled.append(s)
            me.t += s
        monkeypatch.setattr(SM, "time", Clock)
        monkeypatch.setattr(A, "click", click)
        monkeypatch.setattr(A, "focus", lambda n: "focus")
        monkeypatch.setattr(A, "scroll_into_view", lambda n: "scroll")
        monkeypatch.setattr(A, "settle", settle)
        monkeypatch.setattr(recipe, "time", Clock)
        monkeypatch.setattr(SM.S, "app_root", self.tree)
        monkeypatch.setattr(SM.S, "check_answering", lambda pid: None)
        monkeypatch.setattr(windowlist, "windows", self.windows)

    def since(self, after):
        return after is not None and bool(self.pressed) and self.t >= self.pressed[-1] + after

    def windows(self, pid):
        self.listed += 1
        title = f"Main {self.listed}" if self.flicker else "Main"
        return (windowlist.Window(1, title, True),) + ((windowlist.Window(2, "About", True),) if self.since(self.dialog) else ())

    def tree(self, pid):
        self.reads.append(self.t)
        wins = [("window", "Main", {"hwnd": 1}, [
            ("text", "Done" if self.since(self.text) else "Ready", {"aid": "status"}),
            ("checkbox", "Box", {"enabled": False, "toggle": "on", "patterns": ("toggle",)}),
            ("button", "Go", {"patterns": ("invoke",), "focused": self.since(self.focus)})])]
        if self.since(self.dialog):
            wins.append(("window", "About", {"hwnd": 2}, [("button", "OK", {"patterns": ("invoke",)})]))
        failing = self.unreadable and self.since(self.unreadable[0]) and not self.since(self.unreadable[1])
        self.t += READ
        if failing:
            raise COMError("a window is opening")
        return app(*wins)

    def took(self):
        return self.t - self.pressed[-1]


def session():
    s = Session(learn=False)
    s.pid = 1
    return s


def nothing_changed(r):
    return len(r["changes"]) == 1 and r["changes"][0].startswith("no visible change in the UI tree")


def test_a_dialog_that_opens_late_is_opened_and_learned(monkeypatch, tmp_path):
    late = Reacting(monkeypatch, dialog=1.5)
    s = session()
    s.map = GuiMap("demo.exe", path=tmp_path / "demo.json")
    r = s.act("click", GO)
    assert list(r["opened"]) == ["About"] and "OK" in r["opened"]["About"] and len(late.pressed) == 1
    assert late.took() <= 1.5 + 0.03 + 2 * READ                     # Windows' list wakes it, one read tells
    assert "About" in s.map.data["screens"]
    tr = s.map.data["transitions"][0]
    assert (tr["from"], tr["to"], tr["step"]["do"]) == ("Main", "About", "click")


def test_a_change_inside_a_window_is_reported_when_it_comes(monkeypatch):
    late = Reacting(monkeypatch, text=1.2)
    r = session().act("click", GO)
    assert any("Done" in c for c in r["changes"]) and late.took() <= 1.2 + 0.25 + 2 * READ


def test_an_app_that_reacts_at_once_is_read_once_and_without_a_pause(monkeypatch):
    late = Reacting(monkeypatch, text=0)
    r = session().act("click", GO)
    assert any("Done" in c for c in r["changes"])
    assert late.took() == pytest.approx(READ) and len(late.reads) == 2 and late.settled == []


def test_no_change_says_how_long_it_watched(monkeypatch):
    late = Reacting(monkeypatch)
    r = session().act("click", GO)
    assert nothing_changed(r) and "2.1 s" in r["changes"][0] and len(late.pressed) == 1
    assert 2 <= late.took() <= 2 + 2 * READ and len(late.reads) <= 8


def test_a_window_list_that_never_rests_does_not_mean_reads_without_a_pause(monkeypatch):
    late = Reacting(monkeypatch, flicker=True)
    assert nothing_changed(session().act("click", GO))
    assert len(late.reads) <= 12, late.reads


def test_the_focus_moving_is_not_the_change_waited_for(monkeypatch):
    late = Reacting(monkeypatch, focus=0, dialog=1)
    assert "About" in session().act("click", GO)["opened"] and late.took() < 1.4
    Reacting(monkeypatch, focus=0)
    changes = session().act("click", GO)["changes"]
    assert any("focused" in c for c in changes) and "2.1 s" in changes[-1]


def test_with_an_expect_the_check_decides_how_long_and_the_report_comes_after_it(monkeypatch):
    late = Reacting(monkeypatch, text=0, dialog=3)
    r = session().act("click", GO, expect=[{"target": DIALOG}])
    assert r["ok"] and r["verify"]["ok"] and "About" in r["opened"]
    assert late.took() <= 3 + 0.25 + 2 * READ


def test_with_an_expect_an_app_that_hangs_for_a_moment_is_checked_when_it_answers_again(monkeypatch):
    late = Reacting(monkeypatch, dialog=1)

    def answering(pid):
        if late.since(0) and not late.since(2):
            raise _uia.NotAnswering("demo.exe (pid 1) does not answer")
    monkeypatch.setattr(SM.S, "check_answering", answering)
    r = session().act("click", GO, expect=[{"target": DIALOG}])
    assert r["ok"] and r["verify"]["ok"] and "busy" not in r and "About" in r["opened"] and late.took() < 2.5


def test_with_an_expect_that_fails_there_is_no_second_wait(monkeypatch):
    late = Reacting(monkeypatch)
    r = session().act("click", GO, expect=[{"target": DIALOG}])
    assert r["ok"] is False and nothing_changed(r) and late.took() < 5 + 0.25 + 3 * READ


def test_without_a_change_report_nothing_is_watched(monkeypatch):
    late = Reacting(monkeypatch, dialog=1)
    r = session().act("click", GO, changes=False)
    assert "changes" not in r and "opened" not in r and len(late.reads) == 1 and late.took() == pytest.approx(0.3)


def test_a_moment_that_cannot_be_read_is_waited_out_and_the_watch_goes_on(monkeypatch):
    late = Reacting(monkeypatch, unreadable=(0, 0.6), dialog=1.4)
    assert "About" in session().act("click", GO)["opened"] and late.took() < 1.4 + 0.3 + READ


def test_a_batch_watches_for_its_combined_report(monkeypatch):
    late = Reacting(monkeypatch, dialog=1.5)
    r = session().batch([{"do": "focus", "target": GO}, {"do": "click", "target": GO}])
    assert r["ok"] and "About" in r["opened"] and late.settled == [0.3, 0.3] and len(late.pressed) == 1
    late = Reacting(monkeypatch)
    r = session().batch([{"do": "click", "target": GO}, {"do": "focus", "target": GO}])
    assert nothing_changed(r) and 4 <= late.took() < 5            # between the two, and for the report


def test_a_batch_goes_on_at_the_first_visible_change_like_a_script(monkeypatch):
    """ticket 05: the next action of a batch is not sent to the old screen, and a step without a reaction is marked."""
    late = Reacting(monkeypatch, focus=0, text=1.5)
    r = session().batch([{"do": "click", "target": GO}, {"do": "click", "target": GO}, {"do": "wait", "target": GO}])
    assert r["ok"] and len(late.pressed) == 2 and "no visible change" not in r["report"]
    assert 1.5 <= late.pressed[1] - late.pressed[0] <= 1.5 + 0.25 + 3 * READ
    late = Reacting(monkeypatch)
    r = session().batch([{"do": "click", "target": GO}, {"do": "click", "target": GO}, {"do": "wait", "target": GO}])
    assert r["ok"] and 2 <= late.pressed[1] - late.pressed[0] < 2.6 and r["report"].count("no visible change within 2 s") == 1


@pytest.mark.parametrize("steps", [
    [{"do": "click", "target": GO, "expect": [{"target": GO}]}, {"do": "click", "target": GO}],
    [{"do": "click", "target": GO}, {"do": "expect", "checks": [{"target": GO}]}, {"do": "click", "target": GO}],
    [{"do": "click", "target": GO}, {"do": "sleep", "seconds": 0.1}, {"do": "click", "target": GO}]],
    ids=["its own expect", "a check next", "a sleep next"])
def test_the_authors_own_wait_decides_between_the_steps_of_a_batch(monkeypatch, steps):
    late = Reacting(monkeypatch)
    assert session().batch(steps)["ok"] and late.pressed[1] - late.pressed[0] < 1


def test_a_batch_step_that_cannot_change_anything_is_not_watched(monkeypatch):
    late = Reacting(monkeypatch)
    box = {"do": "check", "target": 'checkbox "Box"'}
    r = session().batch([{"do": "focus", "target": GO}, {"do": "scroll_into_view", "target": GO}, box, {"do": "click", "target": GO}])
    assert "no visible change" not in r["report"] and late.pressed[0] - START < 2.2


def test_a_batch_that_ends_with_a_check_does_not_watch_after_it(monkeypatch):
    late = Reacting(monkeypatch)
    r = session().batch([{"do": "click", "target": GO}, {"do": "wait", "target": GO}])
    assert r["ok"] and nothing_changed(r) and late.took() < 1


def test_a_disabled_box_that_is_already_right_is_left_alone_at_once(monkeypatch):
    late = Reacting(monkeypatch)
    r = session().act("check", 'checkbox "Box"')
    assert r["ok"] and "already" in r["note"] and late.t - START < 0.5
    with pytest.raises(A.ActionError, match="still disabled"):
        session().act("uncheck", 'checkbox "Box"', timeout=1)


def test_a_menu_that_is_only_listed_is_not_watched(monkeypatch):
    late = Reacting(monkeypatch)
    monkeypatch.setattr(A, "is_menubar_item", lambda n: True)
    monkeypatch.setattr(nativemenu, "has_menu", lambda h: h == 1)
    monkeypatch.setattr(nativemenu, "resolve", lambda h, p: nativemenu.Item("Go", "", 0, True, False, True))
    r = session().act("click", GO)
    assert r["method"] == "native_menu:listed" and late.t - START < 0.5


# ------------------------------------------------------------------ found by the code review
def test_an_expect_that_held_before_the_action_does_not_pass_on_the_old_screen(monkeypatch):
    late = Reacting(monkeypatch, text=0.2)
    r = session().act("click", GO, expect=[{"target": 'text "Ready"'}])
    assert r["ok"] is False and any("Done" in c for c in r["changes"]) and late.took() < 6


def test_an_expect_that_did_not_hold_before_is_checked_at_once(monkeypatch):
    late = Reacting(monkeypatch, text=0)
    assert session().act("click", GO, expect=[{"target": 'text "Done"'}])["ok"]
    assert late.took() == pytest.approx(READ)


def test_the_time_an_expect_watched_is_the_time_it_took(monkeypatch):
    late = Reacting(monkeypatch)
    r = session().act("click", GO, expect=[{"target": GO}])
    assert r["ok"] and f"{late.took():.1f} s" in r["changes"][-1] and late.took() >= 0.3


def test_a_batch_watches_its_last_action_also_when_an_earlier_step_changed_something(monkeypatch):
    late = Reacting(monkeypatch, dialog=1.5)
    monkeypatch.setattr(A, "set_value", lambda n, v, **kw: late.form.update(value=v) or "value")
    late.form = {"value": ""}
    plain = late.tree

    def tree(pid):
        root = plain(pid)
        n = Node(role="edit", name="F", patterns=("value",), **late.form)
        n.ref = "e99"
        root.children[0].add(n)
        return root
    monkeypatch.setattr(SM.S, "app_root", tree)
    r = session().batch([{"do": "set_value", "target": 'edit "F"', "value": "x"}, {"do": "click", "target": GO}])
    assert "About" in r["opened"] and any("'x'" in c or '"x"' in c for c in r["changes"])     # of the whole batch
    assert 1.5 <= late.took() <= 1.5 + 0.25 + 2 * READ
