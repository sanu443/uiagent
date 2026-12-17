"""Projects: the documents or workspaces an app opens (a vFlash project, an Eclipse workspace), registered per app.

    %LOCALAPPDATA%/uiagent/studio/projects/<app>.json   {"projects": [{id, name, path, playground, created}]}

The registry is this PC's, like apps.json: a path is where the Project is on this PC. A playground Project
(`playground: true`, at most one per app) is the app's Sandbox: Test runs use it (repair.py).

Scope of a Script (`script.json`): `"scope": "general"` (the app's, any Project) or `"scope": "project"` with
`"project": <id>`. A Project Script always has the Project path as a Parameter marked `"project": true` (kind folder or
file); a general Script may have one too, which "Run on this Project" fills. `scoped` applies these rules to every
Script an agent hands over in a chat: a chat started on a Project makes a Project Script; a Project Script stays one
until the agent's block says `"scope": "general"` (ticket 17: the agent proposes the new Parameters and the user
approves first), which makes it general and empties the Project path's default.

"Recently used here": the general Scripts whose run records on this PC (runs.py) name the Project.

Running on a Project (`run_body`, `from_values`, `ensure_open`): the marked Parameter gets the Project's path; the
run's target is the marked Parameter's value (`from_values`: a registered Project, else an unregistered one by its
folder name). When the app isn't running, it is started with the App Model profile's `"open_project"` command line
(`start_command`) when there is one; started plainly with nothing open, the open-Project Capability opens the target,
and with neither the run is refused (`Ask`). After attaching, `detect` reads which Project the app has open (a
registered Project whose path, else folder name, is in a window title; else the Project Studio started this very
process on with the start command, `note_started` / `started_on`, for apps whose titles name only a document);
nothing detected and no title showing the target (`shows`) counts as an unknown Project open. Another or unknown one open -> `Ask` (the server answers 409
`project_open`) unless the request says `switch` ("here": the user saw the target is open, run):
"open" runs the App Model's open-Project Capability (`capabilities/*.json` with `"opens_project": true`; its Parameter
marked `project`, else its first one, gets the path) in the running app; "restart" (only after the user saw the
unsaved-work warning) closes the app and starts it on the Project (`restart`). Detection, opening and restarting are
injectable (the server's `project_probe`, `project_opener`, `app_restarter`).
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from .. import background as B
from .. import script as SC
from . import runs as R
from . import scripts as SS
from .store import _read_json, _write_json, is_uri, locked, slug, start_uri, studio_dir


class Ask(Exception):
    """The user must decide before the run goes on; `payload` is the 409 body."""

    def __init__(self, payload: dict):
        super().__init__(payload.get("error", "a decision is needed"))
        self.payload = payload


# ------------------------------------------------------------------------------ the registry

def _file(a: dict) -> Path:
    return studio_dir() / "projects" / f"{slug(a['id'])}.json"


def list_projects(a: dict) -> list:
    return list(_read_json(_file(a), {}).get("projects") or [])


def get(a: dict, pid: str) -> dict:
    for p in list_projects(a):
        if p["id"] == pid:
            return p
    raise KeyError(f"no Project {pid!r}")


def playground(a: dict) -> Optional[dict]:
    return next((p for p in list_projects(a) if p.get("playground")), None)


def _store(a: dict, items: list) -> None:
    _write_json(_file(a), {"projects": items})


@locked
def save(a: dict, data: dict, pid: Optional[str] = None) -> dict:
    """Import a Project (no `pid`: its path must exist) or change its name / playground flag."""
    items = list_projects(a)
    if pid is None:
        path = str(data.get("path") or "").strip().strip('"')
        if not path or not os.path.exists(path):
            raise ValueError(f"no file or folder {path or '(none)'}")
        name = str(data.get("name") or "").strip() or Path(path).name or path
        base, n, taken = slug(name) or "project", 2, {p["id"] for p in items}
        pid = base
        while pid in taken:
            pid, n = f"{base}-{n}", n + 1
        rec = {"id": pid, "name": name, "path": path, "playground": False, "created": time.strftime("%Y-%m-%d %H:%M")}
        items.append(rec)
    else:
        rec = next((p for p in items if p["id"] == pid), None)
        if rec is None:
            raise KeyError(f"no Project {pid!r}")
        if str(data.get("name") or "").strip():
            rec["name"] = data["name"].strip()
    if "playground" in data:
        rec["playground"] = bool(data["playground"])
        if rec["playground"]:                    # one playground per app
            for p in items:
                if p is not rec:
                    p["playground"] = False
    _store(a, items)
    return rec


@locked
def delete(a: dict, pid: str) -> None:
    """Forget a Project (its files stay). Refused while it has Scripts: they would be listed nowhere."""
    get(a, pid)
    if scripts_of(a, pid):
        raise ValueError("this Project has its own Scripts: make them general or delete them first")
    _store(a, [p for p in list_projects(a) if p["id"] != pid])


def scripts_of(a: dict, pid: str) -> list:
    return [s for s in SS.list_scripts(a) if s.get("project") == pid]


def recent(a: dict, pid: str) -> list:
    """General Scripts already run on this Project on this PC, the most recently run first."""
    out = []
    for s in SS.list_scripts(a):
        if s.get("project"):
            continue
        last = next((r["at"] for r in R.list_runs(a, s["id"]) if r.get("project") == pid), None)
        if last:
            out.append({**s, "last_run": last})
    return sorted(out, key=lambda s: s["last_run"], reverse=True)


def page(a: dict, pid: str) -> dict:
    return {"project": get(a, pid), "scripts": scripts_of(a, pid), "recent": recent(a, pid)}


# ------------------------------------------------------------------------------ scope and the Project Parameter

def project_param(script: dict) -> Optional[str]:
    """The name of the Parameter marked as the Project path, or None."""
    return next((p["name"] for p in script.get("params") or [] if isinstance(p, dict) and p.get("project")), None)


def _with_project(script: dict, project: dict) -> dict:
    params = [dict(p) for p in script.get("params") or []]
    kind = "file" if os.path.isfile(project["path"]) else "folder"
    mark = next((p for p in params if p.get("project")), None)
    if mark is None:
        names, name, n = {p.get("name") for p in params}, "project_path", 2
        while name in names:
            name, n = f"project_path_{n}", n + 1
        params.append({"name": name, "label": "Project", "kind": kind, "project": True, "group": "Project",
                       "default": project["path"]})
    else:
        mark.setdefault("kind", kind)
        if not mark.get("default"):
            mark["default"] = project["path"]
    return {**script, "scope": "project", "project": project["id"], "params": params}


def _general(script: dict, cur: Optional[dict] = None) -> dict:
    """General: no Project; the Project path stays a Parameter (kept from `cur` when the agent left it out), empty."""
    params = list(script.get("params") or [])
    if cur and cur.get("project") and not project_param(script):
        params += [p for p in cur.get("params") or [] if p.get("project")]
    params = [dict(p, default="") if p.get("project") else p for p in params]
    return {**{k: v for k, v in script.items() if k != "project"}, "scope": "general", "params": params}


def scoped(a: dict, chat: dict, script: dict) -> dict:
    """The agent's Script with its scope settled: a Project chat's new Script and a Project Script's revisions stay
    on that Project unless the block says "scope": "general"; the agent can't move a Script to another Project."""
    cur = None
    if chat.get("script"):
        try:
            cur = SS.get(a, chat["script"])["script"]
        except KeyError:
            cur = None
    pid = (cur or {}).get("project") if cur is not None else chat.get("project")
    if script.get("scope") == "general" or not pid:
        return _general(script, cur)
    try:
        return _with_project(script, get(a, pid))
    except KeyError:                              # the Project was forgotten: keep the scope, no path to fill in
        return {**script, "scope": "project", "project": pid}


