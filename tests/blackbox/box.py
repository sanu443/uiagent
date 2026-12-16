"""The Box: one test's own world for the exe. A new folder with a copy of `uiagent.exe` (with its `_internal` folder: the
release is a folder build) and `AGENT_MANUAL.md`, its own data,
log, map and workspace folders, its own hidden desktop, port 0 (a free one) and its own LOCALAPPDATA (sessions and
background records), in an environment without Python or the repo. Every process it starts is recorded by pid and creation
time and ended at `close`, and only those. Tests drive Studio's functions through the engine's API (`box.api`, an engine
started once per Box from its copy of the build) and the target app through the exe's commands (`box.run`).
Guide: docs/blackbox-tests.md. Never imports uiagent."""
import itertools
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

from . import procs
from .api import Api

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "tests" / "fixtures" / "demo_app.ps1"
NOTEPAD_PP = Path(os.environ.get("UIAGENT_NOTEPADPP", r"C:\Program Files\Notepad++\notepad++.exe"))
ECLIPSE = Path(os.environ.get("UIAGENT_ECLIPSE", r"C:\Users\Administrator\tools\eclipse\eclipse.exe"))
CSC = Path(os.environ.get("SystemRoot", r"C:\Windows")) / r"Microsoft.NET\Framework64\v4.0.30319\csc.exe"
FAKES = Path(__file__).resolve().parent / "fakes"

# What the exe keeps of the caller's environment (as acceptance-test.ps1 does); everything else, PYTHON* included, is gone.
KEEP = ["SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
        "APPDATA", "ProgramData", "ALLUSERSPROFILE", "PUBLIC", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
        "CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432", "USERNAME", "USERDOMAIN", "COMPUTERNAME", "OS",
        "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"]
_count = itertools.count(1)


def plain_path() -> str:
    """System32 and Windows PowerShell only: not the Windows folder, which holds `py.exe`."""
    s = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    return os.pathsep.join(str(x) for x in (s, s / "Wbem", s / "WindowsPowerShell" / "v1.0"))


@dataclass
class Result:
    code: int
    out: str
    err: str

    def json(self):
        return json.loads(self.out)


@dataclass
class App:
    """An app started in a Box, on its hidden desktop. `window` is a regex for `--window`."""
    name: str
    window: str
    process: str
    pid: int


