"""Group "users_app": a job of the engine never takes the user's own app (ticket 18). A stand-in "user" Notepad++, with a
settings folder of its own, is opened on the user's desktop; a Survey of Notepad++ then asks before it works in that
copy, whichever desktop the engine is on, and when it runs it starts its own copy with its own settings, on the hidden
desktop. As AGENT_MANUAL.md promises: EXPLORATION AND THE APP MODEL ("It never takes the user's own copy or settings
unasked"), BACKGROUND ("Which desktop the engine is on"), THE CONTRACT (questions), API REFERENCE (Exploration jobs),
all through the engine's API: an engine on the user's desktop, then the Box's on its hidden desktop. 409 a question.

The stand-in is the test's own process (by pid). The real user may have a Notepad++ open too: nothing here depends on it,
and nothing here acts on it (every question comes before anything is attached or started)."""
import ctypes
import json
import subprocess
import time
from ctypes import wintypes as W

from . import procs
from .box import NOTEPAD_PP, need

NPP_CONFIG = ('<?xml version="1.0" encoding="UTF-8" ?>\n<NotepadPlus><GUIConfigs>'
              '<GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>\n')


_u32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


_lines = {}                         # pid -> command line, read once


def _another_box(box, pid: int) -> bool:
    """A Notepad++ of another black-box run (another agent's stand-in, with its settings in that run's folder), which
    shows on the same user's desktop: not the user's, and not this test's doing."""
    if pid not in _lines:
        _lines[pid] = command_line(pid).lower()
    line = _lines[pid]
    return "uiagent-bb" in line and str(box.dir).lower() not in line


def _windows(box) -> dict:
    """{pid: title} of the visible Notepad++ windows on the user's desktop (this process's desktop), read by Win32 here,
    not by uiagent: the oracle of what happened to the stand-in. Another black-box run's stand-in is left out."""
    found, out = [], {}
    _u32.EnumWindows(_ENUM(lambda h, _: found.append(h) or True), 0)
    for h in found:
        if not _u32.IsWindowVisible(h):
            continue
        pid, buf = W.DWORD(), ctypes.create_unicode_buffer(512)
        _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        _u32.GetWindowTextW(h, buf, 512)
        if buf.value.endswith("Notepad++") and procs.name(pid.value).lower() == "notepad++.exe":
            out.setdefault(pid.value, buf.value)
    return {p: t for p, t in out.items() if not _another_box(box, p)}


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


def _plan(api, app) -> str:
    return api.post(f"/api/apps/{app}/explore", {"mode": "survey", "budget": {"actions": 2, "seconds": 120}})["job"]["id"]


def test_a_survey_leaves_the_users_notepad_plus_plus_alone(box):
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    pid, user_settings = _user_copy(box)
    before = _look(box, user_settings)
    others = set(before["title"])                   # the stand-in, and the real user's copy if one is open
    model = box.dir / "model"
    model.mkdir()

    # 1. an engine on the user's desktop, where the app is open: a question, nothing done
    user = box.engine(background=False)
    assert user.get("/api/engine")["desktop"] == "Default"
    app = user.post("/api/apps", {"name": "Notepad++", "exe": str(NOTEPAD_PP), "window": r" - Notepad\+\+",
                                  "model_dir": str(model)})["id"]
    jid = _plan(user, app)
    asked = user.post(f"/api/apps/{app}/jobs/{jid}/start", {}, ok=409)
    assert asked["asks"] == "already_open" and asked["answer_with"] == "use_open" and asked["user_desktop"] is True, asked
    assert "your desktop" in asked["error"], asked
    assert user.get(f"/api/apps/{app}/jobs/{jid}")["job"]["status"] == "awaiting_ok"
    assert set(_windows(box)) <= others and not changed(before, _look(box, user_settings), pid)
    user.post("/api/engine/stop", {"force": True})
    end = time.monotonic() + 30
    while (box.data / "studio" / "engine.json").exists() and time.monotonic() < end:
        time.sleep(0.2)

    # 2. the engine on the hidden desktop: the app open on the user's is a question too
    api = box.api
    assert api.get("/api/engine")["desktop"] != "Default"
    jid = _plan(api, app)
    asked = api.post(f"/api/apps/{app}/jobs/{jid}/start", {}, ok=409)
    assert asked["asks"] == "already_open" and asked["answer_with"] == "new_instance", asked
    assert "already open on your desktop" in asked["error"] and "user_desktop" not in asked, asked

    # 3. a second copy may start, but nothing says how with settings of its own: a question naming the way to add that
    asked = api.post(f"/api/apps/{app}/jobs/{jid}/start", {"new_instance": True}, ok=409)
    assert asked["asks"] == "no_playground" and asked["answer_with"] == "confirm_real", asked
    assert "playground" in asked["no_playground"]["warning"], asked
    assert box.background() == []

    # 4. with profile.json's new_instance as the bundled Notepad++ profile has it (`${own_settings}`: a settings folder of
    #    uiagent's own, in its data folder) it runs, in its own copy on the hidden desktop, never with the stand-in's settings
    (model / "profile.json").write_text(json.dumps({
        "new_instance": ["${app_exe}", "-multiInst", "-nosession", "-settingsDir=${own_settings}"],
        "own_settings_files": {"config.xml": NPP_CONFIG}}), encoding="utf-8")
    api.post(f"/api/apps/{app}/jobs/{jid}/start", {"new_instance": True})
    events = api.stream("GET", f"/api/apps/{app}/jobs/{jid}/events")
    done = api.get(f"/api/apps/{app}/jobs/{jid}")["job"]
    assert events[-1]["type"] == "done" and done["status"] == "done" and done["report"]["actions"] >= 1, done
    ran = [x for x in box.background() if x["process"].lower() == "notepad++.exe"]
    assert ran and pid not in {x["pid"] for x in ran}, ran
    own = box.data / "studio" / "app-settings" / app
    assert (own / "config.xml").is_file(), "uiagent's own settings folder was not made"
    for x in ran:                                               # its command line names that folder, not the stand-in's
        line = command_line(x["pid"])
        assert f"-settingsDir={own}".lower() in line.lower() and str(user_settings).lower() not in line.lower(), line
    assert set(_windows(box)) <= others                         # nothing new on the user's desktop
    assert not changed(before, _look(box, user_settings), pid), changed(before, _look(box, user_settings), pid)
    api.post("/api/background/close")


def test_the_stand_in_check_can_say_no(box):
    """The group's test that must fail: another title, a missing window or another settings file is a change."""
    before = {"title": {7: "new 1 - Notepad++"}, "settings": {"config.xml": b"a"}}
    assert not changed(before, before, 7)
    assert changed(before, {"title": {7: "*new 1 - Notepad++"}, "settings": {"config.xml": b"a"}}, 7)
    assert changed(before, {"title": {}, "settings": {"config.xml": b"a"}}, 7)
    assert changed(before, {"title": {7: "new 1 - Notepad++"}, "settings": {"config.xml": b"b"}}, 7)
