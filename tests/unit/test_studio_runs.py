"""Running Scripts from Studio, through the HTTP API with the fake app behind an injected start-or-attach.

Ticket 08: Run starts the app from its path when it isn't running and attaches when it is; the preview is the step
list with the values filled in (no LLM); a step the App Model marks dangerous needs a confirmation, and without it
nothing runs; runs are recorded on this PC and can be run again with their values. Ticket 09: the Run view lists
published Scripts only and runs their published revision.
"""
import json
from pathlib import Path

import pytest

from uiagent.script import AppNotRunning
from uiagent.studio import runs as R

from .fakeapp import btn, dialog
from .fakeprovider import FakeProvider
from .scriptapp import make_app, projects, ticked, typed
from .test_api_contract import question
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import Studio, answer
from .test_studio_params import TWO
from .test_studio_scripts import events

DEL = 'window "Delete Resources"'
DELETE = {
    "title": "Delete all projects", "group": "Projects",
    "params": [{"name": "disk", "label": "Also delete the files", "kind": "checkbox", "default": False}],
    "steps": [{"do": "menu", "value": "Edit > Delete..."},
              {"do": "wait", "target": DEL},
              {"do": "check", "target": f'{DEL} >> checkbox "Delete project contents on disk"', "value": "${disk}"},
              {"do": "click", "target": f'{DEL} >> button "OK"'},
              {"do": "wait", "target": DEL, "state": "gone"}],
}


class PC:
    """The fake PC: the app is running or not; starting it from its path brings it up."""

    def __init__(self, running=True):
        self.running, self.started, self.apps = running, [], []

    def attach(self, app, script):
        if not self.running:
            raise AppNotRunning("the app is not running: no window 'Main'")
        if not self.apps:
            self.apps.append(make_app())
        return self.apps[-1]

    def launch(self, app):
        self.started.append(app["exe"])
        self.running = True


class Run(Studio):
    def __init__(self, fake, pc):
        self.pc = pc
        super().__init__(fake)

    def restart(self):
        super().restart()
        self.httpd.backend_factory, self.httpd.app_launcher = self.pc.attach, self.pc.launch


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Run(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


def app_with(studio, *scripts):
    """An app whose App Model marks the Delete Resources dialog dangerous, with these Scripts saved."""
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "process": "fake.exe"})[1]
    root = Path(a["model_dir"])
    (root / "graph.json").write_text(json.dumps({"states": {
        "delete-resources": {"title": "Delete Resources", "status": "described"}}}))
    (root / "knowledge.json").write_text(json.dumps({"cards": {"delete-resources": {
        "purpose": "Confirms deleting projects",
        "danger": ["OK deletes the selected projects", "Delete project contents on disk removes their files"]}}}))
    ids = [studio("POST", f"/api/apps/{a['id']}/scripts", {"script": s})[1]["id"] for s in scripts]
    return a, ids


def run(studio, a, sid, body):
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run", body)
    assert code == 200, stream
    return events(stream)


# ------------------------------------------------------------------------------------------- ticket 08

def test_run_starts_the_app_from_its_path_when_it_is_not_running_and_attaches_when_it_is(studio):
    a, [sid] = app_with(studio, TWO)
    studio.pc.running = False
    evs = run(studio, a, sid, {"values": {"name": "Alpha"}})
    assert studio.pc.started == [r"C:\fake\fake.exe"] and evs[0] == {"type": "status", "text": "Started Fake"}
    assert evs[-1]["ok"] is True and projects(studio.pc.apps[-1]) == ["Alpha"]
    evs = run(studio, a, sid, {"values": {"name": "Beta"}})                   # now running: attach only
    assert studio.pc.started == [r"C:\fake\fake.exe"] and evs[0]["type"] == "start"
    assert projects(studio.pc.apps[-1]) == ["Alpha", "Beta"]


