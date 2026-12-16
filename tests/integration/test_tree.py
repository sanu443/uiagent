"""`uiagent tree` as a witness (UIAGENT_BACKGROUND=1; UIAGENT_EXE for the exe): it reads the demo app and Notepad++ on the
hidden desktop while another uiagent process runs a Script on them."""
import json
import os
import subprocess
import sys
import threading
import uuid

import pytest

from uiagent import background as B

from .conftest import DEMO, ROOT
from .test_background import DESKTOP, EXE, cli, hidden, notepad, pytestmark, until  # noqa: F401

COMMAND = [EXE] if EXE else [sys.executable, "-m", "uiagent"]
SECRET = "demo-secret-4711"                                 # what the demo app's password field holds


def walk(elements):
    for e in elements:
        yield e
        yield from walk(e["children"])


def named(line, name):
    return [e for e in walk(line["windows"]) if e["name"] == name]


def by_id(line, aid):
    [found] = [e for e in walk(line["windows"]) if e["id"] == aid]
    return found


class Witness:
    """`uiagent tree --watch --background` in a process of its own; `lines` fills while it runs."""

    def __init__(self, *args):
        self.p = subprocess.Popen([*COMMAND, "tree", "--watch", "--background", *args], cwd=ROOT,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, UIAGENT_DESKTOP=DESKTOP))
        self.lines, self.raw = [], []
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for x in self.p.stdout:
            self.raw.append(x)
            self.lines.append(json.loads(x))

    def ended(self, seconds=30):
        self.thread.join(seconds)
        assert not self.thread.is_alive(), "its output is still open"
        return self.lines[-1]

    def family(self):
        parents, out = B.parents(), {self.p.pid}
        while more := {c for c, p in parents.items() if p in out} - out:
            out |= more
        return {p for p in out if B.process_name(p).lower() != "conhost.exe"}


