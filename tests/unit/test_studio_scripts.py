"""Scripts as step lists (ADR 0003), driven through the Studio HTTP API with the fake app behind the Backend.

Ticket 03: save a Script, run it with values, receive ok/fail step events; the generated Python, run from a
terminal, gives the same step results.
"""
import json
import os
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from .scriptapp import make_app, projects
from .test_studio import call, dirs  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parents[2]
WIZ = 'window "New Project"'
CREATE = {
    "title": "Create a project", "group": "Projects",
    "app": {"window": "Main", "process": "fake.exe"},
    "params": [{"name": "name", "label": "Project name", "default": "Demo"}],
    "steps": [{"do": "menu", "value": "File > New Project..."},
              {"do": "wait", "target": WIZ},
              {"do": "set_value", "target": f'{WIZ} >> edit[label="Name"]', "value": "${name}"},
              {"do": "click", "target": f'{WIZ} >> button "Finish"'},
              {"do": "wait", "target": WIZ, "state": "gone"}],
    "postcondition": [{"target": 'treeitem "${name}"', "state": "exists"}],
}


@pytest.fixture
def studio(dirs):  # noqa: F811
    """Studio on a free port whose Backend is the fake app; yields (base url, the fake apps it handed out)."""
    from uiagent.studio.server import Handler
    handed = []

    def factory(app, script):
        handed.append(make_app())
        return handed[-1]

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.backend_factory = factory
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", handed
    httpd.shutdown()


def events(stream: str) -> list:
    return [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]


def results(evs: list) -> list:
    """What a user sees of each step, without timings."""
    return [{k: e.get(k) for k in ("index", "text", "ok", "expected", "found")} for e in evs if e["type"] == "step"]


def new_app(base):
    return call(base, "POST", "/api/apps", {"name": "Fake"})[1]


def test_saved_script_runs_with_values_and_creates_the_project(studio):
    base, handed = studio
    a = new_app(base)
    code, s = call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": CREATE})
    assert code == 200 and s["id"] == "create-a-project"
    code, stream = call(base, "POST", f"/api/apps/{a['id']}/scripts/{s['id']}/run", {"values": {"name": "Alpha"}})
    assert code == 200
    evs = events(stream)
    assert [(r["ok"], r["text"]) for r in results(evs)] == [
        (True, "Choose File > New Project..."), (True, "Wait for New Project"),
        (True, "Type Alpha into Name"), (True, "Click Finish"), (True, "Wait for New Project to close"),
        (True, "Check that Alpha exists")]
    assert evs[-1]["type"] == "done" and evs[-1]["ok"] is True
    assert projects(handed[0]) == ["Alpha"] and handed[0].open_names() == ["Main"]


def test_a_failing_step_stops_the_run_and_says_what_was_expected_and_found(studio):
    base, handed = studio
    a = new_app(base)
    broken = dict(CREATE, steps=CREATE["steps"][:3] + [{"do": "click", "target": f'{WIZ} >> button "Apply"'}]
                  + CREATE["steps"][3:])
    s = call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": broken})[1]
    evs = events(call(base, "POST", f"/api/apps/{a['id']}/scripts/{s['id']}/run", {"values": {"name": "Beta"}})[1])
    *passed, fail = results(evs)
    assert [r["ok"] for r in passed] == [True, True, True]
    assert fail["ok"] is False and fail["text"] == "Click Apply" and fail["index"] == 3
    assert 'button "Apply"' in fail["expected"]
    assert "not found" in fail["found"] and "New Project" in fail["found"]   # the windows open at that moment
    assert evs[-1] == {**evs[-1], "type": "done", "ok": False, "failed_step": 3}
    assert projects(handed[0]) == [] and "Finish" not in handed[0].fired()   # nothing after the failure ran


def test_a_postcondition_that_does_not_hold_fails_the_last_step(studio):
    base, handed = studio
    a = new_app(base)
    wrong = dict(CREATE, postcondition=[{"target": 'treeitem "${name}"', "state": "gone"}])
    s = call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": wrong})[1]
    evs = events(call(base, "POST", f"/api/apps/{a['id']}/scripts/{s['id']}/run", {"values": {"name": "Gamma"}})[1])
    last = results(evs)[-1]
    assert (last["ok"], last["text"], last["found"]) == (False, "Check that Gamma is gone", "it is still there")
    assert last["expected"] == 'treeitem "Gamma" gone' and evs[-1]["ok"] is False


