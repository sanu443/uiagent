"""Session.act reads the app again after the action. While a window opens or closes (Office's Backstage, a dialog
that just got its Save) UIA can raise COMError for a moment: the action already ran, so act must not report it as
failed (the agent would try it again). Found by the Excel Script chat of agent-authored-scripts ticket 07."""
import pytest

from uiagent import actions as A
from uiagent import session as SM
from uiagent.session import Session

from .fakes import app


class COMError(Exception):              # comtypes' COMError, matched by name like the Script runner does
    pass


def fake_app(monkeypatch, reads):
    """The Session's tree reads: each call takes the next item; an exception is raised, a tree returned."""
    calls = []

    def app_root(pid):
        item = reads[min(len(calls), len(reads) - 1)]
        calls.append(item)
        if isinstance(item, Exception):
            raise item
        return item
    monkeypatch.setattr(SM.S, "app_root", app_root)
    monkeypatch.setattr(A, "click", lambda n, **kw: "invoke")
    monkeypatch.setattr(A, "settle", lambda s: None)
    monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
    return calls


def ok_tree():
    return app(("window", "Book1 - Excel", {"hwnd": 1}, [("button", "File Tab", {"aid": "FileTabButton",
                                                                               "patterns": ("invoke",)})]))


def test_a_read_that_fails_for_a_moment_after_the_action_ran_is_retried(monkeypatch):
    calls = fake_app(monkeypatch, [ok_tree(), COMError("Unspecified error"), ok_tree()])
    s = Session(learn=False)
    s.pid = 1
    r = s.act("click", "button#FileTabButton")
    assert r["ok"] and r["method"] == "invoke" and len(calls) == 3


def test_a_tree_still_unreadable_after_the_action_is_reported_not_raised(monkeypatch):
    fake_app(monkeypatch, [ok_tree(), COMError("Unspecified error")])
    monkeypatch.setattr(SM, "AFTER_READ_SECONDS", 0.3)
    s = Session(learn=False)
    s.pid = 1
    r = s.act("click", "button#FileTabButton")
    assert r["ok"] and r["method"] == "invoke"
    assert any("could not be read" in c for c in r["changes"])


def test_a_moment_without_windows_is_waited_out_while_the_app_runs(monkeypatch):
    """Eclipse while it leaves its Welcome page."""
    calls = fake_app(monkeypatch, [app(), ok_tree()])
    s = Session(learn=False)
    s.pid = 1
    monkeypatch.setattr(SM.S, "process_name", lambda pid: "eclipse.exe")
    assert "File Tab" in s.snapshot() and len(calls) == 2
    fake_app(monkeypatch, [app()])
    monkeypatch.setattr(SM.S, "process_name", lambda pid: "")                # it has ended
    with pytest.raises(SM.TargetError):
        s.snapshot()


def test_a_read_that_fails_before_the_action_still_raises(monkeypatch):
    fake_app(monkeypatch, [COMError("Unspecified error")])
    s = Session(learn=False)
    s.pid = 1
    with pytest.raises(COMError):
        s.act("click", "button#FileTabButton")


def test_a_batch_that_ran_is_not_reported_as_failed_either(monkeypatch):
    """Seen on the hidden desktop, where a dialog closing fails the next read more often."""
    s = Session(learn=False)
    s.pid = 1
    steps = [{"do": "expect", "checks": [{"target": "button#FileTabButton"}]}]
    calls = fake_app(monkeypatch, [ok_tree()])
    s.batch(steps)
    before = [ok_tree()] * (len(calls) - 1)                  # the batch's reads but the last
    fake_app(monkeypatch, before + [COMError("Unspecified error"), ok_tree()])
    assert s.batch(steps)["ok"]
    monkeypatch.setattr(SM, "AFTER_READ_SECONDS", 0.3)
    fake_app(monkeypatch, before + [COMError("Unspecified error")])
    r = s.batch(steps)
    assert r["ok"] and any("could not be read" in c for c in r["changes"])


def test_waiting_goes_on_through_a_read_that_fails_while_a_dialog_closes(monkeypatch):
    """A chat's ui_batch failed here right after it pressed No in Notepad++'s Save question (headless-parity ticket 09)."""
    s = Session(learn=False)
    s.pid = 1
    fake_app(monkeypatch, [COMError("Unspecified error"), ok_tree()])
    assert s.wait_for('window "Save"', "gone", timeout=5)["ok"]
    fake_app(monkeypatch, [COMError("Unspecified error")])
    r = s.wait_for('window "Save"', "gone", timeout=0.3)         # never readable: no proof that it is gone
    assert not r["ok"] and "could not be read" in r["results"][0]


def test_attach_resolve_and_expect_wait_out_an_unreadable_moment(monkeypatch):
    import pytest
    from uiagent import session as SS
    from .fakes import app
    tree = app(("window", "W", {"hwnd": 1, "pid": 7}, [("button", "OK")]))
    fails = []

    def flaky(result):
        def read(*a):
            fails.append(1)
            if len(fails) % 3:
                raise OSError("a window is closing")
            return result
        return read
    monkeypatch.setattr(SS.time, "sleep", lambda s: None)
    monkeypatch.setattr(SS.S, "top_windows", flaky(tree.children))
    monkeypatch.setattr(SS.S, "process_name", lambda pid: "demo.exe")
    s = SS.Session(learn=False)
    assert s.attach(pid=7, timeout=5)["pid"] == 7
    s.snap = flaky(tree)
    assert s.resolve('button "OK"', timeout=5).name == "OK"
    assert s.expect([{"target": 'button "OK"'}], timeout=5)["ok"]
    with pytest.raises(OSError):
        s.resolve('button "OK"', timeout=0)
