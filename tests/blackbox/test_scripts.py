"""Group "Scripts": the engine runs a Script file as `test` or `run-script` would (`POST /api/runs`) while the Witness (the
engine's tree watch) watches the app, so a run is judged by what the app showed and by the files on disk, not by the
Script's own "passed". Notepad++ and Eclipse, started in the Box's background (`start`, `new_instance`,
`background`) with their own settings or workspace. As AGENT_MANUAL.md promises (API REFERENCE, "Script files"): the run's
`code` is `test`'s exit code, 0 passed, 1 a step failed; the app open on another desktop is the 409 `already_open` and
nothing runs; `POST /api/report` gives a log's report. The Scripts are in tests/blackbox/scripts/; the witness checks in
checks.py."""
import json
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

from .box import NOTEPAD_PP, find
from .checks import eclipse_new_project, eclipse_project_on_disk, eclipse_state, npp_new_tab_with_text, settled, user_files

SCRIPTS = Path(__file__).resolve().parent / "scripts"
NPP = "notepad-plus-plus"


@pytest.fixture
def untouched():
    """The user's own Notepad++ settings and Eclipse workspaces are the same after the test as before."""
    before = user_files()
    yield
    assert user_files() == before, "the user's Notepad++ settings or Eclipse workspaces changed"


@dataclass
class Ran:
    code: int
    out: str        # the lines `test` printed, but its `::step` lines, which are the `step` events
    steps: list     # the `step` events: {index, ok, seconds, name}
    log: Path
    result: dict


def run_test(box, app, script, params=None, ok=0, new_instance=True):
    """`test APP/SCRIPT` of the Box's workspace run by the engine (`POST /api/runs`: start, new_instance, background), with
    a log in the Box; asserts its exit code `ok`. `new_instance=False`: in the copy already open on the Box's desktop."""
    log = box.logs / f"{script}-{uuid.uuid4().hex[:4]}.jsonl"
    ran = box.api.run_file("test", f"{app}/{script}", start=True, new_instance=new_instance, background=True, log=str(log),
                           params=params or {})
    out = "\n".join(e["text"] for e in ran.of("line"))
    assert ran.done["code"] == ok, f"code {ran.done['code']}, wanted {ok}:\n{out}"
    return Ran(ran.done["code"], out, ran.of("step"), log, ran.operation["result"])


def npp_with(box, *scripts):
    box.notepad_pp_app()
    for s in scripts:
        box.add_script(NPP, s, SCRIPTS / NPP / s / "script.json")


def npp_witness(box):
    return box.witness(process="notepad++.exe", wait=120, name="npp")


@pytest.mark.parametrize("text", ["Hello from the first run", "a second text, 42"])
def test_notepad_pp_new_tab_then_text(box, untouched, text):
    npp_with(box, "new-tab")
    with npp_witness(box) as w:
        r = run_test(box, NPP, "new-tab", {"text": text})
        assert "::done PASSED" in r.out and r.steps and all(e["ok"] for e in r.steps)
        npp_new_tab_with_text(w, text)


def test_eclipse_new_project_in_its_workspace_and_again_in_the_same_eclipse(box, untouched):
    """Two runs, one Eclipse: the first starts it, the second works in the open one. The Script's postcondition for the
    next run: it leaves the UI as it found it but for the project (the same windows, no dialog, the same tabs)."""
    ws = box.eclipse_app()
    box.add_script("eclipse", "new-project", SCRIPTS / "eclipse" / "new-project" / "script.json")
    left = []
    for prefix in ("BbAlpha", "BbBeta"):
        name = f"{prefix}{uuid.uuid4().hex[:4]}"
        with box.witness(process="eclipse.exe", wait=300, name=prefix) as w:
            r = run_test(box, "eclipse", "new-project", {"name": name}, new_instance=not left)
            assert "::done PASSED" in r.out and r.steps and all(e["ok"] for e in r.steps)
            eclipse_new_project(w, ws, name)
        eclipse_project_on_disk(ws, name)
        left.append((settled(box, eclipse_state, process="eclipse.exe"), [x["pid"] for x in box.background()]))
    assert left[0] == left[1], "the second run left another UI, or another Eclipse"
    assert "Project Explorer" in left[0][0]["tabs"] and "Welcome" not in left[0][0]["tabs"], left[0]


@pytest.mark.parametrize("script, step", [("wrong-selector", "Type x7 (wrong selector)"),
                                          ("wrong-value", "Check the text (deliberately wrong)")])
def test_a_broken_script_fails_at_that_step(box, script, step):
    npp_with(box, script)
    r = run_test(box, NPP, script, {"text": "x7"}, ok=1)
    fails = [i for i, e in enumerate(r.steps) if not e["ok"]]
    assert len(fails) == 1 and r.steps[fails[0]]["name"].endswith(step), r.steps
    assert fails[0] == len(r.steps) - 1, f"a step ran after the failed one: {r.steps}"
    lines = r.out.splitlines()
    assert [x.split(" ", 1)[0] for x in lines if x.startswith(("::expected ", "::found "))] == ["::expected", "::found"], r.out
    assert any(x.startswith("::done FAILED") for x in lines)
    report = r.out[r.out.index("# Failure report"):]
    assert step in report and step in r.result["report"]
    again = box.api.post("/api/report", {"log": str(r.log)})     # the report from the log alone names it too
    assert step in again["report"] and again["log"] == str(r.log)


