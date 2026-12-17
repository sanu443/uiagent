"""Studio's data: registered apps, settings, the App Model of each app (read-only here) and its Scripts.

On disk (Studio's own state; App Models stay where uiagent.explore keeps them):
  %LOCALAPPDATA%\\uiagent\\studio\\apps.json      [{id, name, exe, window, process, model_dir, docs_dir}]
  %LOCALAPPDATA%\\uiagent\\studio\\settings.json  {provider, models: {copilot, claude}, copilot_host, copilot_path, copilot_signin, tools, sidebar, docs_root}
  <docs_root>/<app id>/                            the app's documentation (one folder for all apps: docs_root())
  <model_dir>/scripts/<group>/<name>.py            Python Scripts (header line: see uiagent/script.py); step lists: scripts.py
  <model_dir>/scripts/<group>/<name>.params.json   the Script's Parameter file (values it runs with)
"""
from __future__ import annotations

import ctypes
import functools
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from .. import script as SC
from ..jsonfile import read_json, replace_file, write_json
from ..model import REACTION_SECONDS

try:
    from ..explore.appmodel import models_dir
except Exception:  # explore is optional for Studio
    def models_dir() -> Path:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "models"

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "sample"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def studio_dir() -> Path:
    d = Path(os.environ.get("UIAGENT_STUDIO_DIR") or
             Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "studio")
    d.mkdir(parents=True, exist_ok=True)
    return d


_read_json = read_json         # the JSON file helpers (uiagent/jsonfile.py) under the names Studio's modules use


# Read-modify-write of Studio's JSON files (Projects registry, a Script's revisions, sets, publish pointer) runs
# under this lock: the HTTP server is threaded, and two requests must not both take the same next number or
# lose each other's change. Reentrant, so a locked function may call another.
WRITE_LOCK = threading.RLock()


def locked(fn):
    """Run `fn` holding WRITE_LOCK."""
    @functools.wraps(fn)
    def wrapper(*args, **kw):
        with WRITE_LOCK:
            return fn(*args, **kw)
    return wrapper


_replace, _write_json = replace_file, write_json


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "app"


# --------------------------------------------------------------------- settings

# tools: uiagent MCP tools a new chat starts with (providers.READ_TOOLS: start the app and read it); `tools_chosen` beside it in
# the file: somebody chose that list. sidebar: "left" (default) or "right".
# chat_context_chars: past this many characters of history a chat's older turns are condensed (chats.condense).
# copilot_path: a copilot.exe to run instead of the one that comes with uiagent; copilot_signin: "own" (uiagent's own
# COPILOT_HOME) or "shared" (the user's own Copilot sign-in and settings); copilot_token_env: the token variable
# (GH_TOKEN, ...) the user chose as Copilot's sign-in, else none reaches Copilot. See uiagent/copilotcli.py.
# approval_wait: seconds an agent's action waits for the user's Approval before it counts as a no (studio/approvals.py).
# docs_root: the one folder holding every app's documentation (`<docs_root>/<app id>`); see docs_root().
DEFAULT_SETTINGS = {"provider": "copilot", "models": {"copilot": None, "claude": "sonnet"},
                    "copilot_host": "", "copilot_path": "", "copilot_signin": "own", "copilot_token_env": "",
                    "tools": None, "sidebar": "left", "chat_context_chars": 200000,
                    "approval_wait": 300, "docs_root": ""}


def settings() -> dict:
    from .providers import READ_TOOLS
    s = dict(DEFAULT_SETTINGS)
    s.update(_read_json(studio_dir() / "settings.json", {}))
    chosen, tools = s.pop("tools_chosen", False), s.get("tools")
    # Any save used to write the default list into the file; up to 2026-12-17 that default could attach but not start
    # (the first one also had no ui_log).
    old = (set(READ_TOOLS) - {"ui_start"}, set(READ_TOOLS) - {"ui_start", "ui_log"})
    if not isinstance(tools, list) or not chosen and set(tools) in old:
        s["tools"] = list(READ_TOOLS)
    return s


