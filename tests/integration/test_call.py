"""`uiagent call`: one command per step on real apps, on the hidden desktop (UIAGENT_BACKGROUND=1; UIAGENT_EXE for the
exe). Each step is its own uiagent process; only the session keeps the attachment and the refs."""
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

import pytest

from uiagent import background as B
from uiagent import sessions as S

from .conftest import DEMO, ECLIPSE
from .test_background import DESKTOP, Watch, cli, hidden, need_closed, npp_session, pytestmark  # noqa: F401

NPP = r"C:\Program Files\Notepad++\notepad++.exe"
TYPED = "Typed step by step"


@pytest.fixture(autouse=True)
def names(hidden):  # noqa: F811
    """Session names of this run; whatever is left of them is ended before `hidden` closes the apps."""
    run = uuid.uuid4().hex[:6]
    yield lambda name: f"{name}-{run}"
    for r in S.sessions():
        if r["name"].endswith(run):
            S.detach(r["name"])


def call(session, tool, *args, ok=0):
    out = json.loads(cli("call", tool, "--session", session, "--json", *args, ok=ok))
    return out["result"] if ok == 0 else out


def ref(snapshot, line):
    """The [e12] of the one line of a snapshot that matches."""
    [found] = re.findall(rf"\[(e\d+)\] {line}", snapshot)
    return found


def gone(pid):
    end = time.monotonic() + 15
    while B.running_since(pid):
        assert time.monotonic() < end, "still running"
        time.sleep(0.2)


def test_the_demo_app_step_by_step(names):
    s, title = names("demo"), f"call demo {uuid.uuid4().hex[:6]}"
    launch = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{DEMO}" -Title "{title}"'
    at = call(s, "ui_attach", "--launch", launch, "--window", f"^{title}$", "--background", "--new-instance")
    rec = S.record(s)
    assert rec["desktop"] == DESKTOP and rec["app_pid"] == at["pid"]
    snap = call(s, "ui_snapshot")
    name, add = ref(snap, 'edit "Project name:"'), ref(snap, 'button "Add"')
    assert call(s, "ui_act", "--action", "set_value", "--target", name, "--value", "Alpha")["method"] == "value"
    assert call(s, "ui_wait", "--target", "button#add", "--state", "enabled")["ok"]
    call(s, "ui_act", "--action", "click", "--target", add)                             # refs still hold
    assert call(s, "ui_wait", "--target", 'listitem[name^="Alpha"]')["ok"]
    call(s, "ui_act", "--action", "menu", "--value", "Help > About...")
    assert call(s, "ui_wait", "--target", 'window "About demo"')["ok"]
    call(s, "ui_act", "--action", "click", "--target", 'window "About demo" >> button "OK"')
    assert call(s, "ui_verify", "--checks", '[{"target": "edit#projectName", "value": "Beta"}]', "--timeout", "0",
                ok=1)["result"]["ok"] is False
    assert "headless" in call(s, "ui_act", "--action", "double_click", "--target", name, ok=1)["error"]
    assert title in cli("background", "list")
    cli("background", "close", "--force")
    said = call(s, "ui_snapshot", ok=1)["error"]
    assert "closed" in said and "ui_attach" in said
    gone(rec["pid"])


def test_notepad_plus_plus_and_eclipse_in_two_sessions(names):
    need_closed("notepad++.exe")
    need_closed("eclipse.exe")
    if not ECLIPSE.exists() or not shutil.which(NPP):
        pytest.skip("Notepad++ or Eclipse is not installed")
    n, e = names("npp"), names("eclipse")
    tabs, notes = npp_session()
    with Watch() as seen:
        call(n, "ui_attach", "--launch", f'"{NPP}"', "--window", r" - Notepad\+\+", "--background")
        call(e, "ui_attach", "--launch", f'"{ECLIPSE}"', "--window", "Eclipse", "--background", "--timeout", "120")
        call(e, "ui_wait", "--target", 'button "Launch"', "--timeout", "60")
        launch = ref(call(e, "ui_snapshot"), 'button "Launch"')

        call(n, "ui_act", "--action", "menu", "--value", "File > New")
        try:                                            # the new tab must not stay among the user's
            empty = 'window[name~="^new [0-9]+ - Notepad"] >> pane[class="Scintilla"][name=""]'
            call(n, "ui_wait", "--args", "@" + args(target=empty))
            text = re.search(r"\[(e\d+)\]", call(n, "ui_find", "--args", "@" + args(selector=empty))[0]["line"])[1]

            call(e, "ui_act", "--action", "click", "--target", launch)                  # a ref from before all that
            call(e, "ui_wait", "--target", 'window[title$="Eclipse IDE"] >> menubar', "--timeout", "180")

            call(n, "ui_act", "--action", "type", "--target", text, "--value", TYPED)
            assert call(n, "ui_verify", "--args", "@" + args(checks=[{"target": text, "name": TYPED}]))["ok"]
        finally:
            call(n, "ui_act", "--action", "menu", "--value", "File > Close")
            call(n, "ui_wait", "--target", 'window "Save"')
            no = ref(call(n, "ui_snapshot"), 'button "No"')
            call(n, "ui_act", "--action", "click", "--target", no)
            call(n, "ui_wait", "--target", 'window "Save"', "--state", "gone")

        call(e, "ui_act", "--action", "menu", "--value", "File > New > Project...")
        call(e, "ui_wait", "--target", 'window "New Project"', "--timeout", "30")
        cancel = ref(call(e, "ui_snapshot", "--root", 'window "New Project"'), 'button "Cancel"')
        call(e, "ui_act", "--action", "click", "--target", cancel)
        assert call(e, "ui_wait", "--target", 'window "New Project"', "--state", "gone")["ok"]

        listed = {r["name"]: r for r in json.loads(cli("session", "list", "--json"))["sessions"]}
        assert listed[n]["process"] == "notepad++.exe" and listed[e]["process"] == "eclipse.exe"
        cli("session", "detach", n)
        assert "notepad++.exe" in cli("background", "list")                              # detached, not closed
        assert call(e, "ui_find", "--selector", "menubar")                               # the other one goes on
        cli("background", "close", "--timeout", "60")
        assert "eclipse.exe" in call(e, "ui_snapshot", ok=1)["error"]
    seen.check("notepad++.exe")
    seen.check("eclipse.exe")
    after, left = npp_session()
    assert after == tabs
    for f in left.keys() - notes.keys():                # Notepad++ can leave its auto-backup of the closed test tab
        left_file = Path(os.environ["APPDATA"]) / "Notepad++" / "backup" / f
        assert left_file.read_text(encoding="utf-8") == TYPED
        left_file.unlink()


_files = []


def args(**kw) -> str:
    """A file with the tool's arguments, as PowerShell users pass quotes."""
    _files[-1].write_text(json.dumps(kw), encoding="utf-8")
    return str(_files[-1])


@pytest.fixture(autouse=True)
def args_file(tmp_path):
    _files.append(tmp_path / "args.json")
    yield
    _files.pop()