def context(a: dict, chat: dict, conv, sent: str) -> str:
    """Tell a fresh CLI conversation of a Project chat which Project it is about (once per conversation)."""
    pid = chat.get("project")
    if chat.get("script"):
        try:
            pid = SS.get(a, chat["script"])["script"].get("project")
        except KeyError:
            pid = None
    if not pid or getattr(conv, "studio_project", None) == pid:
        return sent
    try:
        p = get(a, pid)
    except KeyError:
        return sent
    conv.studio_project = pid
    return (f"This chat is about a Script specific to the Project {p['name']!r} at {p['path']}. Studio keeps the "
            "Project path as a Parameter marked \"project\": true and the Script's scope \"project\".\n\n" + sent)


# ------------------------------------------------------------------------------ running on a Project

def target(a: dict, script: dict, body: dict) -> Optional[dict]:
    """The Project a run is for: the one asked for, else the Script's own Project."""
    pid = body.get("project") or script.get("project")
    return get(a, pid) if pid else None


def by_path(a: dict, path: str) -> dict:
    """The registered Project at `path`, else an unregistered one {id: None, name: its folder name, path}."""
    hit = next((p for p in list_projects(a) if same(p["path"], path)), None)
    return hit or {"id": None, "name": Path(str(path).rstrip("\\/")).name or str(path), "path": str(path)}


