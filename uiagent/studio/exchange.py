"""Script exchange (ticket 18): export a step-list Script to one zip, import one into Studio, run one from the zip.

    export_script(a, sid, revision=None, chats=False, installed="") -> (zip bytes, manifest)
    import_script(src, app=None, app_path=None, project_path=None, version=installed_version) -> report
    view(a, script view) -> the view with `not_verified_on_version`
    run_zip(path, argv) -> exit code            (`py -m uiagent run-script x.zip`)

The zip (`<id>.uiagent-script.zip`):

    manifest.json        {format: "uiagent-script", format_version, id, title, revision, published, exported,
                          app: {name, window, process, exe_name}, app_version, scope: general|project,
                          project: {id, name, path}?, params: [{name, label, kind, project?}],
                          capabilities: [{name, title, status, verified_on}], chats: bool}
    script.json          the step list: the published revision unless another is asked for (`revision`: a number or
                         "draft"), with the app's window/process filled in so it can attach on its own
    sets/<key>.json, sets.json   the Author Parameter files and the Author's default (never the Operator's)
    <id>.py, <id>.params.json    the generated Python (uiagent/script.py `generate`) and the default set's values, so
                         the extracted file runs with `py <id>.py` too
    chats/<cid>.json     the Script chats, only when `chats` is asked for

`app_version`: the installed exe's file version on the exporting PC, else the App Model's (graph.json), else
"unknown". "Capabilities used": the App Model Capabilities the Script names (`capabilities: [...]` or a step's
`capability`) or whose every step (do + target, any Parameter) is one of the Script's steps.

Import: the app is the one asked for (`app`), else the registered app with the manifest's process (else name);
none -> `NeedsInput` {needs_app} (the server's 409) until `app_path` names the exe, which registers the app (no
research or Survey: the Script runs without an App Model or an LLM). A Project Script maps to the registered Project
with the given (else the Author's) path, else `project_path` imports one; none -> `NeedsInput` {needs_project}. When
this app has a Script with the export's id and title, the import is its next revision (source "import"); else it is
a new Script (id from its title). The Author sets are replaced by the imported ones;
this PC's Operator sets and default (`scripts.local_dir`) are never touched. A published export is published here.
Chats are added where their id is new. Zip members are checked as App Model imports are (explore/exchange.py).

Version check: when the export's `app_version` differs from this PC's (`version(app)`), the Script carries
`not_verified_on_version` {exported_on, this_pc} (`local_dir/imported.json`) until a run passes here after the
import.
"""
from __future__ import annotations

import io
import json
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .. import script as SC
from ..explore.exchange import MAX_BYTES, _safe_name
from . import projects as PJ
from . import runs as R
from . import scripts as SS
from . import store as S
from .store import _read_json, _write_json

FORMAT = "uiagent-script"
FORMAT_VERSION = 1
KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
CHAT_ID = re.compile(r"[a-z0-9]{4,32}")
IMPORTED = "imported.json"


class NeedsInput(Exception):
    """The import needs an answer first (the app's path, the Project's path); `payload` is the 409 body."""

    def __init__(self, payload: dict):
        super().__init__(payload["error"])
        self.payload = payload


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)


def installed_version(a: dict) -> str:
    """The file version of the app's exe on this PC, "" when there is none."""
    from ..explore.backend import file_version
    exe = (a.get("exe") or "").strip('"')
    return file_version(exe) if exe and os.path.isfile(exe) else ""


# ------------------------------------------------------------------------------ export

def _capabilities(a: dict, script: dict) -> list:
    caps = [_read_json(f, {}) for f in sorted((Path(a["model_dir"]) / "capabilities").glob("*.json"))]
    named = set(script.get("capabilities") or []) | {s["capability"] for s in script["steps"] if s.get("capability")}

    def key(s):
        return s.get("do"), SC.PLACEHOLDER.sub("${}", str(s.get("target") or s.get("value") or s.get("path") or ""))
    mine = {key(s) for s in script["steps"]}
    out = []
    for c in caps:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        steps = [s for s in c.get("steps") or [] if isinstance(s, dict)]
        if c["name"] in named or (steps and all(key(s) in mine for s in steps)):
            out.append({k: c.get(k) for k in ("name", "title", "status", "verified_on")})
    return out


def _version(a: dict, installed: str) -> str:
    return installed or _read_json(Path(a["model_dir"]) / "graph.json", {}).get("app_version") or "unknown"


