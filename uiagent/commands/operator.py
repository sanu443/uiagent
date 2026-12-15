"""Published Scripts as an Operator uses them: list, show, preview, run, history; export and import a Script."""
from __future__ import annotations

from pathlib import Path

from ..studio.client import ApiError
from . import Failed, Question, background_options, pairs, read_json, run_in_background
from .params import typed


def register(group) -> None:
    c = group.command("list", list_published, "the app's published Scripts")
    c.add_argument("app")
    c = _script(group.command("show", show, "a Script's steps, its Parameter form and its Parameter files"))
    _start_values(c)
    c = _script(group.command("preview", preview, "the steps with the values filled in, and what would stop the run; "
                                                  "nothing runs"))
    _values(c)
    c = _script(group.command("run", run, "run it, printing each step as it happens; starts the app when needed"))
    _values(c)
    c.add_argument("--confirm", action="store_true", help="run the dangerous steps too (`preview` marks them)")
    c.add_argument("--switch", choices=("open", "restart", "here"),
                   help="the app shows another Project: open this one in it, restart the app on it (unsaved work is "
                        "lost), or it is open after all")
    background_options(c)
    c = _script(group.command("history", history, "this PC's runs of it, newest first; with RUN that one, step by step"),
                draft=False)
    c.add_argument("run_id", nargs="?", metavar="RUN")
    c = _script(group.command("export", export, "write the Script to one zip: the published revision, else the draft"),
                draft=False)
    c.add_argument("--out", metavar="FILE", help="default: SCRIPT.uiagent-script.zip in this folder")
    c.add_argument("--overwrite", action="store_true", help="replace the file if it exists")
    c.add_argument("--revision", help="a revision's number, or draft")
    c.add_argument("--chats", action="store_true", help="with the Script's chats: everything said in them")
    c = group.command("import", import_zip, "add an exported Script to this Studio; this PC's own Parameter files stay")
    c.add_argument("file", metavar="ZIP")
    c.add_argument("--app", help="the registered app it goes to (default: the one with the same process or name)")
    c.add_argument("--app-path", metavar="EXE", help="the app's program on this PC, when the app is not registered")
    c.add_argument("--project-path", metavar="PATH", help="the Project on this PC, for a Project's Script")


def _script(c, draft: bool = True):
    c.add_argument("app")
    c.add_argument("script", help="the Script's id")
    if draft:
        c.add_argument("--draft", action="store_true", help="the current draft instead of the published revision")
    return c


def _start_values(c) -> None:
    c.add_argument("--set", metavar="SCOPE/ID", help="the Parameter file to start from, as `uiagent params list` shows "
                                                     "it (default: the Script's default one)")
    c.add_argument("--project", help="run on this Project: its path goes into the Script's Project Parameter")


def _values(c) -> None:
    _start_values(c)
    c.add_argument("--again", metavar="RUN", help="start from the values of an earlier run")
    c.add_argument("--params-file", metavar="JSON", help="values from a JSON object in a file (- for stdin)")
    c.add_argument("--param", action="append", default=[], metavar="NAME=VALUE",
                   help="one value, for this run only; wins over the files. checkbox: true or false; checklist: a,b,c")


# ------------------------------------------------------------------------------------------- what there is

def list_published(ctx, a) -> dict:
    found = ctx.api.get("/api/apps/{}/published", a.app)["scripts"]
    for x in found:
        ctx.say(f"{x['id']:<32} {x['title']}  ({x.get('group') or 'Ungrouped'}, revision {x['published']})")
    if not found:
        ctx.say("no published Scripts (uiagent script publish)")
    return {"scripts": found}


def _view(ctx, a) -> dict:
    """The Script a command is about: its published revision, or with --draft the current draft."""
    if a.draft:
        return ctx.api.get("/api/apps/{}/scripts/{}", a.app, a.script)
    try:
        return ctx.api.get("/api/apps/{}/scripts/{}/published", a.app, a.script)
    except ApiError as e:
        if e.status != 404:
            raise
    ctx.api.get("/api/apps/{}/scripts/{}", a.app, a.script)         # no such app or Script: that is the error
    raise Failed(f"{a.script} is not published: publish it, or use the current draft with --draft")


