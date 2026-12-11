"""Studio: Project Exploration jobs and live options (ticket 15).

Importing a Project (`POST /api/apps/<id>/projects`) starts a read-only Project Exploration job at once (the
import was the request; no LLM, no action): it attaches to the running app (never starts it), checks that the
app has this Project open (`projects.detect`), and writes the Project profile (explore/project_explore.py).

    POST /api/apps/<id>/projects               -> the Project with its `job` (kind "project", studio/jobs.py)
    POST /api/apps/<id>/projects/<pid>/explore -> {job}: explore it again (replaces what the last one saw)
    GET  /api/apps/<id>/projects/<pid>/profile -> {project, explored?, entries {name: {kind, value, source?, ..}}}

The job fails (its line says why, nothing is written) when the app isn't running or shows another registered
Project.

**Live options.** A checklist or choice Parameter may declare where its options come from:
`"source": {"list": "<selector of the list control>", "screen": "<window title>"?}` (or the selector as a
string). When the form opens (`POST .../form`, which needs X-Studio; a plain `GET .../form` never touches the app
and uses the cache) and before a preview or run is validated, `live` reads each such list from the
running app through the same attach a run uses, read-only. `options_from` says where the options came from:
`live`; `cache` (the app isn't running, shows another Project or not that list: the Project profile's entry
with the same `source`, else the same name; `options_note` says so and when it was read); else the Script's
own options with the note. Validation (`script.problems`) uses these options; when there are none at all (the app
not running or not showing the list, no profile entry, no Script options), a chosen item can't be checked, so the
preview and the run refuse it with the reason (`unchecked`, studio/runs.py) instead of letting it through.

Injectable on the server: `backend_factory(app, script)` (attach; raises `AppNotRunning`), `project_probe`.
"""
from __future__ import annotations

from typing import Optional

from .. import script as SC
from ..explore import knowledge as K
from ..explore.project_explore import explore_project, read_items
from . import jobs as J
from . import projects as PJ
from . import runs as R
from . import scripts as SS


def source_of(p: dict) -> str:
    """The selector a Parameter's options are read from, "" when it declares none."""
    src = p.get("source")
    if isinstance(src, str):
        return src.strip()
    if not isinstance(src, dict):
        return ""
    sel = str(src.get("list") or src.get("control") or "").strip()
    if sel and src.get("screen") and not sel.startswith("window"):
        sel = f'window "{src["screen"]}" >> {sel}'
    return sel


def sources(script: dict) -> dict:
    """{Parameter name: selector} of the choice / checklist Parameters that declare a source."""
    return {p["name"]: source_of(p) for p in SC.normalize(script)["params"]
            if p["kind"] in ("choice", "checklist") and source_of(p)}


def attach(h, a: dict):
    """The running app's Backend, None when it isn't running (never starts it)."""
    script = {"app": {"window": a.get("window") or "", "process": a.get("process") or ""}}
    factory = getattr(h.server, "backend_factory", None) or (lambda app, s: SC.backend_for(s))
    try:
        return factory(a, script)
    except SC.AppNotRunning:
        return None
    except RuntimeError:                  # no window or process to attach to
        return None


def _probe(h):
    return getattr(h.server, "project_probe", None) or PJ.detect


def _name_of(a: dict, path: str) -> str:
    return next((p["name"] for p in PJ.list_projects(a) if PJ.same(p["path"], path)), path)


# ------------------------------------------------------------------------------ the job

def _all_sources(a: dict) -> list:
    out = []
    for s in SS.list_scripts(a):
        try:
            out += list(sources(SS.get(a, s["id"])["script"]).values())
        except (KeyError, ValueError):
            continue
    return out


