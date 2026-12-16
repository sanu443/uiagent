"""Projects through the Studio HTTP API with the fake app (scriptapp.py) and the fake provider.

Ticket 14: a Project (name + path, optionally the playground) is imported under an app; a Script made from a
Project's chat belongs to that Project and carries the Project path as a marked Parameter; a Project lists its own
Scripts plus the general ones already run on it ("Recently used here"); "Run on this Project" fills the Project path;
when the app has another Project open, Studio asks first, then opens the target through the App Model's open-Project
Capability, restarting only as a fallback with an unsaved-work warning.
"""
import json
from pathlib import Path

import pytest

from uiagent.script import AppNotRunning

from .fakeapp import btn, dialog, edit
from .fakeprovider import FakeProvider
from .scriptapp import make_app, projects
from .test_api_contract import question
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import Studio, answer
from .test_studio_params import TWO
from .test_studio_scripts import events

OPEN = 'window "Open Project"'
# The App Model's open-Project Capability (what Exploration verified): File > Open Project..., type the path, OK.
OPEN_CAP = {"name": "open_project", "title": "Open a project", "status": "verified", "opens_project": True,
            "params": {"path": {"example": "C:/work/demo", "project": True}},
            "steps": [{"do": "menu", "value": "File > Open Project..."},
                      {"do": "wait", "target": OPEN},
                      {"do": "set_value", "target": f'{OPEN} >> edit[label="Path"]', "value": "${path}"},
                      {"do": "click", "target": f'{OPEN} >> button "OK"'},
                      {"do": "wait", "target": OPEN, "state": "gone"}]}
# A general Script: the Project path is its marked Parameter.
GENERAL = dict(TWO, title="Create a project here", params=TWO["params"] + [
    {"name": "where", "label": "Project", "kind": "folder", "project": True, "group": "Project"}])


def opened(app, win, node, action, value):
    path = next(n.value for n in win.root.walk() if n.role == "edit")
    app.main.root.name = f"Fake - {path}"
    app.close(win)


def project_app(open_path=None):
    """The fake app with File > Open Project...; its main window title shows the open Project's path."""
    app = make_app()
    app.menus["File > Open Project..."] = "Open Project"
    app.dialogs["Open Project"] = dialog("Open Project", *edit("Path"), btn("OK"))
    app.rules[("Open Project", "OK")] = opened
    if open_path:
        app.main.root.name = f"Fake - {open_path}"
    return app


class PC:
    """The fake PC: one running app with a Project open (or none); restarting opens the given Project."""

    def __init__(self, open_path=None):
        self.app, self.restarts, self.launches = project_app(open_path), [], []

    def launch(self, app, command=None):
        """Start the app: with a start command (the App Model's profile says how), on the Project it names last."""
        self.launches.append(command)
        self.app = project_app(command[-1] if command else None)

    def attach(self, app, script):
        if self.app is None:
            raise AppNotRunning("not running")
        return self.app

    def restart(self, app, project):
        self.restarts.append(project["path"])
        self.app = project_app(project["path"])


class Proj(Studio):
    def __init__(self, fake, pc):
        self.pc = pc
        super().__init__(fake)

    def restart(self):
        super().restart()
        self.httpd.backend_factory = lambda app, script: self.pc.attach(app, script)
        self.httpd.app_restarter = lambda app, project: self.pc.restart(app, project)
        self.httpd.app_launcher = lambda app, command=None: self.pc.launch(app, command)


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Proj(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


def setup(studio, dirs, capability=True):  # noqa: F811
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    (Path(a["model_dir"]) / "index.md").write_text("# Fake\n")
    if capability:
        (Path(a["model_dir"]) / "capabilities").mkdir()
        (Path(a["model_dir"]) / "capabilities" / "open_project.json").write_text(json.dumps(OPEN_CAP))
    paths = {}
    for name in ("alpha", "beta"):
        paths[name] = dirs / "work" / name
        paths[name].mkdir(parents=True)
    alpha = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(paths["alpha"])})[1]
    beta = studio("POST", f"/api/apps/{a['id']}/projects", {"name": "Beta line", "path": str(paths["beta"])})[1]
    return a, alpha, beta