def docs_root() -> Path:
    """The one documentation folder of all apps: UIAGENT_DOCS_ROOT, else the `docs_root` setting, else
    %LOCALAPPDATA%\\uiagent\\docs. An app's docs are `<docs_root>/<app id>` (save_app); nobody picks a folder per app."""
    root = os.environ.get("UIAGENT_DOCS_ROOT") or _read_json(studio_dir() / "settings.json", {}).get("docs_root")
    return Path(root or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "docs")


SETTING_CHOICES = {"provider": ("copilot", "claude"), "sidebar": ("left", "right"), "copilot_signin": ("own", "shared")}


def check_settings(patch: dict) -> None:
    """A patch from outside (POST /api/settings, `settings set`): ValueError naming the first key that is unknown or
    has a value it can't take, so that nothing is saved."""
    for k, v in patch.items():
        if k not in DEFAULT_SETTINGS:
            raise ValueError(f"no setting {k!r}; there are: {', '.join(DEFAULT_SETTINGS)}")
        if k in SETTING_CHOICES and v not in SETTING_CHOICES[k]:
            raise ValueError(f"{k} is one of: {', '.join(SETTING_CHOICES[k])}")
        if k == "models":
            if not isinstance(v, dict):
                raise ValueError("models is {provider: model}")
            for other in set(v) - set(DEFAULT_SETTINGS["models"]):
                raise ValueError(f"models.{other}: no such provider; there are: {', '.join(DEFAULT_SETTINGS['models'])}")
        if isinstance(DEFAULT_SETTINGS[k], int) and (not isinstance(v, int) or isinstance(v, bool)):
            raise ValueError(f"{k} is a number")
        if k == "tools" and not (v is None or isinstance(v, list) and all(isinstance(x, str) for x in v)):
            raise ValueError("tools is a list of tool names")


def save_settings(patch: dict) -> dict:
    s = settings()
    for k, v in patch.items():
        if k in DEFAULT_SETTINGS:
            if k == "models" and isinstance(v, dict):
                s["models"] = {**s["models"], **v}
            else:
                s[k] = v
    chosen = (patch["tools"] is not None if "tools" in patch else
              _read_json(studio_dir() / "settings.json", {}).get("tools_chosen"))
    _write_json(studio_dir() / "settings.json", {**s, **({"tools_chosen": True} if chosen else {})})
    return s


# ------------------------------------------------------------------------- apps

def apps() -> list:
    return _read_json(studio_dir() / "apps.json", [])


def app(app_id: str) -> dict:
    for a in apps():
        if a["id"] == app_id:
            return a
    raise KeyError(f"unknown app {app_id!r}")


def save_app(data: dict) -> dict:
    items = apps()
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("an app needs a name")
    app_id = data.get("id") or slug(name)
    taken = {a["id"] for a in items if a["id"] != data.get("id")}
    base, n = app_id, 2
    while app_id in taken:
        app_id, n = f"{base}-{n}", n + 1
    exe = (data.get("exe") or "").strip().strip('"')
    rec = {
        "id": app_id, "name": name, "exe": exe,
        "process": (data.get("process") or ("" if is_uri(exe) else Path(exe).name) or "").strip(),
        "window": data.get("window") if (data.get("window") or "").strip() else "",
        "model_dir": (data.get("model_dir") or "").strip().strip('"') or str(models_dir() / app_id),
        "docs_dir": str(docs_root() / app_id),       # one place for all docs, never picked per app
        "created": data.get("created") or time.strftime("%Y-%m-%d %H:%M"),
    }
    Path(rec["model_dir"]).mkdir(parents=True, exist_ok=True)
    Path(rec["docs_dir"]).mkdir(parents=True, exist_ok=True)
    items = [a for a in items if a["id"] != data.get("id")] + [rec]
    _write_json(studio_dir() / "apps.json", items)
    return rec


_URI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")   # a scheme of 2+ letters, so a drive (C:\) is not one


def is_uri(target: str) -> bool:
    """The app's "Executable" is a URI the Windows shell opens (`ms-settings:display`), not a program path. Store-style
    apps such as Windows Settings start only this way: their exe run directly does not open a window."""
    return bool(_URI.match((target or "").strip().strip('"')))