def test_an_app_still_coming_up_is_waited_for_when_attaching_fails_with_another_error(studio):
    """Excel, just started, made the first attach fail with a COM error ("An event was unable to invoke any of the
    subscribers") instead of "not running": Studio waits for it as for an app that isn't up yet (ticket 02)."""
    a, [sid] = app_with(studio, TWO)
    studio.pc.running = False
    attach, fails = studio.pc.attach, []

    def flaky(app, script):
        if studio.pc.running and not fails:
            fails.append(1)
            raise OSError(-2147220991, "An event was unable to invoke any of the subscribers")
        return attach(app, script)
    studio.httpd.backend_factory = flaky
    evs = run(studio, a, sid, {"values": {"name": "Alpha"}})
    assert fails and evs[-1]["ok"] is True and projects(studio.pc.apps[-1]) == ["Alpha"]


@pytest.mark.parametrize("state, looks, starts", [("not running", 2, 1), ("coming up", 3, 0), ("ending", 4, 1)])
def test_an_app_that_is_not_running_is_started_at_once_and_one_coming_up_is_waited_for(monkeypatch, state, looks, starts):
    """The attach waits up to 10 s for a window; that wait used to come before every start (2026-12-17: 10.7 s to open
    Notepad). Only an app that already runs and has no window yet is waited for (a second copy must not be started), and
    not one that is ending."""
    seen, started = [], []

    def attach(app, script):
        seen.append(script["app"]["timeout"])
        if started or (state == "coming up" and len(seen) == 3):
            return "backend"
        raise AppNotRunning("no window")
    monkeypatch.setattr(R.B, "coming_up", lambda a: state == "coming up" or state == "ending" and len(seen) < 3)
    got = R.start_or_attach({"exe": "x.exe"}, {"app": {"process": "x.exe"}}, attach, started.append, sleep=lambda s: None)
    assert got == ("backend", bool(starts)) and len(started) == starts and seen == [0] * looks


def test_an_app_is_coming_up_when_it_has_a_window_here_or_a_process_without_any_window(monkeypatch):
    B, app = R.B, {"exe": r"C:\x\pad.exe", "process": "pad.exe"}

    def pc(windows, processes):
        monkeypatch.setattr(B, "windows", lambda: [{"desktop": d, "pid": p, "process": "pad.exe", "title": "t"}
                                                   for d, p in windows])
        monkeypatch.setattr(B, "processes", lambda: [(p, 1, "Pad.exe") for p in processes] + [(99, 1, "other.exe")])
        return B.coming_up(app)
    assert pc([], []) is False
    assert pc([(B.here(), 5)], [5]) is True
    assert pc([], [5]) is True                                  # started, no window yet
    assert pc([("another desktop", 5)], [5]) is False           # the user's own copy elsewhere: nothing to wait for


def test_the_preview_is_the_step_list_with_the_values_filled_in_and_calls_no_llm(studio):
    a, [sid] = app_with(studio, TWO)
    code, pre = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/preview",
                       {"values": {"name": "Alpha", "template": "Library"}})
    assert code == 200 and pre["ok"] is True and pre["danger"] == []
    assert [s["text"] for s in pre["steps"]] == [
        "Choose File > New Project...", "Wait for New Project", "Type Alpha into Name", "Type Library into Template",
        "Click Finish", "Wait for New Project to close", "Check that Alpha exists"]
    assert studio.fake.conversations == [] and studio.pc.apps == []         # no LLM, nothing ran


