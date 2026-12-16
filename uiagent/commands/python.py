"""An app's Python Scripts (.py files): list, show, save, run, delete, and the Parameter file next to each."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ..script import TRUE, header
from ..studio.store import script_path
from . import Failed, Question, background_options, pairs, read_json, run_in_background
from ._runs import follow


def register(group) -> None:
    c = group.command("list", list_scripts, "the app's Python Scripts")
    c.add_argument("app")
    _script(group.command("show", show, "print its code (with --json also its title, Parameters and their values)"))
    c = group.command("save", save, "save a .py file as a Script of the app; its first line may be a "
                                    "`# uiagent-script: {...}` header with title, group and params")
    c.add_argument("app")
    c.add_argument("file", metavar="FILE", help="the code (- for stdin)")
    c.add_argument("--path", help="where in the app's Scripts folder, replacing what is there (default: GROUP/TITLE.py)")
    for name in ("title", "group", "status", "description"):
        c.add_argument("--" + name, help="goes into the header")
    c = _script(group.command("params", params, "its Parameter values; with --param or --params-file, change the ones given"))
    _values(c)
    c = _script(group.command("run", run, "run it, printing its steps and output as they come"))
    _values(c)
    background_options(c)
    _script(group.command("delete", delete, "delete it and its Parameter file"))


def _script(c):
    c.add_argument("app")
    c.add_argument("path", help="as `python list` shows it, for example group/title.py")
    return c


def _values(c) -> None:
    c.add_argument("--params-file", metavar="JSON", help="values from a JSON object in a file (- for stdin)")
    c.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="one value; wins over the file")


def _read(ctx, a) -> dict:
    return ctx.api.get("/api/apps/{}/script", a.app, query={"path": a.path})


def _given(a, f: dict) -> dict:
    """The values on the command line. A Script that names its Parameters in its header takes no others."""
    out = {**(read_json(a.params_file, "Parameter values") if a.params_file else {}), **pairs(a.param)}
    known = f["param_values"]
    unknown = sorted(set(out) - set(known)) if f["meta"].get("params") else []
    if unknown:
        raise Failed(f"{a.path} has no Parameter {', '.join(unknown)}; it has: {', '.join(known)}")
    return out


def _all(ctx, a) -> list:
    return [x for x in ctx.api.get("/api/apps/{}/scripts", a.app)["scripts"] if x["kind"] == "python"]


def list_scripts(ctx, a) -> dict:
    found = _all(ctx, a)
    for x in found:
        ctx.say(f"{x['path']:<40} {x['title']}  ({x['group']}, {x['status']}, {x['modified']})")
    if not found:
        ctx.say("no Python Scripts (uiagent python save)")
    return {"scripts": found}


def show(ctx, a) -> dict:
    f = _read(ctx, a)
    ctx.say(f["code"].rstrip("\n"))
    return {"script": f}


def save(ctx, a) -> dict:
    try:
        raw = getattr(sys.stdin, "buffer", sys.stdin).read() if a.file == "-" else Path(a.file).read_bytes()
        code = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    except UnicodeDecodeError as e:
        raise Failed(f"{a.file} is not UTF-8 text: {e}") from None
    meta = {k: getattr(a, k) for k in ("title", "group", "status", "description") if getattr(a, k)}
    if not a.path:
        path = script_path({**header(code), **meta})
        if path in {x["path"] for x in _all(ctx, a)}:
            raise Question(f"the app already has {path}: replace it, or choose another --title or --path",
                           f"--path {path}", path=path)
    f = ctx.api.post("/api/apps/{}/script", a.app, body={"code": code, "meta": meta, "path": a.path})
    ctx.say(f"saved {f['path']}")
    return {"script": f}


def _like(now, v):
    """A value typed as text, as the type the Parameter has now (a number, true/false); else as it is."""
    if not isinstance(v, str) or isinstance(now, str) or now is None:
        return v
    if isinstance(now, bool):
        return v.strip().lower() in TRUE
    try:
        return json.loads(v)
    except ValueError:
        return v


def params(ctx, a) -> dict:
    f = _read(ctx, a)
    given = _given(a, f)
    if given:
        values = {**f["param_values"], **{k: _like(f["param_values"].get(k), v) for k, v in given.items()}}
        f = ctx.api.post("/api/apps/{}/script/params", a.app, body={"path": a.path, "values": values})
        ctx.say(f"saved {f['param_file']}")
    for k, v in f["param_values"].items():
        ctx.say(f"  {k} = {v}")
    if not f["param_values"]:
        ctx.say("no Parameters")
    return {"values": f["param_values"], "param_file": f["param_file"]}


def run(ctx, a) -> dict:
    data: dict = {"steps": [], "output": [], "exit": None}
    with run_in_background(ctx, a, data):
        return _run(ctx, a, data)


def _run(ctx, a, data: dict) -> dict:
    given = _given(a, _read(ctx, a))

    def on(ev: dict) -> None:
        if ev["type"] == "step":
            data["steps"].append({k: ev[k] for k in ("name", "ok", "seconds")})
            ctx.say(f"{'ok  ' if ev['ok'] else 'FAIL'} {ev['name']}  ({ev['seconds']:.2f} s)")
        elif ev["type"] == "line":
            data["output"].append(ev["text"])
            ctx.say(ev["text"])
        elif ev["type"] == "exit":
            data.update(exit=ev["code"], seconds=ev["seconds"])

    started = ctx.api.post("/api/apps/{}/script/run", a.app,
                           body={"path": a.path, "params": given, "new_instance": a.new_instance,
                                 "use_open": a.use_open, "wait": False})
    data["operation"] = follow(ctx, started, on)        # a long operation: Ctrl+C cancels it (commands/_runs.py)
    if data["exit"]:
        raise Failed(f"FAILED (its exit code: {data['exit']})", **data)
    ctx.say(f"PASSED in {data['seconds']:.1f} s")
    return data


def delete(ctx, a) -> dict:
    f = _read(ctx, a)                                       # the API says nothing about one that isn't there
    ctx.api.delete("/api/apps/{}/script", a.app, query={"path": a.path})
    ctx.say(f"deleted {f['path']}")
    return {"path": f["path"]}