def start(h, a: dict, project: dict) -> J.Job:
    """Start the read-only Project Exploration of `project` (no OK needed: nothing changes, no LLM)."""
    sels = _all_sources(a)                # read now: the thread must not depend on this request's folders
    folder, probe = a["model_dir"], _probe(h)
    app = a.get("name") or "the app"

    def work(job, jobs):
        jobs.emit(job, {"type": "status", "line": f"{job.title}: attaching to {app}…"})
        backend = attach(h, a)
        if backend is None:
            return jobs.finish(job, "failed", f"{job.title}: {app} is not running; open {project['name']} in it "
                                              "and explore the Project again", "app not running")
        cur = probe(a, backend)
        if cur and not PJ.same(cur, project["path"]):
            return jobs.finish(job, "failed", f"{job.title}: {app} has {_name_of(a, cur)} open; open "
                                              f"{project['name']} and explore the Project again", "another Project open")
        job.report = explore_project(backend, folder, project["name"], sels)
        lists = job.report["lists"]
        jobs.finish(job, "done", f"{job.title} done: {len(lists)} lists, {sum(lists.values())} items")

    jobs = J._jobs(h)
    job = jobs.add(J.Job(a, "project", f"Reading {project['name']}"))
    job.project = project["id"]
    jobs.start(job, work)
    return job


def after_import(h, a: dict, rec: dict) -> dict:
    return {**rec, "job": start(h, a, rec).view()}


def route(h, a: dict, method: str, rest: list):
    """/api/apps/<id>/projects/<pid>/explore|profile."""
    project = PJ.get(a, rest[0])
    if rest[1:] == ["explore"] and method == "POST":
        return h._json({"job": start(h, a, project).view()})
    if rest[1:] == ["profile"]:
        return h._json(K.read_profile(a["model_dir"], project["name"]))
    raise KeyError("no such API: projects/" + "/".join(rest))


# ------------------------------------------------------------------------------ live options

def _cached(a: dict, project: Optional[dict], name: str, sel: str):
    """(items, when) from the Project profile, (None, None) when it has no such entry."""
    if project is None:
        return None, None
    prof = K.read_profile(a["model_dir"], project["name"])
    entries = prof["entries"]
    e = next((e for e in entries.values() if e.get("source") == sel), None) \
        or entries.get(SC.control_name(sel)) or entries.get(name)
    if e is None or not isinstance(e.get("value"), list):
        return None, None
    return list(e["value"]), prof.get("explored") or e.get("updated")


def live(h, a: dict, script: dict, project: Optional[dict], read_app: bool = True) -> dict:
    """{Parameter name: {options?, from, note?}} for the Parameters that declare a source (see the docstring).
    `read_app=False` (a plain GET of the form) never attaches: the cache, with a note."""
    srcs = sources(script)
    if not srcs:
        return {}
    app = a.get("name") or "the app"
    if read_app:
        backend, why = attach(h, a), f"{app} is not running"
    else:
        backend, why = None, f"{app} was not read for this request"
    if backend is not None and project is not None:
        cur = _probe(h)(a, backend)
        if cur and not PJ.same(cur, project["path"]):
            backend, why = None, f"{app} has {_name_of(a, cur)} open, not {project['name']}"
    out = {}
    for name, sel in srcs.items():
        reason = why
        if backend is not None:
            items = read_items(backend, sel)
            if items is not None:
                out[name] = {"options": items, "from": "live"}
                continue
            reason = f"{app} doesn't show this list now"
        items, when = _cached(a, project, name, sel)
        if items is not None:
            out[name] = {"options": items, "from": "cache",
                         "note": f"{reason}: items from the Project profile of {project['name']}"
                                 + (f" (read {when})" if when else "")}
        else:
            own = next((p.get("options") for p in SC.normalize(script)["params"] if p["name"] == name), None)
            out[name] = {"from": "script", "note": f"{reason}, and "
                         + (f"the Project profile of {project['name']} doesn't list it" if project
                            else "no Project is chosen")
                         + (": the Script's own options" if own else
                            f" (start {app} with the Project open so Studio can read the items)")}
    return out


def for_script(h, a: dict, sid: str, published: bool, pid: Optional[str], read_app: bool = True) -> dict:
    """`live` for a Script's form / preview / run on the Project `pid` (else the Script's own Project)."""
    script, _ = R._script(a, sid, published)
    if not sources(script):
        return {}
    try:
        project = PJ.target(a, script, {"project": pid})
    except KeyError:
        project = None
    return live(h, a, script, project, read_app)