def test_a_dangerous_step_needs_confirmation_and_declining_runs_nothing(studio):
    a, [made, sid] = app_with(studio, TWO, DELETE)
    run(studio, a, made, {"values": {"name": "Keep"}})
    pre = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/preview", {"values": {"disk": True}})[1]
    assert [(d["index"], d["text"]) for d in pre["danger"]] == [
        (2, "Tick Delete project contents on disk"), (3, "Click OK")]
    assert "removes their files" in pre["danger"][0]["why"] and pre["steps"][3]["danger"]
    fired = list(studio.pc.apps[-1].fired())
    code, r = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run", {"values": {"disk": True}})
    assert code == 409 and len(question(r, "danger")["danger"]) == 2                        # declined (not confirmed): nothing runs
    assert studio.pc.apps[-1].fired() == fired and projects(studio.pc.apps[-1]) == ["Keep"]
    assert studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/runs")[1]["runs"] == []
    evs = run(studio, a, sid, {"values": {"disk": True}, "confirm": True})
    assert evs[-1]["ok"] is True and projects(studio.pc.apps[-1]) == []
    assert ticked(studio.pc.apps[-1]) == ["Delete project contents on disk"]


def test_a_dangerous_step_is_found_when_its_window_is_named_with_a_wildcard(studio):
    wild = json.loads(json.dumps(DELETE).replace("Delete Resources", "Delete Res*"))
    a, [sid] = app_with(studio, wild)
    pre = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/preview", {"values": {"disk": True}})[1]
    assert [d["index"] for d in pre["danger"]] == [2, 3]


def test_runs_are_recorded_listed_on_request_and_run_again_with_their_values(studio):
    a, [sid] = app_with(studio, TWO)
    base = f"/api/apps/{a['id']}/scripts/{sid}"
    run(studio, a, sid, {"values": {"name": "Alpha", "template": "Library"}})
    studio.pc.apps[-1].dialogs["New Project"] = dialog("New Project", btn("Finish"))     # the app changed
    evs = run(studio, a, sid, {"values": {"name": "Beta"}})
    assert evs[-1]["ok"] is False
    assert "runs" not in studio("GET", base)[1]                         # the Script page doesn't carry them
    runs = studio("GET", f"{base}/runs")[1]["runs"]
    assert [(r["ok"], r["values"]["name"], r["failed_step"]) for r in runs] == [(False, "Beta", 2),
                                                                             (True, "Alpha", None)]
    assert runs[0]["id"] == evs[-1]["run"] and "steps" not in runs[0]
    failed = studio("GET", f"{base}/runs/{runs[0]['id']}")[1]
    assert [s["ok"] for s in failed["steps"]] == [True, True, False]
    assert 'edit[label="Name"]' in failed["steps"][2]["expected"] and failed["steps"][2]["found"]

    studio.pc.apps.clear()
    old = studio("GET", f"{base}/runs/{runs[1]['id']}")[1]
    run(studio, a, sid, {"values": old["values"]})                      # "Run again with these values"
    assert typed(studio.pc.apps[-1]) == {"Name": "Alpha", "Template": "Library"}
    assert studio("GET", f"{base}/runs")[1]["runs"][0]["values"] == old["values"]
    assert studio("GET", f"{base}/runs/nope")[0] == 404


# ------------------------------------------------------------------------------------------- ticket 09

def test_drafts_never_appear_in_the_run_view_and_operators_run_the_published_revision(studio):
    a, [sid, draft] = app_with(studio, TWO, dict(TWO, title="Work in progress"))
    base = f"/api/apps/{a['id']}"
    assert studio("GET", f"{base}/published")[1]["scripts"] == []
    studio("POST", f"{base}/scripts/{sid}/publish", {})
    studio("POST", f"{base}/scripts/{sid}", {"script": dict(TWO, title="Newer draft", steps=TWO["steps"][:2])})
    listed = studio("GET", f"{base}/published")[1]["scripts"]
    assert [(s["id"], s["title"], s["published"]) for s in listed] == [(sid, "Newer draft", 1)]
    assert studio("GET", f"{base}/scripts/{draft}/form?published=1")[0] == 404
    code, r = studio("POST", f"{base}/scripts/{draft}/run", {"published": True})
    assert code == 404 and studio.pc.apps == []

    form = studio("GET", f"{base}/scripts/{sid}/form?published=1")[1]
    assert (form["title"], form["revision"]) == ("Create a project", 1)      # the published revision, not the draft
    pre = studio("POST", f"{base}/scripts/{sid}/preview", {"published": True, "values": {"name": "Op"}})[1]
    assert len(pre["steps"]) == 7


