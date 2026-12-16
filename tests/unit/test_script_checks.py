"""What a Script's checks may say: the keys of `ui_verify`, each really evaluated; a key nobody knows is refused, never
ignored. Found by the third acceptance agent of headless-parity ticket 10: a Script with a false `count` passed."""
import pytest

from uiagent import script as SC

from .scriptapp import make_app

NAME = 'window "New Project" >> edit[label="Name"]'
FINISH = 'window "New Project" >> button "Finish"'
BOXES = 'window "New Project" >> checkbox'


def run(*steps, postcondition=()):
    script = {"title": "t", "steps": [{"do": "menu", "value": "File > New Project..."},
                                      {"do": "set_value", "target": NAME, "value": "Demo 12"}, *steps],
              "postcondition": list(postcondition)}
    evs = list(SC.run(script, {}, make_app(), timeout=0.5))
    return evs[-1]["ok"], next((e for e in evs if e["type"] == "step" and not e["ok"]), None)


@pytest.mark.parametrize("true, false", [
    ({"target": BOXES, "count": 4}, {"target": BOXES, "count": 99}),
    ({"target": BOXES + ' "No such box"', "count": 0}, {"target": BOXES, "count": 0}),
    ({"target": FINISH, "name": "Finish"}, {"target": FINISH, "name": "Fin"}),
    ({"target": FINISH, "name_contains": "fin"}, {"target": FINISH, "name_contains": "Cancel"}),
    ({"target": NAME, "value": "Demo 12"}, {"target": NAME, "value": "Demo"}),
    ({"target": NAME, "value_contains": "demo"}, {"target": NAME, "value_contains": "Other"}),
    ({"target": NAME, "value_matches": r"^Demo \d+$"}, {"target": NAME, "value_matches": r"^\d+$"}),
    ({"target": NAME, "text_contains": "12"}, {"target": NAME, "text_contains": "13"}),
])
def test_each_key_of_a_check_is_evaluated_wherever_a_check_may_stand(true, false):
    places = [lambda c: run({"do": "expect", **c}), lambda c: run({"do": "expect", "checks": [c]}),
              lambda c: run({"do": "set_value", "target": NAME, "value": "Demo 12", "expect": [c]}),
              lambda c: run({"do": "wait", **c}), lambda c: run(postcondition=[c])]
    for place in places:
        ok, failed = place(true)
        assert ok, failed
        ok, failed = place(false)
        assert not ok and failed["found"], false


def test_a_wait_for_a_state_waits_for_that_state_not_only_for_the_control():
    box = BOXES + ' "Core"'
    assert run({"do": "wait", "target": box, "state": "unchecked"})[0]
    ok, failed = run({"do": "wait", "target": box, "state": "checked"})
    assert not ok and "unchecked" in failed["found"]


def test_the_steps_text_says_what_is_checked():
    assert SC.say({"do": "expect", "target": BOXES, "count": 4}).endswith("count 4")
    assert "name_contains 'Fin'" in SC.say({"do": "expect", "target": FINISH, "name_contains": "Fin"})


@pytest.mark.parametrize("steps, post", [
    ([{"do": "expect", "target": NAME, "nmae": "x"}], []),
    ([{"do": "expect", "checks": [{"target": NAME, "enabled": True}]}], []),
    ([{"do": "wait", "target": NAME, "state": "visble"}], []),
    ([{"do": "click", "target": FINISH, "expect": [{"target": NAME, "contains": "x"}]}], []),
    ([{"do": "click", "target": FINISH}], [{"target": NAME, "valeu": "x"}]),
])
def test_a_check_nobody_knows_is_refused_when_saved_and_fails_in_a_script_saved_before(steps, post):
    script = {"title": "t", "steps": steps, "postcondition": post}
    with pytest.raises(ValueError, match="nmae|enabled|visble|contains|valeu"):
        SC.check_conditions(script)
    ok, failed = run(*[s for s in steps if s["do"] != "click"] or [{"do": "select", "target": FINISH}],
                     postcondition=post or steps[-1].get("expect") or [])
    assert not ok and "not a check" in failed["found"]


def test_a_saved_script_with_an_unknown_wait_state_opens_but_is_refused_when_taken_in():
    saved = {"title": "t", "steps": [{"do": "wait", "target": NAME, "state": "visble"}]}
    assert len(SC.steps_text(saved)) == 1 and SC.opened(saved)["steps"] == saved["steps"]
    with pytest.raises(ValueError, match="unknown state 'visble'"):
        SC.normalize(saved)