def from_values(a: dict, script: dict, values: dict) -> Optional[dict]:
    """The Project a run's values point at: the marked Project Parameter's value (typed or filled in), or None."""
    name = project_param(script)
    path = str((values or {}).get(name) or "").strip() if name else ""
    return by_path(a, path) if path else None


def run_body(a: dict, sid: str, body: dict) -> tuple:
    """(body with the Project path filled into the marked Parameter, the Project or None)."""
    script, _ = R._script(a, sid, bool(body.get("published")))
    project = target(a, script, body)
    name = project_param(script)
    if project and name:
        body = {**body, "values": {**(body.get("values") or {}), name: project["path"]}}
    return body, project


def form(a: dict, sid: str, fm: dict, pid: Optional[str]) -> dict:
    """The Parameter form with the Project path filled in when it is opened for a Project ("Run on this Project")."""
    script, _ = R._script(a, sid, bool(fm.get("published")))
    project = target(a, script, {"project": pid})
    name = project_param(script)
    out = {**fm, "project": project["id"] if project else None, "project_param": name}
    if project and name:
        out["values"] = {**fm["values"], name: project["path"]}
    return out


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(str(path))).rstrip("\\/")


def same(x: Optional[str], y: Optional[str]) -> bool:
    return bool(x and y) and _norm(x) == _norm(y)


def _titles(backend) -> list:
    """Each window's UIA Name and its Win32 caption (`title`): SWT names the shell after the product
    ("Eclipse SDK"); only the caption shows the workspace."""
    return [t for w in backend.snapshot().children for t in {str(w.name or ""), str(w.title or "")} if t]


def shows(backend, project: dict) -> bool:
    """Does a window title of the running app show `project` (its path, else its folder name as a word)?"""
    titles = _titles(backend)
    if any(_norm(project["path"]) in os.path.normcase(t) for t in titles):
        return True
    name = Path(project["path"]).name.lower()
    word = re.compile(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])") if name else None
    return bool(word) and any(word.search(t.lower()) for t in titles)


