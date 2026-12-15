"""A Script step whose snapshot catches the app with no window for a moment (Eclipse while an editor
opens, found in ticket 06): the step waits for the windows to come back instead of crashing with an
IndexError."""
from uiagent import script as SC
from uiagent.model import Node

from .scriptapp import make_app


class Flicker:
    """The fake app whose next snapshots show no window at all."""

    def __init__(self, app, empty):
        self.app, self.empty = app, empty

    def __getattr__(self, name):
        return getattr(self.app, name)

    def snapshot(self):
        if self.empty:
            self.empty -= 1
            self.app.t += 0.05
            return Node(role="app", name="fake.exe")
        return self.app.snapshot()


def run(app, empty):
    script = {"title": "t", "steps": [{"do": "menu", "value": "File > New Project..."},
                                      {"do": "set_value", "target": 'window "New Project" >> edit[label="Name"]',
                                       "value": "P1"}]}
    return list(SC.run(script, {}, Flicker(app, empty)))


def test_a_moment_with_no_window_is_waited_out():
    evs = run(make_app(), empty=2)
    assert evs[-1]["ok"], evs


def test_an_app_that_keeps_showing_no_window_fails_the_step_in_words():
    evs = run(make_app(), empty=10_000)
    assert not evs[-1]["ok"]
    [failed] = [e for e in evs if e["type"] == "step" and not e["ok"]]
    assert "no window" in failed["found"] and "IndexError" not in failed["found"]
