"""The Operator's commands on real apps, through a real engine on the hidden desktop (UIAGENT_BACKGROUND=1;
`UIAGENT_EXE`: the built exe). Studio's data is a temp folder; Notepad++ and Eclipse are skipped when the user has them
open. What is shared with test_background.py (the watch on the foreground window and the cursor) comes from there."""
import json
import shutil

import pytest

from uiagent import background as B

from .conftest import DEMO, ROOT
from .test_background import DESKTOP, Watch, cli, hidden, need_closed, npp_session, pytestmark  # noqa: F401

APPS = ROOT / "workspace" / "apps"
NPP = "notepad-plus-plus"


def js(*args, ok=0, desktop=DESKTOP):
    return json.loads(cli(*args, "--json", ok=ok, desktop=desktop))


@pytest.fixture
def studio(hidden, tmp_path, monkeypatch):  # noqa: F811
    """`studio(name)` makes that empty data folder the current one. Every engine started is stopped."""
    used = []

    def use(name):
        used.append(name)
        for var, sub in (("UIAGENT_STUDIO_DIR", "studio"), ("UIAGENT_DOCS_ROOT", "docs"), ("UIAGENT_MODEL_DIR", "models")):
            (tmp_path / name / sub).mkdir(parents=True, exist_ok=True)
            monkeypatch.setenv(var, str(tmp_path / name / sub))
        monkeypatch.setenv("UIAGENT_STUDIO_PORT", "0")
        monkeypatch.delenv("UIAGENT_STUDIO_URL", raising=False)
    use("author")
    yield use
    for name in dict.fromkeys(used):
        use(name)
        js("engine", "stop", "--force")


def register(app, folder):
    """The workspace's app with `folder` (its copy, with profile.json) as its App Model; returns app.json."""
    rec = json.loads((APPS / app / "app.json").read_text(encoding="utf-8"))
    js("app", "add", app, "--exe", rec["exe"], "--process", rec["process"], "--window", rec["window"],
       "--model-dir", str(folder))
    return rec


def published(app, script):
    sid = js("script", "save", app, str(APPS / app / "scripts" / script / "script.json"))["script"]["id"]
    js("script", "publish", app, sid)
    return sid


@pytest.fixture
def notepad(tmp_path):
    """A workspace whose Notepad++ is a second instance with its own settings folder (`--new-instance` starts it), never
    the user's normal session, which stays exactly as it was."""
    need_closed("notepad++.exe")
    before = npp_session()
    shutil.copytree(APPS / NPP, tmp_path / "apps" / NPP)
    (tmp_path / "settings").mkdir()
    (tmp_path / "apps" / NPP / "profile.json").write_text(json.dumps({"new_instance": [
        "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={tmp_path / 'settings'}"]}), encoding="utf-8")
    yield tmp_path
    assert npp_session() == before


def test_the_whole_operator_flow_on_notepad_plus_plus_unseen(notepad, studio, tmp_path):
    app, zipped = NPP, tmp_path / "x.zip"
    with Watch() as seen:
        assert js("engine", "start", "--background")["desktop"] == DESKTOP
        rec = register(app, notepad / "apps" / NPP)
        sid = published(app, "new-tab")
        assert [s["id"] for s in js("operator", "list", app)["scripts"]] == [sid]
        js("params", "create", app, sid, "Mine", "--scope", "operator", "--param", "text=From a Parameter file")
        assert "Type From a Parameter file" in cli("operator", "preview", app, sid, "--set", "operator/mine")
        out = cli("operator", "run", app, sid, "--set", "operator/mine", "--background", "--new-instance")
        assert "PASSED" in out and "still running in the background: notepad++.exe" in out
        assert "Started notepad" in out
        out = cli("operator", "run", app, sid, "--param", "text=Overridden", "--background")     # attaches now
        assert "PASSED" in out and "Started" not in out and "Type Overridden" in out
        runs = js("operator", "history", app, sid)["runs"]
        assert [r["values"]["text"] for r in runs] == ["Overridden", "From a Parameter file"]
        assert "Type Overridden" in cli("operator", "history", app, sid, runs[0]["id"])
        js("operator", "export", app, sid, "--out", str(zipped))

        studio("clean")                                 # its first command starts its engine, in the background
        assert js("engine", "start", "--background")["started"]
        assert js("operator", "import", str(zipped), ok=2)["answer"] == "--app-path"
        new = js("operator", "import", str(zipped), "--app-path", rec["exe"])["imported"]
        # in the copy that is still open: this Studio has no profile.json to start one with
        assert "PASSED" in cli("operator", "run", new["app"], new["script"], "--background")
        assert "closed notepad++.exe" in cli("background", "close")
    seen.check("notepad++.exe")


def test_an_app_open_elsewhere_stops_the_run_and_a_second_instance_answers(notepad, studio, tmp_path):
    """The open copy is on a second hidden desktop, which the rule treats as it does the user's."""
    other = DESKTOP + "-other"
    app = NPP
    try:
        assert "::done PASSED" in cli("test", f"{app}/new-tab", "--workspace", str(notepad), "--start", "--background",
                                      "--new-instance", "--log", str(tmp_path / "o.jsonl"), desktop=other)
        js("engine", "start", "--background")
        register(app, notepad / "apps" / NPP)
        sid = published(app, "new-tab")
        asked = js("operator", "run", app, sid, "--background", ok=2)
        assert asked["answer"] == "--background --new-instance" and "already open" in asked["question"]
        assert [w for w in B.windows() if w["desktop"] == DESKTOP and w["process"].lower() == "notepad++.exe"] == []
        assert js("operator", "history", app, sid)["runs"] == []
        assert js("operator", "run", app, sid, "--background", "--new-instance")["done"]["ok"]
        cli("background", "close")
        assert any(w["desktop"] == other and w["process"].lower() == "notepad++.exe" for w in B.windows())
    finally:
        cli("background", "close", "--force", desktop=other)


def test_an_eclipse_script_unseen(studio, tmp_path):
    need_closed("eclipse.exe")
    with Watch() as seen:
        js("engine", "start", "--background")
        register("eclipse", shutil.copytree(APPS / "eclipse", tmp_path / "eclipse"))
        sid = published("eclipse", "new-project-wizard")
        assert "PASSED" in cli("operator", "run", "eclipse", sid, "--background")
        assert "closed eclipse.exe" in cli("background", "close")
    seen.check("eclipse.exe")


def test_what_a_python_script_leaves_open_in_the_background_is_known(studio, tmp_path):
    f = tmp_path / "open_demo.py"
    f.write_text('# uiagent-script: {"title": "Open the demo", "group": "Demo", "params": {"title": "op demo"}}\n'
                 "import subprocess, time\nfrom uiagent import background as B, script\n"
                 'p = script.params({"title": "op demo"})\nwith script.step("open it"):\n'
                 f"    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "
                 f"{str(DEMO)!r}, '-Title', p['title']])\n"
                 "    while not any(w['title'] == p['title'] and w['desktop'] == B.here() for w in B.windows()):\n"
                 "        time.sleep(0.2)\n", encoding="utf-8")
    js("engine", "start", "--background")
    js("app", "add", "demo", "--exe", str(tmp_path / "demo.exe"))
    path = js("python", "save", "demo", str(f))["script"]["path"]
    out = cli("python", "run", "demo", path, "--param", "title=op demo 2", "--background")
    assert "PASSED" in out and "still running in the background: powershell.exe" in out and "op demo 2" in out
    cli("background", "close", "--force")
    assert not any(w["title"] == "op demo 2" for w in B.windows())
