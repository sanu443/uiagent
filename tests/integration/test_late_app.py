"""An app that reacts some time after a press, on the WinForms demo with `-Late 1.5` (the probe's cases of
.scratch/wait-for-the-app/spec.md): `ui_act` waits until the control or menu item can be used (ticket 02), and so does a Script step (ticket 01).

    py -3 tests/integration/test_late_app.py [pytest args]        # on a hidden desktop of its own
    py -3 -m pytest tests/integration/test_late_app.py            # on this desktop
"""
import sys
import time
import uuid
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest

from tests.integration.test_disguised_click import STATUS, start
from uiagent.actions import ActionError

DESKTOP = "uiagent-late"
LATE = 1.5
pytestmark = pytest.mark.desktop


@pytest.fixture
def late():
    s = start(f"uiagent late {uuid.uuid4().hex[:6]}", "-Late", str(LATE))
    yield s
    s.proc.kill()


def timed(s, *a, **kw):
    t = time.perf_counter()
    r = s.act(*a, **kw)
    print(round(time.perf_counter() - t, 2), r["method"], r.get("changes"))
    return time.perf_counter() - t, r


@pytest.mark.parametrize("action, target, value, done", [
    ("click", "button#go", None, "Went 1"), ("menu", None, "Tools > Run", "Ran 1")])
def test_what_is_enabled_late_is_used_once_when_it_can_be(late, action, target, value, done):
    late.act("click", "button#load", changes=False)
    secs, r = timed(late, action, target, value)
    assert r["ok"] and any(done in c for c in r["changes"]), r
    assert not any("enabled" in c or "{disabled}" in c for c in r["changes"]), r    # what the action did, not "Load"
    assert LATE - 0.7 < secs < LATE + 1
    time.sleep(0.5)
    assert late.expect([{"target": STATUS, "name": done}])["ok"]


@pytest.mark.parametrize("action, target, value", [("click", "button#go", None), ("menu", None, "Tools > Run")])
def test_what_stays_disabled_fails_with_how_long_it_was(late, action, target, value):
    with pytest.raises((ActionError, LookupError), match=r"still disabled after [12]\.\d s") as e:
        late.act(action, target, value, timeout=1.5)
    print(e.value)
    assert late.expect([{"target": STATUS, "name": "Ready"}])["ok"]


def play(s, *steps, **kw):
    """A Script on the same app: its step events."""
    from uiagent import script
    from uiagent.explore.backend import PywinautoBackend
    evs = [e for e in script.run({"title": "late", "steps": list(steps)}, {}, PywinautoBackend(s.pid), **kw)
           if e["type"] == "step"]
    print([(e["text"], e["seconds"], e.get("found")) for e in evs])
    return evs


LOAD = {"do": "click", "target": "button#load"}


@pytest.mark.parametrize("step, done", [({"do": "click", "target": "button#go"}, "Went 1"),
                                        ({"do": "menu", "value": "Tools > Run"}, "Ran 1")], ids=["control", "menu"])
def test_a_script_step_uses_what_is_enabled_late_once_it_can(late, step, done):
    evs = play(late, LOAD, step, {"do": "expect", "target": STATUS, "name": done})
    assert all(e["ok"] for e in evs), evs
    assert LATE - 0.5 < evs[0]["seconds"] + evs[1]["seconds"] < LATE + 1.5
    time.sleep(0.5)
    assert late.expect([{"target": STATUS, "name": done}])["ok"]            # once


@pytest.mark.parametrize("step", [{"do": "click", "target": "button#go"}, {"do": "menu", "value": "Tools > Run"}],
                         ids=["control", "menu"])
def test_a_script_step_on_what_stays_disabled_says_so(late, step):
    ev = play(late, {**step, "timeout": 1})[0]
    assert not ev["ok"] and "still disabled after 1." in ev["found"], ev
    assert late.expect([{"target": STATUS, "name": "Ready"}])["ok"]


def test_the_late_dialog_and_the_late_page_come_when_the_fixture_says(late):
    """The fixture itself, for the tickets that use it: nothing at first, then the dialog; a value written before the page
    turned lands on the page being left."""
    late.act("click", "button#lateDialog", changes=False)
    assert not late.find('window "About demo"')
    assert late.wait_for('window "About demo" >> button "OK"', "exists", 5)["ok"]
    late.act("click", 'window "About demo" >> button "OK"')
    late.act("set_value", "edit#answer", "first", changes=False)
    late.act("click", "button#next", changes=False)
    late.act("set_value", "edit#answer", "second", changes=False)
    assert late.expect([{"target": "text#page", "name": "Page 2"}, {"target": 'listitem "page 1 got second"'},
                        {"target": "edit#answer", "value": "default"}], timeout=5)["ok"]


if __name__ == "__main__":
    from tests.integration.conftest import on_hidden_desktop
    sys.exit(on_hidden_desktop(__file__, DESKTOP))
