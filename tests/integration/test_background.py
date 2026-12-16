"""Background mode on real apps (UIAGENT_BACKGROUND=1): the app is on a hidden desktop, the foreground window is never
its and nothing but the person's mouse moves the cursor. `UIAGENT_EXE`: run the built exe instead of the source.
Notepad++ and Eclipse are skipped when they are open: that copy is the user's."""
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path

import pytest

from uiagent import background as B

from .conftest import DEMO, ROOT, cursor

pytestmark = pytest.mark.skipif(not os.environ.get("UIAGENT_BACKGROUND"), reason="set UIAGENT_BACKGROUND=1")
EXE = os.environ.get("UIAGENT_EXE")
DESKTOP = f"uiagent-test-{os.getpid()}"


def cli(*args, desktop=DESKTOP, ok=0):
    p = subprocess.run([*([EXE] if EXE else [sys.executable, "-m", "uiagent"]), *args], cwd=ROOT,
                       env=dict(os.environ, UIAGENT_DESKTOP=desktop), capture_output=True, text=True,
                       encoding="utf-8", timeout=400)
    assert p.returncode == ok, p.stdout + p.stderr
    return p.stdout


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def last_input():
    """When the person last used the mouse or keyboard (ticks). A program's SetCursorPos doesn't change it."""
    x = _LastInput(ctypes.sizeof(_LastInput))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(x))
    return x.tick


class Watch:
    """What the user sees while a block runs: which process owns the foreground window, and cursor moves that came
    with no input (the person at the PC may use the mouse meanwhile). Input a program fakes (SendInput) looks like
    the person's here; `test_the_hidden_desktop_has_no_input` covers it. While the session is locked Windows tells neither
    (no foreground window, GetCursorPos fails): such a watch saw nothing, and `check` fails instead of passing."""

    def __enter__(self):
        self.foreground, self.foreign_moves, self.stop = set(), [], threading.Event()
        self.samples = self.blind = 0
        self.thread = threading.Thread(target=self._sample)
        self.thread.start()
        return self

    def _sample(self):
        u, pid = ctypes.WinDLL("user32"), wintypes.DWORD()
        tick, at = last_input(), cursor()
        while not self.stop.wait(0.05):
            u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
            self.foreground.add(B.process_name(pid.value).lower())
            self.samples += 1
            self.blind += not u.GetCursorPos(ctypes.byref(wintypes.POINT()))
            before, now = last_input(), cursor()
            if now != at and last_input() == tick:
                self.foreign_moves.append((at, now, f"{(ctypes.windll.kernel32.GetTickCount() - tick) & 0xffffffff} ms after input"))
            tick, at = before, now

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def check(self, process):
        assert self.samples and not self.blind, (f"the session was locked for {self.blind} of {self.samples} samples: "
                                                 "focus and cursor were not watched")
        assert self.foreground and process not in self.foreground
        assert not self.foreign_moves


@pytest.fixture(autouse=True)
def hidden(monkeypatch):
    monkeypatch.setenv("UIAGENT_DESKTOP", DESKTOP)
    yield
    if B.started():
        cli("background", "close", "--force")
    assert B.started() == []
    shutil.rmtree(B._records(), ignore_errors=True)         # this desktop's own records, empty now


def need_closed(process):
    if any(w["process"].lower() == process for w in B.windows()):
        pytest.skip(f"{process} is open: it is the user's")


def npp_session():
    """The tabs Notepad++ remembers and the unsaved notes' contents."""
    d = Path(os.environ["APPDATA"]) / "Notepad++"
    tabs = re.findall(r'filename="([^"]*)" backupFilePath="([^"]*)"', (d / "session.xml").read_text(encoding="utf-8"))
    return tabs, {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (d / "backup").iterdir()}


def test_the_hidden_desktop_has_no_input(tmp_path):
    """Windows gives mouse and keyboard to the desktop on screen only: a process on the hidden one can't fake them."""
    f = tmp_path / "try.py"
    f.write_text("import sys\nfrom uiagent import background as B\nfrom pywinauto import win32functions as W\n"
                 "assert B.hidden()\nsys.exit(10 + bool(W.SetCursorPos(3, 3)))\n", encoding="utf-8")
    os.environ["PYTHONPATH"] = str(ROOT)
    try:
        assert B.run(["run-py", str(f)]) == 10
    finally:
        del os.environ["PYTHONPATH"]


