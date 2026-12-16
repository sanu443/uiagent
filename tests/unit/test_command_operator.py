"""`uiagent operator ...` (published Scripts: preview, run, history, export, import) against Studio's HTTP API, on the
fake Script app (uiagent/commands/operator.py)."""
import json
import time

import pytest

from uiagent import background as B
from uiagent import commands

from .commandline import Cli
from .fakeapp import btn, dialog
from .fakeprovider import FakeProvider
from .scriptapp import projects, typed
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_exchange import APP, pcs  # noqa: F401 - fixture
from .test_studio_params import MORE, TWO
from .test_studio_projects import GENERAL, Proj
from .test_studio_projects import PC as ProjectPC
from .test_studio_projects import setup as two_projects
from .test_studio_runs import DELETE, PC, Run, app_with


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Run(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


def published(studio, *scripts):
    """(app id, Script id...) of published Scripts."""
    a, ids = app_with(studio, *scripts)
    for sid in ids:
        assert studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/publish", {})[0] == 200
    return (a["id"], *ids)


# ------------------------------------------------------------------------------------------- what there is

def test_only_published_scripts_are_listed(cli, studio):
    a, [sid, _] = app_with(studio, TWO, dict(TWO, title="Work in progress"))
    code, out, _ = cli("operator", "list", a["id"])
    assert code == 0 and "no published Scripts" in out
    studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/publish", {})
    assert [s["id"] for s in cli.json("operator", "list", a["id"])[1]["scripts"]] == [sid]
    code, out, _ = cli("operator", "list", a["id"])
    assert sid in out and "Create a project" in out and "Work in progress" not in out


def test_show_prints_the_parameter_form_and_the_parameter_files(cli, studio):
    a, sid = published(studio, MORE)
    cli("params", "create", a, sid, "Mine", "--scope", "operator", "--param", "name=Me")
    code, out, _ = cli("operator", "show", a, sid)
    assert code == 0 and "operator/mine" in out
    [template] = [x for x in out.splitlines() if x.strip().startswith("template ")]
    assert "choice" in template and "Empty, Library" in template
    [where] = [x for x in out.splitlines() if x.strip().startswith("where ")]
    assert "folder" in where and "required" not in where
    code, data = cli.json("operator", "show", a, sid, "--set", "operator/mine")
    assert code == 0 and data["form"]["values"]["name"] == "Me" and len(data["form"]["params"]) == 5


def test_an_unpublished_script_says_how_to_run_the_draft(cli, studio):
    a, [sid] = app_with(studio, TWO)
    for command in ("show", "preview", "run"):
        code, data = cli.json("operator", command, a["id"], sid)
        assert code == 1 and "not published" in data["error"] and "--draft" in data["error"]
    assert studio.pc.apps == []
    assert cli("operator", "run", a["id"], sid, "--draft")[0] == 0
    code, data = cli.json("operator", "run", a["id"], "nope")
    assert code == 1 and "nope" in data["error"] and "--draft" not in data["error"]


# ------------------------------------------------------------------------------------------- preview and run

def test_the_preview_fills_in_the_values_and_runs_nothing(cli, studio):
    a, sid = published(studio, TWO)
    cli("params", "create", a, sid, "Mine", "--scope", "operator", "--param", "name=Alpha", "--param", "template=Library")
    code, out, _ = cli("operator", "preview", a, sid, "--set", "operator/mine", "--param", "name=Beta")
    assert code == 0 and "Type Beta into Name" in out and "Type Library into Template" in out
    assert studio.pc.apps == []


def test_a_run_takes_a_parameter_file_and_single_overrides_and_prints_each_step(cli, studio, tmp_path):
    a, sid = published(studio, TWO)
    cli("params", "create", a, sid, "Mine", "--scope", "operator", "--param", "name=Alpha", "--param", "template=Library")
    studio.pc.running = False
    code, out, _ = cli("operator", "run", a, sid, "--set", "operator/mine", "--param", "name=Beta")
    assert code == 0 and typed(studio.pc.apps[-1]) == {"Name": "Beta", "Template": "Library"}
    lines = out.splitlines()
    assert "Started Fake" in lines[0] and "PASSED" in lines[-1]
    assert [x for x in lines if "Type Beta into Name" in x and x.startswith("ok")]
    f = tmp_path / "values.json"
    f.write_text(json.dumps({"name": "Gamma", "template": "Library"}))
    code, data = cli.json("operator", "run", a, sid, "--params-file", str(f), "--param", "template=Empty")
    assert code == 0 and typed(studio.pc.apps[-1])["Template"] == "Empty"
    assert "Gamma" in projects(studio.pc.apps[-1])
    assert len(data["steps"]) == 7 and data["done"]["ok"] and data["done"]["run"]


def test_each_step_is_printed_before_the_next_one_runs(cli, studio, monkeypatch):
    a, sid = published(studio, TWO)
    said, say, attach, in_time = [], commands.Context.say, studio.pc.attach, []
    monkeypatch.setattr(commands.Context, "say", lambda ctx, *p: (said.append(" ".join(map(str, p))), say(ctx, *p)))

    def watched(app, script):
        app = attach(app, script)
        act = app.act

        def first_wait_for_the_menu_step(*args, **kw):
            end = time.time() + 5
            while not any("New Project..." in s for s in said) and time.time() < end:
                time.sleep(0.01)
            in_time.append(any("New Project..." in s for s in said))
            return act(*args, **kw)
        app.act = first_wait_for_the_menu_step
        return app
    studio.httpd.backend_factory = watched
    assert cli("operator", "run", a, sid)[0] == 0 and in_time and all(in_time)


def test_the_engine_is_not_stopped_under_a_run_or_a_chat_turn(cli, studio):
    a, sid = published(studio, TWO)
    attach, stops = studio.pc.attach, []

    def stop():
        stops.append(studio("POST", "/api/engine/stop", {}))

    def during(app, script):
        stop()
        return attach(app, script)
    studio.httpd.backend_factory = during
    assert cli("operator", "run", a, sid)[0] == 0
    chat = studio("POST", f"/api/apps/{a}/chats", {"provider": "claude"})[1]
    studio.fake.turns.append([stop, {"type": "text", "text": "Done."}])
    studio.say(a, chat["id"], "hi")
    (code, run), (code2, turn) = stops[0], stops[-1]
    assert (code, code2) == (409, 409) and run["busy"] == ["a run of Create a project"]
    assert turn["busy"] == ["a chat turn"] and "a chat turn" in turn["error"]
    assert cli.json("engine", "status")[1]["busy"] == []


def test_invalid_values_stop_the_run_and_name_the_field(cli, studio, tmp_path):
    a, sid = published(studio, MORE)
    for command in ("preview", "run"):
        code, data = cli.json("operator", command, a, sid, "--param", "name=", "--param", "template=Huge")
        assert code == 1 and set(data["errors"]) == {"name", "template"}
        assert "name: " in data["error"] and "Empty, Library" in data["error"]
    for args, said in ((("--param", "nmae=1"), "nmae"), (("--param", "sample=maybe"), "sample"),
                       (("--set", "operator/none"), "operator/none"),
                       (("--params-file", str(tmp_path / "no.json")), "no.json")):
        code, data = cli.json("operator", "run", a, sid, *args)
        assert code == 1 and said in data["error"]
    assert studio.pc.apps == [] and cli.json("operator", "history", a, sid)[1]["runs"] == []


def test_dangerous_steps_need_confirm(cli, studio):
    a, sid = published(studio, DELETE)
    code, out, _ = cli("operator", "preview", a, sid, "--param", "disk=true")
    assert code == 0 and "--confirm" in out and "removes their files" in out
    code, _, err = cli("operator", "run", a, sid, "--param", "disk=true")
    assert code == 2 and "--confirm" in err and "Click OK" in err and studio.pc.apps == []
    assert cli.json("operator", "run", a, sid)[1]["answer"] == "--confirm"
    assert cli("operator", "run", a, sid, "--param", "disk=true", "--confirm")[0] == 0


# ------------------------------------------------------------------------------------------- history

def test_the_history_lists_runs_and_shows_one_with_its_steps(cli, studio):
    a, sid = published(studio, TWO)
    assert "no runs" in cli("operator", "history", a, sid)[1]
    cli("operator", "run", a, sid, "--param", "name=Alpha", "--param", "template=Library")
    studio.pc.apps[-1].dialogs["New Project"] = dialog("New Project", btn("Finish"))     # the app changed
    code, out, err = cli("operator", "run", a, sid, "--param", "name=Beta")
    assert code == 1 and "expected" in out and "step 3" in out + err
    runs = cli.json("operator", "history", a, sid)[1]["runs"]
    assert [(r["ok"], r["values"]["name"]) for r in runs] == [(False, "Beta"), (True, "Alpha")]
    out = cli("operator", "history", a, sid)[1].splitlines()
    assert runs[0]["id"] in out[0] and "failed at step 3" in out[0] and "passed" in out[1]
    code, out, _ = cli("operator", "history", a, sid, runs[0]["id"])
    assert code == 0 and "name = Beta" in out and "Type Beta into Name" in out and "found" in out
    assert cli("operator", "history", a, sid, "nope")[0] == 1
    studio.pc.apps.clear()                                              # "Run again with these values"
    assert cli("operator", "run", a, sid, "--again", runs[1]["id"], "--param", "template=Empty")[0] == 0
    assert typed(studio.pc.apps[-1]) == {"Name": "Alpha", "Template": "Empty"}


# ------------------------------------------------------------------------------------------- Projects

@pytest.mark.parametrize("capability", [True, False])
def test_another_open_project_stops_the_run_and_names_the_switch(dirs, capsys, capability):  # noqa: F811
    studio = Proj(FakeProvider(), ProjectPC())
    try:
        cli = Cli(studio.base, capsys)
        a, alpha, beta = two_projects(studio, dirs, capability)
        studio.pc.app.main.root.name = f"Fake - {alpha['path']}"
        sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
        go = ("operator", "run", a["id"], sid, "--draft", "--project", beta["id"])
        assert beta["path"] in cli.json("operator", "preview", *go[2:])[1]["preview"]["values"]["where"]
        code, data = cli.json(*go)
        answer = "--switch open" if capability else "--switch restart"
        assert code == 2 and data["answer"] == answer and alpha["path"] in data["question"]
        assert ("unsaved work" in data["question"]) is not capability
        assert projects(studio.pc.app) == [] and studio.pc.restarts == []
        assert cli.json("operator", "history", a["id"], sid)[1]["runs"] == []
        assert cli(*go, *answer.split())[0] == 0
        assert projects(studio.pc.app) == ["Demo"] and beta["path"] in studio.pc.app.main.root.name
    finally:
        studio.httpd.shutdown()


# ------------------------------------------------------------------------------------------- export and import

def on(pc, capsys):
    """The command line of one of the two PCs."""
    def cli(*args):
        pc.use()
        return Cli(pc.base, capsys).json(*args)
    return cli


def test_an_exported_script_imports_into_a_clean_studio_and_runs_there(pcs, capsys, tmp_path):  # noqa: F811
    author, here = (on(pc, capsys) for pc in pcs)
    exe = tmp_path / "fake.exe"
    exe.write_bytes(b"")
    a = pcs[0]("POST", "/api/apps", APP)[1]["id"]
    sid = pcs[0]("POST", f"/api/apps/{a}/scripts", {"script": TWO})[1]["id"]
    author("params", "create", a, sid, "Library one", "--param", "name=Lib1", "--param", "template=Library", "--default")
    pcs[0]("POST", f"/api/apps/{a}/scripts/{sid}/publish", {})
    f = tmp_path / "x.zip"
    code, data = author("operator", "export", a, sid, "--out", str(f))
    assert code == 0 and data["file"] == str(f)
    before = f.read_bytes()
    code, data = author("operator", "export", a, sid, "--out", str(f), "--revision", "draft")
    assert code == 2 and data["answer"] == "--overwrite" and f.read_bytes() == before

    code, data = here("operator", "import", str(f))
    assert code == 2 and data["answer"] == "--app-path" and "fake.exe" in data["question"]
    code, data = here("operator", "import", str(f), "--app-path", str(exe))
    new = data["imported"]
    assert code == 0 and new["published"]
    assert [s["id"] for s in here("operator", "list", new["app"])[1]["scripts"]] == [new["script"]]
    assert here("operator", "run", new["app"], new["script"])[0] == 0
    assert projects(pcs[1].handed[-1]) == ["Lib1"]                          # the Author's default Parameter file came along


def test_what_cannot_be_imported_or_exported_is_said(cli, studio, tmp_path):
    f = tmp_path / "bad.zip"
    f.write_bytes(b"no zip")
    assert "not a Script export" in cli.json("operator", "import", str(f))[1]["error"]
    code, data = cli.json("operator", "import", str(tmp_path / "none.zip"))
    assert code == 1 and "none.zip" in data["error"]
    a, sid = published(studio, TWO)
    code, data = cli.json("operator", "export", a, sid, "--revision", "99", "--out", str(tmp_path / "x.zip"))
    assert code == 1 and "99" in data["error"] and not (tmp_path / "x.zip").exists()


# ------------------------------------------------------------------------------------------- in the background

@pytest.fixture
def hidden(studio, monkeypatch):
    """This engine is on the hidden desktop; `opened`: the apps it was told to start there; `windows`: all desktops'."""
    class Hidden:
        opened, windows = [], []
    h = Hidden()
    h.opened, h.windows = [], []
    monkeypatch.setattr(B, "here", B.name)
    monkeypatch.setattr(B, "windows", lambda: h.windows)
    monkeypatch.setattr(B, "started", lambda: [{"pid": 7, "process": "fake.exe", "windows": []}] if h.opened else [])

    def start_there(app, new_instance=False, command=None):
        B.check_open(app, new_instance)
        h.opened.append(new_instance)
        studio.pc.running = True
    monkeypatch.setattr(B, "start", start_there)
    studio.httpd.engine = {"desktop": B.name()}
    studio.httpd.app_launcher = None
    studio.pc.running = False
    return h


def test_a_background_run_starts_the_app_there_and_says_what_stays_open(cli, studio, hidden):
    a, sid = published(studio, TWO)
    code, out, _ = cli("operator", "run", a, sid, "--background")
    assert code == 0 and "PASSED" in out and hidden.opened == [False]
    assert "fake.exe (pid 7)" in out and "uiagent background close" in out
    assert cli.json("operator", "run", a, sid, "--background")[1]["still_open"][0]["pid"] == 7
    studio.pc.apps[-1].dialogs.clear()                                  # a failed run says it too
    code, data = cli.json("operator", "run", a, sid, "--background")
    assert code == 1 and data["still_open"][0]["pid"] == 7 and data["steps"]


def test_an_app_open_on_the_users_desktop_is_a_question_and_nothing_is_started(cli, studio, hidden):
    a, sid = published(studio, TWO)
    hidden.windows.append({"desktop": "Default", "hwnd": 1, "pid": 5, "process": "fake.exe", "title": "Main",
                           "visible": True, "enabled": True})
    code, data = cli.json("operator", "run", a, sid, "--background")
    assert code == 2 and data["answer"] == "--background --new-instance" and "already open on your desktop" in data["question"]
    assert hidden.opened == [] and cli.json("operator", "history", a, sid)[1]["runs"] == []
    assert cli("operator", "run", a, sid, "--background", "--new-instance")[0] == 0 and hidden.opened == [True]


def test_a_run_on_a_hidden_engine_says_what_stays_open_without_the_flag_too(cli, studio, hidden):
    a, sid = published(studio, TWO)
    code, out, _ = cli("operator", "run", a, sid)
    assert code == 0 and "fake.exe (pid 7)" in out and "uiagent background close" in out


def test_a_test_run_in_the_background_asks_and_says_what_stays_open(cli, studio, hidden):
    a, sid = published(studio, TWO)
    hidden.windows.append({"desktop": "Default", "hwnd": 1, "pid": 5, "process": "fake.exe", "title": "Main",
                           "visible": True, "enabled": True})
    code, data = cli.json("script", "test-run", a, sid, "--real", "--background")
    assert code == 2 and data["answer"] == "--background --new-instance" and hidden.opened == []
    code, data = cli.json("script", "test-run", a, sid, "--real", "--background", "--new-instance")
    assert code == 0 and hidden.opened == [True] and data["still_open"][0]["pid"] == 7


def test_switching_by_a_restart_asks_when_the_user_has_the_app_open(dirs, capsys, monkeypatch):  # noqa: F811
    studio = Proj(FakeProvider(), ProjectPC())
    try:
        cli = Cli(studio.base, capsys)
        a, alpha, beta = two_projects(studio, dirs, capability=False)
        studio.pc.app.main.root.name = f"Fake - {alpha['path']}"
        sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
        windows = [{"desktop": d, "hwnd": pid, "pid": pid, "process": "fake.exe", "title": "Main", "visible": True,
                    "enabled": True} for d, pid in (("uiagent", 7), ("Default", 5))]
        monkeypatch.delenv("UIAGENT_DESKTOP", raising=False)
        monkeypatch.setattr(B, "here", B.name)
        monkeypatch.setattr(B, "windows", lambda: list(windows))
        monkeypatch.setattr(B, "started", lambda: [])
        monkeypatch.setattr(B, "close_here", lambda app: windows.pop(0))
        monkeypatch.setattr("uiagent.studio.runs.launch", lambda app, command=None: studio.pc.launch(app, command))
        studio.httpd.engine = {"desktop": B.name()}
        studio.httpd.app_restarter = None
        go = ("operator", "run", a["id"], sid, "--draft", "--project", beta["id"], "--background", "--switch", "restart")
        code, data = cli.json(*go)
        assert code == 2 and "--new-instance" in data["answer"] and "your desktop" in data["question"]
        assert len(windows) == 2 and studio.pc.launches == []
        assert cli(*go, "--new-instance")[0] == 0
        assert projects(studio.pc.app) == ["Demo"] and len(windows) == 1
    finally:
        studio.httpd.shutdown()


def test_background_refuses_an_engine_on_the_users_desktop(cli, studio):
    a, sid = published(studio, TWO)
    studio.httpd.engine = {"desktop": "Default"}
    code, data = cli.json("operator", "run", a, sid, "--background")
    assert code == 1 and "engine stop" in data["error"] and studio.pc.apps == []
    assert "--background" in cli("operator", "run", a, sid, "--new-instance")[2]


# ------------------------------------------------------------------ an engine on the user's desktop (ticket 18)

@pytest.mark.parametrize("command", [("operator", "run"), ("script", "test-run")])
def test_on_the_users_desktop_a_run_never_goes_into_the_users_copy_unasked(cli, studio, monkeypatch, command):
    a, sid = published(studio, TWO)
    monkeypatch.delenv("UIAGENT_DESKTOP", raising=False)
    monkeypatch.setattr(B, "here", lambda: "Default")
    monkeypatch.setattr(B, "windows", lambda: [{"desktop": "Default", "hwnd": 1, "pid": 5, "process": "fake.exe",
                                                "title": "Main", "visible": True, "enabled": True}])
    real = ["--real"] if command[0] == "script" else []
    code, data = cli.json(*command, a, sid, *real)
    assert code == 2 and data["answer"] == "--use-open" and data["user_desktop"] is True
    assert "open on your desktop" in data["question"] and "--background" in data["question"]
    assert studio.pc.apps == [] and cli.json("operator", "history", a, sid)[1]["runs"] == []
    assert cli(*command, a, sid, *real, "--use-open")[0] == 0 and studio.pc.apps
    assert "--background" in cli(*command, a, sid, *real, "--use-open", "--background")[2]