@pytest.mark.parametrize("postcondition_state", ["exists", "gone"])
def test_generated_python_run_from_a_terminal_gives_the_same_step_results(studio, tmp_path, postcondition_state):
    base, _ = studio
    a = new_app(base)
    script = dict(CREATE, postcondition=[{"target": 'treeitem "${name}"', "state": postcondition_state}])
    s = call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": script})[1]
    in_studio = results(events(call(base, "POST", f"/api/apps/{a['id']}/scripts/{s['id']}/run",
                                    {"values": {"name": "Delta"}})[1]))
    code, r = call(base, "GET", f"/api/apps/{a['id']}/scripts/{s['id']}/code")
    assert code == 200 and "import" in r["code"]
    f = tmp_path / "create_a_project.py"
    f.write_text(r["code"], encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(ROOT), UIAGENT_SCRIPT_BACKEND="tests.unit.scriptapp:backend")
    p = subprocess.run([sys.executable, str(f), "--param", "name=Delta", "--json"], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    from_terminal = results([json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")])
    assert from_terminal == in_studio and len(in_studio) == 6
    assert p.returncode == (0 if postcondition_state == "exists" else 1), p.stderr


def test_generated_python_names_the_app_it_attaches_to(studio):
    # "Show code" is what the Author copies to run from a terminal: without the app's window/process it can't attach
    base, _ = studio
    a = call(base, "POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "window": "^play - Fake"})[1]
    agents = {k: v for k, v in CREATE.items() if k != "app"}         # what an agent hands over: no app block
    s = call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": agents})[1]
    code = call(base, "GET", f"/api/apps/{a['id']}/scripts/{s['id']}/code")[1]["code"]
    ns = {}
    exec(code.replace('if __name__ == "__main__":', "if False:"), ns)
    assert ns["SCRIPT"]["app"] == {"window": "^play - Fake", "process": "fake.exe"}


def test_script_page_data_validation_parameter_file_and_guards(studio):
    base, handed = studio
    a = new_app(base)
    url = f"/api/apps/{a['id']}/scripts"
    code, r = call(base, "POST", url, {"script": dict(CREATE, steps=[{"do": "fly", "target": "x"}])})
    assert code == 400 and "do" in r["error"]
    code, r = call(base, "POST", url, {"script": dict(CREATE, postcondition=[{"target": 'treeitem "${nmae}"'}])})
    assert code == 400 and "${nmae}" in r["error"]
    s = call(base, "POST", url, {"script": CREATE})[1]
    again = call(base, "POST", url, {"script": CREATE})[1]
    assert again["id"] == "create-a-project-2"                      # a new Script never overwrites another

    code, got = call(base, "GET", f"{url}/{s['id']}")
    assert code == 200 and got["steps_text"][2] == "Type {name} into Name" and got["values"] == {"name": "Demo"}
    code, got = call(base, "POST", f"{url}/{s['id']}/values", {"values": {"name": "Saved", "junk": 1}})
    assert code == 400 and "junk" in got["error"]                   # a Parameter file's rule (http-api 07): nothing saved
    code, got = call(base, "POST", f"{url}/{s['id']}/values", {"values": {"name": "Saved"}})
    assert got["values"] == {"name": "Saved"}
    renamed = call(base, "POST", f"{url}/{s['id']}", {"script": dict(CREATE, title="Make a project")})[1]
    assert renamed["id"] == s["id"] and renamed["script"]["title"] == "Make a project"

    evs = events(call(base, "POST", f"{url}/{s['id']}/run", {})[1])
    assert evs[0]["type"] == "start" and evs[0]["values"] == {"name": "Saved"} and evs[-1]["ok"]
    assert projects(handed[-1]) == ["Saved"]                        # the Parameter file's value was typed

    listed = call(base, "GET", url)[1]["scripts"]
    assert {(x["kind"], x.get("id"), x["title"]) for x in listed} == {
        ("steps", "create-a-project", "Make a project"), ("steps", "create-a-project-2", "Create a project")}
    assert call(base, "POST", f"{url}/{s['id']}/run", {}, {"X-Studio": ""})[0] == 403
    assert call(base, "GET", f"{url}/..%5C..%5Cstudio")[0] in (400, 404)
    assert call(base, "GET", f"{url}/nope")[0] == 404
    assert call(base, "DELETE", f"{url}/{s['id']}")[0] == 200
    assert [x["id"] for x in call(base, "GET", url)[1]["scripts"]] == ["create-a-project-2"]


def test_a_script_checks_what_an_agent_can_check_selected_and_expanded():
    """`ui_verify` knows these states, so an agent that tried a step with them writes them into its Script."""
    from uiagent import script as SC
    from uiagent.model import Node

    from .fakeapp import FakeApp, main_window

    def ended(target, state):
        app = FakeApp(main=main_window(("tree", "Projects", {})))
        tree = next(n for n in app.main.root.walk() if n.role == "tree")
        tree.add(Node(role="treeitem", name="Demo", selected=True, expand="expanded"))
        tree.add(Node(role="treeitem", name="Other", selected=False, expand="collapsed"))
        script = {"title": "t", "steps": [{"do": "expect", "target": target, "state": state, "timeout": 0}]}
        return [e for e in SC.run(script, {}, app) if e["type"] == "step"][-1]
    for target, state in (('treeitem "Demo"', "selected"), ('treeitem "Demo"', "expanded"), ('treeitem "Other"', "collapsed")):
        assert ended(target, state)["ok"], (target, state)
    assert ended('treeitem "Other"', "selected")["found"] == "it is not selected"
    assert ended('treeitem "Demo"', "collapsed")["found"] == "it is expanded"