class Box:
    @classmethod
    def reopen(cls, folder: Path) -> "Box":
        """The Box of an earlier run that was killed before it could close (its `running.json`), to close it now."""
        b = cls.__new__(cls)
        b.dir = Path(folder)
        b.exe, b.data, b.logs, b.workspace, b.trees = (b.dir / x for x in (EXE, "data", "logs", "workspace", "trees"))
        b.path, b._api = [], None
        b._mark = b.dir / "running.json"
        mark = json.loads(b._mark.read_text(encoding="utf-8"))
        b.desktop, b.started = mark["desktop"], [tuple(x) for x in mark["started"]]
        return b

    def __init__(self, folder: Path, exe: Path, manual: Path):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True)
        self.exe = copy_build(exe, self.dir)
        shutil.copy2(manual, self.dir / "AGENT_MANUAL.md")
        self.data, self.logs, self.workspace = self.dir / "data", self.dir / "logs", self.dir / "workspace"
        self.trees = self.dir / "trees"
        for d in (self.data, self.logs, self.workspace / "apps", self.trees, self.dir / "localappdata"):
            d.mkdir(parents=True, exist_ok=True)
        self.desktop = f"uiagent-bb-{os.getpid()}-{next(_count)}-{uuid.uuid4().hex[:4]}"
        self.started = []                       # (pid, creation time) of every process this Box started
        self.path = []                          # folders put before PATH (a fake provider CLI: `fake_claude`)
        self._api = None                        # the engine's API, once started (`api`)
        self._mark = self.dir / "running.json"  # what a later run's sweep needs if this one is killed
        self._save()

    # -- environment and commands ------------------------------------------------------------------------------
    def env(self, **more) -> dict:
        env = {k: os.environ[k] for k in KEEP if k in os.environ}
        d = self.data
        env.update(PATH=os.pathsep.join([*map(str, self.path), plain_path()]), LOCALAPPDATA=str(self.dir / "localappdata"), UIAGENT_DESKTOP=self.desktop,
                   UIAGENT_STUDIO_DIR=str(d / "studio"), UIAGENT_MODEL_DIR=str(d / "models"), UIAGENT_DOCS_ROOT=str(d / "docs"),
                   UIAGENT_MAP_DIR=str(d / "map"), UIAGENT_LOG=str(self.logs), UIAGENT_STUDIO_PORT="0",
                   UIAGENT_WORKSPACE=str(self.workspace))
        env.update({k: str(v) for k, v in more.items()})
        return env

    # -- the engine and its API ------------------------------------------------------------------------------------
    @property
    def api(self) -> Api:
        """The engine's API for this Box's data folder (tests/blackbox/api.py), started at the first use (`engine`)."""
        if self._api is None:
            self._api = self.engine()
        return self._api

    def engine(self, env: dict = None) -> Api:
        """Start the build's engine (`engine start --background`: `studio --auto` on this Box's hidden desktop, port 0)
        for this Box's data folder, or for the data folder of `env` (a clean one, for an import), and return its API.
        Its pid is recorded, so it ends at `close` even if a test does not stop it. Set `path` (`fake_claude`) before:
        the engine keeps the PATH it started with."""
        info = self.run("engine", "start", "--background", "--json", env=env).json()
        assert info["desktop"] == self.desktop and info["started_by"] == "command", info
        self.own(info["pid"])
        return Api(info["url"], self.dir / "commands.log")

    def fake_claude(self, answer: str = "Done.") -> Path:
        """A fake `claude` CLI first on this Box's PATH: call it before the engine starts. Built from fakes/claude.cs
        with .NET Framework's csc.exe, no Python. `auth status` says signed in as fake@example.invalid; a chat turn
        answers with the text in `answer.txt` (change it between turns), after `delay.txt` seconds if that file exists
        (a cancel ends the wait). It writes its arguments to `calls.txt` and each message to `inbox.txt`. No LLM is
        called. Returns its folder."""
        assert self._api is None, "fake_claude must come before the engine starts"
        if not CSC.exists():
            pytest.skip(f"csc.exe of .NET Framework 4 is not at {CSC}: no fake claude")
        folder = self.dir / "fake-claude"
        folder.mkdir()
        r = subprocess.run([str(CSC), "/nologo", "/target:exe", f"/out:{folder / 'claude.exe'}", str(FAKES / "claude.cs")],
                           capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        assert r.returncode == 0, r.stdout + r.stderr
        (folder / "answer.txt").write_text(answer, encoding="utf-8")
        self.path.insert(0, folder)
        return folder

    def add_app(self, name: str, exe, **fields) -> str:
        """Register an app with Studio (`POST /api/apps`); returns its id. `fields`: process, window, model_dir, ..."""
        rec = self.api.post("/api/apps", {"name": name, "exe": str(exe), **{k: str(v) for k, v in fields.items()}})
        return rec["id"]

    def register_notepad_pp(self, playground: bool = True) -> str:
        """Notepad++ as a Studio app of this Box, through the API, for runs that the engine starts on the Box's hidden
        desktop: an App Model folder in the Box whose `profile.json` starts Notepad++ with a settings folder of its own
        (`notepad_pp_app`), and with `playground` a playground Project (a folder in the Box), so that Test runs may
        change it. Returns the app's id."""
        need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
        settings = self.notepad_pp_app()
        model = self.dir / "npp-model"
        model.mkdir(exist_ok=True)
        (model / "profile.json").write_text(json.dumps({"new_instance": [
            "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"]}), encoding="utf-8")
        app = self.add_app("Notepad++", NOTEPAD_PP, process="notepad++.exe", window=r" - Notepad\+\+", model_dir=model)
        if playground:
            (self.dir / "playground").mkdir(exist_ok=True)
            self.api.post(f"/api/apps/{app}/projects", {"path": str(self.dir / "playground"), "playground": True})
        return app

    # -- commands ------------------------------------------------------------------------------------------------
    def run(self, *args, ok=0, timeout=300, input=None, env=None) -> Result:
        """`uiagent.exe ARGS` in this Box; asserts the exit code `ok` (None: any). Output is UTF-8 text."""
        t = time.monotonic()
        p = self.popen(*args, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL, env=env)
        try:
            out, err = p.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            procs.end_all([procs.record(p.pid)])
            raise
        r = Result(p.returncode, out, err)
        with open(self.dir / "commands.log", "a", encoding="utf-8") as f:
            f.write(f"$ uiagent.exe {subprocess.list2cmdline([str(a) for a in args])}\n-> exit {r.code} in {time.monotonic() - t:.1f} s\n{out[-4000:]}{err[-4000:]}\n")
        assert ok is None or r.code == ok, f"exit {r.code}, wanted {ok}: uiagent.exe {' '.join(map(str, args))}\n{out}\n{err}"
        return r

    def popen(self, *args, env=None, **kw) -> subprocess.Popen:
        """The exe as a process of this Box (recorded, ended at `close`). Text pipes, UTF-8."""
        kw.setdefault("stdout", subprocess.PIPE)
        kw.setdefault("stderr", subprocess.PIPE)
        p = subprocess.Popen([str(self.exe), *map(str, args)], cwd=self.dir, env=env or self.env(), text=True,
                             encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW, **kw)
        self.own(p.pid)
        return p

    def own(self, pid: int):
        """Record a process as this Box's, to be ended at `close`."""
        self.started.append(procs.record(pid))
        self._save()

    def _save(self):
        self._mark.write_text(json.dumps({"desktop": self.desktop, "started": self.started}), encoding="utf-8")

    # -- apps ----------------------------------------------------------------------------------------------------
    def launch(self, command: str, window: str, name: str, process: str, timeout=60) -> App:
        """Start a program on this Box's hidden desktop through the exe (`call ui_attach --launch --new-instance`) and wait
        for its window; the session used for that is ended again. The app is recorded for `close`."""
        session = "start-" + uuid.uuid4().hex[:6]
        self.run("call", "ui_attach", "--session", session, "--window", window, "--launch", command, "--new-instance",
                 "--no-explore", "--timeout", timeout, "--background", timeout=timeout + 60)
        self.run("session", "detach", session)
        known = {r[0] for r in self.started}             # a second app of the same program is not the first one
        ours = [x for x in self.background() if x["process"].lower() == process.lower() and x["pid"] not in known]
        assert ours, f"a new {process} not in `background list`: {self.background()}"
        pid = ours[-1]["pid"]
        self.own(pid)
        return App(name, window, process, pid)

    def background(self) -> list:
        """`background list --json`: the apps the exe started on this Box's desktop."""
        return self.run("background", "list", "--json").json()

    def demo(self, title: str = None) -> App:
        """The WinForms demo app (tests/fixtures/demo_app.ps1, copied into the Box). Its process is powershell.exe."""
        title = title or f"bb demo {uuid.uuid4().hex[:6]}"
        script = self.dir / "demo_app.ps1"
        shutil.copy2(DEMO, script)
        return self.launch(f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{script}" -Title "{title}"',
                           f"^{title}$", "demo", "powershell.exe")

    def notepad_pp_app(self) -> Path:
        """Register Notepad++ in the Box's workspace with a settings folder of its own (no update check), so that
        `--new-instance` never uses the user's settings or session. Returns the settings folder."""
        settings = self.dir / "npp-settings"
        settings.mkdir(exist_ok=True)
        (settings / "config.xml").write_text('<?xml version="1.0" encoding="UTF-8" ?>\n<NotepadPlus><GUIConfigs>'
                                             '<GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>\n',
                                             encoding="utf-8")
        app = self.workspace / "apps" / "notepad-plus-plus"
        app.mkdir(parents=True, exist_ok=True)
        (app / "app.json").write_text(json.dumps({"id": "notepad-plus-plus", "name": "Notepad++", "exe": str(NOTEPAD_PP),
                                                  "process": "notepad++.exe", "window": r" - Notepad\+\+( \[Administrator\])?$"}),
                                      encoding="utf-8")
        (app / "profile.json").write_text(json.dumps({"new_instance": [
            "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"]}), encoding="utf-8")
        return settings

    def eclipse_app(self) -> Path:
        """Register Eclipse in the Box's workspace with a `new_instance` command on a new, empty workspace and a
        configuration folder of its own (so the user's workspaces and Eclipse's own settings stay untouched), for
        `test ... --start --new-instance`. Returns the Eclipse workspace (its folder name is unique: it is the start of
        the workbench's title)."""
        need(ECLIPSE, "Eclipse", "UIAGENT_ECLIPSE")
        ws = self.dir / f"ews-{uuid.uuid4().hex[:6]}"
        ws.mkdir()
        app = self.workspace / "apps" / "eclipse"
        app.mkdir(parents=True, exist_ok=True)
        (app / "app.json").write_text(json.dumps({"id": "eclipse", "name": "Eclipse", "exe": str(ECLIPSE),
                                                  "process": "eclipse.exe", "window": "Eclipse"}), encoding="utf-8")
        (app / "profile.json").write_text(json.dumps({"new_instance": [
            "${app_exe}", "-data", str(ws), "-configuration", str(self.dir / "eclipse-config"), "-nosplash"]}),
            encoding="utf-8")
        return ws

    def add_script(self, app: str, name: str, script) -> Path:
        """Put a Script into the Box's workspace as `apps/<app>/scripts/<name>/script.json`, for `test <app>/<name>`.
        `script`: a dict, or a path to a script.json (e.g. one of tests/blackbox/scripts/)."""
        f = self.workspace / "apps" / app / "scripts" / name / "script.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(script, dict):
            f.write_text(json.dumps(script, indent=1), encoding="utf-8")
        else:
            shutil.copy2(script, f)
        return f

    def notepad_pp(self) -> App:
        """Notepad++ beside any other copy, with its own settings folder (see `notepad_pp_app`)."""
        need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
        settings = self.notepad_pp_app()
        return self.launch(f'"{NOTEPAD_PP}" -multiInst -nosession -settingsDir="{settings}"', r"Notepad\+\+$",
                           "notepad-plus-plus", "notepad++.exe")

    def eclipse(self) -> App:
        """Eclipse on a new, empty workspace in the Box (it opens on the Welcome page). Eclipse still writes to its own
        `configuration` folder and to ~/.eclipse, whatever the workspace."""
        need(ECLIPSE, "Eclipse", "UIAGENT_ECLIPSE")
        ws = self.dir / "eclipse-ws"
        ws.mkdir(exist_ok=True)
        return self.launch(f'"{ECLIPSE}" -data "{ws}" -nosplash', "Eclipse IDE", "eclipse", "eclipse.exe", timeout=240)

    # -- the witness -------------------------------------------------------------------------------------------
    def witness(self, *args, name: str = None) -> "Witness":
        """`uiagent tree --watch --background ARGS` as a context manager; see `Witness`."""
        return Witness(self, args, self.trees / f"{name or 'witness'}-{next(_count)}.jsonl")

    # -- cleaning up ---------------------------------------------------------------------------------------------
    def close(self) -> list:
        """Close what this Box started: the background apps (`background close --force`), the `call` sessions, the engine,
        then every recorded process and its children by pid. Returns what is left (should be nothing)."""
        problems = []
        try:
            apps = self.background()
            for x in apps:
                self.own(x["pid"])
            if apps:
                self.run("background", "close", "--force", "--timeout", 20, ok=None, timeout=120)
            for s in self.sessions():
                self.run("session", "detach", s, ok=None, timeout=60)
            if self._api is not None and (self.data / "studio" / "engine.json").exists():
                self._api, api = None, self._api
                api.post("/api/engine/stop", {"force": True}, ok=None, timeout=30)
                end = time.monotonic() + 30
                while (self.data / "studio" / "engine.json").exists() and time.monotonic() < end:
                    time.sleep(0.2)
            if (self.data / "studio" / "engine.json").exists():
                self.run("engine", "stop", "--force", ok=None, timeout=120)
        except Exception as e:                  # the exe misbehaving must not stop the pid clean-up below
            problems.append(f"closing through the exe: {e!r}")
        left = procs.end_all(self.started)
        if left:
            problems.append(f"still running: {[(p, procs.name(p)) for p, _ in left]}")
        if not problems:
            self._mark.unlink(missing_ok=True)
        return problems

    def sessions(self) -> list:
        r = self.run("session", "list", "--json", ok=None)
        if r.code:
            return []
        return [s["name"] for s in r.json().get("sessions", []) if s.get("running", s.get("alive", True))]


EXE = "uiagent.exe"


def copy_build(build: Path, folder: Path) -> Path:
    """Put the build under test into a Box's folder; returns the exe to run there. The one place that knows the build's
    shape: the exe, and the folder build's `_internal` beside it (the exe runs only with it)."""
    exe = Path(folder) / EXE
    shutil.copy2(build, exe)
    if (Path(build).parent / "_internal").is_dir():
        shutil.copytree(Path(build).parent / "_internal", Path(folder) / "_internal")
    return exe


def need(program: Path, name: str, variable: str):
    if not program.exists():
        pytest.skip(f"{name} is not installed at {program} (set {variable} to its exe)")


def sweep(root: Path) -> list:
    """Close the Boxes of earlier runs that were killed or stopped before closing them: every `running.json` in a run
    folder whose owner (the pytest process in `owner.json`) no longer runs. Runs going on now are never touched.
    Returns the problems; empty run folders are removed."""
    problems = []
    for run in sorted(Path(root).glob("*")) if Path(root).exists() else []:
        try:
            owner = json.loads((run / "owner.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if procs.alive(tuple(owner["process"])):
            continue
        for mark in run.glob("*/running.json"):
            problems += Box.reopen(mark.parent).close()
        if not [x for x in run.iterdir() if x.name != "owner.json"]:
            shutil.rmtree(run, ignore_errors=True)
    return problems


def exe_problem(exe: Path, head: str):
    """Why the suite must not run on this exe, with what to do; None when it is built from commit `head` (full hash).
    `exe` is the build's `uiagent.exe` (default `dist\\uiagent\\uiagent.exe`, `_internal\\` beside it); its `--version`
    must be an exe's line (`(exe`) naming that commit."""
    build = "Build it with .\\build-exe.ps1 in the repo root, or give another one with --exe PATH."
    if not Path(exe).is_file():
        return f"No uiagent.exe at {exe}. {build}"
    try:
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=120).stdout.strip()
    except OSError as e:
        return f"{exe} --version failed: {e}. {build}"
    words = out.split()
    if len(words) < 2 or words[0] != "uiagent" or "(exe" not in out:
        return f"{exe} --version printed {out!r}, not an exe's version line. {build}"
    if not head.startswith(words[1]):
        return (f"{exe} is built from commit {words[1]}, but the repo is at {head[:7]}: rebuild it. {build}")
    return None


class Witness:
    """A second exe process that watches an app's tree (`tree --watch --background`). Each tree line is parsed into
    `lines` and written raw to a file in the Box's `trees/` (kept when the test fails). Use as a context manager: on exit
    the process is ended (no end line then); `stop()` instead waits for the end line when the app closes."""

    def __init__(self, box: Box, args, file: Path):
        self.box, self.file, self.lines, self.args = box, file, [], ["tree", "--watch", "--background", *args]
        self._new = threading.Condition()

    def __enter__(self):
        self.p = self.box.popen(*self.args)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        return self

    def _read(self):
        with open(self.file, "w", encoding="utf-8") as f:
            for raw in self.p.stdout:
                f.write(raw)
                f.flush()
                with self._new:
                    self.lines.append(json.loads(raw))
                    self._new.notify_all()

    def until(self, check, seconds=60, after=-1):
        """Wait for a tree line for which `check(line)` is true; returns its index in `lines`. `after`: only lines
        after that index (the index of an earlier state, so that the states are seen in order)."""
        end = time.monotonic() + seconds
        seen = after + 1
        with self._new:
            while True:
                for i in range(seen, len(self.lines)):
                    if self.lines[i].get("event") == "tree" and check(self.lines[i]):
                        return i
                seen = len(self.lines)
                left = end - time.monotonic()
                assert left > 0 and self.p.poll() is None or seen < len(self.lines), (
                    f"the witness saw no such tree in {seconds} s ({len(self.lines)} lines, exit {self.p.poll()}): {self.file}")
                self._new.wait(min(left, 0.5) if left > 0 else 0.1)

    def ended(self, seconds=60) -> dict:
        """Wait until the watch ends by itself (the app closed, `--seconds` over); the end line."""
        self.thread.join(seconds)
        assert not self.thread.is_alive(), "the witness is still running"
        self.p.wait(10)
        return self.lines[-1]

    def trees(self):
        return [x for x in self.lines if x.get("event") == "tree"]

    def __exit__(self, *_):
        if self.p.poll() is None:
            procs.end_all([procs.record(self.p.pid)])
        self.thread.join(10)


def walk(elements):
    """Every element of a tree line's `windows` (or of a list of elements), depth first, in UIA's order."""
    for e in elements:
        yield e
        yield from walk(e["children"])


def find(line, role=None, name=None, id=None) -> list:
    """The elements of a tree line with that role / exact name / AutomationId."""
    return [e for e in walk(line["windows"]) if (role is None or e["role"] == role) and (name is None or e["name"] == name)
            and (id is None or e["id"] == id)]
