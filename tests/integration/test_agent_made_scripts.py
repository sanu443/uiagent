"""The four Scripts a Claude chat made for ticket 09 (`.scratch/headless-parity/runs/09/scripts/`), each run twice from a
fresh app start with no LLM, on the hidden desktop, while foreground and cursor are watched (UIAGENT_BACKGROUND=1;
`UIAGENT_EXE`: the built exe). The Eclipse ones need the Sandbox template workspace (profiles/eclipse.json)."""
import json
import os
import shutil
from pathlib import Path

import pytest

from .conftest import ROOT
from .test_background import Watch, cli, hidden, need_closed, notepad, pytestmark  # noqa: F401
from .test_operator import APPS, NPP, js, register, studio  # noqa: F401

MADE = ROOT / ".scratch" / "headless-parity" / "runs" / "09" / "scripts"
TEMPLATE = Path(os.path.expandvars(r"%LOCALAPPDATA%\uiagent\sandbox\eclipse-template"))


def published(app, script, project, tmp_path):
    """Save and publish it as a Script of `project`: the one it was made on was this PC's of that day."""
    rec = json.loads((MADE / script / "script.json").read_text(encoding="utf-8"))
    pid = js("project", "import", app, str(project), "--playground")["project"]["id"]
    for p in rec["params"]:
        if p.get("project"):
            p["default"] = str(project)
    f = tmp_path / "made.json"
    f.write_text(json.dumps({**rec, "project": pid}), encoding="utf-8")
    sid = js("script", "save", app, str(f))["script"]["id"]
    js("script", "publish", app, sid)
    return sid


def test_the_notepad_plus_plus_scripts(notepad, studio, tmp_path):
    play = tmp_path / "play"
    play.mkdir()
    with Watch() as seen:
        js("engine", "start", "--background")
        register(NPP, notepad / "apps" / NPP)
        for script, other in (
                ("new-tab-type-text-close-without-saving", ["text=Second run, 42"]),
                ("replace-all-in-a-new-tab-then-discard-it",
                 ["text=red car, blue car, old cart", "find=car", "replace=bus", "result=red bus, blue bus, old bust"])):
            sid = published(NPP, script, play, tmp_path)
            for values in ([], other):
                args = [x for v in values for x in ("--param", v)]
                out = cli("operator", "run", NPP, sid, *args, "--background", "--new-instance", "--confirm")   # it discards text
                assert "PASSED" in out and "Started" in out
                assert "closed notepad++.exe" in cli("background", "close")
    seen.check("notepad++.exe")
    assert list(play.iterdir()) == []


@pytest.mark.skipif(not TEMPLATE.exists(), reason=f"needs the Sandbox template {TEMPLATE}")
def test_the_eclipse_scripts(studio, tmp_path):
    need_closed("eclipse.exe")
    ws = tmp_path / "ws"
    with Watch() as seen:
        js("engine", "start", "--background")
        register("eclipse", shutil.copytree(APPS / "eclipse", tmp_path / "eclipse"))
        shutil.copytree(TEMPLATE, ws)
        for script, other, made in (
                ("create-a-project-with-a-saved-text-file-project-", ["project=T09Second", "file=second.txt", "note=Second run, 42"],
                 [("T09Demo/note.txt", "Written by uiagent"), ("T09Second/second.txt", "Second run, 42")]),
                ("check-workspace-text-file-encoding-is-utf-8", [], [(None, None)] * 2)):
            sid = published("eclipse", script, ws, tmp_path)
            for values, (file, text) in zip(([], other), made):
                shutil.rmtree(ws)
                shutil.copytree(TEMPLATE, ws)
                args = [x for v in values for x in ("--param", v)]
                out = cli("operator", "run", "eclipse", sid, *args, "--background")
                assert "PASSED" in out and "Started" in out
                assert "closed eclipse.exe" in cli("background", "close")
                if file:
                    assert (ws / file).read_text(encoding="utf-8").strip() == text
                else:
                    assert {d.name for d in ws.iterdir()} <= {d.name for d in TEMPLATE.iterdir()} | {".metadata"}
    seen.check("eclipse.exe")
