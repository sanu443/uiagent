"""UIAGENT_MAX_POLICY: the highest input policy allowed on this PC. An action or ui_policy above it is refused before
anything touches the app, so an agent can't fall back to the physical keyboard or mouse where the person forbade it
(a Studio chat inherits Studio's environment). The lowest policy is `no-input`; its old name `headless` is still read."""
import json

import pytest

from uiagent import actions as A
from uiagent import recipe as R
from uiagent.mcp_server import Server
from uiagent.session import Session

BOTH = pytest.mark.parametrize("lowest", ["no-input", "headless", " Headless "])


@BOTH
def test_an_action_above_the_pcs_policy_cap_is_refused_before_touching_the_app(monkeypatch, lowest):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", lowest)
    for policy in ("keyboard", "mouse"):
        with pytest.raises(A.ActionError, match=r"\(UIAGENT_MAX_POLICY=no-input\)"):
            Session().act("keys", "button 'OK'", "enter", policy=policy)


@pytest.mark.parametrize("cap", ["no_input", "none", "off"])
def test_a_cap_nobody_knows_allows_no_input_only_and_says_so(monkeypatch, cap):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", cap)
    s = Session()
    for policy in ("keyboard", "mouse"):
        r = Server(s)._tool("ui_policy", {"policy": policy})
        text = r["content"][0]["text"]
        assert r["isError"] and cap in text and "no-input, keyboard, mouse" in text
    assert s.policy == "no-input"
    assert not Server(s)._tool("ui_policy", {"policy": "no-input"})["isError"]


def test_ui_policy_above_the_cap_is_refused_and_the_policy_stays(monkeypatch):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "keyboard")
    s = Session()
    r = Server(s)._tool("ui_policy", {"policy": "mouse"})
    assert r["isError"] and "UIAGENT_MAX_POLICY" in r["content"][0]["text"]
    assert s.policy == "no-input"
    assert not Server(s)._tool("ui_policy", {"policy": "keyboard"})["isError"] and s.policy == "keyboard"


def test_without_a_cap_every_policy_is_allowed(monkeypatch):
    monkeypatch.delenv("UIAGENT_MAX_POLICY", raising=False)
    s = Session()
    assert not Server(s)._tool("ui_policy", {"policy": "mouse"})["isError"] and s.policy == "mouse"


@BOTH
def test_the_current_policy_is_shown_as_no_input(lowest):
    s = Session(policy=lowest)
    assert s.policy == "no-input"
    s.policy = "mouse"
    assert Server(s)._tool("ui_policy", {"policy": lowest})["content"][0]["text"] == "policy = no-input"
    assert s.policy == "no-input"


def test_a_policy_nobody_knows_is_refused_and_the_old_one_stays():
    s = Session()
    r = Server(s)._tool("ui_policy", {"policy": "touch"})
    assert r["isError"] and "no-input, keyboard, mouse" in r["content"][0]["text"] and s.policy == "no-input"
    with pytest.raises(A.PolicyRefused, match="no-input, keyboard, mouse"):
        s.act("click", "button 'OK'", policy="touch")


@BOTH
def test_a_physical_click_needs_mouse_under_either_name(lowest):
    with pytest.raises(A.PolicyRefused, match=r"\(current: 'no-input'\)"):
        A.physical_click(None, policy=lowest)


@BOTH
@pytest.mark.parametrize("where", ["recipe", "step"])
def test_a_saved_recipe_runs_under_either_name(where, lowest, monkeypatch):
    """The session is at `mouse`, the PC's cap at `no-input`: only the recipe's own policy lets the step reach the app."""
    class NoApp(Session):
        def snap(self, *a, **kw):
            raise LookupError("reached the app")
    step = {"do": "keys", "target": "button", "value": "enter"}
    recipe = {"name": "r", "steps": [step]}
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "no-input")
    assert "UIAGENT_MAX_POLICY" in R.run(recipe, session=NoApp(policy="mouse"))["steps"][0]["error"]
    (recipe if where == "recipe" else step)["policy"] = lowest
    assert "reached the app" in R.run(recipe, session=NoApp(policy="mouse"))["steps"][0]["error"]


def test_the_model_is_offered_no_input_only():
    from uiagent.mcp_server import BACKGROUND, INSTRUCTIONS, TOOLS
    schemas = {n: s["properties"] for n, _, s in TOOLS}
    for tool in ("ui_act", "ui_policy"):
        assert schemas[tool]["policy"]["enum"] == ["no-input", "keyboard", "mouse"]
    assert "headless" not in (INSTRUCTIONS + BACKGROUND + json.dumps(TOOLS)).lower()


def test_the_agent_is_told_to_prefer_click_and_that_double_and_right_click_are_physical():
    # an agent double-clicked a list item (Excel's "Blank workbook") that a click without the mouse (Invoke) opens
    from uiagent.mcp_server import INSTRUCTIONS, TOOLS
    act = next(d for n, d, _ in TOOLS if n == "ui_act")
    for text in (INSTRUCTIONS, act):
        assert "prefer click" in text.lower()
        assert "double_click" in text and "right_click" in text and "physical" in text
        assert "context_menu" in text