def until(check, seconds=60):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.1)


def test_a_detached_process_outlives_its_starter_on_the_hidden_desktop(tmp_path):
    """The starter is tracked (as a run is) and its output is a pipe: neither may tie the detached process to it."""
    child, starter, said, stop = (tmp_path / x for x in ("child.py", "starter.py", "said.json", "stop"))
    child.write_text("import json, os, sys, time\nfrom pathlib import Path\nfrom uiagent import background as B\n"
                     "print('child log')\nsys.stdout.flush()\ntime.sleep(2)\n"      # the starter is gone by now
                     "here = Path(os.environ['SAID'])\n"
                     "here.with_suffix('.tmp').write_text(json.dumps([B.here(), os.getpid(), os.getcwd()]))\n"
                     "here.with_suffix('.tmp').replace(here)\n"
                     f"while not Path({str(stop)!r}).exists(): time.sleep(0.1)\n", encoding="utf-8")
    starter.write_text("from uiagent import background as B\nB.track()\n"
                       f"p = B.detach(['run-py', {str(child)!r}], log={str(tmp_path / 'child.log')!r}, "
                       f"cwd={str(tmp_path)!r}, env={{'SAID': {str(said)!r}}})\n"
                       "B.save()\nprint('started', p.pid, p.poll(), B.started())\n", encoding="utf-8")
    pid = None
    try:
        out = cli("run-py", str(starter)).split()       # returns: the child doesn't hold the pipe
        assert out[0] == "started" and out[2:] == ["None", "[]"]
        until(said.exists)
        desktop, pid, cwd = json.loads(said.read_text())
        assert desktop == DESKTOP and Path(cwd) == tmp_path and B.running_since(pid)
        assert (tmp_path / "child.log").read_text().strip() == "child log"
    finally:
        stop.touch()
    until(lambda: not B.running_since(pid))


