"""Group "users_app": a job of the engine never takes the user's own app (ticket 18). A stand-in "user" Notepad++, with a
settings folder of its own, is opened on the user's desktop; a Survey of Notepad++ then asks before it works in that
copy, whichever desktop the engine is on, and when it runs it starts its own copy with its own settings, on the hidden
desktop. As AGENT_MANUAL.md promises: EXPLORATION AND THE APP MODEL ("It never takes the user's own copy or settings
unasked"), BACKGROUND ("Which desktop the engine is on"), COMMAND REFERENCE (`explore`). Exit codes: 0 done, 2 a question.

The stand-in is the test's own process (by pid). The real user may have a Notepad++ open too: nothing here depends on it,
and nothing here acts on it (every question comes before anything is attached or started)."""
import json
import re
import subprocess
import time

from .api import Api
from .box import NOTEPAD_PP, need

NPP_CONFIG = ('<?xml version="1.0" encoding="UTF-8" ?>\n<NotepadPlus><GUIConfigs>'
              '<GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>\n')


def _windows(box) -> dict:
    """{pid: title} of the Notepad++ windows on the user's desktop, from `windows notepad++` (lines `exe  pid=N  title`)."""
    out = {}
    for line in box.run("windows", "notepad++").out.splitlines():
        m = re.match(r"\s*notepad\+\+\.exe\s+pid=(\d+)\s+(.*\S)", line, re.I)
        if m and m.group(2).endswith("Notepad++"):
            out.setdefault(int(m.group(1)), m.group(2))
    return out


def command_line(pid: int) -> str:
    """A process's command line, as Windows has it (CIM through Windows PowerShell)."""
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                           f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                          capture_output=True, text=True, timeout=60).stdout.strip()


def _files(folder) -> dict:
    return {str(f.relative_to(folder)): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


def changed(before: dict, after: dict, pid: int) -> list:
    """What differs about the stand-in between two looks {"title": {pid: title}, "settings": {file: bytes}}: gone, another
    title, another settings file."""
    problems = []
    if pid not in after["title"]:
        problems.append(f"the stand-in (pid {pid}) has no window any more: {after['title']}")
    elif after["title"][pid] != before["title"][pid]:
        problems.append(f"the stand-in's title changed: {before['title'][pid]!r} -> {after['title'][pid]!r}")
    if after["settings"] != before["settings"]:
        problems.append(f"its settings changed: {sorted(set(after['settings']) ^ set(before['settings']))} or a file's content")
    return problems


def _look(box, settings) -> dict:
    return {"title": _windows(box), "settings": _files(settings)}


def _user_copy(box):
    """The stand-in: Notepad++ started by this test on the user's desktop, with a settings folder of its own."""
    settings = box.dir / "user-settings"
    settings.mkdir()
    (settings / "config.xml").write_text(NPP_CONFIG, encoding="utf-8")
    proc = subprocess.Popen([str(NOTEPAD_PP), "-multiInst", "-nosession", f"-settingsDir={settings}"])
    box.own(proc.pid)
    end = time.time() + 60
    while proc.pid not in _windows(box):
        assert time.time() < end, "the stand-in Notepad++ showed no window"
        time.sleep(1)
    return proc.pid, settings


def test_a_survey_leaves_the_users_notepad_plus_plus_alone(box):
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    pid, user_settings = _user_copy(box)
    before = _look(box, user_settings)
    others = set(before["title"])                   # the stand-in, and the real user's copy if one is open
    model = box.dir / "model"
    model.mkdir()
    app = box.run("app", "add", "Notepad++", "--exe", NOTEPAD_PP, "--window", r" - Notepad\+\+",
                  "--model-dir", model, "--json").json()["app"]["id"]
    survey = ("explore", "plan", app, "--mode", "survey", "--actions", 2, "--minutes", 2, "--yes", "--follow", "--json")

    # 1. the engine that this command starts is on the user's desktop, where the app is open: a question, nothing done
    asked = box.run(*survey, ok=2).json()
    assert asked["answer"] == "--use-open" and asked["user_desktop"] is True, asked
    assert "--background" in asked["question"] and "your desktop" in asked["question"]
    engine = box.run("engine", "status", "--json").json()
    assert engine["desktop"] == "Default" and engine["started_by"] == "command", engine
    jobs = Api(engine["url"]).get(f"/api/apps/{app}/jobs")["jobs"]          # that engine, through its API
    assert jobs[0]["status"] == "awaiting_ok"
    assert set(_windows(box)) <= others and not changed(before, _look(box, user_settings), pid)
    box.run("engine", "stop", "--force")

    # 2. the engine on the hidden desktop: the app open on the user's is a question too
    asked = box.run(*survey, "--background", ok=2).json()
    assert asked["answer"] == "--new-instance" and "already open on your desktop" in asked["question"], asked
    assert box.run("engine", "status", "--json").json()["desktop"] != "Default"

    # 3. a second copy may start, but nothing says how with settings of its own: a question naming the way to add that
    asked = box.run(*survey, "--background", "--new-instance", ok=2).json()
    assert asked["answer"] == "--real" and f"uiagent project import {app} FOLDER --playground" in asked["question"], asked
    assert box.background() == []

    # 4. with profile.json's new_instance as the bundled Notepad++ profile has it (`${own_settings}`: a settings folder of
    #    uiagent's own, in its data folder) it runs, in its own copy on the hidden desktop, never with the stand-in's settings
    (model / "profile.json").write_text(json.dumps({
        "new_instance": ["${app_exe}", "-multiInst", "-nosession", "-settingsDir=${own_settings}"],
        "own_settings_files": {"config.xml": NPP_CONFIG}}), encoding="utf-8")
    done = box.run(*survey, "--background", "--new-instance", timeout=600).json()["job"]
    assert done["status"] == "done" and done["report"]["actions"] >= 1, done
    ran = [x for x in box.background() if x["process"].lower() == "notepad++.exe"]
    assert ran and pid not in {x["pid"] for x in ran}, ran
    own = box.data / "studio" / "app-settings" / app
    assert (own / "config.xml").is_file(), "uiagent's own settings folder was not made"
    for x in ran:                                               # its command line names that folder, not the stand-in's
        line = command_line(x["pid"])
        assert f"-settingsDir={own}".lower() in line.lower() and str(user_settings).lower() not in line.lower(), line
    assert set(_windows(box)) <= others                         # nothing new on the user's desktop
    assert not changed(before, _look(box, user_settings), pid), changed(before, _look(box, user_settings), pid)
    box.run("background", "close")


def test_the_stand_in_check_can_say_no(box):
    """The group's test that must fail: another title, a missing window or another settings file is a change."""
    before = {"title": {7: "new 1 - Notepad++"}, "settings": {"config.xml": b"a"}}
    assert not changed(before, before, 7)
    assert changed(before, {"title": {7: "*new 1 - Notepad++"}, "settings": {"config.xml": b"a"}}, 7)
    assert changed(before, {"title": {}, "settings": {"config.xml": b"a"}}, 7)
    assert changed(before, {"title": {7: "new 1 - Notepad++"}, "settings": {"config.xml": b"b"}}, 7)
