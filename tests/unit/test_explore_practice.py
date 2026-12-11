"""Practice: Capabilities verified in a Sandbox. Ticket 10."""
import json

import pytest

from uiagent.explore import PracticeRefused, explore, practice
from uiagent.model import Node

from .fakeapp import FakeApp, btn, dialog, edit, label, main_window
from .stubagent import StubAgent

GOAL = "create a project"
WIZ = 'window "New Project"'


def finish(app, win, node, action, value):
    name = next(n.value for n in win.root.walk() if n.role == "edit")
    tree = next(n for n in app.main.root.walk() if n.role == "tree")
    tree.add(Node(role="treeitem", name=name, patterns=("select",)))
    app.close(win)


class Sandbox:
    def __init__(self, app):
        self.app, self.resets = app, 0

    def reset(self):
        self.resets += 1
        self.app.windows = [self.app.main]
        tree = next(n for n in self.app.main.root.walk() if n.role == "tree")
        tree.children = []


def make_app():
    return FakeApp(main=main_window(("tree", "Projects", {})),
                   menus={"File > New Project...": "New Project"},
                   dialogs={"New Project": dialog("New Project", *edit("Name"), btn("Finish"))},
                   rules={("New Project", "Finish"): finish})


def good_cap(goal=GOAL, context=None):
    return {"name": "create-project", "goal": goal, "area": "Projects",
            "params": {"project": {"example": "Demo1", "description": "project name"}},
            "preconditions": ["main window, no dialog open"],
            "steps": [{"do": "menu", "value": "File > New Project..."},
                      {"do": "wait", "target": WIZ},
                      {"do": "set_value", "target": f'{WIZ} >> edit[label="Name"]', "value": "${project}"},
                      {"do": "click", "target": f'{WIZ} >> button "Finish"'},
                      {"do": "wait", "target": WIZ, "state": "gone"}],
            "postcondition": [{"target": 'treeitem "${project}"', "state": "exists"}]}


def broken_cap(goal=GOAL, context=None):
    cap = good_cap()
    cap["steps"] = [s for s in cap["steps"] if s["do"] != "click"]       # forgets Finish
    return cap


def cap_file(tmp_path):
    return json.loads(tmp_path.joinpath("fake", "capabilities", "create-project.json").read_text(encoding="utf-8"))


def test_practice_refuses_without_a_sandbox(tmp_path):
    with pytest.raises(PracticeRefused, match="Sandbox"):
        practice("fake", make_app(), StubAgent(propose=good_cap), GOAL, models=tmp_path)


def test_passing_capability_is_saved_verified_after_a_sandbox_reset(tmp_path):
    app = make_app()
    sb = Sandbox(app)
    rep = practice("fake", app, StubAgent(propose=good_cap), GOAL, sandbox=sb, models=tmp_path)
    cap = cap_file(tmp_path)
    assert cap["status"] == "verified" and sb.resets >= 1
    assert cap["verified_on"]["app_version"] == "1.0" and cap["verified_on"]["date"]
    assert set(cap) >= {"params", "preconditions", "steps", "postcondition", "verified_on", "status"}
    assert rep["capabilities_verified"] == 1
    assert "Finish" in app.fired()                       # Practice may press Finish


def test_broken_capability_is_fixed_from_the_change_report(tmp_path):
    app = make_app()
    agent = StubAgent(propose=broken_cap, fix=lambda cap, failure: good_cap())
    rep = practice("fake", app, agent, GOAL, sandbox=Sandbox(app), models=tmp_path)
    assert agent.kinds() == ["propose", "fix"]
    failure = agent.calls[1][1]["failure"]
    assert failure["error"] and failure["change"]
    assert any("New Project" in line for line in failure["change"])       # the wizard is still open
    assert cap_file(tmp_path)["status"] == "verified" and rep["attempts"] == 2


def test_retry_limit_saves_the_capability_not_verified_with_the_last_failure(tmp_path):
    app = make_app()
    agent = StubAgent(propose=broken_cap, fix=lambda cap, failure: broken_cap())
    rep = practice("fake", app, agent, GOAL, sandbox=Sandbox(app), models=tmp_path, retries=2)
    cap = cap_file(tmp_path)
    assert cap["status"] != "verified" and cap["last_failure"]["error"]
    assert agent.kinds().count("fix") == 2 and rep["capabilities_verified"] == 0


def test_capability_is_linked_by_name_from_area_guide_and_cards(tmp_path):
    app = make_app()
    explore("fake", app, agent=StubAgent(), models=tmp_path, probe=False)
    practice("fake", app, StubAgent(propose=good_cap), GOAL, sandbox=Sandbox(app), models=tmp_path)
    area = tmp_path.joinpath("fake", "areas", "projects.md").read_text(encoding="utf-8")
    assert "[create-project](../capabilities/create-project.json)" in area and "`verified`" in area
    cards = [p.read_text(encoding="utf-8") for p in tmp_path.joinpath("fake", "screens").glob("*.md")]
    card = next(c for c in cards if "# Screen: New Project" in c)
    assert "[create-project](../capabilities/create-project.json) `verified`" in card
    assert "set_value" not in card                                         # linked, not copied


def test_practice_reads_the_sandbox_from_the_profile(tmp_path):
    app = make_app()
    prof = {"sandbox": {"reset": ["cmd", "/c", "exit 0"]}}
    rep = practice("fake", app, StubAgent(propose=good_cap), GOAL, models=tmp_path, profile=prof)
    assert rep["sandbox"] == "profile"


def test_a_malformed_fix_is_reported_and_the_capability_saved_unverified(tmp_path):
    app = make_app()
    agent = StubAgent(propose=broken_cap, fix=lambda cap, failure: {"name": "x"})   # no steps: invalid
    rep = practice("fake", app, agent, GOAL, sandbox=Sandbox(app), models=tmp_path, retries=2)
    assert "steps" in rep["agent_error"]
    assert agent.kinds().count("fix") == 1
    cap = cap_file(tmp_path)
    assert cap["status"] != "verified" and cap["last_failure"]["error"]