def test_projects_are_imported_and_list_their_own_scripts(studio, dirs):  # noqa: F811
    a, alpha, beta = setup(studio, dirs)
    assert (alpha["name"], alpha["path"], alpha["playground"]) == ("alpha", str(dirs / "work" / "alpha"), False)
    code, bad = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(dirs / "nowhere")})
    assert code == 400 and "nowhere" in bad["error"]
    listed = studio("GET", f"/api/apps/{a['id']}/projects")[1]["projects"]
    assert [p["name"] for p in listed] == ["alpha", "Beta line"]

    # "New script" on the Project alpha: the agent is told which Project, and its draft belongs to alpha
    studio.fake.turns = [answer(TWO)]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"project": alpha["id"]})[1]
    assert chat["project"] == alpha["id"]
    [made] = [e for e in studio.say(a["id"], chat["id"], "Make a project") if e["type"] == "script"]
    assert alpha["path"] in studio.fake.conversations[0].sent[0]
    got = studio("GET", f"/api/apps/{a['id']}/scripts/{made['id']}")[1]["script"]
    assert got["scope"] == "project" and got["project"] == alpha["id"]
    [marked] = [p for p in got["params"] if p.get("project")]
    assert (marked["kind"], marked["default"]) == ("folder", alpha["path"])

    general = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]
    scripts = {s["id"]: s for s in studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"]}
    assert (scripts[made["id"]]["project"], scripts[general["id"]]["project"]) == (alpha["id"], None)

    page = studio("GET", f"/api/apps/{a['id']}/projects/{alpha['id']}")[1]
    assert [s["id"] for s in page["scripts"]] == [made["id"]] and page["recent"] == []
    other = studio("GET", f"/api/apps/{a['id']}/projects/{beta['id']}")[1]
    assert other["scripts"] == [] and other["recent"] == []
    # a Project with Scripts can't be forgotten (they would be listed nowhere)
    assert studio("DELETE", f"/api/apps/{a['id']}/projects/{alpha['id']}")[0] == 400
    assert studio("DELETE", f"/api/apps/{a['id']}/projects/{beta['id']}")[0] == 200


def test_run_on_this_project_fills_the_project_path_and_shows_under_recently_used(studio, dirs):  # noqa: F811
    studio.pc.app = project_app(str(dirs / "work" / "alpha"))
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"

    form = studio("GET", f"{url}/form?project={alpha['id']}")[1]
    assert form["values"]["where"] == alpha["path"] and form["project"] == alpha["id"]
    pre = studio("POST", f"{url}/preview", {"project": alpha["id"], "values": {"name": "P1"}})[1]
    assert pre["ok"] and pre["values"]["where"] == alpha["path"]

    code, stream = studio("POST", f"{url}/run", {"project": alpha["id"], "values": {"name": "P1"}})
    assert code == 200 and events(stream)[-1]["ok"] and projects(studio.pc.app) == ["P1"]
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]
    assert rec["project"] == alpha["id"] and rec["values"]["where"] == alpha["path"]

    page = studio("GET", f"/api/apps/{a['id']}/projects/{alpha['id']}")[1]
    assert page["scripts"] == [] and [s["id"] for s in page["recent"]] == [sid]
    assert studio("GET", f"/api/apps/{a['id']}/projects/{beta['id']}")[1]["recent"] == []


def test_another_project_open_asks_first_then_opens_the_target_in_the_running_app(studio, dirs):  # noqa: F811
    studio.pc.app = project_app(str(dirs / "work" / "alpha"))
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"

    code, ask = studio("POST", f"{url}/run", {"project": beta["id"], "values": {"name": "P2"}})
    assert code == 409 and question(ask, "project_open")["project_open"] == {"open": alpha["path"], "target": beta["path"],
                                                   "can_open": True, "warning": ask["project_open"]["warning"]}
    assert studio.pc.app.log == [] and studio("GET", f"{url}/runs")[1]["runs"] == []     # nothing ran or recorded

    code, stream = studio("POST", f"{url}/run", {"project": beta["id"], "values": {"name": "P2"}, "switch": "open"})
    evs = events(stream)
    assert code == 200 and evs[-1]["ok"] and studio.pc.restarts == []
    assert studio.pc.app.log[0] == {"menu": "File > Open Project..."}                  # through the Capability
    assert studio.pc.app.main.root.name == f"Fake - {beta['path']}" and projects(studio.pc.app) == ["P2"]
    assert any(e["type"] == "status" and "Opened Beta line" in e["text"] for e in evs)