def start_uri(uri: str) -> None:
    """Open a URI through the shell, as `start ms-settings:` does."""
    os.startfile(uri.strip().strip('"'))


COMMAND_LINES = ("new_instance", "open_project")       # profile.json keys that are a command line: a list of strings


def profile(a: dict) -> dict:
    """The app's profile.json (in its model_dir): how it is started and explored; {} when it has none."""
    prof = _read_json(Path(a["model_dir"]) / "profile.json", {})
    return prof if isinstance(prof, dict) else {}


def save_profile(a: dict, prof) -> dict:
    """Write the app's profile.json (UTF-8, no BOM) -> the profile. A command line must be a list of strings, since
    `${...}` is filled in per item."""
    if not isinstance(prof, dict):
        raise ValueError("profile must be one JSON object: {\"new_instance\": [...], \"deny\": \"...\", ...}")
    for k in COMMAND_LINES:
        if k in prof and not (isinstance(prof[k], list) and prof[k] and all(isinstance(x, str) for x in prof[k])):
            raise ValueError(f"{k} is a command line as a list of strings, e.g. [\"${{app_exe}}\", \"-multiInst\"]")
    Path(a["model_dir"]).mkdir(parents=True, exist_ok=True)
    _write_json(Path(a["model_dir"]) / "profile.json", prof)
    return prof


def delete_app(app_id: str) -> None:
    """Forget the app in Studio. Its App Model folder and Scripts stay on disk."""
    from ..explore import first
    first.remember(app_id, None)
    _write_json(studio_dir() / "apps.json", [a for a in apps() if a["id"] != app_id])


def add_sample() -> dict:
    """Register the bundled Eclipse sample App Model (a copy, so it can be edited)."""
    dest = models_dir() / "eclipse-sample"
    if not dest.exists():
        shutil.copytree(SAMPLE / "eclipse", dest)
    existing = next((a for a in apps() if a["id"] == "eclipse-sample"), None)
    return existing or save_app({"id": "eclipse-sample", "name": "Eclipse (sample)", "exe": r"C:\eclipse\eclipse.exe",
                                 "process": "eclipse.exe", "window": "Eclipse", "model_dir": str(dest)})


# ------------------------------------------------------------------ App Model

STATUSES = ("unknown", "seen", "described", "verified", "pruned", "unverified")


def model_summary(a: dict) -> dict:
    """Counts and the page tree of the App Model. Reads graph.json, knowledge.json, capabilities/, *.md."""
    root = Path(a["model_dir"])
    graph = _read_json(root / "graph.json", {})
    states = graph.get("states") or {}
    frontier = graph.get("frontier") or {}

    def count(items):
        c = {s: 0 for s in STATUSES}
        for x in items:
            c[x.get("status", "unknown")] = c.get(x.get("status", "unknown"), 0) + 1
        return c

    caps = []
    for p in sorted((root / "capabilities").glob("*.json")):
        d = _read_json(p, {})
        caps.append({"name": p.stem, "title": d.get("title") or d.get("name") or p.stem,
                     "status": d.get("status", "seen"), "params": d.get("params", {}),
                     "verified_on": d.get("verified_on"), "path": f"capabilities/{p.name}"})
    pages = []
    for sub, kind in (("", "index"), ("areas", "area"), ("screens", "screen")):
        folder = root / sub if sub else root
        for p in sorted(folder.glob("*.md")):
            if not sub and p.name != "index.md":
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"^#\s+(.+)$", text, re.M)
            st = re.search(r"(?i)status[:*\s|]+`?(unknown|seen|described|verified|pruned|unverified)", text)
            pages.append({"path": f"{sub}/{p.name}".lstrip("/"), "kind": kind,
                          "title": m.group(1).strip() if m else p.stem,
                          "status": st.group(1).lower() if st else None})
    runs = sorted((root / "runs").glob("*.json"), reverse=True)
    last_run = _read_json(runs[0], {}) if runs else None
    return {"exists": root.exists(), "model_dir": str(root),
            "states": len(states), "state_status": count(states.values()),
            "transitions": len(graph.get("transitions") or []),
            "frontier": len(frontier), "frontier_status": count(frontier.values()),
            "capabilities": caps, "pages": pages, "last_run": last_run,
            "has_index": (root / "index.md").exists()}