def export_script(a: dict, sid: str, revision=None, chats: bool = False, installed: str = "") -> tuple:
    """(zip bytes, manifest) for Script `sid`: the published revision (else the current draft), or `revision`."""
    view = SS.get(a, sid)
    if revision in (None, "") and view["published"]:
        rev = SS.revision(a, sid, view["published"])
    elif revision in (None, "", "draft"):
        rev = {"revision": view["revision"], "script": view["script"]}
    else:
        rev = SS.revision(a, sid, revision)
    script = SC.normalize(rev["script"])
    script["app"] = {"window": a.get("window") or "", "process": a.get("process") or "",
                     **{k: v for k, v in script["app"].items() if v}}
    sets = [x for x in SS.sets(a, sid) if x["scope"] == "author"]
    default = _read_json(SS._dir(a, sid) / SS.SETS_INDEX, {}).get("default")
    project = None
    if script.get("project"):
        try:
            p = PJ.get(a, script["project"])
            project = {"id": p["id"], "name": p["name"], "path": p["path"]}
        except KeyError:
            project = {"id": script["project"], "name": script["project"], "path": ""}
    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION, "id": sid, "title": script["title"],
                "revision": rev["revision"], "published": rev["revision"] == view["published"] and bool(view["published"]),
                "exported": time.strftime("%Y-%m-%d %H:%M:%S"),
                "app": {"name": a.get("name") or "", "window": a.get("window") or "",
                        "process": a.get("process") or "", "exe_name": Path(a.get("exe") or "").name},
                "app_version": _version(a, installed),
                "scope": "project" if script.get("project") else "general", "project": project,
                "params": [{k: p[k] for k in ("name", "label", "kind", "project") if k in p} for p in script["params"]],
                "capabilities": _capabilities(a, script), "chats": bool(chats)}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", _dump(manifest))
        z.writestr("script.json", _dump(script))
        for x in sets:
            z.writestr(f"sets/{x['id']}.json", _dump({"name": x["name"], "values": x["values"]}))
        if default and any(x["id"] == default for x in sets):
            z.writestr("sets.json", _dump({"default": default}))
        z.writestr(f"{sid}.py", SC.generate(script))
        dflt = next((x["values"] for x in sets if x["id"] == default), None)
        if dflt:
            z.writestr(f"{sid}.params.json", _dump(dflt))
        if chats:
            for f in sorted((SS._dir(a, sid) / "chats").glob("*.json")):
                z.write(f, f"chats/{f.name}")
    return buf.getvalue(), manifest


# ------------------------------------------------------------------------------ reading a zip

def read(src) -> dict:
    """{manifest, script, sets {key: {name, values}}, default, chats {cid: chat}}; ValueError for a bad file."""
    if isinstance(src, (bytes, bytearray)):
        src = io.BytesIO(src)
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise ValueError("not a Script export (not a zip file)")
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        bad = [i.filename for i in infos if not _safe_name(i.filename)]
        if bad:
            raise ValueError(f"unsafe path in Script export: {bad[0]}")
        if sum(i.file_size for i in infos) > MAX_BYTES:
            raise ValueError("Script export too large")
        files = {i.filename: z.read(i) for i in infos}

    def js(name, default):
        try:
            v = json.loads(files[name].decode("utf-8"))
            return v if isinstance(v, type(default)) else default
        except (KeyError, ValueError):
            return default
    manifest = js("manifest.json", {})
    if manifest.get("format") != FORMAT:
        raise ValueError("not a Script export (no uiagent-script manifest)")
    script = SC.normalize(js("script.json", {}))
    sets, chats = {}, {}
    for name in files:
        parts = name.split("/")
        if len(parts) == 2 and parts[1].endswith(".json"):
            key = parts[1][:-5]
            if parts[0] == "sets" and KEY.fullmatch(key):
                rec = js(name, {})
                sets[key] = {"name": str(rec.get("name") or key), "values": dict(rec.get("values") or {})}
            elif parts[0] == "chats" and CHAT_ID.fullmatch(key):
                chats[key] = js(name, {})
    default = js("sets.json", {}).get("default")
    return {"manifest": manifest, "script": script, "sets": sets,
            "default": default if default in sets else None, "chats": chats}


# ------------------------------------------------------------------------------ import

def _find_app(m: dict, app_id: Optional[str], app_path: Optional[str]) -> dict:
    if app_id:
        return S.app(app_id)
    want = m.get("app") or {}
    proc, name = (want.get("process") or "").lower(), (want.get("name") or "").lower()
    items = S.apps()
    hit = next((x for x in items if proc and (x.get("process") or "").lower() == proc), None) \
        or next((x for x in items if name and (x.get("name") or "").lower() == name), None)
    if hit:
        return hit
    path = (app_path or "").strip().strip('"')
    if not path:
        raise NeedsInput({"error": f"Studio doesn't know {want.get('name') or 'this app'} yet: give the path of its "
                                   f"program ({want.get('exe_name') or want.get('process') or 'the .exe'})",
                          "needs_app": want})
    if not os.path.isfile(path):
        raise ValueError(f"no program {path}")
    return S.save_app({"name": want.get("name") or Path(path).stem, "exe": path,
                       "process": want.get("process") or Path(path).name, "window": want.get("window") or ""})