def test_without_an_open_project_capability_studio_restarts_only_after_the_unsaved_work_warning(studio, dirs):  # noqa: F811
    studio.pc.app = project_app(str(dirs / "work" / "alpha"))
    a, alpha, beta = setup(studio, dirs, capability=False)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"

    code, ask = studio("POST", f"{url}/run", {"project": beta["id"], "values": {"name": "P3"}})
    assert code == 409 and ask["project_open"]["can_open"] is False
    assert "unsaved" in ask["project_open"]["warning"] and "alpha" in ask["project_open"]["warning"]
    code, again = studio("POST", f"{url}/run", {"project": beta["id"], "values": {"name": "P3"}, "switch": "open"})
    assert code == 409 and studio.pc.restarts == []                                     # no silent restart

    code, stream = studio("POST", f"{url}/run", {"project": beta["id"], "values": {"name": "P3"}, "switch": "restart"})
    assert code == 200 and events(stream)[-1]["ok"] and studio.pc.restarts == [beta["path"]]
    assert projects(studio.pc.app) == ["P3"]


def test_the_same_project_open_runs_without_asking(studio, dirs):  # noqa: F811
    studio.pc.app = project_app(str(dirs / "work" / "alpha"))
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run",
                          {"project": alpha["id"], "values": {"name": "P4"}})
    assert code == 200 and events(stream)[-1]["ok"] and "File > Open Project..." not in studio.pc.app.fired()



def test_the_project_in_the_win32_caption_counts_when_the_uia_name_is_the_product(studio, dirs):  # noqa: F811
    # SWT (Eclipse) reports "Eclipse SDK" as the shell's UIA Name; only its Win32 caption names the workspace
    studio.pc.app = project_app()
    studio.pc.app.main.root.name = "Fake SDK"
    studio.pc.app.main.root.title = f"Fake - {dirs / 'work' / 'alpha'}"
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run",
                          {"project": alpha["id"], "values": {"name": "P4"}})
    assert code == 200 and events(stream)[-1]["ok"], stream


# ------------------------------------------------------------------------------ the target Project on a fresh start

def test_a_fresh_start_passes_the_project_path_when_the_app_model_says_how(studio, dirs):  # noqa: F811
    studio.pc.app = None                                             # the app isn't running
    a, alpha, beta = setup(studio, dirs, capability=False)
    (Path(a["model_dir"]) / "profile.json").write_text(json.dumps({"open_project": ["${app_exe}", "-data", "${project}"]}))
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run",
                          {"project": alpha["id"], "values": {"name": "P5"}})
    assert code == 200 and events(stream)[-1]["ok"], stream
    assert studio.pc.launches == [[r"C:\fake\fake.exe", "-data", alpha["path"]]]
    assert studio.pc.app.main.root.name == f"Fake - {alpha['path']}" and projects(studio.pc.app) == ["P5"]


def test_a_fresh_start_with_no_project_open_opens_the_target_through_the_capability(studio, dirs):  # noqa: F811
    studio.pc.app = None
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run",
                          {"project": alpha["id"], "values": {"name": "P6"}})
    evs = events(stream)
    assert code == 200 and evs[-1]["ok"] and studio.pc.launches == [None]
    assert studio.pc.app.log[0] == {"menu": "File > Open Project..."} and projects(studio.pc.app) == ["P6"]
    assert any(e["type"] == "status" and "Opened alpha" in e["text"] for e in evs)


def test_a_fresh_start_that_cannot_open_the_project_asks_and_runs_nothing(studio, dirs):  # noqa: F811
    studio.pc.app = None
    a, alpha, beta = setup(studio, dirs, capability=False)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    code, ask = studio("POST", f"{url}/run", {"project": alpha["id"], "values": {"name": "P7"}})
    assert code == 409 and "alpha" in ask["error"] and "open" in ask["error"]
    assert ask["project_open"]["open"] is None and ask["project_open"]["can_open"] is False
    assert projects(studio.pc.app) == [] and studio("GET", f"{url}/runs")[1]["runs"] == []
    # the user opened it by hand and says so: the run goes on
    code, stream = studio("POST", f"{url}/run", {"project": alpha["id"], "values": {"name": "P7"}, "switch": "here"})
    assert code == 200 and events(stream)[-1]["ok"] and projects(studio.pc.app) == ["P7"]


def test_a_path_typed_into_the_project_parameter_is_the_target(studio, dirs):  # noqa: F811
    studio.pc.app = project_app(str(dirs / "work" / "alpha"))
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    code, ask = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run",
                       {"values": {"name": "P8", "where": beta["path"]}})
    assert code == 409 and ask["project_open"]["open"] == alpha["path"]
    assert ask["project_open"]["target"] == beta["path"] and projects(studio.pc.app) == []


