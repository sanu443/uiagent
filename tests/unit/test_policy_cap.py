"""UIAGENT_MAX_POLICY: the highest input policy allowed on this PC. An action or ui_policy above it is refused before
anything touches the app, so an agent can't fall back to the physical keyboard or mouse where the person forbade it
(a Studio chat inherits Studio's environment)."""
import pytest

from uiagent import actions as A
from uiagent.mcp_server import Server
from uiagent.session import Session


def test_an_action_above_the_pcs_policy_cap_is_refused_before_touching_the_app(monkeypatch):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "headless")
    with pytest.raises(A.ActionError, match="UIAGENT_MAX_POLICY.*headless"):
        Session().act("keys", "button 'OK'", "enter", policy="keyboard")


def test_ui_policy_above_the_cap_is_refused_and_the_policy_stays(monkeypatch):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "keyboard")
    s = Session()
    r = Server(s)._tool("ui_policy", {"policy": "mouse"})
    assert r["isError"] and "UIAGENT_MAX_POLICY" in r["content"][0]["text"]
    assert s.policy == "headless"
    assert not Server(s)._tool("ui_policy", {"policy": "keyboard"})["isError"] and s.policy == "keyboard"


def test_without_a_cap_every_policy_is_allowed(monkeypatch):
    monkeypatch.delenv("UIAGENT_MAX_POLICY", raising=False)
    s = Session()
    assert not Server(s)._tool("ui_policy", {"policy": "mouse"})["isError"] and s.policy == "mouse"


def test_the_agent_is_told_to_prefer_click_and_that_double_and_right_click_are_physical():
    # an agent double-clicked a list item (Excel's "Blank workbook") that a headless click (Invoke) opens
    from uiagent.mcp_server import INSTRUCTIONS, TOOLS
    act = next(d for n, d, _ in TOOLS if n == "ui_act")
    for text in (INSTRUCTIONS, act):
        assert "prefer click" in text.lower()
        assert "double_click" in text and "right_click" in text and "physical" in text
        assert "context_menu" in text
