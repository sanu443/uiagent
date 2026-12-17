"""The Box: one test's own world for the exe. A new folder with a copy of `uiagent.exe` (with its `_internal` folder: the
release is a folder build) and `AGENT_MANUAL.md`, its own data,
log, map and workspace folders, its own hidden desktop, port 0 (a free one) and its own LOCALAPPDATA (sessions and
background records), in an environment without Python or the repo. Every process it starts is recorded by pid and creation
time and ended at `close`, and only those. Tests drive everything through the engine's API (`box.api`, an engine started
once per Box from its copy of the build: the Box's only start of the exe); the exe's commands (`box.run`) are for the
groups that test the command line (`CLI_GROUPS`), which `cli_starts_problem` enforces.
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

# The groups that test the command line itself, and so start the exe for a command; every other test starts it only for
# the Box's engine (`BOOTSTRAP`) and does the rest through the API (`cli_starts_problem`, applied by the `box` fixture).
CLI_GROUPS = {
    "test_cli.py": "the command line's contract: --json, exit codes 0/1/2, usage",
    "test_mcp.py": "the MCP server over stdio (`mcp`) and `call` / `session`, which are commands",
    "test_suite.py": "the suite's own promises: `--version` and the stale-exe check, the Box's clean-up after a killed run",
}
BOOTSTRAP = ("engine", "start", "--background", "--json")
USER_BOOTSTRAP = ("engine", "start", "--json")                  # an engine on the user's desktop (`engine(background=False)`)
# A test outside CLI_GROUPS that starts the exe for a command anyway, and why. Keep this short.
CLI_EXCEPTIONS = {}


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
        b.path, b._api, b.starts = [], None, []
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
        self.starts = []                        # the arguments of every start of the exe (`cli_starts_problem`)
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

    def engine(self, env: dict = None, background: bool = True) -> Api:
        """Start the build's engine (`engine start --background`: `studio --auto` on this Box's hidden desktop, port 0)
        for this Box's data folder, or for the data folder of `env` (a clean one, for an import), and return its API.
        `background=False`: on the user's desktop (`engine start`; a test of which desktop the engine is on). Its pid is
        recorded, so it ends at `close` even if a test does not stop it. Set `path` (`fake_claude`) before: the engine
        keeps the PATH it started with."""
        info = self.run(*(BOOTSTRAP if background else USER_BOOTSTRAP), env=env).json()
        desktop = (env or {}).get("UIAGENT_DESKTOP", self.desktop) if background else "Default"
        assert info["desktop"] == desktop and info["started_by"] == "command", info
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
        self.starts.append(tuple(map(str, args)))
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
        """Start a program on this Box's hidden desktop through the API (a session's `ui_attach` with `launch` and
        `new_instance`) and wait for its window; the session used for that is closed again. The app is recorded for
        `close`."""
        session = "start-" + uuid.uuid4().hex[:6]
        out = self.api.post(f"/api/sessions/{session}/attach", {
            "args": {"window": window, "launch": command, "new_instance": True, "explore": False, "timeout": timeout},
            "background": True, "timeout": timeout + 60}, timeout=timeout + 90)
        assert out["ok"], f"{name} did not start: {out}"
        self.api.delete(f"/api/sessions/{session}")
        known = {r[0] for r in self.started}             # a second app of the same program is not the first one
        ours = [x for x in self.background() if x["process"].lower() == process.lower() and x["pid"] not in known]
        assert ours, f"a new {process} not in `background list`: {self.background()}"
        pid = ours[-1]["pid"]
        self.own(pid)
        return App(name, window, process, pid)

    def background(self) -> list:
        """`GET /api/background`: the apps uiagent started on this Box's desktop."""
        return self.api.get("/api/background")["apps"]

    def discard_apps(self, api: Api = None):
        """Close every app of this Box's desktop, with what is unsaved in it. An app with unsaved text asks "Save?" and nobody
        answers, so it is ended at once; Eclipse gets its time to close (killed, it could leave its own files half written)."""
        api = api or self.api
        apps = (api.get("/api/background", ok=None) or {}).get("apps", [])
        for pids, seconds in (([x["pid"] for x in apps if x["process"].lower() != "eclipse.exe"], 0),
                              ([x["pid"] for x in apps if x["process"].lower() == "eclipse.exe"], 20)):
            if pids:
                api.post("/api/background/close", {"pids": pids, "force": True, "timeout": seconds}, ok=None, timeout=120)

    def demo(self, title: str = None, options: str = "") -> App:
        """The WinForms demo app (tests/fixtures/demo_app.ps1, copied into the Box; `options`: its own, "-StartPage"). Its
        process is powershell.exe."""
        title = title or f"bb demo {uuid.uuid4().hex[:6]}"
        script = self.dir / "demo_app.ps1"
        shutil.copy2(DEMO, script)
        return self.launch(f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{script}" -Title "{title}" {options}',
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
    def witness(self, window: str = None, process: str = None, pid: int = None, wait: float = 5, seconds: float = None,
                name: str = None) -> "Witness":
        """The tree watch of an app on this Box's hidden desktop (`POST /api/read/tree/watch`), as a context manager; see
        `Witness`. The app by `window` (a title regex), `process` or `pid`; `wait`: seconds for its window to appear."""
        app = {k: v for k, v in (("window", window), ("process", process), ("pid", pid)) if v is not None}
        return Witness(self, {**app, "background": True, "wait_window": wait, "seconds": seconds},
                       self.trees / f"{name or 'witness'}-{next(_count)}.jsonl")

    # -- cleaning up ---------------------------------------------------------------------------------------------
    def close(self) -> list:
        """Close what this Box started: the background apps, the sessions and the engine through the engine's API (an
        engine that runs for the Box's data folder, also one of a killed run), else through the exe's commands (a test
        of the command line that never started the engine); then every recorded process and its children by pid.
        Returns what is left (should be nothing)."""
        problems = []
        family = procs.descendants(self.started)    # now: once its parent is gone, a child that is still ending has no family
        try:
            api = self._running_engine()        # (`_api` may be an engine a test stopped)
            if api is not None:
                self._close_through(api)
            elif self.starts:                   # (a Box that never ran the exe has nothing of it to close)
                self._close_through_commands()
        except Exception as e:                  # the exe misbehaving must not stop the pid clean-up below
            problems.append(f"closing through the exe: {e!r}")
        left = procs.end_all([*self.started, *family])
        if left:
            problems.append(f"still running: {[(p, procs.name(p)) for p, _ in left]}")
        if not problems:
            self._mark.unlink(missing_ok=True)
        return problems

    def _running_engine(self):
        """The API of the engine that runs for this Box's data folder (`engine.json`), or None."""
        try:
            info = json.loads((self.data / "studio" / "engine.json").read_text(encoding="utf-8"))
            api = Api(info["url"], self.dir / "commands.log", timeout=30)
            api.get("/api/engine")
            return api
        except Exception:                       # no record, or a stale one: no engine
            return None

    def _close_through(self, api: Api):
        apps = api.get("/api/background", ok=None) or {}
        for x in apps.get("apps", []):
            self.own(x["pid"])
        self.discard_apps(api)
        for s in (api.get("/api/sessions", ok=None) or {}).get("sessions", []):
            if s.get("running"):
                api.delete(f"/api/sessions/{s['name']}", ok=None, timeout=60)
        self._api = None
        api.post("/api/engine/stop", {"force": True}, ok=None, timeout=30)
        end = time.monotonic() + 30
        while (self.data / "studio" / "engine.json").exists() and time.monotonic() < end:
            time.sleep(0.2)

    def _close_through_commands(self):
        """The same by the exe's commands, for a Box whose engine never ran (the command-line groups)."""
        apps = self.run("background", "list", "--json", ok=None).json()
        for x in apps:
            self.own(x["pid"])
        if apps:
            self.run("background", "close", "--force", "--timeout", 20, ok=None, timeout=120)
        r = self.run("session", "list", "--json", ok=None)
        for s in ([] if r.code else r.json().get("sessions", [])):
            if s.get("running", s.get("alive", True)):
                self.run("session", "detach", s["name"], ok=None, timeout=60)
        if (self.data / "studio" / "engine.json").exists():
            self.run("engine", "stop", "--force", ok=None, timeout=120)


def cli_starts_problem(file: str, test: str, starts) -> str:
    """Why a test broke the rule "the command line only to test the command line": the exe's starts (`Box.starts`) of a
    test in `file` other than the engine's `BOOTSTRAP`, unless `file` is a CLI group or the test an exception. None when
    it kept it."""
    if file in CLI_GROUPS or (file, test) in CLI_EXCEPTIONS:
        return None
    other = [" ".join(s) for s in starts if tuple(s) not in (BOOTSTRAP, USER_BOOTSTRAP)]
    if not other:
        return None
    return (f"{file}::{test} started the exe for {len(other)} command(s) ({'; '.join(other[:5])}): use the engine's API "
            "(AGENT_MANUAL.md, API REFERENCE); only the command-line groups start the exe (box.CLI_GROUPS)")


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
    """The engine's tree watch of an app (`POST /api/read/tree/watch`, a long operation of kind `watch`), read in a thread
    from its event stream: each `tree` event is parsed into `lines` and written raw to a file in the Box's `trees/` (kept
    when the test fails); the last line is the `done` event. Use as a context manager: the watch starts at once and waits
    for its app's window (`wait`); on exit it is cancelled; `ended()` instead waits for it to end by itself (the app
    closed, `seconds` over)."""

    def __init__(self, box: Box, body: dict, file: Path):
        self.box, self.file, self.lines, self.body = box, file, [], {k: v for k, v in body.items() if v is not None}
        self.id, self.error = None, None
        self._new = threading.Condition()

    def __enter__(self):
        api = self.box.api
        self.thread = threading.Thread(target=self._read, args=(api,), daemon=True)
        self.thread.start()
        return self

    def _read(self, api):
        try:
            started = api.post("/api/read/tree/watch", {**self.body, "wait": False},
                               timeout=self.body.get("wait_window", 5) + 120)
            if not started.get("id"):
                raise AssertionError(f"the watch did not start: {started}")
            self.id = started["id"]
            with open(self.file, "w", encoding="utf-8") as f:
                for event in api.events("GET", f"/api/operations/{self.id}/events", timeout=3600):
                    f.write(json.dumps(event) + "\n")
                    f.flush()
                    with self._new:
                        self.lines.append(event)
                        self._new.notify_all()
        except Exception as e:                  # noqa: BLE001 - said by `until` / `ended`
            self.error = e
        finally:
            with self._new:
                self._new.notify_all()

    def running(self) -> bool:
        return self.thread.is_alive()

    def until(self, check, seconds=60, after=-1):
        """Wait for a tree line for which `check(line)` is true; returns its index in `lines`. `after`: only lines
        after that index (the index of an earlier state, so that the states are seen in order)."""
        end = time.monotonic() + seconds
        seen = after + 1
        with self._new:
            while True:
                for i in range(seen, len(self.lines)):
                    if self.lines[i].get("type") == "tree" and check(self.lines[i]):
                        return i
                seen = len(self.lines)
                left = end - time.monotonic()
                assert left > 0 and self.thread.is_alive() or seen < len(self.lines), (
                    f"the witness saw no such tree in {seconds} s ({len(self.lines)} lines, "
                    f"{'running' if self.thread.is_alive() else f'ended: {self.error or self.lines[-1:]}'}): {self.file}")
                self._new.wait(min(left, 0.5) if left > 0 else 0.1)

    def ended(self, seconds=60) -> dict:
        """Wait until the watch ends by itself (the app closed, `seconds` over); its `done` event."""
        self.thread.join(seconds)
        assert not self.thread.is_alive(), "the witness is still running"
        assert not self.error, f"the witness failed: {self.error!r}"
        return self.lines[-1]

    def trees(self):
        return [x for x in self.lines if x.get("type") == "tree"]

    def __exit__(self, *_):
        if self.thread.is_alive() and self.id:
            try:
                self.box.api.post(f"/api/operations/{self.id}/cancel", ok=None, timeout=30)
            except Exception:                   # noqa: BLE001 - the engine gone: the thread ends with its stream
                pass
        self.thread.join(30)


def walk(elements):
    """Every element of a tree line's `windows` (or of a list of elements), depth first, in UIA's order."""
    for e in elements:
        yield e
        yield from walk(e["children"])


def find(line, role=None, name=None, id=None) -> list:
    """The elements of a tree line with that role / exact name / AutomationId."""
    return [e for e in walk(line["windows"]) if (role is None or e["role"] == role) and (name is None or e["name"] == name)
            and (id is None or e["id"] == id)]