def test_an_unknown_project_open_is_asked_about_not_run_on(studio, dirs):  # noqa: F811
    (dirs / "work" / "gamma").mkdir(parents=True)
    studio.pc.app = project_app(str(dirs / "work" / "gamma"))         # not registered, not the target
    a, alpha, beta = setup(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    code, ask = studio("POST", f"{url}/run", {"project": alpha["id"], "values": {"name": "P9"}})
    assert code == 409 and ask["project_open"]["open"] is None and "another Project" in ask["error"]
    assert projects(studio.pc.app) == []

    # an unregistered target typed into the Parameter that the window shows: runs
    gamma = str(dirs / "work" / "gamma")
    code, stream = studio("POST", f"{url}/run", {"values": {"name": "P9", "where": gamma}})
    assert code == 200 and events(stream)[-1]["ok"] and projects(studio.pc.app) == ["P9"]


# ------------------------------------------------------------------------------ an app that never names its Project

class Untitled(PC):
    """An app whose window title names its document, never the Project folder (Excel: "Book1 - Excel"); each
    start is a new process (pid)."""

    def __init__(self):
        super().__init__()
        self.app, self.next_pid = None, 4000

    def launch(self, app, command=None):
        self.launches.append(command)
        self.app = project_app()
        self.app.main.root.name = "Book1 - Fake"
        self.next_pid += 1
        self.app.pid = self.next_pid


def untitled(studio, dirs, monkeypatch):  # noqa: F811
    from uiagent.studio import projects as PJ
    monkeypatch.setattr(PJ, "process_started", lambda pid: 100.0 + pid)     # every fake pid is a live process
    studio.pc = Untitled()
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    # its Projects are folders of documents: nothing to open, a new instance is the Project's (Excel: /x)
    (Path(a["model_dir"]) / "profile.json").write_text(json.dumps({"new_instance": ["${app_exe}", "/x"]}))
    (dirs / "play").mkdir()
    play = studio("POST", f"/api/apps/{a['id']}/projects", {"name": "Play", "path": str(dirs / "play"),
                                                            "playground": True})[1]
    return a, play


def test_the_instance_studio_started_on_the_playground_counts_as_showing_it(studio, dirs, monkeypatch):  # noqa: F811
    a, play = untitled(studio, dirs, monkeypatch)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}/run"
    code, stream = studio("POST", url, {"project": play["id"], "values": {"name": "T1"}})
    assert code == 200 and events(stream)[-1]["ok"], stream                 # Studio started it on the playground
    code, stream = studio("POST", url, {"project": play["id"], "values": {"name": "T2"}})
    assert code == 200 and events(stream)[-1]["ok"], stream                 # still that instance: no question
    assert studio.pc.launches == [[r"C:\fake\fake.exe", "/x"]]

    studio.pc.launch(a)                                                     # the user's own instance now
    code, ask = studio("POST", url, {"project": play["id"], "values": {"name": "T3"}})
    assert code == 409 and ask["project_open"]["unknown"]


def test_a_playground_chat_starts_the_app_on_it_and_is_pinned_to_that_instance(studio, dirs, monkeypatch):  # noqa: F811
    a, play = untitled(studio, dirs, monkeypatch)
    opened, factory = [], studio.httpd.conversation_factory
    studio.httpd.conversation_factory = lambda app, *rest: (opened.append(app), factory(app, *rest))[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": play["id"]})[1]
    studio.fake.turns = ["ok", "ok"]
    studio.say(a["id"], chat["id"], "try it end to end")
    assert studio.pc.launches == [[r"C:\fake\fake.exe", "/x"]]
    env = opened[-1]["mcp_env"]
    assert env["UIAGENT_SAFETY"] == "sandbox" and env["UIAGENT_APP_PID"] == str(studio.pc.app.pid)

    studio.pc.launch(a)                                                     # another instance (not Studio's)
    studio.say(a["id"], chat["id"], "go on")
    env = opened[-1]["mcp_env"]
    assert env["UIAGENT_SAFETY"] == "ask" and "UIAGENT_APP_PID" not in env


def test_a_chat_on_a_real_project_never_starts_the_app(studio, dirs, monkeypatch):  # noqa: F811
    a, play = untitled(studio, dirs, monkeypatch)
    (dirs / "real").mkdir()
    real = studio("POST", f"/api/apps/{a['id']}/projects", {"name": "Real", "path": str(dirs / "real")})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude", "project": real["id"]})[1]
    studio.fake.turns = ["ok"]
    studio.say(a["id"], chat["id"], "look")
    assert studio.pc.launches == []


def test_a_process_is_known_by_its_pid_and_start_time():
    import os
    from uiagent.studio.projects import process_started
    assert process_started(os.getpid()) == process_started(os.getpid()) is not None
    assert process_started(None) is None and process_started(0x7FFFFFF0) is None