def _shown(v) -> str:
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else str(v)


def show(ctx, a) -> dict:
    view = _view(ctx, a)
    form = ctx.api.post("/api/apps/{}/scripts/{}/form", a.app, a.script,
                        body={"published": not a.draft, "set": a.set, "project": a.project})
    ctx.say(f"{form['title']}  ({'draft, ' if a.draft else ''}revision {form['revision']})")
    other = view.get("not_verified_on_version")
    if other:
        ctx.say(f"not verified on this version of the app: made on {other['exported_on']}, this PC has {other['this_pc']}")
    ctx.say("\nSteps")
    for i, text in enumerate(view["steps_text"], 1):
        ctx.say(f"{i:>4}. {text}")
    ctx.say("\nParameters" if form["params"] else "\nno Parameters")
    for p in form["params"]:
        ctx.say(f"  {p['name']:<20} {p['kind']:<10} = {_shown(form['values'][p['name']])!r}"
                + ("  required" if p["required"] else "") + (f"  ({p['label']})" if p.get("label") else "")
                + (f"  one of: {_shown(p['options'])}" if p.get("options") else "")
                + (f"  [{p['options_note']}]" if p.get("options_note") else ""))
    ctx.say("\nParameter files" if form["sets"] else "\nno Parameter files")
    for x in form["sets"]:
        ref = f"{x['scope']}/{x['id']}"
        ctx.say(f"  {ref:<24} {x['name']}{'  (default)' if x['default'] else ''}"
                f"{'  (used above)' if ref == form['set'] else ''}")
    return {"script": view["script"], "steps": view["steps_text"], "form": form, "not_verified_on_version": other}


# ------------------------------------------------------------------------------------------- preview and run

def _request(ctx, a) -> dict:
    """The body of a preview or run. Values: the Parameter file < an earlier run < --params-file < --param."""
    params = _view(ctx, a)["script"]["params"]
    values = {}
    if a.again:
        earlier = ctx.api.get("/api/apps/{}/scripts/{}/runs/{}", a.app, a.script, a.again)["values"]
        values = {p["name"]: earlier[p["name"]] for p in params if p["name"] in earlier}
    given = read_json(a.params_file, "Parameter values") if a.params_file else {}
    values.update(typed({**given, **pairs(a.param)}, params))
    return {"published": not a.draft, "set": a.set, "project": a.project, "values": values}


def _invalid(errors: dict) -> Failed:
    return Failed("these values can't run:\n" + "\n".join(f"  {k}: {v}" for k, v in errors.items()), errors=errors)


def _dangers(steps: list) -> str:
    return "\n".join(f"  step {x['index'] + 1}: {x['text']}: {x['why']}" for x in steps)


def preview(ctx, a) -> dict:
    pre = ctx.api.post("/api/apps/{}/scripts/{}/preview", a.app, a.script, body=_request(ctx, a))
    if pre["errors"]:
        raise _invalid(pre["errors"])
    for i, s in enumerate(pre["steps"], 1):
        ctx.say(f"{i:>4}. {s['text']}" + (f"  DANGEROUS: {s['danger']}" if s.get("danger") else ""))
    if pre["danger"]:
        ctx.say("the run needs --confirm for the dangerous steps")
    return {"preview": pre}


def _step(ctx, s: dict) -> None:
    ctx.say(f"{'ok  ' if s['ok'] else 'FAIL'} {s['index'] + 1:>3}. {s['text']}  ({s.get('seconds') or 0:.2f} s)")
    if not s["ok"]:
        ctx.say(f"          expected: {s.get('expected')}")
        ctx.say(f"          found:    {s.get('found')}")


def run(ctx, a) -> dict:
    data: dict = {"steps": [], "done": {}}
    with run_in_background(ctx, a, data):
        return _run(ctx, a, data)