def engine(*args, env, ok=0):
    p = subprocess.run([*([EXE] if EXE else [sys.executable, "-m", "uiagent"]), "engine", *args, "--json"], cwd=ROOT,
                       env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert p.returncode == ok, p.stdout + p.stderr
    return json.loads(p.stdout)


def test_the_studio_engine_on_the_hidden_desktop(tmp_path):
    """Started by a command on the user's desktop; the provider's login console still opens on the user's."""
    said = tmp_path / "desktop.txt"
    look = tmp_path / "look.py"
    look.write_text(f"from uiagent import background as B\nopen({str(said)!r}, 'w').write(B.here())\n", encoding="utf-8")
    run = f'"{EXE}" run-py' if EXE else f'"{sys.executable}"'
    (tmp_path / "claude.cmd").write_text(f'@{run} "{look}"\n', encoding="utf-8")
    env = dict(os.environ, UIAGENT_STUDIO_DIR=str(tmp_path / "studio"), UIAGENT_STUDIO_PORT="0", PYTHONPATH=str(ROOT),
               UIAGENT_DESKTOP=DESKTOP, PATH=str(tmp_path) + os.pathsep + os.environ["PATH"])
    env.pop("UIAGENT_STUDIO_URL", None)
    try:
        info = engine("start", "--background", env=env)
        assert info["started"] and info["desktop"] == DESKTOP
        assert engine("start", "--background", env=env)["started"] is False
        elsewhere = engine("start", "--background", env=dict(env, UIAGENT_DESKTOP=DESKTOP + "-other"), ok=1)
        assert "engine stop" in elsewhere["error"]
        from uiagent.studio.client import Client
        Client(info["url"]).post("/api/providers/{}/login", "claude")
        until(lambda: said.exists() and said.read_text())
        assert said.read_text() == "Default"
    finally:
        engine("stop", "--force", env=env)


def npp_settings(folder):
    """A new Notepad++ settings folder that doesn't look for updates: its "Update Available" dialog, some seconds after the
    start, disables the main window, and `background close` then closes only the dialog."""
    folder.mkdir(parents=True)
    (folder / "config.xml").write_text('<?xml version="1.0" encoding="UTF-8" ?>\n<NotepadPlus><GUIConfigs>'
                                       '<GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>\n',
                                       encoding="utf-8")


@pytest.fixture
def notepad(tmp_path):
    """A workspace whose Notepad++ is a second instance with its own settings folder (`--new-instance` starts it), never
    the user's normal session, which stays exactly as it was."""
    need_closed("notepad++.exe")
    before = npp_session()
    npp = tmp_path / "apps" / "notepad-plus-plus"
    shutil.copytree(ROOT / "workspace" / "apps" / npp.name, npp)
    npp_settings(tmp_path / "settings")
    (npp / "profile.json").write_text(json.dumps({"new_instance": [
        "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={tmp_path / 'settings'}"]}), encoding="utf-8")
    yield tmp_path
    assert npp_session() == before


def test_notepad_plus_plus_script_twice_unseen(notepad, tmp_path):
    with Watch() as seen:
        for i in range(2):
            out = cli("test", "notepad-plus-plus/new-tab", "--workspace", str(notepad), "--start", "--background",
                      "--new-instance", "--log", str(tmp_path / f"{i}.jsonl"))
            assert "::done PASSED" in out and "::open notepad++.exe" in out
        at = ("--process", "notepad++.exe", "--background")
        assert "Notepad++" in cli("windows", "Notepad", "--background")
        assert 'menuitem "File"' in cli("snapshot", *at)
        assert "tabitem" in cli("find", *at, "tab >> tabitem:nth(0)")
        assert json.loads(cli("describe", *at, "tab"))["element"]
        assert "New" in json.loads(cli("menu", *at, "File"))["items"]
        assert {w["desktop"] for w in B.windows() if w["process"].lower() == "notepad++.exe"} == {DESKTOP}
        assert "closed notepad++.exe" in cli("background", "close")
    seen.check("notepad++.exe")


def test_eclipse_script_unseen(tmp_path):
    need_closed("eclipse.exe")
    with Watch() as seen:
        out = cli("test", "eclipse/new-project-wizard", "--start", "--background", "--log", str(tmp_path / "e.jsonl"))
        assert "::done PASSED" in out
        cli("background", "close")
    seen.check("eclipse.exe")


def test_an_app_open_on_another_desktop_is_asked_about(tmp_path):
    """The open copy is on a second hidden desktop here, which the rule treats as it does the user's."""
    title, other = f"bg demo {uuid.uuid4().hex[:6]}", DESKTOP + "-other"
    app = tmp_path / "apps" / "demo"
    (app / "scripts" / "about").mkdir(parents=True)
    (app / "app.json").write_text(json.dumps({"id": "demo", "name": "Demo", "window": f"^{title}$"}), encoding="utf-8")
    (app / "scripts" / "about" / "script.json").write_text(json.dumps(
        {"title": "Look", "app": {"window": f"^{title}$"}, "steps": [{"do": "expect", "target": f'window "{title}" >> button "About..."'}]}),
        encoding="utf-8")
    opener = tmp_path / "open.py"
    opener.write_text(f"import subprocess, time\nfrom uiagent import background as B\nB.track()\n"
                      f"subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "
                      f"{str(DEMO)!r}, '-Title', {title!r}])\n"
                      f"while not any(w['title'] == {title!r} for w in B.windows()): time.sleep(0.5)\n"
                      f"B.save()\n", encoding="utf-8")
    os.environ["UIAGENT_DESKTOP"] = other               # put back by `hidden`'s monkeypatch
    os.environ["PYTHONPATH"] = str(ROOT)
    try:
        assert B.run(["run-py", str(opener)]) == 0
        args = ("test", "demo/about", "--workspace", str(tmp_path), "--start", "--background", "--log",
                str(tmp_path / "log.jsonl"))
        out = cli(*args, ok=2)
        assert out.startswith("::question Demo is already open on the desktop") and "--use-open" in out
        assert [w for w in B.windows() if w["desktop"] == DESKTOP and w["visible"] and w["title"]] == []
        assert "::done PASSED" in cli(*args, "--use-open")
    finally:
        cli("background", "close", "--force", desktop=other)
        os.environ["UIAGENT_DESKTOP"] = DESKTOP
        del os.environ["PYTHONPATH"]
