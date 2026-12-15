"""Practice: Capabilities verified in a Sandbox. Ticket 10."""
import json
from pathlib import Path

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


def test_capability_area_spelled_another_way_lands_in_the_cards_area(tmp_path):
    """Eclipse run (script-authoring ticket 02): cards said "Project Creation", Practice "Project creation"."""
    app = make_app()
    explore("fake", app, agent=StubAgent(), models=tmp_path, probe=False)
    practice("fake", app, StubAgent(propose=lambda g, c: {**good_cap(), "area": "projects"}), GOAL,
             sandbox=Sandbox(app), models=tmp_path)
    area = tmp_path.joinpath("fake", "areas", "projects.md").read_text(encoding="utf-8")
    assert "[create-project](../capabilities/create-project.json)" in area
    assert "New Project" in area                                           # the cards stayed on the page
    assert cap_file(tmp_path)["area"] == "Projects"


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


# ---- WorkspaceSandbox (ticket 13): restart the app on a fresh copy of a template workspace ----------

from uiagent.explore.practice import WorkspaceSandbox, make_sandbox   # noqa: E402


class Procs:
    """Fake process control: records stops and starts, hands out new pids."""

    def __init__(self, ws="", running=None):
        self.stopped, self.started, self.next = [], [], 500
        self.ws, self.running = ws, running or {}

    def exe_of(self, pid):
        return r"C:\tools\eclipse\eclipse.exe"

    def cmdline(self, pid):
        return self.running.get(pid, f"eclipse.exe -data {self.ws}")

    def stop(self, pid):
        self.stopped.append(pid)

    def start(self, argv):
        self.started.append(argv)
        self.next += 1
        return self.next


class Restartable:
    """Backend stub: a main window with a menu bar once attached."""

    def __init__(self, pid):
        self.pid, self.t = pid, 0.0

    def attach(self, pid):
        self.pid = pid

    def snapshot(self):
        return Node(role="app", children=[Node(role="window", name="Eclipse", hwnd=1)])

    def menu_items(self, w):
        return ["File > Exit"]

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_workspace_sandbox_restarts_the_app_on_a_fresh_copy_of_the_template(tmp_path):
    tpl, ws = tmp_path / "tpl", tmp_path / "sandbox" / "ws"
    (tpl / ".metadata").mkdir(parents=True)
    (tpl / ".metadata" / "prefs").write_text("welcome=closed")
    (ws / "Demo1").mkdir(parents=True)                       # left over from the last attempt
    b, procs = Restartable(42), Procs(ws=str(ws))
    sb = WorkspaceSandbox({"workspace": str(ws), "template": str(tpl),
                           "restart": ["${app_exe}", "-data", "${workspace}"], "settle": 0}, b, procs=procs)
    sb.reset()
    assert procs.stopped == [42]
    assert procs.started == [[r"C:\tools\eclipse\eclipse.exe", "-data", str(ws)]]
    assert b.pid == 501                                      # backend follows the restarted app
    assert not (ws / "Demo1").exists() and (ws / ".metadata" / "prefs").read_text() == "welcome=closed"
    sb.reset()
    assert procs.stopped == [42, 501]


def test_workspace_sandbox_refuses_a_workspace_that_is_not_a_scratch_folder(tmp_path):
    for bad in ("C:\\", str(Path.home())):
        with pytest.raises(PracticeRefused):
            WorkspaceSandbox({"workspace": bad, "restart": ["x"]}, Restartable(1), procs=Procs())


def test_make_sandbox_picks_the_workspace_sandbox_from_the_profile(tmp_path):
    spec = {"workspace": str(tmp_path / "ws"), "restart": ["x"]}
    assert isinstance(make_sandbox(spec, Restartable(1)), WorkspaceSandbox)


def test_workspace_sandbox_never_stops_an_app_running_on_another_workspace(tmp_path):
    ws = tmp_path / "sandbox" / "ws"
    procs = Procs(ws=str(ws), running={42: r"eclipse.exe -data C:\Users\me\work"})
    sb = WorkspaceSandbox({"workspace": str(ws), "restart": ["x"], "settle": 0}, Restartable(42), procs=procs)
    with pytest.raises(PracticeRefused, match="not running on the sandbox workspace"):
        sb.reset()
    assert procs.stopped == [] and procs.started == []


def test_practice_refuses_a_deny_listed_step_and_never_runs_it(tmp_path):
    app = make_app()
    app.menus["File > Delete Project..."] = "New Project"
    fired = []
    real = app.invoke_menu
    app.invoke_menu = lambda w, path: (fired.append(path), real(w, path))
    def deleting(goal=GOAL, context=None):
        cap = good_cap()
        cap["steps"][0] = {"do": "menu", "value": "File > Delete Project..."}
        return cap
    practice("fake", app, StubAgent(propose=deleting, fix=lambda c, f: deleting()), GOAL,
             sandbox=Sandbox(app), models=tmp_path, retries=1)
    cap = cap_file(tmp_path)
    assert cap["status"] != "verified" and "deny list" in cap["last_failure"]["error"]
    assert "File > Delete Project..." not in fired


class Ribbon(Restartable):
    """An app with no menu bar (Excel): its window is ready once the workbook shows a cell."""

    def __init__(self, pid, ready_after=2):
        super().__init__(pid)
        self.snaps, self.ready_after = 0, ready_after

    def snapshot(self):
        self.snaps += 1
        kids = [Node(role="dataitem", name="A1", aid="A1")] if self.snaps > self.ready_after else []
        return Node(role="app", children=[Node(role="window", name="Book1 - Excel", hwnd=1, children=kids)])

    def menu_items(self, w):
        return []


def test_workspace_sandbox_waits_for_the_profiles_ready_selector_on_an_app_without_a_menu_bar(tmp_path):
    ws = tmp_path / "sandbox" / "ws"
    b = Ribbon(42)
    sb = WorkspaceSandbox({"workspace": str(ws), "restart": ["excel.exe", "/x", "/p", "${workspace}"],
                           "ready": "#A1", "settle": 0, "wait": 60}, b, procs=Procs(ws=str(ws)))
    sb.reset()
    assert b.snaps == 3 and b.t < 60                          # waited until A1 showed, not for a menu bar


def test_the_agent_writing_a_capability_sees_what_screen_cards_say_does_not_work(tmp_path):
    from uiagent.explore import knowledge
    from uiagent.explore.appmodel import AppModel
    app = make_app()
    explore("fake", app, agent=StubAgent(), models=tmp_path, wait=0)
    knowledge.note_screen(AppModel("fake", tmp_path), "New Project",
                          constraints=["The Name box ignores set_value; type the name instead."])
    agent = StubAgent(propose=good_cap)
    practice("fake", app, agent, GOAL, sandbox=Sandbox(app), models=tmp_path)
    screens = agent.calls[0][1]["context"]["screens"]
    card = next(s for s in screens if s["title"] == "New Project")
    assert card["constraints"] == ["The Name box ignores set_value; type the name instead."]
