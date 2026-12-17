"""An app that reacts some time after a press, on the WinForms demo with `-Late 1.5` (the probe's cases of
.scratch/wait-for-the-app/spec.md): `ui_act` waits until the control or menu item can be used (ticket 02) and reports what
comes late, or that nothing came (ticket 03); a Script step waits the same way (ticket 01), also for
the app to react before the next action (ticket 05).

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
from uiagent.guimap import GuiMap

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


def test_a_dialog_that_opens_late_is_reported_and_learned(late, tmp_path):
    late.map = GuiMap("demo", path=tmp_path / "demo.json")
    secs, r = timed(late, "click", "button#lateDialog")
    assert list(r["opened"]) == ["About demo"] and 'button "OK"' in r["opened"]["About demo"], r
    assert LATE < secs < LATE + 1.2        # a few reads of a loaded machine
    tr = late.map.data["transitions"]
    assert len(tr) == 1 and tr[0]["from"].startswith("uiagent late") and tr[0]["to"] == "About demo"
    assert "About demo" in late.map.data["screens"]


def test_with_an_expect_the_check_waits_for_the_late_dialog(late):
    secs, r = timed(late, "click", "button#lateDialog", expect=[{"target": 'window "About demo" >> button "OK"'}])
    assert r["ok"] and "About demo" in r["opened"] and secs < LATE + 1.5


def test_a_press_that_changes_nothing_says_how_long_it_watched(late):
    secs, r = timed(late, "click", "button#load")                        # enables "Go" after 1.5 s: that is the change
    assert any("#go" in c for c in r["changes"]) and LATE - 0.1 < secs < LATE + 1.2
    secs, r = timed(late, "click", "button#load")                        # already enabled: nothing comes
    assert "after watching it for 2." in r["changes"][-1] and 2 <= secs < 3.5


def test_a_script_fills_the_second_page_only_once_it_is_there(late):
    """The probe's P3: the same field is on both pages, and the second value was written into the first page (ticket 05)."""
    fill = {"do": "set_value", "target": "edit#answer"}
    evs = play(late, {**fill, "value": "first"}, {"do": "click", "target": "button#next"}, {**fill, "value": "second"},
               {"do": "expect", "target": 'listitem "page 1 got first"'}, {"do": "expect", "target": "edit#answer", "value": "second"})
    assert all(e["ok"] for e in evs) and not any(e.get("no_reaction") for e in evs), evs


def test_a_script_step_that_shows_nothing_passes_with_a_mark(late):
    evs = play(late, LOAD, {"do": "wait", "target": "button#go", "state": "enabled"}, LOAD,       # nothing left to enable
               {"do": "click", "target": "button#go"}, {"do": "expect", "target": STATUS, "name": "Went 1"})
    assert all(e["ok"] for e in evs), evs
    assert [e["index"] for e in evs if e.get("no_reaction")] == [2] and 2 <= evs[2]["seconds"] < 4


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