def test_an_operator_picks_a_script_sets_values_runs_it_and_sees_the_result(studio):
    a, [sid] = app_with(studio, TWO)
    base = f"/api/apps/{a['id']}"
    studio("POST", f"{base}/scripts/{sid}/publish", {})
    [pick] = studio("GET", f"{base}/published")[1]["scripts"]
    form = studio("GET", f"{base}/scripts/{pick['id']}/form?published=1")[1]
    values = {**form["values"], "name": "Operated", "template": form["params"][1]["options"][1]}
    assert studio("POST", f"{base}/scripts/{sid}/preview", {"published": True, "values": values})[1]["ok"]
    evs = run(studio, a, sid, {"published": True, "values": values})
    assert evs[-1]["ok"] is True and projects(studio.pc.apps[-1]) == ["Operated"]
    [rec] = studio("GET", f"{base}/scripts/{sid}/runs")[1]["runs"]
    assert (rec["ok"], rec["published"], rec["revision"]) == (True, True, 1)


def test_an_app_whose_executable_is_a_uri_is_opened_by_the_shell_and_names_no_process(studio, monkeypatch):
    """Windows Settings starts only through `ms-settings:`; its exe run directly opens no window."""
    from uiagent.studio import runs as R
    from uiagent.studio import store as S
    opened, popen = [], []
    monkeypatch.setattr(S.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(R.subprocess, "Popen", lambda *a, **k: popen.append(a))
    a = studio("POST", "/api/apps", {"name": "Windows Settings", "exe": "ms-settings:display", "window": "^Settings$"})[1]
    assert a["process"] == ""
    R.launch(a)
    assert opened == ["ms-settings:display"] and popen == []
    assert not S.is_uri(r"C:\Windows\ImmersiveControlPanel\SystemSettings.exe") and S.is_uri('"ms-settings:"')
    with pytest.raises(RuntimeError):            # a missing program path still fails as before
        R.launch({"exe": r"C:\nope\missing.exe"})


def test_a_file_dialog_is_not_opened_where_nobody_sees_it(studio, monkeypatch):
    from uiagent import background as B
    from uiagent.studio import store as S
    monkeypatch.setattr(B, "here", B.name)
    monkeypatch.setattr(S.subprocess, "run", lambda *a, **k: pytest.fail("a dialog on the hidden desktop"))
    code, err = studio("POST", "/api/pick", {"kind": "file"})
    assert code == 400 and "type the path" in err["error"]


def test_on_the_hidden_desktop_a_run_starts_the_app_with_its_own_settings(tmp_path, monkeypatch):
    """The engine's own start of an app that is not running (a run, a Test run) uses the profile's own-settings
    command line on the hidden desktop: never the user's settings when the profile says how to avoid them (ticket 12)."""
    from uiagent import background as BG
    from uiagent.studio import runs as RR
    (tmp_path / "profile.json").write_text(json.dumps({"new_instance": ["${app_exe}", "-settingsDir=${own_settings}"]}),
                                           encoding="utf-8")
    a = {"id": "npp", "name": "Npp", "exe": r"C:\npp\npp.exe", "model_dir": str(tmp_path)}
    seen = []
    monkeypatch.setattr(BG, "hidden", lambda: True)
    monkeypatch.setattr(BG, "check_open", lambda app, new_instance=False: None)
    monkeypatch.setattr(BG, "save", lambda: None)
    monkeypatch.setattr(RR, "launch", lambda app, command=None: seen.append(command))
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(tmp_path / "studio"))
    RR.open_app(a)
    assert seen[0][0] == r"C:\npp\npp.exe" and "-settingsDir=" in seen[0][1]
    RR.open_app(a, ["x.exe", "--project", "p"])                 # a Project's start command stays as it is
    assert seen[1] == ["x.exe", "--project", "p"]
