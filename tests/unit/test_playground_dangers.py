"""A playground chat's agent (UIAGENT_SAFETY=sandbox) acts freely in the app, but never runs an action the App Model
marks dangerous without the user's Approval (ticket 12 of http-api, blocker 1): the playground is a copy of the
user's Project, not of the device the app writes to (vFlash flashes a real ECU from a copied `.vflashpack`).

Dangerous = a control or menu entry named with a device word of the Exploration deny list (flash, program, download,
write, erase ...), the app profile's `deny` pattern, a Screen card's danger entry, or a step that carries `danger`.
Tested at the uiagent MCP server, as a Studio chat starts it."""
import json

import pytest

from uiagent.explore import gate as G
from uiagent.mcp_server import Server

from .test_explore_knowledge import FakeSession, learned, tool


@pytest.fixture
def play(tmp_path, monkeypatch):
    folder = learned(tmp_path / "model")
    monkeypatch.setenv("UIAGENT_APP_MODEL", str(folder))
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    monkeypatch.setenv("UIAGENT_APPROVALS", str(tmp_path / "approvals"))
    return folder


def asked(tmp_path, srv, s, name, **args):
    """The call is refused with an Approval request and nothing ran; returns the request."""
    err, out = tool(srv, name, **args)
    assert err and "approval" in out and "dangerous" in out, out
    assert s.done == []
    [req] = [r for r in G.requests(tmp_path / "approvals") if r["status"] == "pending"]
    return req


def test_a_device_word_asks_in_the_playground_and_runs_once_approved(play, tmp_path):
    s = FakeSession()
    srv = Server(s)
    start = 'window "vFlash" >> button "Start flashing"'
    req = asked(tmp_path, srv, s, "ui_act", action="click", target=start)
    assert "Start flashing" in req["text"]
    G.decide(tmp_path / "approvals", req["id"], True)
    assert not tool(srv, "ui_act", action="click", target=start)[0]
    assert s.done == [("click", start, None)]
    s.done.clear()
    assert tool(srv, "ui_act", action="click", target=start)[0] and s.done == []     # one approval, one action


def test_a_menu_entry_that_programs_the_device_asks_in_the_playground(play, tmp_path):
    s = FakeSession()
    asked(tmp_path, Server(s), s, "ui_act", action="menu", value="Target > Program ECU")


def test_a_screen_card_danger_asks_in_the_playground(play, tmp_path):
    s = FakeSession()
    srv = Server(s)
    tool(srv, "ui_note_screen", screen="New Project", purpose="p", danger=["Name starts the bench"])
    asked(tmp_path, srv, s, "ui_act", action="click", target='window "New Project" >> button "Name"')


def test_the_profiles_deny_pattern_asks_in_the_playground(play, tmp_path):
    (play / "profile.json").write_text(json.dumps({"deny": "^go$"}), encoding="utf-8")
    s = FakeSession()
    asked(tmp_path, Server(s), s, "ui_act", action="click", target='button "Go"')


def test_a_batch_step_marked_danger_asks_in_the_playground(play, tmp_path):
    s = FakeSession()
    steps = [{"do": "click", "target": 'button "Next"'},
             {"do": "click", "target": 'button "Begin"', "danger": "writes the ECU"}]
    req = asked(tmp_path, Server(s), s, "ui_batch", steps=steps)
    assert "writes the ECU" in req["text"]


def test_ordinary_state_changes_stay_free_in_the_playground(play):
    s = FakeSession()
    srv = Server(s)
    for target in ('button "Apply"', 'button "Save"', 'button "OK"'):
        assert not tool(srv, "ui_act", action="click", target=target)[0]
    assert not tool(srv, "ui_act", action="menu", value="File > Save")[0]
    assert len(s.done) == 4
