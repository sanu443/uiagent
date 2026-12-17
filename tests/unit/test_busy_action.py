"""An action whose handler blocks the app (vFlash running a flash on its UI thread; ticket 12 of http-api, blocker 2):
the action counts as sent, the result says the app is busy (never "failed"), nothing sends it again, and a Script step
after it waits for the app to answer. At the Session seam (ui_act) with UIA's pattern call faked, and at the Script
seam on a fake flashing app."""
import time

import pytest

from uiagent import _uia
from uiagent import actions as A
from uiagent import session as SM
from uiagent.session import Session

from .fakes import app
from .test_script_long_steps import BAR, FLASH, FlashApp, failed, run


class BlockingApp:
    """A button whose Invoke blocks for `block` seconds; while it blocks the app answers no message when `hangs`
    (a handler on the UI thread), or keeps answering (a modal dialog's own message loop)."""

    def __init__(self, monkeypatch, block=2.5, hangs=True):
        self.invokes, self.until = 0, 0.0
        me = self

        class Wrapper:
            def invoke(self):
                me.invokes += 1
                me.until = time.monotonic() + block
                time.sleep(block)

        def answering(pid):
            if hangs and time.monotonic() < me.until:
                raise _uia.NotAnswering("flash.exe (pid 1) does not answer")
        tree = app(("window", "Flash", {"hwnd": 1}, [("button", "Start", {"patterns": ("invoke",)})]))
        monkeypatch.setattr(A, "W", lambda n: Wrapper())
        monkeypatch.setattr(A, "settle", lambda s: None)
        monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
        monkeypatch.setattr(SM.S, "app_root", lambda pid: tree)
        monkeypatch.setattr(SM.S, "check_answering", answering)
        monkeypatch.setattr(SM, "AFTER_READ_SECONDS", 0.3)


def session():
    s = Session(learn=False)
    s.pid = 1
    return s


def test_a_click_that_blocks_the_app_is_sent_and_says_busy(monkeypatch):
    fake = BlockingApp(monkeypatch)
    s = session()
    r = s.act("click", 'button "Start"')
    assert r["ok"] is True and r["busy"] is True
    assert "sent" in r["note"] and "again" in r["note"]
    assert fake.invokes == 1
    with pytest.raises(_uia.NotAnswering):              # pressed again while busy: refused before anything is done
        s.act("click", 'button "Start"')
    assert fake.invokes == 1


def test_a_check_after_a_click_that_blocks_the_app_does_not_fail_the_click(monkeypatch):
    BlockingApp(monkeypatch, block=9)                    # longer than the check waits for an answer
    r = session().act("click", 'button "Start"', expect=[{"target": 'button "Start"'}], timeout=1)
    assert r["ok"] is True and r["busy"] is True and r["verify"]["busy"] is True


def test_a_click_that_opens_a_modal_dialog_is_not_busy(monkeypatch):
    BlockingApp(monkeypatch, hangs=False)                # Invoke returns only when the dialog closes; the app answers
    r = session().act("click", 'button "Start"')
    assert r["ok"] is True and "busy" not in r


def test_a_script_step_that_blocks_the_app_is_sent_once_and_the_next_wait_waits():
    blocking = FlashApp(seconds=600, busy=(0, 300), blocks=True)
    app_, evs = run([{"do": "click", "target": FLASH},
                     {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 1800}], blocking)
    assert evs[-1]["ok"], failed(evs)
    click = evs[1]
    assert click["ok"] is True and click["busy"] is True and "again" in click["note"]
    assert "busy" not in evs[2]                          # the wait itself is not busy: it waited the app out
    assert app_.fired() == ["Flash"]                     # never sent again
    plain, evs = run([{"do": "click", "target": FLASH}], FlashApp(seconds=600))
    assert evs[-1]["ok"] and "busy" not in evs[1]


def test_a_session_waits_for_a_progress_bar_with_the_scripts_range_checks(monkeypatch):
    """`ui_wait` / `ui_expect` / Python's `Session.expect` take the Script's check keys: the busy action's end is waited
    for the same way in a session as in a Script; a key nobody knows fails instead of passing unchecked."""
    bar = {"range_value": 40.0}
    monkeypatch.setattr(SM.S, "app_root", lambda pid: app(("window", "Flash", {"hwnd": 1},
                                                           [("progressbar", "Progress", dict(bar))])))
    s = session()
    assert not s.expect([{"target": "progressbar", "range_at_least": 100}], timeout=0.3)["ok"]
    assert s.expect([{"target": "progressbar", "range_at_least": 40}], timeout=0.3)["ok"]
    assert s.expect([{"target": "progressbar", "range_value": 40}], timeout=0.3)["ok"]
    r = s.expect([{"target": "progressbar", "range_at_leest": 100}], timeout=0.3)
    assert not r["ok"] and "range_at_leest" in r["results"][0]