def _inside(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root.resolve() not in p.parents and p != root.resolve():
        raise PermissionError("path outside the App Model folder")
    return p


def read_page(a: dict, rel: str) -> dict:
    p = _inside(Path(a["model_dir"]), rel)
    if p.suffix not in (".md", ".json", ".py", ".txt"):
        raise PermissionError("only .md, .json, .py and .txt files are served")
    return {"path": rel, "text": p.read_text(encoding="utf-8", errors="replace")}


# ------------------------------------------------------------------------ Scripts

def _scripts_root(a: dict) -> Path:
    root = Path(a["model_dir"]) / "scripts"
    _migrate_legacy(root)
    return root


# Scripts were called "Flows" before 2026-12: saved under flows/, with these header and import lines.
_LEGACY_DIR = "flows"
_LEGACY_LINES = ((re.compile(r"^(#\s*uiagent-)flow:", re.M), r"\1script:"),
                 (re.compile(r"^(\s*from\s+uiagent\.)flow(\s+import\b)", re.M), r"\1script\2"),
                 (re.compile(r"^(\s*import\s+uiagent\.)flow\b", re.M), r"\1script"))


def _migrate_legacy(root: Path) -> None:
    """One-time move of <model_dir>/flows/ into scripts/, rewriting old header/import lines. A file already in
    scripts/ is never overwritten (the legacy copy stays). Best effort: an error leaves the old files in place."""
    old = root.parent / _LEGACY_DIR
    if not old.is_dir():
        return
    try:
        for p in sorted(old.rglob("*")):
            if not p.is_file():
                continue
            dest = root / p.relative_to(old)
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if p.suffix == ".py":
                text = p.read_text(encoding="utf-8", errors="replace")
                for rx, repl in _LEGACY_LINES:
                    text = rx.sub(repl, text)
                dest.write_text(text, encoding="utf-8")
                p.unlink()
            else:
                p.replace(dest)
        for d in sorted((d for d in old.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
            if not any(d.iterdir()):
                d.rmdir()
        if not any(old.iterdir()):
            old.rmdir()
    except OSError:
        pass


def scripts(a: dict) -> list:
    out = []
    root = _scripts_root(a)
    for p in sorted(root.rglob("*.py")):
        text = p.read_text(encoding="utf-8", errors="replace")
        meta = SC.header(text)
        rel = p.relative_to(root).as_posix()
        out.append({"path": rel, "title": meta.get("title") or p.stem.replace("_", " "),
                    "group": meta.get("group") or (rel.split("/")[0] if "/" in rel else "Ungrouped"),
                    "status": meta.get("status", "draft"), "params": meta.get("params", {}),
                    "description": meta.get("description", ""),
                    "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))})
    return out


def _param_file(p: Path) -> Path:
    return p.with_name(p.stem + ".params.json")


def read_script(a: dict, rel: str) -> dict:
    p = _inside(_scripts_root(a), rel)
    if not p.is_file():
        raise KeyError(f"no Python Script {rel}")
    text = p.read_text(encoding="utf-8", errors="replace")
    meta = SC.header(text)
    values = {**(meta.get("params") or {}), **_read_json(_param_file(p), {})}
    return {"path": rel, "code": text, "meta": meta, "param_values": values,
            "param_file": _param_file(p).name if _param_file(p).exists() else None}


def save_param_file(a: dict, rel: str, values: dict) -> dict:
    """The Parameter file next to the Script: the values it runs with (defaults stay in the header)."""
    p = _inside(_scripts_root(a), rel)
    _write_json(_param_file(p), {k: v for k, v in values.items()})
    return read_script(a, rel)


def script_path(meta: dict) -> str:
    """Where a Python Script goes when nobody says: GROUP/TITLE.py in the app's Scripts folder."""
    return "/".join(slug(meta.get(k) or d).replace("-", "_")
                    for k, d in (("group", "Ungrouped"), ("title", "Untitled script"))) + ".py"


def save_script(a: dict, code: str, meta: dict, path: Optional[str] = None,
              param_values: Optional[dict] = None) -> dict:
    meta = {**SC.header(code), **{k: v for k, v in meta.items() if v not in (None, "")}}
    meta = {"title": "Untitled script", "group": "Ungrouped", "status": "draft", **meta}
    path = path or script_path(meta)
    p = _inside(_scripts_root(a), path)
    if p.suffix != ".py":
        raise ValueError("a Script is a .py file")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(SC.with_header(code.replace("\r\n", "\n"), meta), encoding="utf-8")
    if param_values is not None:
        _write_json(_param_file(p), param_values)
    return read_script(a, path)


def delete_script(a: dict, rel: str) -> None:
    p = _inside(_scripts_root(a), rel)
    p.unlink(missing_ok=True)
    _param_file(p).unlink(missing_ok=True)


def script_command(a: dict, rel: str, params: dict) -> list:
    from .. import background as B
    from ..frozen import python_command, self_command
    p = _inside(_scripts_root(a), rel)
    # on the hidden desktop `run-py` remembers the apps the Script starts, for `uiagent background close`
    cmd = self_command("run-py", str(p)) if B.hidden() else python_command(str(p))
    for k, v in params.items():
        cmd += ["--param", f"{k}={v}"]
    return cmd


# ------------------------------------------------------------- native pickers

def pick(kind: str, start: str = "") -> Optional[str]:
    """A native Windows open-file / folder dialog (WinForms through Windows PowerShell; no packages)."""
    if kind == "folder":
        script = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$d=New-Object System.Windows.Forms.FolderBrowserDialog;$d.ShowNewFolderButton=$true;"
                  f"$d.SelectedPath='{start.replace(chr(39), '')}';"
                  "if($d.ShowDialog((New-Object System.Windows.Forms.Form -Property @{TopMost=$true}))-eq'OK'){$d.SelectedPath}")
    else:
        script = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$d=New-Object System.Windows.Forms.OpenFileDialog;"
                  "$d.Filter='Programs (*.exe;*.lnk;*.bat;*.cmd)|*.exe;*.lnk;*.bat;*.cmd|All files (*.*)|*.*';"
                  "if($d.ShowDialog((New-Object System.Windows.Forms.Form -Property @{TopMost=$true}))-eq'OK'){$d.FileName}")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", script], capture_output=True,
                       text=True, encoding="utf-8", timeout=600, creationflags=NO_WINDOW)
    out = r.stdout.strip()
    return out or None


# ------------------------------------------------------------ finding a program by name

# Windows' own apps that start only through a URI (their exe run directly opens no window).
BUILTIN_URIS = {"settings": ("Settings", "ms-settings:")}
_STORE_APPS: dict = {"at": 0.0, "items": []}


def _start_menu_dirs() -> list:
    return [Path(os.environ.get(v, "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            for v in ("ProgramData", "APPDATA") if os.environ.get(v)]


def _lnk_target(p: Path) -> str:
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        return win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(p)).TargetPath or ""
    except Exception:
        return ""


def _app_paths() -> list:
    """(name, exe) from the App Paths registry keys (HKLM and HKCU)."""
    import winreg
    out = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            k = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
        except OSError:
            continue
        with k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    name = winreg.EnumKey(k, i)
                    with winreg.OpenKey(k, name) as sub:
                        exe = str(winreg.QueryValue(sub, None) or "").strip().strip('"')
                except OSError:
                    continue
                if exe:
                    out.append((Path(name).stem, os.path.expandvars(exe)))
    return out


def _store_apps() -> list:
    """(name, AppID) of the Start menu's apps (Get-StartApps), cached for 10 minutes: it takes about a second."""
    if time.time() - _STORE_APPS["at"] > 600:
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                                "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                               creationflags=NO_WINDOW)
            _STORE_APPS["items"] = [tuple(line.split("\t", 1)) for line in (r.stdout or "").splitlines() if "\t" in line]
            _STORE_APPS["at"] = time.time()
        except (OSError, subprocess.SubprocessError):
            pass
    return _STORE_APPS["items"]


def _unpacked_dirs() -> list:
    """Where people unpack programs that have no installer."""
    env = os.environ.get
    drives = [f"{d}:\\" for d in "CDEFGH" if os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") == 3]   # fixed
    return [Path(p) for p in (env("USERPROFILE"), env("ProgramFiles"), env("ProgramFiles(x86)"),
                              env("LOCALAPPDATA") and Path(env("LOCALAPPDATA")) / "Programs", *drives) if p]


NOT_UNPACKED = {"windows", "users", "programdata", "program files", "program files (x86)", "appdata", "node_modules"}


def _on_disk(q: str, depth: int = 3, seconds: float = 4.0):
    """The .exe files named like `q` in `_unpacked_dirs`, at most `depth` folders down, hidden ones left out."""
    end = time.monotonic() + seconds
    level = _unpacked_dirs()
    for d in range(depth + 1):
        below = []
        for folder in level:
            if time.monotonic() > end:
                return
            try:
                items = list(os.scandir(folder))
            except OSError:
                continue
            for x in items:
                low = x.name.lower()
                if low.endswith(".exe"):
                    if q in low[:-4]:
                        yield x.path
                elif d < depth and low not in NOT_UNPACKED and low[0] not in ".$" and x.is_dir(follow_symlinks=False):
                    below.append(x.path)
        level = below


def find_programs(query: str, limit: int = 10) -> list:
    """Programs on this PC whose name contains `query`, best first, each ready to register:
    {name, exe, process, window, source}. Looks in Start menu shortcuts, the App Paths registry, PATH, the Start
    menu's packaged (Store) apps (`shell:AppsFolder\\<AppID>`) and Windows' own URI apps (Settings); when none of these
    has it, on disk (`_on_disk`), where an unpacked Eclipse is."""
    q = (query or "").strip().lower()
    if len(q) < 2:
        return []
    out, seen = [], set()

    def add(name: str, exe: str, source: str):
        if not exe or exe.lower() in seen:
            return
        if not is_uri(exe) and (not exe.lower().endswith(".exe") or not os.path.isfile(exe)):
            return
        seen.add(exe.lower())
        name = name[:1].upper() + name[1:] if name.islower() else name     # App Paths keys: "notepad"
        out.append({"name": name, "exe": exe, "process": "" if is_uri(exe) else Path(exe).name,
                    "window": re.sub(r"([\\.^$*+?{}\[\]|()])", r"\\\1", name), "source": source})      # a pattern, not a text

    for key, (name, uri) in BUILTIN_URIS.items():
        if q in key or q in name.lower():
            add(name, uri, "Windows")
    for d in _start_menu_dirs():
        for lnk in d.rglob("*.lnk") if d.is_dir() else ():
            if q in lnk.stem.lower() and not re.search(r"uninstall|readme|help|website", lnk.stem, re.I):
                add(lnk.stem, _lnk_target(lnk), "Start menu")
    for name, exe in _app_paths():
        if q in name.lower():
            add(name, exe, "App Paths")
    which = shutil.which(q) or shutil.which(q + ".exe")
    if which:
        add(Path(which).stem, which, "PATH")
    for name, appid in _store_apps():
        named = {r["name"].lower() for r in out}
        if q in name.lower() and "!" in appid and name.lower() not in named:   # packaged apps not found above
            add(name, "shell:AppsFolder\\" + appid, "Store app")
    if not out:
        for exe in _on_disk(q):
            add(Path(exe).stem, exe, "on disk")
    out.sort(key=lambda r: (not r["name"].lower().startswith(q), len(r["name"])))
    return out[:limit]


# ---------------------------------------------------------- the agent's brief

# The shape of a Script the agent hands over: one ```uiagent-script block (chats.extract_script, uiagent/script.py).
SCRIPT_EXAMPLE = """{"title": "Create a Java project", "group": "Projects",
 "params": [{"name": "project", "label": "Project name", "kind": "text", "default": "Demo", "group": "Project",
             "target": "window \\"New Java Project\\" >> edit[label=\\"Project name\\"]", "screen": "New Java Project"},
            {"name": "module_info", "label": "Create module-info.java", "kind": "checkbox", "default": false,
             "group": "Options", "screen": "New Java Project",
             "target": "window \\"New Java Project\\" >> checkbox \\"Create module-info.java file\\""}],
 "steps": [
  {"do": "menu", "value": "File > New > Java Project", "say": "Open the New Java Project wizard"},
  {"do": "wait", "target": "window \\"New Java Project\\""},
  {"do": "set_value", "target": "window \\"New Java Project\\" >> edit[label=\\"Project name\\"]", "value": "${project}",
   "expect": [{"target": "window \\"New Java Project\\" >> button \\"Finish\\"", "state": "enabled"}]},
  {"do": "check", "target": "window \\"New Java Project\\" >> checkbox \\"Create module-info.java file\\"", "value": "${module_info}"},
  {"do": "click", "target": "window \\"New Java Project\\" >> button \\"Finish\\""},
  {"do": "wait", "target": "window \\"New Java Project\\"", "state": "gone"}],
 "postcondition": [{"target": "tab \\"Package Explorer\\" >> treeitem \\"${project}\\"", "state": "exists"}]}"""


def system_prompt(a: dict, tools) -> str:
    from .providers import LEARN_TOOLS, READ_TOOLS
    tools = sorted(tools or ())
    acting = [t for t in tools if t not in READ_TOOLS + LEARN_TOOLS]
    docs = (f"The user's own documentation for this app is in {a['docs_dir']}; read it when the App Model "
            "does not answer the question, and say which facts came from the docs (unverified)."
            if a.get("docs_dir") else
            "No documentation was provided for this app: rely on the App Model and the live app.")
    if not tools:
        act = "No uiagent tool is enabled in this chat: work from the App Model files only."
    elif acting:
        act = (f"The user enabled these uiagent tools: {', '.join(tools)}. You may act on the live app with "
               f"{', '.join(acting)} to check a step, but never press buttons that delete, remove, overwrite or "
               "exit without asking the user first.")
    else:
        act = (f"The user enabled only reading tools: {', '.join(tools)}. Don't act on the live app; if a step "
               "can only be confirmed by acting, say so and mark it unverified.")
    if "ui_start" in tools and a.get("safety") != "sandbox":        # there Studio starts it, on the playground
        act += (" When the app isn't running, start it yourself with ui_start: that needs no approval, so don't ask the user "
                "to open it.")
    return f"""You are the automation author inside uiagent Studio, for the Windows app "{a['name']}" \
(executable {a.get('exe') or 'unknown'}, process {a.get('process') or 'unknown'}, window title like {a.get('window') or 'unknown'!r}).

Your working folder is this app's App Model (its knowledge base). Read it progressively: index.md first \
(purpose, areas, terms, Goals), then only the area guide (areas/*.md) and Screen cards (screens/*.md) the task needs. \
capabilities/*.json are parameterized step lists; status "verified" means they passed in a Sandbox. \
scripts/ holds Scripts the user already saved. graph.json is the crawler's structural graph: search it, don't read it whole. \
Each item carries a Knowledge status: unknown, seen, described, verified, pruned, unverified.
{docs}

The uiagent MCP server is connected (tools ui_*, possibly listed as uiagent-ui_* or found through tool search): it drives the app through the UI Automation tree, without the mouse or keyboard by default. \
{act} Call tools one at a time when one of them may be refused. There is no shell: don't try to run commands.

When the user asks to automate something, the answer is ONE Script: a step list that runs with no LLM, \
written as JSON in a single fenced block whose language is uiagent-script (Studio saves it as a draft revision; \
never write Python, the code is generated from the steps). Like this:
```uiagent-script
{SCRIPT_EXAMPLE}
```
Rules for Scripts: "title" is a short name you propose; "group" is the App Model area. Steps use "do" = menu, \
context_menu (a "target" and "value" = the item path, e.g. "New > Folder": the target's right-click menu), click, \
set_value, type (a "target" and "value" = text typed into it as keystrokes posted to its window, no real keyboard: "\\n" is \
Enter, "\\t" Tab, "{{F12}}" a named key; use it where set_value is ignored, as in editors and grid cells, and \
follow it with an expect that reads the value back; name the control, not its window. A file dialog's "File name:" takes set_value), keys (a "target" and "value" = single keys such as "f12" or \
"down enter", no Ctrl/Alt chords), select, toggle, check, uncheck, expand, close, wait (a state) or expect (a condition, or \
"checks": [...]); an action may carry "expect" conditions; states are exists, gone, enabled, disabled, checked, \
unchecked, selected, expanded, collapsed, and a condition may also have "count" (how many match), "name", \
"name_contains", "value", "value_contains", "value_matches" (a regex) or "text_contains"; no other keys. \
After an action that changes the screen (Next, a tab, OK), add a wait for something only the new screen has (its title, or a \
control the old one lacks): without it the next action comes at the first visible change, or after {REACTION_SECONDS:g} s, and can land on the old screen. Give a step a "say" (plain-language text the user reads) when the generated one would be unclear. \
Fill in the obvious steps yourself from the App Model; ask only what it can't tell you. Parameters ("params", \
used as ${{name}}) are exactly the values the user said should change, nothing else; when the user later asks for \
another one, add it and send the whole Script again. Each Parameter is {{"name", "label", "kind", "default", \
"target" (the selector of the control it fills), "screen" (that control's window title), "group" (the form section \
it belongs in: you decide the form's layout), "required"?, "options"?}}; "kind" is text, longtext, checkbox, choice \
(give "options", the values the app accepts: the Screen card's measured values when it has them), checklist (several \
of "options"; the step that uses it carries "each": name and runs once per ticked item with ${{name}} = that item), \
file or folder (a path that must exist). A checkbox Parameter is used as {{"do": "check", "target": ..., "value": \
"${{name}}"}} (ticked when true, else unticked). Mark a step "danger": "why" when the Screen card lists its control \
as dangerous. When a checklist's or choice's items depend on the Project (data blocks, files, targets listed in the \
app), give it "source": {{"list": "<selector of the list or tree control that shows them>", "screen": "<its window \
title>"}} instead of fixed "options": Studio reads the items from the running app when the form opens (the Project \
profile is only the fallback when the app isn't running). \
Projects: a Script is general (works on any Project of the app) or specific to one Project ("scope": "project", \
"project": its id; Studio sets both). The Project path is always a Parameter marked "project": true (kind folder or \
file); keep it, Studio fills it in for the Project a run is for. When the user asks to make a Project Script general, \
don't change it yet: list the project-specific values in it (names, paths, items of that Project) and propose which \
become Parameters, ask, and only after the user agrees send the whole Script with "scope": "general" and those new \
Parameters. A repair chat starts with a failed run (the step, expected vs found): fix the cause, don't just loosen the check. \
Selectors come from verified Capabilities, Screen cards or a snapshot, never invented; names in quotes are exact, except that \
in a window's name a * that is not just its first character stands for any text (window "*new* - Notepad++*"), and for a part of any other name there is [name*="..."]; \
${{env.DOCUMENTS}}, ${{env.DESKTOP}}, ${{env.DOWNLOADS}}, ${{env.USERPROFILE}} and ${{env.TEMP}} are the only folders a step can name without a Parameter; prefer composing verified \
Capabilities; wait for dialogs and end with a "postcondition" read from the tree; no sleeps, coordinates or screenshots. \
When you change a Script, send the whole revised Script again in one block. After the block, say in one short list \
where each selector came from (Capability, Screen card, live snapshot, docs, guess) so the user sees what is unverified. \
Answer questions about the app briefly and cite the App Model page you used.

{_brief_extra(a, tools)}"""


def _brief_extra(a: dict, tools) -> str:
    """The parts of the brief owned elsewhere: Exploration plans (studio/jobs.py), an app without an App Model
    (explore/first.py), the chat's safety mode and the
    knowledge tools (studio/approvals.py)."""
    from ..explore import first
    from .approvals import brief
    from .jobs import BRIEF
    return "\n\n".join(filter(None, (BRIEF, first.brief(a, tools), brief(a))))
