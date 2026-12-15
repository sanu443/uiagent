"""A Script step whose snapshot catches the app with no window for a moment (Eclipse while an editor
opens), or fails while a window closes (a COMError from UIA), found in ticket 06: the step waits for the
app to be readable again instead of crashing."""
import comtypes

from uiagent import script as SC
from uiagent.model import Node

from .scriptapp import make_app


class Flicker:
    """The fake app whose next snapshots show no window at all."""

    def __init__(self, app, empty, errors=0):
        self.app, self.empty, self.errors = app, empty, errors

    def __getattr__(self, name):
        return getattr(self.app, name)

    def snapshot(self):
        if self.errors:
            self.errors -= 1
            self.app.t += 0.05
            raise comtypes.COMError(-2147467259, "Unspecified error", (None,) * 5)   # UIA, a vanishing window
        if self.empty:
            self.empty -= 1
            self.app.t += 0.05
            return Node(role="app", name="fake.exe")
        return self.app.snapshot()


def run(app, empty, errors=0):
    script = {"title": "t", "steps": [{"do": "menu", "value": "File > New Project..."},
                                      {"do": "set_value", "target": 'window "New Project" >> edit[label="Name"]',
                                       "value": "P1"}]}
    return list(SC.run(script, {}, Flicker(app, empty, errors)))


def test_a_moment_with_no_window_is_waited_out():
    evs = run(make_app(), empty=2)
    assert evs[-1]["ok"], evs


def test_an_app_that_keeps_showing_no_window_fails_the_step_in_words():
    evs = run(make_app(), empty=10_000)
    assert not evs[-1]["ok"]
    [failed] = [e for e in evs if e["type"] == "step" and not e["ok"]]
    assert "no window" in failed["found"] and "IndexError" not in failed["found"]


def test_a_snapshot_that_fails_while_a_window_closes_is_retried():
    evs = run(make_app(), empty=0, errors=2)
    assert evs[-1]["ok"], evs