def _run(ctx, a, data: dict) -> dict:
    body = {**_request(ctx, a), "confirm": a.confirm, "switch": a.switch, "new_instance": a.new_instance}

    def on(ev: dict) -> None:
        if ev["type"] == "status":
            ctx.say(ev["text"])
        elif ev["type"] == "step":
            data["steps"].append(ev)
            _step(ctx, ev)
        elif ev["type"] == "done":
            data["done"] = ev

    try:
        ctx.api.stream("/api/apps/{}/scripts/{}/run", a.app, a.script, body=body, on_event=on)
    except ApiError as e:
        raise _asked(e) from None
    done = data["done"]
    if not done["ok"]:
        where = done.get("error") or f"step {done['failed_step'] + 1}"
        raise Failed(f"FAILED at {where}  (run {done.get('run')})", **data)
    ctx.say(f"PASSED in {done['seconds']:.1f} s  (run {done['run']})")
    return data


def _asked(e: ApiError) -> Exception:
    """A run that Studio refused before anything happened: what to decide and the flag for it, or what to fix."""
    d = e.data if isinstance(e.data, dict) else {}
    if d.get("errors"):
        return _invalid(d["errors"])
    if d.get("danger"):
        return Question(f"this run has dangerous steps:\n{_dangers(d['danger'])}", "--confirm", danger=d["danger"])
    p = d.get("project_open")
    if not p:
        return e
    here = "--switch here runs it as it is, if that Project is open after all"
    if p.get("started"):
        return Question(d["error"], "--switch here", project_open=p)
    if p["can_open"]:
        return Question(f"{d['error']}\nThis run is for {p['target']}. --switch open opens it in the running app; {here}.",
                        "--switch open", project_open=p)
    return Question(f"{d['error']}\nThis run is for {p['target']}. --switch restart starts the app again on it. "
                    f"{p['warning']} Or {here}.", "--switch restart", project_open=p)


# ------------------------------------------------------------------------------------------- history

def _outcome(r: dict) -> str:
    if r["ok"]:
        return "passed"
    return r["error"] if r.get("error") and r.get("failed_step") is None else f"failed at step {(r.get('failed_step') or 0) + 1}"


def history(ctx, a) -> dict:
    if a.run_id:
        r = ctx.api.get("/api/apps/{}/scripts/{}/runs/{}", a.app, a.script, a.run_id)
        ctx.say(f"{r['id']}  {r['at']}  revision {r['revision']}{'' if r['published'] else ' (draft)'}: {_outcome(r)}")
        for k, v in r["values"].items():
            ctx.say(f"  {k} = {_shown(v)}")
        for s in r["steps"]:
            _step(ctx, s)
        return {"run": r}
    runs = ctx.api.get("/api/apps/{}/scripts/{}/runs", a.app, a.script)["runs"]
    for r in runs:
        ctx.say(f"{r['id']:<24} {r['at']}  {_outcome(r)}{'' if r['published'] else '  (draft)'}")
    if not runs:
        ctx.say("no runs on this PC yet")
    return {"runs": runs}


# ------------------------------------------------------------------------------------------- export and import

def export(ctx, a) -> dict:
    out = Path(a.out or f"{a.script}.uiagent-script.zip").resolve()
    if out.exists() and not a.overwrite:
        raise Question(f"{out} exists", "--overwrite", file=str(out))
    data = ctx.api.download("/api/apps/{}/scripts/{}/export", a.app, a.script,
                            query={"revision": a.revision, "chats": "1" if a.chats else None})
    out.write_bytes(data)
    ctx.say(f"wrote {out}")
    return {"file": str(out)}


def import_zip(ctx, a) -> dict:
    query = {"app": a.app, "app_path": a.app_path and str(Path(a.app_path).resolve()),
             "project_path": a.project_path and str(Path(a.project_path).resolve())}
    try:
        r = ctx.api.upload("/api/scripts/import", data=Path(a.file).read_bytes(), query=query)
    except ApiError as e:
        d = e.data if isinstance(e.data, dict) else {}
        flag = "--app-path" if d.get("needs_app") else "--project-path" if d.get("needs_project") else None
        if not flag:
            raise
        raise Question(d["error"], flag, **{k: v for k, v in d.items() if k != "error"}) from None
    ctx.say(f"imported {r['title']} into {r['app']} as {r['script']} "
            f"({'published' if r['published'] else 'a draft'}, revision {r['revision']})")
    other = r.get("not_verified_on_version")
    if other:
        ctx.say(f"not verified on this version of the app: made on {other['exported_on']}, this PC has {other['this_pc']}")
    return {"imported": r}
