"""The agent explores by itself during a chat (ticket 13), at the explore() seam: an App Model learned by explore()
on the fake app, then the uiagent MCP server as a Studio chat starts it (UIAGENT_APP_MODEL, UIAGENT_SAFETY,
UIAGENT_APPROVALS). The knowledge writer tools add structured entries that show in the Markdown tree with the
right Knowledge status; a state-changing action outside a Sandbox is refused until the user approves it; the
agent gets no general file write.
"""
import json
from pathlib import Path

import pytest

from uiagent.explore import Budget, explore
from uiagent.explore import gate as G
from uiagent.mcp_server import TOOLS, Server

from .fakeapp import FakeApp, btn, dialog, edit, main_window
from .stubagent import StubAgent


def learned(folder: Path) -> Path:
    app = FakeApp(main=main_window(("tree", "Projects", {})),
                  menus={"File > New Project...": "New Project"},
                  dialogs={"New Project": dialog("New Project", *edit("Name"), btn("Finish"))})
    explore("Fake", app, agent=StubAgent(), folder=folder, budget=Budget(actions=3), probe=False)
    return folder


class FakeSession:
    """The MCP server's Session: records what it was asked to do, resolves selectors to their quoted name."""

    def __init__(self):
        self.done = []

    def app_name(self):
        return "Fake"

    def resolve(self, target, timeout=0.0):
        raise LookupError("no live app in this test")

    def act(self, action, target, value, **kw):
        self.done.append((action, target, value))
        return {"ok": True, "method": "invoke", "changes": []}

    def batch(self, steps, stop_on_error=True):
        self.done.append(("batch", len(steps)))
        return {"ok": True}

    def record_stop(self):
        return {"name": "r", "steps": []}

    def goto(self, screen, timeout=15):
        self.done.append(("goto", screen))
        return {"screen": screen, "steps": ["menu File > New Project..."], "snapshot": ""}

    pid = 1


@pytest.fixture
def model(tmp_path, monkeypatch):
    folder = learned(tmp_path / "model")
    monkeypatch.setenv("UIAGENT_APP_MODEL", str(folder))
    monkeypatch.setenv("UIAGENT_SAFETY", "ask")
    monkeypatch.setenv("UIAGENT_APPROVALS", str(tmp_path / "approvals"))
    return folder


def tool(srv, name, **args):
    r = srv._tool(name, args)
    return r["isError"], r["content"][0]["text"]