def test_a_script_clicks_a_text_that_only_the_app_knows_is_clickable(box):
    """The demo's start page: "Open ..." is a Label with a click handler, "Recent projects" one without (AGENT_MANUAL.md,
    SCRIPTS, "A text that can be clicked"). The witness sees what the first click did; the second one fails its step."""
    demo = box.demo(options="-StartPage")
    folder = box.workspace / "apps" / "demo"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "app.json").write_text(json.dumps({
        "id": "demo", "name": "Demo", "exe": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
        "process": "powershell.exe", "window": demo.window}), encoding="utf-8")
    for name, target in (("open", "text#openProject"), ("caption", "text#recent")):
        box.add_script("demo", name, {"title": name, "app": {"window": demo.window, "process": "powershell.exe"},
                                      "steps": [{"do": "click", "target": target, "timeout": 3}]})
    with box.witness(pid=demo.pid, name="demo") as w:
        r = run_test(box, "demo", "open", new_instance=False)
        assert "::done PASSED" in r.out
        w.until(lambda x: find(x, id="status")[0]["name"] == "Opened 1", seconds=20)
        step = next(json.loads(x) for x in r.log.read_text(encoding="utf-8").splitlines() if '"script.step"' in x)
        assert step["method"] == "message:click", step
        r = run_test(box, "demo", "caption", ok=1, new_instance=False)
        assert "nothing changed within 3 s" in r.out and "::done FAILED" in r.out, r.out
    assert [x["pid"] for x in box.background()] == [demo.pid]


def test_a_script_that_passes_but_does_something_else_is_caught(box):
    """The group's test that must fail: the Script types the text into the first tab instead of a new one. It passes its
    own checks; the witness, asked whether a new tab got the text, says no."""
    npp_with(box, "first-tab")
    with npp_witness(box) as w:
        r = run_test(box, NPP, "first-tab", {"text": "typed elsewhere"})
        assert "::done PASSED" in r.out
        with pytest.raises(AssertionError, match="never saw: a new tab 'new 2'"):
            npp_new_tab_with_text(w, "typed elsewhere", seconds=5)


def test_an_app_open_on_another_desktop_is_a_question(box):
    npp = box.notepad_pp()                                  # open on the Box's hidden desktop
    box.add_script(NPP, "new-tab", SCRIPTS / NPP / "new-tab" / "script.json")
    other = box.engine(env=box.env(UIAGENT_DESKTOP=f"{box.desktop}-other", UIAGENT_STUDIO_DIR=box.dir / "other" / "studio"))
    asked = other.post("/api/runs", {"command": "test", "target": f"{NPP}/new-tab", "start": True, "background": True,
                                     "params": {"text": "x"}, "wait": False}, ok=409)
    assert asked["asks"] == "already_open" and asked["answer_with"] == "new_instance", asked
    assert "is already open" in asked["error"] and "use_open" in asked["error"] and "new_instance" in asked["error"]
    started = other.get("/api/background")
    for x in started["apps"]:                               # (closed by the Box if the rule broke)
        box.own(x["pid"])
    assert started["desktop"] == f"{box.desktop}-other" and started["apps"] == []
    other.post("/api/engine/stop", {"force": True})
    assert [x["pid"] for x in box.background()] == [npp.pid]


def test_an_exported_script_runs_from_its_zip(box):
    """Made, published and exported through the API; the zip then run by the engine as `run-script` would
    (`POST /api/runs`), in the Notepad++ already open on the Box's hidden desktop."""
    api = box.api
    app = box.add_app("Notepad++", NOTEPAD_PP, process="notepad++.exe", window=r" - Notepad\+\+")
    sid = api.post(f"/api/apps/{app}/scripts", {"script": json.loads((SCRIPTS / NPP / "new-tab" / "script.json")
                                                                        .read_text(encoding="utf-8"))})["id"]
    api.post(f"/api/apps/{app}/scripts/{sid}/publish", {})
    zip_file = box.dir / "new-tab.zip"
    zip_file.write_bytes(api.get(f"/api/apps/{app}/scripts/{sid}/export", raw=True))
    npp = box.notepad_pp()
    with box.witness(process="notepad++.exe", pid=npp.pid, name="zip") as w:
        ran = api.run_file("run-script", zip_file, params={"text": "from the zip"}, background=True)
        assert ran.done["code"] == 0 and ran.operation["result"]["ok"], ran.events
        assert all(e["ok"] for e in ran.of("step")) and ran.of("step"), ran.events
        npp_new_tab_with_text(w, "from the zip")
    assert [x["pid"] for x in box.background()] == [npp.pid]               # it used the open copy, started nothing