def process_started(pid) -> Optional[float]:
    """When process `pid` started (Win32 GetProcessTimes, 100 ns units), None when no such process runs. With the
    pid it names one process: a later process that reuses the pid has another start time."""
    if not pid:
        return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    h = k32.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        code, times = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:     # STILL_ACTIVE
            return None
        if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in times)):
            return None
        return float((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
    finally:
        k32.CloseHandle(h)


def _started_file(a: dict) -> Path:
    return studio_dir() / "started" / f"{slug(a['id'])}.json"


def note_started(a: dict, project: dict, pid) -> None:
    """Studio just started the app on `project` (the profile's start command) as process `pid`: remember it, so
    that instance counts as showing the Project while it runs (`started_on`), for apps whose window titles name a
    document and never the Project folder (Excel: "Book1 - Excel")."""
    when = process_started(pid)
    if when is not None:
        _write_json(_started_file(a), {"pid": int(pid), "started": when, "path": project["path"],
                                       "at": time.strftime("%Y-%m-%d %H:%M:%S")})


def started_on(a: dict, pid) -> Optional[str]:
    """The Project path Studio started process `pid` on, when it is still that process; else None."""
    rec = _read_json(_started_file(a), {}) or {}
    if not pid or rec.get("pid") != pid or rec.get("started") is None:
        return None
    return rec.get("path") if process_started(pid) == rec["started"] else None


def started_pid(a: dict, project: dict) -> Optional[int]:
    """The process Studio started on `project` and which still runs, else None (pins a chat's MCP server to it)."""
    rec = _read_json(_started_file(a), {}) or {}
    pid = rec.get("pid")
    return pid if pid and same(started_on(a, pid), project["path"]) else None


def detect(a: dict, backend) -> Optional[str]:
    """The path of the registered Project the running app shows in a window title (path first, then folder name);
    with no title naming one, the Project Studio started this very process on (`started_on`)."""
    titles = _titles(backend)
    low = [t.lower() for t in titles]
    items = list_projects(a)
    for p in sorted(items, key=lambda p: -len(p["path"])):
        if any(_norm(p["path"]) in os.path.normcase(t) for t in titles):
            return p["path"]
    for p in items:
        word = re.compile(r"(?<![\w.])" + re.escape(Path(p["path"]).name.lower()) + r"(?![\w.])")
        if any(word.search(t) for t in low):
            return p["path"]
    path = started_on(a, getattr(backend, "pid", None))
    return next((p["path"] for p in items if same(p["path"], path)), None)


def capability(a: dict) -> Optional[dict]:
    """The App Model's open-Project Capability (verified ones first), or None."""
    caps = [_read_json(f, {}) for f in sorted((Path(a["model_dir"]) / "capabilities").glob("*.json"))]
    caps = [c for c in caps if isinstance(c, dict) and c.get("opens_project")]
    caps.sort(key=lambda c: c.get("status") != "verified")
    return caps[0] if caps else None


def open_in_app(a: dict, backend, project: dict) -> bool:
    """Open `project` in the running app through the open-Project Capability; False when there is none or it failed."""
    cap = capability(a)
    if cap is None:
        return False
    cap = SC.opened(cap)
    if not cap["params"]:
        return False
    name = project_param(cap) or cap["params"][0]["name"]
    done = [ev for ev in SC.run(cap, {name: project["path"]}, backend) if ev["type"] == "done"]
    return bool(done and done[-1]["ok"])


def start_command(a: dict, project: dict) -> Optional[list]:
    """The command line that starts the app on `project`, when the App Model's profile (`profile.json`) says how:
    `"open_project": ["${app_exe}", "-data", "${project}"]`; else `"new_instance": ["${app_exe}", "/x"]`, for an app
    whose Projects are folders of documents with nothing to open (Excel and its scratch folder): a new instance
    started for the Project is that Project's (`note_started`). None when the profile says neither."""
    prof = _read_json(Path(a["model_dir"]) / "profile.json", {}) or {}
    prof = prof if isinstance(prof, dict) else {}
    cmd = prof.get("open_project")
    if not isinstance(cmd, list) or not cmd or not any("${project}" in str(x) for x in cmd):
        cmd = prof.get("new_instance")
    if not isinstance(cmd, list) or not cmd:
        return None
    return R.expand(a, cmd, prof, project["path"])


def starts_apart(a: dict) -> bool:
    """The Project start command is the profile's `new_instance` (no `open_project` naming `${project}`): an instance
    with data of its own, which may start beside a copy the user has open, as `--new-instance` does."""
    prof = _read_json(Path(a["model_dir"]) / "profile.json", {}) or {}
    prof = prof if isinstance(prof, dict) else {}
    cmd = prof.get("open_project")
    uses_project = isinstance(cmd, list) and cmd and any("${project}" in str(x) for x in cmd)
    return not uses_project and isinstance(prof.get("new_instance"), list) and bool(prof["new_instance"])


CLOSE_WAIT = 20.0           # seconds an app gets to end after it was asked to close
CLOSE_POLL = 0.05           # between two looks at the processes (a look takes about 10 ms)


def _running_here(proc: str) -> set:
    """The pids of program `proc` that a restart on this desktop waits for: not a copy whose windows are on another
    desktop (nor the helpers it started), nor another signed-in user's."""
    shown = {}
    for w in B.windows():
        shown.setdefault(w["pid"], set()).add(w["desktop"])
    here = {pid for pid, desktops in shown.items() if B.here() in desktops}
    away = set(shown) - here
    return {pid for pid, parent, exe in B.processes() if exe.lower() == proc.lower()
            and (pid in here or (pid not in away and parent not in away and B.same_session(pid)))}


def _close(a: dict, proc: str) -> None:
    """Ask the app to close, as a click on X does (never by force), and return once its processes have ended;
    RuntimeError when one still runs after `CLOSE_WAIT`. Not with `taskkill`: on a desktop of our own it said SUCCESS and
    closed none of three apps (2026-12-17), and it doesn't choose between copies on several desktops."""
    old = _running_here(proc)
    ask = B.ask_to_close(old)
    end = time.monotonic() + CLOSE_WAIT
    while old & {pid for pid, _, exe in B.processes() if exe.lower() == proc.lower()}:
        if time.monotonic() >= end:
            raise RuntimeError(f"{a.get('name') or proc} is still open {CLOSE_WAIT:g} s after it was asked to close, and "
                               "may be asking something (about unsaved work?): nothing was started. Answer it or close "
                               "it yourself, then run again")
        time.sleep(CLOSE_POLL)
        ask()


def restart(a: dict, project: dict, new_instance: bool = False) -> None:
    """Close the app and start it on the Project (the fallback, after the user accepted losing unsaved work): with
    the profile's start command, else the Project path as the only argument. On the hidden desktop an app that the user
    has open too raises `background.AlreadyOpen` unless `new_instance`, before anything is closed. On the user's desktop
    the app starts as soon as the old one has ended; one that stays open is a RuntimeError and nothing starts (`_close`)."""
    proc, exe = a.get("process") or "", a.get("exe") or ""
    if B.hidden():
        B.check_open(a, new_instance, restart=True)
        B.close_here(a)
        return B.start(a, new_instance, command=start_command(a, project) or [exe, project["path"]])
    if proc:
        _close(a, proc)
    if is_uri(exe) and not start_command(a, project):
        return start_uri(exe)             # a URI app takes no Project argument
    if not os.path.isfile(exe):
        raise RuntimeError(f"can't start the app: {exe or '(no path)'} is not a program on this PC")
    subprocess.Popen(start_command(a, project) or [exe, project["path"]], cwd=str(Path(exe).parent))


def ensure_open(a: dict, project: dict, backend, switch: Optional[str], reattach: Callable,
                probe: Callable = detect, opener: Callable = open_in_app, restarter: Callable = restart,
                started: bool = False, started_on_project: bool = False) -> tuple:
    """(backend, status text or None) once the app has `project` open, else `Ask` (nothing runs):

    - `probe` names the target, or names nothing but a window title shows the target (`shows`): run.
    - `started_on_project` (Studio just started the app with the profile's start command): run.
    - `started` with nothing open: open it through the open-Project Capability; no Capability -> ask (the user opens it
      by hand and answers `switch: "here"`).
    - Another Project open (named, or unknown: nothing detected and no title shows the target): ask, unless `switch` is
      "open" (through the Capability; a failure asks again, now for a restart), "restart", or "here" (the user saw
      the target is open)."""
    if switch == "here":
        return backend, None
    cur = probe(a, backend)
    if (cur and same(cur, project["path"])) or (not cur and (started_on_project or shows(backend, project))):
        return backend, None
    can = capability(a) is not None or opener is not open_in_app
    app = a.get("name") or "the app"
    ask = {"open": cur, "target": project["path"], "can_open": can,
           "warning": f"Restarting {app} closes {cur or 'what it has open'}; unsaved work in it is lost."}

    def opened():
        if opener(a, backend, project):
            now = probe(a, backend)
            return same(now, project["path"]) or (not now and shows(backend, project))
        return False

    if switch == "restart":
        restarter(a, project)
        backend = reattach()
        B.save()                                        # what a launcher started, as in runs.start_or_attach
        return backend, f"Restarted {app} with {project['name']}"
    if (switch == "open" or (started and not cur)) and can:
        if opened():
            return backend, f"Opened {project['name']} in {app}"
        raise Ask({"error": f"could not open {project['name']} in the running {app}",
                   "project_open": {**ask, "can_open": False, "open_failed": True}})
    if started and not cur:
        raise Ask({"error": f"{app} started without {project['name']} open and Studio has no way to open it (no "
                            "open-Project Capability in the App Model, no start command in its profile): open "
                            f"{project['path']} in {app}, then run again",
                   "project_open": {**ask, "started": True}})
    if switch == "open":
        raise Ask({"error": f"{app} has {cur or 'another Project'} open and the App Model can't open another "
                            "Project in it", "project_open": ask})
    if not cur:
        raise Ask({"error": f"{app} may have another Project open: no window shows {project['name']}",
                   "project_open": {**ask, "unknown": True}})
    raise Ask({"error": f"{app} has another Project open: {cur}", "project_open": ask})