def page(folder: Path, rel: str) -> str:
    return (folder / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------- knowledge writers

def test_written_entries_appear_in_the_markdown_tree_with_their_knowledge_status(model):
    srv = Server(FakeSession())
    err, out = tool(srv, "ui_note_screen", screen="New Project", purpose="Creates a project from a name",
                    area="Projects", fields=[{"name": "Name", "meaning": "the new project's name"}],
                    danger=["Finish creates the project"])
    assert not err, out
    card = next(p for p in (model / "screens").glob("new-project-*.md"))
    text = card.read_text(encoding="utf-8")
    assert "Purpose: Creates a project from a name" in text and "status `described`" in text
    assert "| Name | the new project's name |" in text and "- Finish creates the project" in text
    assert "Creates a project from a name" in page(model, "areas/projects.md")

    cap = {"name": "Create project", "goal": "create a project", "area": "Projects", "status": "verified",
           "params": {"name": {"example": "Demo"}},
           "steps": [{"do": "menu", "value": "File > New Project..."},
                     {"do": "set_value", "target": "window \"New Project\" >> edit[label=\"Name\"]", "value": "${name}"},
                     {"do": "click", "target": "window \"New Project\" >> button \"Finish\""}],
           "postcondition": [{"target": "treeitem \"${name}\"", "state": "exists"}]}
    err, out = tool(srv, "ui_note_capability", capability=cap)
    assert not err, out
    saved = json.loads(page(model, "capabilities/create-project.json"))
    assert saved["status"] == "described" and saved["source"] == "chat"   # only Practice makes it verified
    assert "[create-project](../capabilities/create-project.json): create a project `described`" in page(model, "areas/projects.md")

    err, out = tool(srv, "ui_note_online", topic="Projects", summary="Projects hold source folders.",
                    sources=[{"url": "https://help.example.org/p", "title": "Projects", "date": "2026-01-02",
                              "facts": ["A project has a src folder."]}])
    assert not err, out
    assert "[Projects](topics/projects.md)" in page(model, "online/index.md")
    note = next((model / "online" / "sources").glob("*.md")).read_text(encoding="utf-8")
    assert "- A project has a src folder. `unverified`" in note

    err, out = tool(srv, "ui_note_project", project="Demo workspace",
                    entries=[{"name": "Projects", "kind": "list", "value": ["alpha", "beta"],
                              "meaning": "projects in the workspace"}])
    assert not err, out
    prof = page(model, "projects/demo-workspace/profile.md")
    assert "alpha, beta" in prof and "`seen`" in prof and "projects in the workspace" in prof
    assert "](projects/demo-workspace/profile.md)" in page(model, "index.md")


def test_a_card_for_a_screen_never_observed_is_refused(model):
    err, out = tool(Server(FakeSession()), "ui_note_screen", screen="Preferences", purpose="x")
    assert err and "not in the App Model" in out


# ------------------------------------------------------------------------------- safety rails

FINISH = "window \"New Project\" >> button \"Finish\""


def test_a_state_changing_action_outside_a_sandbox_is_refused_until_approved(model, tmp_path):
    s = FakeSession()
    srv = Server(s)
    err, out = tool(srv, "ui_act", action="click", target=FINISH)
    assert err and "needs the user's approval" in out and s.done == []
    [req] = G.requests(tmp_path / "approvals")
    assert req["status"] == "pending" and "Finish" in req["text"]
    assert not tool(srv, "ui_act", action="set_value", target="edit[label=\"Name\"]", value="x")[0]   # typing is fine
    assert tool(srv, "ui_act", action="menu", value="File > Delete Project")[0]                       # deny list
    assert tool(srv, "ui_batch", steps=[{"do": "click", "target": FINISH}])[0]
    assert s.done == [("set_value", "edit[label=\"Name\"]", "x")]

    G.decide(tmp_path / "approvals", req["id"], True)
    err, out = tool(srv, "ui_act", action="click", target=FINISH)
    assert not err and s.done[-1] == ("click", FINISH, None)
    assert tool(srv, "ui_act", action="click", target=FINISH)[0]           # one approval, one action

    G.decide(tmp_path / "approvals", req["id"], False)
    err, out = tool(srv, "ui_act", action="click", target=FINISH)
    assert err and "refused" in out


def test_goto_and_learn_act_on_the_app_so_they_wait_for_approval_on_a_real_project(model, tmp_path):
    s = FakeSession()
    srv = Server(s)
    err, out = tool(srv, "ui_goto", screen="New Project")
    assert err and "needs the user's approval" in out and s.done == []
    err, out = tool(srv, "ui_learn", goal="create a project")
    assert err and "needs the user's approval" in out
    reqs = {r["tool"]: r for r in G.requests(tmp_path / "approvals")}
    assert set(reqs) == {"ui_goto", "ui_learn"} and "New Project" in reqs["ui_goto"]["text"]

    G.decide(tmp_path / "approvals", reqs["ui_goto"]["id"], True)
    assert not tool(srv, "ui_goto", screen="New Project")[0] and s.done == [("goto", "New Project")]
    G.decide(tmp_path / "approvals", reqs["ui_learn"]["id"], True)
    err, out = tool(srv, "ui_learn", goal="create a project")
    assert "approval" not in out                     # past the gate (fails later: no agent configured here)


def test_goto_runs_freely_in_a_sandbox(model, monkeypatch):
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    s = FakeSession()
    assert not tool(Server(s), "ui_goto", screen="New Project")[0] and s.done == [("goto", "New Project")]


def test_a_screen_card_danger_entry_makes_a_control_state_changing(model):
    srv = Server(FakeSession())
    tool(srv, "ui_note_screen", screen="New Project", purpose="p", danger=["Name field renames the project"])
    assert tool(srv, "ui_act", action="click", target="window \"New Project\" >> button \"Name\"")[0]


def test_in_a_sandbox_the_agent_acts_freely(model, monkeypatch):
    # freely on what the App Model doesn't mark dangerous: the learned card lists Finish ("Finish creates it"), which
    # asks even here (tests/unit/test_playground_dangers.py); OK and Apply, state-changing elsewhere, run at once
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    s = FakeSession()
    ok, apply = 'window "New Project" >> button "OK"', 'window "New Project" >> button "Apply"'
    assert not tool(Server(s), "ui_act", action="click", target=ok)[0]
    assert not tool(Server(s), "ui_act", action="click", target=apply)[0]
    assert s.done == [("click", ok, None), ("click", apply, None)]
    assert tool(Server(s), "ui_act", action="click", target=FINISH)[0] and len(s.done) == 2


# ------------------------------------------------------------------------------- no general file write

def test_the_agent_has_no_general_file_write(model, tmp_path):
    srv = Server(FakeSession())
    for name, _, schema in TOOLS:
        if name.startswith("ui_note_"):
            assert not {"path", "file", "folder"} & set(schema["properties"]), name
    err, _ = tool(srv, "ui_note_project", project="../../evil", entries=[{"name": "../x", "value": "1"}])
    assert not err
    written = [p for p in tmp_path.rglob("*") if p.is_file() and "evil" in str(p)]
    assert written and all(model in p.parents for p in written)
    err, out = tool(srv, "ui_recipe_save", path=str(tmp_path / "elsewhere.json"))
    assert err and "App Model" in out and not (tmp_path / "elsewhere.json").exists()
    err, out = tool(srv, "ui_recipe_save", path="mine.json")
    assert not err and (model / "recipes" / "mine.json").exists()


# ------------------------------------------------------------------------------- the chat's own app only

class AttachSession(FakeSession):
    def attach(self, window=None, pid=None, process=None, timeout=0.0):
        self.done.append(("attach", window, pid, process))
        return {"pid": 7, "process": process, "window": "play - Fake"}

    def launch(self, command, window=None, timeout=60.0):
        self.done.append(("launch", command, window))
        return {"pid": 7, "process": "fake.exe", "window": "play - Fake"}


def test_a_chat_attaches_only_to_its_apps_window(model, monkeypatch):
    # the user's own instance of the same program ("work - Fake") must stay out of reach of the chat's agent
    monkeypatch.setenv("UIAGENT_APP_WINDOW", "^play - Fake$")
    monkeypatch.setenv("UIAGENT_APP_PROCESS", "fake.exe")
    s = AttachSession()
    err, out = tool(Server(s), "ui_attach", window="work - Fake")
    assert not err and s.done[-1] == ("attach", "^play - Fake$", None, "fake.exe")
    tool(Server(s), "ui_attach", pid=99)
    assert s.done[-1] == ("attach", "^play - Fake$", 99, "fake.exe")      # a pid of another window: no match
    monkeypatch.setenv("UIAGENT_APP_EXE", "fake.exe")
    tool(Server(s), "ui_attach", launch="fake.exe")
    assert s.done[-1] == ("launch", "fake.exe", "^play - Fake$")


def test_outside_studio_attach_is_as_asked(model):
    s = AttachSession()
    tool(Server(s), "ui_attach", window="work - Fake", process="other.exe")
    assert s.done[-1] == ("attach", "work - Fake", None, "other.exe")


def test_an_approved_action_tried_before_attaching_keeps_its_approval(model, tmp_path):
    from uiagent.session import TargetError

    class Detached(FakeSession):
        pid = None

        def act(self, action, target, value, **kw):
            if self.pid is None:                                            # as Session.act does
                raise TargetError("no application attached: call attach(window=...) first")
            return super().act(action, target, value, **kw)
    s = Detached()
    s.pid = 42
    srv = Server(s)
    assert tool(srv, "ui_act", action="click", target=FINISH)[0]
    [req] = G.requests(tmp_path / "approvals")
    G.decide(tmp_path / "approvals", req["id"], True)
    s.pid = None                                                            # e.g. the chat's MCP server restarted
    err, out = tool(srv, "ui_act", action="click", target=FINISH)
    assert err and "no application attached" in out
    s.pid = 42                                                              # the agent attaches, then tries again
    err, out = tool(srv, "ui_act", action="click", target=FINISH)
    assert not err and s.done[-1] == ("click", FINISH, None)


def test_an_approval_is_spent_only_by_an_action_that_ran(model, tmp_path):
    from uiagent.session import TargetError

    class Missing(FakeSession):
        gone = True

        def act(self, action, target, value, **kw):
            if self.gone:
                raise TargetError("no element matches: the dialog is not open yet")
            return super().act(action, target, value, **kw)
    s = Missing()
    srv = Server(s)
    assert tool(srv, "ui_act", action="click", target=FINISH)[0]
    [req] = G.requests(tmp_path / "approvals")
    G.decide(tmp_path / "approvals", req["id"], True)
    err, out = tool(srv, "ui_act", action="click", target=FINISH)          # approved, but nothing was pressed
    assert err and "no element matches" in out
    assert G.requests(tmp_path / "approvals")[0]["status"] == "approved"
    s.gone = False
    assert not tool(srv, "ui_act", action="click", target=FINISH)[0] and s.done[-1] == ("click", FINISH, None)
    assert G.requests(tmp_path / "approvals")[0]["status"] == "used"
    assert tool(srv, "ui_act", action="click", target=FINISH)[0]           # one approval, one action


def test_a_batch_still_waiting_for_one_approval_spends_none(model, tmp_path):
    s = FakeSession()
    srv = Server(s)
    steps = [{"do": "click", "target": FINISH}, {"do": "click", "target": "window \"New Project\" >> button \"OK\""}]
    assert tool(srv, "ui_batch", steps=steps)[0]                           # Finish waits
    [finish] = G.requests(tmp_path / "approvals")
    G.decide(tmp_path / "approvals", finish["id"], True)
    err, out = tool(srv, "ui_batch", steps=steps)                          # now OK waits: nothing ran
    assert err and "needs the user's approval" in out and s.done == []
    status = {r["id"]: r["status"] for r in G.requests(tmp_path / "approvals")}
    assert status[finish["id"]] == "approved" and "pending" in status.values()
    G.decide(tmp_path / "approvals", next(k for k, v in status.items() if v == "pending"), True)
    assert not tool(srv, "ui_batch", steps=steps)[0] and s.done == [("batch", 2)]
    assert {r["status"] for r in G.requests(tmp_path / "approvals")} == {"used"}


def test_a_chat_reattaches_to_its_app_when_its_server_lost_the_attachment(model, tmp_path, monkeypatch):
    # a provider may restart the chat's MCP server between turns: the pinned app is attached again by itself
    monkeypatch.setenv("UIAGENT_SAFETY", "sandbox")
    monkeypatch.setenv("UIAGENT_APP_WINDOW", "^play - Fake$")
    monkeypatch.setenv("UIAGENT_APP_PROCESS", "fake.exe")

    class Fresh(AttachSession):
        pid = None

        def attach(self, window=None, pid=None, process=None, timeout=0.0):
            self.pid = 7
            return super().attach(window, pid, process, timeout)
    s = Fresh()
    OK = 'window "New Project" >> button "OK"'     # not marked dangerous: no Approval in a Sandbox
    err, out = tool(Server(s), "ui_act", action="click", target=OK)
    assert not err, out
    assert s.done == [("attach", "^play - Fake$", None, "fake.exe"), ("click", OK, None)]


def test_a_chat_pinned_to_the_playground_instance_attaches_only_to_it(model, monkeypatch):
    # an app whose title never names the playground (Excel): Studio pins the instance it started on it by pid
    monkeypatch.setenv("UIAGENT_APP_WINDOW", "Fake$")
    monkeypatch.setenv("UIAGENT_APP_PROCESS", "fake.exe")
    monkeypatch.setenv("UIAGENT_APP_PID", "4321")
    s = AttachSession()
    tool(Server(s), "ui_attach", pid=99)
    assert s.done[-1] == ("attach", "Fake$", 4321, "fake.exe")
    tool(Server(s), "ui_attach", launch="fake.exe")                         # no second instance either
    assert s.done[-1] == ("attach", "Fake$", 4321, "fake.exe")


def test_an_approved_action_refused_before_touching_the_app_keeps_its_approval(model, tmp_path, monkeypatch):
    # a refusal by input policy (this PC's cap, or a click with no way but the mouse) or a malformed selector presses
    # nothing: the agent's next try, without input, is still the action the user approved
    from uiagent import actions as A
    from uiagent.selector import SelectorError

    class Refusing(FakeSession):
        error = None

        def act(self, action, target, value, **kw):
            if self.error:
                raise self.error
            return super().act(action, target, value, **kw)
    s = Refusing()
    srv = Server(s)
    assert tool(srv, "ui_act", action="click", target=FINISH)[0]
    [req] = G.requests(tmp_path / "approvals")
    G.decide(tmp_path / "approvals", req["id"], True)
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "no-input")
    refusals = []
    try:
        A.check_cap("keyboard")
    except A.ActionError as e:
        refusals.append(e)
    try:
        A._need("no-input", "mouse", "a physical mouse click")
    except A.ActionError as e:
        refusals.append(e)
    refusals.append(SelectorError("unbalanced quote"))
    for s.error in refusals:
        assert tool(srv, "ui_act", action="click", target=FINISH)[0]
        assert G.requests(tmp_path / "approvals")[0]["status"] == "approved"
    s.error = None
    assert not tool(srv, "ui_act", action="click", target=FINISH)[0]
    assert G.requests(tmp_path / "approvals")[0]["status"] == "used"