def _find_project(a: dict, m: dict, project_path: Optional[str]) -> Optional[dict]:
    if m.get("scope") != "project":
        return None
    theirs = m.get("project") or {}
    path = (project_path or "").strip().strip('"')
    hit = next((p for p in PJ.list_projects(a) if PJ.same(p["path"], path or theirs.get("path"))), None)
    if hit:
        return hit
    if not path:
        raise NeedsInput({"error": f"this Script is for the Project {theirs.get('name') or ''}: give its path on "
                                   "this PC", "needs_project": theirs})
    return PJ.save(a, {"path": path, "name": theirs.get("name") or ""})


def _on_project(script: dict, project: dict) -> dict:
    params = [dict(p, default=project["path"]) if p.get("project") else p for p in script["params"]]
    return {**script, "scope": "project", "project": project["id"], "params": params}


def _write_sets(a: dict, sid: str, pkg: dict, project: Optional[dict]) -> None:
    d = SS._dir(a, sid)
    for f in (d / SS.SETS).glob("*.json"):
        f.unlink()
    mark = PJ.project_param(pkg["script"])
    for key, rec in pkg["sets"].items():
        vals = rec["values"]
        if project and mark and mark in vals:
            vals = {**vals, mark: project["path"]}
        _write_json(d / SS.SETS / f"{key}.json", {"name": rec["name"], "values": vals})
    if pkg["default"]:
        _write_json(d / SS.SETS_INDEX, {"default": pkg["default"]})
    else:
        (d / SS.SETS_INDEX).unlink(missing_ok=True)


def import_script(src, app: Optional[str] = None, app_path: Optional[str] = None,
                  project_path: Optional[str] = None, version: Callable = installed_version) -> dict:
    """Import the Script export `src` (bytes, path or file object); see the module docstring."""
    pkg = read(src)
    m = pkg["manifest"]
    a = _find_app(m, app, app_path)
    project = _find_project(a, m, project_path)
    script = pkg["script"]
    script = _on_project(script, project) if project else {k: v for k, v in script.items() if k != "project"}
    sid = m.get("id") if KEY.fullmatch(str(m.get("id") or "")) else None
    if not (sid and (SS._dir(a, sid) / SS.FILE).is_file() and SS.get(a, sid)["script"]["title"] == script["title"]):
        sid = None                                  # new here: its id comes from the title, as any new Script's
    view = SS.save(a, script, sid, source="import", imported={"revision": m.get("revision"), "at": m.get("exported")})
    sid = view["id"]
    _write_sets(a, sid, pkg, project)
    if m.get("published"):
        view = SS.publish(a, sid)
    added = 0
    for cid, chat in pkg["chats"].items():
        f = SS._dir(a, sid) / "chats" / f"{cid}.json"
        if not f.exists():
            _write_json(f, {**chat, "id": cid, "script": sid})
            added += 1
    theirs, here = str(m.get("app_version") or ""), str(version(a) or "")
    mark = SS.local_dir(a, sid) / IMPORTED
    if theirs and theirs != "unknown" and theirs != here:
        _write_json(mark, {"exported_on": theirs, "this_pc": here or "unknown",
                           "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    else:
        mark.unlink(missing_ok=True)
    return {"app": a["id"], "script": sid, "title": script["title"], "revision": view["revision"],
            "published": view["published"], "project": project and project["id"], "chats": added,
            "not_verified_on_version": not_verified(a, sid)}


def not_verified(a: dict, sid: str) -> Optional[dict]:
    """{exported_on, this_pc} while an imported Script hasn't passed a run on this PC's other app version."""
    rec = _read_json(SS.local_dir(a, sid) / IMPORTED, None)
    if not rec:
        return None
    if any(r.get("ok") and str(r.get("at") or "") >= rec.get("at", "") for r in R.list_runs(a, sid)):
        return None
    return {"exported_on": rec.get("exported_on"), "this_pc": rec.get("this_pc")}


def view(a: dict, v: dict) -> dict:
    return {**v, "not_verified_on_version": not_verified(a, v["id"])}


# ------------------------------------------------------------------------------ run from the zip

def run_zip(path, argv=None) -> int:
    """`py -m uiagent run-script x.zip [--set NAME] [--param k=v] [--json]`: the Script with the Author's default
    Parameter file (or the one `--set` names), attached to the app's window/process; exit codes as `script.main`."""
    args = list(argv or [])
    pkg = read(Path(path).read_bytes())
    ref = pkg["default"]
    if "--set" in args:
        i = args.index("--set")
        want = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
        ref = next((k for k, x in pkg["sets"].items() if want in (k, x["name"])), None)
        if ref is None:
            raise SystemExit(f"no Parameter file {want!r} in {path} (has: "
                             f"{', '.join(x['name'] for x in pkg['sets'].values()) or 'none'})")
    vals = SC.coerce(pkg["script"], pkg["sets"][ref]["values"] if ref else {})
    script = {**pkg["script"], "params": [dict(p, default=vals[p["name"]]) for p in pkg["script"]["params"]]}
    return SC.main(script, args)