@pytest.fixture
def demo(tmp_path):
    """The demo app on the hidden desktop, with a workspace that has a Script for it: its title."""
    title, session = f"tree demo {uuid.uuid4().hex[:6]}", f"tree-{uuid.uuid4().hex[:6]}"
    cli("call", "ui_attach", "--session", session, "--window", f"^{title}$", "--background", "--new-instance", "--launch",
        f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{DEMO}" -Title "{title}"')
    cli("session", "detach", session)
    script = tmp_path / "apps" / "demo" / "scripts" / "add" / "script.json"
    script.parent.mkdir(parents=True)
    (tmp_path / "apps" / "demo" / "app.json").write_text(json.dumps(
        {"id": "demo", "name": "Demo", "window": f"^{title}$"}), encoding="utf-8")
    script.write_text(json.dumps({"title": "Add", "app": {"window": f"^{title}$"}, "steps": [
        {"do": "set_value", "target": "edit#projectName", "value": "știință"},
        {"do": "click", "target": "button#add"},
        {"do": "expect", "target": 'listitem[name^="știință"]'},
        {"do": "menu", "value": "Help > About..."},
        {"do": "wait", "target": 'window "About demo"'},
        {"do": "wait", "target": 'button "OK"', "timeout": 10},
        {"do": "click", "target": 'window "About demo" >> button "OK"'},
        {"do": "wait", "target": 'window "About demo"', "state": "gone"}]}), encoding="utf-8")
    return title


def run_the_script(tmp_path):
    out = cli("test", "demo/add", "--workspace", str(tmp_path), "--background", "--log", str(tmp_path / "log.jsonl"))
    assert "::done PASSED" in out


def test_one_tree_against_an_independent_reading(demo, tmp_path):
    """The oracle is pywinauto on the same minimized window: same elements in the same order, same off-screen state."""
    look, said = tmp_path / "look.py", tmp_path / "said.json"
    look.write_text(
        "import ctypes, json, time\nfrom pywinauto import Desktop\n"
        f"w = Desktop(backend='uia').window(title={demo!r}).wrapper_object()\n"
        "ctypes.windll.user32.ShowWindow(w.handle, 7)\ntime.sleep(1)\n"
        "out = [[e.element_info.name, e.element_info.automation_id, bool(e.element_info.element.CurrentIsOffscreen)]"
        " for e in [w, *w.descendants()]]\n"
        f"open({str(said)!r}, 'w').write(json.dumps(out))\n", encoding="utf-8")
    _hidden_py(look)
    line = json.loads(cli("tree", "--window", f"^{demo}$", "--background"))
    own = [x for x in line["windows"] if x["name"] == demo]     # Windows may give the process a helper window of its own
    found = list(walk(line["windows"]))
    assert [[e["name"], e["id"], e["states"]["offscreen"]] for e in walk(own)] == json.loads(said.read_text())
    assert line["elements"] == len(found) and any(e["states"]["offscreen"] for e in found)
    assert by_id(line, "note")["name"] == "A long note: " + "0123456789" * 12 + " end"
    password = by_id(line, "password")
    assert password["states"]["password"] and password["value"] is None and password["left_out"] == ["value"]
    for args in (["tree"], ["find", "edit#password"], ["describe", "edit#password"], ["snapshot", "--offscreen"]):
        assert SECRET not in cli(*args, "--window", f"^{demo}$", "--background")


def _hidden_py(file):
    os.environ["PYTHONPATH"] = str(ROOT)
    try:
        assert B.run(["run-py", str(file)]) == 0
    finally:
        del os.environ["PYTHONPATH"]


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh.exe"])
def test_powershell_reads_it(demo, tmp_path, shell):
    run_the_script(tmp_path)                                # leaves a name with letters outside the console's code page
    exe = " ".join(f"'{x}'" for x in COMMAND)
    file = tmp_path / "tree.json"
    script = (f"$t = & {exe} tree --window '^{demo}$' --background | ConvertFrom-Json\n"
              f"& {exe} tree --window '^{demo}$' --background > '{file}'\n"
              f"$f = Get-Content -Raw '{file}' | ConvertFrom-Json\n"
              "function All($e) { foreach ($x in $e) { $x; All $x.children } }\n"
              "foreach ($x in $t, $f) { $i = All $x.windows | Where-Object { $_.role -eq 'listitem' -and $_.name -like '*Library*' }\n"
              "  ($i.name.ToCharArray() | ForEach-Object { [int]$_ }) -join ',' }\n")
    p = subprocess.run([shell, "-NoProfile", "-Command", script], cwd=ROOT, capture_output=True, text=True, timeout=120)
    want = ",".join(str(ord(c)) for c in "știință (Library)")
    assert p.stdout.split() == [want, want], p.stdout + p.stderr


def test_the_witness_sees_each_step_of_another_processes_script_and_the_end_of_the_app(demo, tmp_path):
    w = Witness("--window", f"^{demo}$")
    until(lambda: w.lines)
    run_the_script(tmp_path)
    until(lambda: any(by_id(x, "status")["name"] == "About closed" for x in w.lines))
    added = next(i for i, x in enumerate(w.lines) if named(x, "știință (Library)"))
    about = next(i for i, x in enumerate(w.lines) if named(x, "uiagent demo 1.0"))
    closed = next(i for i, x in enumerate(w.lines) if by_id(x, "status")["name"] == "About closed")
    assert 0 < added < about < closed
    assert len([e for e in named(w.lines[about], "About demo") if e["role"] == "window"]) == 1
    cli("background", "close", "--force")
    end = w.ended()
    assert end["event"] == "end" and end["reason"] == "closed" and w.p.wait(10) == 0
    assert all(a["windows"] != b["windows"] for a, b in zip(w.lines, w.lines[1:-1]))
    assert end["trees"] == len(w.lines) - 1 and b"".join(w.raw).isascii() and SECRET.encode() not in b"".join(w.raw)


def test_it_ends_when_its_process_is_ended_or_nobody_reads(demo):
    w = Witness("--window", f"^{demo}$")
    until(lambda: w.lines)
    family = w.family()
    assert len(family) >= (3 if EXE else 2)                 # (the exe's unpacker,) uiagent, and uiagent on the hidden desktop
    w.p.kill()
    w.ended(10)                                             # nobody holds its output open
    until(lambda: not any(B.running_since(p) for p in family), 10)

    p = subprocess.Popen([*COMMAND, "tree", "--watch", "--background", "--window", f"^{demo}$"], cwd=ROOT,
                         stdout=subprocess.PIPE, env=dict(os.environ, UIAGENT_DESKTOP=DESKTOP))
    p.stdout.readline()
    p.stdout.close()
    assert p.wait(15) == 0


def test_it_ends_after_the_given_time_and_on_ctrl_c(demo):
    w = Witness("--window", f"^{demo}$", "--seconds", "2")
    assert w.ended()["reason"] == "time" and w.p.wait(10) == 0
    # Ctrl+C goes to a whole console: a process with a console of its own sends it to itself and its witness
    ask = ("import ctypes, subprocess, sys, time\nk = ctypes.windll.kernel32\nk.SetConsoleCtrlHandler(None, False)\n"
           "p = subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE)\nfirst = p.stdout.readline()\n"
           "k.SetConsoleCtrlHandler(None, True)\nk.GenerateConsoleCtrlEvent(0, 0)\n"
           "rest = p.stdout.read()\nsys.stderr.buffer.write(rest)\nsys.exit(p.wait())\n")
    p = subprocess.run([sys.executable, "-c", ask, *COMMAND, "tree", "--watch", "--background", "--window", f"^{demo}$"],
                       cwd=ROOT, capture_output=True, env=dict(os.environ, UIAGENT_DESKTOP=DESKTOP), timeout=60,
                       creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=_unseen())
    assert json.loads(p.stderr.splitlines()[-1])["reason"] == "stopped", p.stderr[-2000:]
    assert p.returncode == 0


def _unseen():
    s = subprocess.STARTUPINFO()
    s.dwFlags, s.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 0
    return s


def test_notepad_plus_plus_while_its_script_runs(notepad, tmp_path):  # noqa: F811
    def run():
        assert "::done PASSED" in cli("test", "notepad-plus-plus/new-tab", "--workspace", str(notepad), "--start",
                                      "--background", "--new-instance", "--log", str(tmp_path / "n.jsonl"))
    w = Witness("--process", "notepad++.exe", "--wait", "60")       # started before the app
    run()
    run()
    tabs = [sum(e["role"] == "tabitem" for e in walk(x["windows"])) for x in w.lines]
    assert max(tabs) > tabs[0] or len(set(tabs)) > 1, tabs
    assert "closed notepad++.exe" in cli("background", "close")
    assert w.ended()["reason"] == "closed"
