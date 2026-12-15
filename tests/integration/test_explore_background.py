"""A Survey on the hidden desktop, through the commands (UIAGENT_BACKGROUND=1): Notepad++ is started there by an engine
on that desktop, the foreground window is never its, a running job is cancelled from another command. Notepad++ gets
its own settings folder (`-settingsDir`), because a Survey types into its dialogs: the user's settings, tabs and
notes are never touched. Skipped while Notepad++ is open: that copy is the user's."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from uiagent import background as B

from .conftest import ROOT
from .test_background import DESKTOP, Watch, cli, hidden, need_closed, npp_session, npp_settings, pytestmark  # noqa: F401

NPP = Path(r"C:\Program Files\Notepad++\notepad++.exe")


@pytest.fixture
def engine(tmp_path, hidden, monkeypatch):  # noqa: F811
    """A Studio engine on the hidden desktop, on a data folder of its own; the commands find it by that folder."""
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("UIAGENT_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("UIAGENT_DOCS_ROOT", str(tmp_path / "docs"))
    monkeypatch.setenv("UIAGENT_STUDIO_PORT", "8797")
    exe, start = os.environ.get("UIAGENT_EXE"), tmp_path / "engine.py"
    start.write_text("import subprocess, sys\nsys.exit(subprocess.call("
                     f"{[exe, 'studio', '--auto'] if exe else [sys.executable, '-m', 'uiagent', 'studio', '--auto']!r}, "
                     f"cwd={str(ROOT)!r}))\n", encoding="utf-8")
    t = threading.Thread(target=lambda: B.run(["run-py", str(start)]))
    t.start()
    end = time.monotonic() + 60
    # no command before the engine is up: a process that B.run starts meanwhile would inherit that command's output pipe
    while not (tmp_path / "studio" / "engine.json").exists():
        assert time.monotonic() < end and t.is_alive()
        time.sleep(0.5)
    assert json.loads(cli("engine", "status", "--json"))["running"]
    yield
    cli("engine", "stop", "--force")
    t.join(30)


def test_a_survey_of_notepad_plus_plus_runs_unseen(engine, tmp_path):
    need_closed("notepad++.exe")
    model, settings = tmp_path / "model", tmp_path / "npp-settings"
    model.mkdir()
    npp_settings(settings)
    (model / "profile.json").write_text(json.dumps(
        {"new_instance": ["${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"]}), encoding="utf-8")
    before = npp_session()
    with Watch() as seen:
        cli("app", "add", "Notepad++", "--exe", str(NPP), "--window", r" - Notepad\+\+", "--model-dir", str(model))
        out = cli("explore", "plan", "notepad", "--mode", "survey", "--actions", "6", "--minutes", "3", "--yes",
                  "--new-instance", "--follow", "--json")
        job = json.loads(out)["job"]
        assert job["status"] == "done" and job["report"]["actions"] >= 3 and job["report"]["states_found"] >= 3, out
        assert {w["desktop"] for w in B.windows() if w["process"].lower() == "notepad++.exe"} == {DESKTOP}

        summary = json.loads(cli("model", "show", "notepad", "--json"))
        assert summary["states"] == job["report"]["states_found"]
        exported = cli("model", "export", "notepad", "--out", str(tmp_path / "npp.zip"))
        assert "app version 8." in exported

        jid = json.loads(cli("explore", "plan", "notepad", "--mode", "survey", "--yes", "--json"))["job"]["id"]
        cli("explore", "cancel", "notepad", jid)
        job = json.loads(cli("explore", "follow", "notepad", jid, "--json", ok=1))["job"]
        assert job["status"] == "cancelled" and job["report"]["actions"] < 6

        assert "notepad++.exe" in cli("background", "list")
        cli("background", "close")
    seen.check("notepad++.exe")
    assert npp_session() == before
