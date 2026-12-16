"""Registered apps: list, find a program, add, change, forget, load the Eclipse sample."""
from __future__ import annotations

import os

from . import Failed, Question
from .explore import say_started
from ..studio.store import is_uri

FIELDS = ("name", "exe", "process", "window", "model_dir")


def register(group) -> None:
    group.command("list", list_apps, "the registered apps")
    c = group.command("find", find, "programs on this PC whose name contains NAME")
    c.add_argument("name")
    c = group.command("add", add, "register a program, found by NAME or given with --exe")
    c.add_argument("name", nargs="?", help="the program's name (with --exe: what to call it)")
    _fields(c)
    c.add_argument("--research", action="store_true",
                   help="also start web research (LLM) and a Survey, which starts and reads the app")
    c = group.command("change", change, "change a registered app; what you leave out stays")
    c.add_argument("app")
    c.add_argument("--name")
    _fields(c)
    c = group.command("forget", forget, "remove an app from Studio; its App Model and Scripts stay on disk")
    c.add_argument("app")
    group.command("sample", sample, "register the bundled Eclipse sample App Model")


def _fields(c) -> None:
    c.add_argument("--exe", help="the program's path, or a URI such as ms-settings:")
    c.add_argument("--process", help="its process name (default: the exe's file name)")
    c.add_argument("--window", help="regular expression for its main window's title")
    c.add_argument("--model-dir", help="its App Model folder")


def _line(a: dict) -> str:
    return f"{a['id']:<24} {a.get('name', '')}  {a.get('exe') or ''}"


def _warn(ctx, a: dict) -> None:
    """Registered all the same: the program may come later, or be on another PC's path."""
    exe = (a.get("exe") or "").strip('"')
    if exe and not is_uri(exe) and not os.path.isfile(exe):
        ctx.say(f"warning: there is no such file: {exe}. Set the program's path: uiagent app change {a['id']} --exe PATH")


def _app(ctx, app_id: str) -> dict:
    apps = ctx.api.get("/api/state")["apps"]
    for a in apps:
        if a["id"] == app_id:
            return a
    raise Failed(f"no app {app_id!r}; registered: {', '.join(a['id'] for a in apps) or 'none'}")


def list_apps(ctx, a) -> dict:
    apps = ctx.api.get("/api/state")["apps"]
    for x in apps:
        ctx.say(_line(x))
    if not apps:
        ctx.say("no apps registered (uiagent app add NAME)")
    return {"apps": apps}


def _programs(ctx, name: str) -> list:
    return ctx.api.get("/api/programs", query={"q": name})["programs"]


def find(ctx, a) -> dict:
    found = _programs(ctx, a.name)
    for p in found:
        ctx.say(f"{p['name']:<32} {p['exe']}  ({p['source']})")
    if not found:
        ctx.say(f"no program found for {a.name!r}")
    return {"programs": found}


def _pick(ctx, name: str) -> dict:
    """The program called exactly `name`, else the only one found; several are a question."""
    found = _programs(ctx, name)
    if not found:
        raise Failed(f"no program found for {name!r}: give its path with --exe")
    exact = [p for p in found if p["name"].lower() == name.lower()]
    best = exact if len(exact) == 1 else found
    if len(best) > 1:
        lines = "\n".join(f"  {p['name']}: {p['exe']}" for p in found)
        raise Question(f"several programs match {name!r}:\n{lines}", "--exe", programs=found)
    return best[0]


def add(ctx, a) -> dict:
    given = {k: getattr(a, k) for k in FIELDS if getattr(a, k)}
    if a.exe:
        program = {"name": a.exe.strip('"').replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]}
    elif a.name:
        program = _pick(ctx, a.name)
        given.pop("name")
    else:
        raise Failed("name the program, or give its path with --exe")
    body = {k: v for k, v in {**program, **given}.items() if k in FIELDS}
    rec = ctx.api.post("/api/apps", body={**body, "research": a.research})
    ctx.say("added " + _line(rec))
    _warn(ctx, rec)
    if rec.get("job"):
        say_started(ctx, rec["job"])
    return {"app": rec}


def change(ctx, a) -> dict:
    rec = _app(ctx, a.app)
    given = {k: getattr(a, k) for k in FIELDS if getattr(a, k) is not None}
    if not given:
        raise Failed("nothing to change: give --name, --exe, --process, --window or --model-dir")
    if "exe" in given and "process" not in given:
        given["process"] = ""                       # the server takes it from the new exe
    rec = ctx.api.post("/api/apps", body={**rec, **given})
    ctx.say("changed " + _line(rec))
    _warn(ctx, rec)
    return {"app": rec}


def forget(ctx, a) -> dict:
    rec = _app(ctx, a.app)
    ctx.api.delete("/api/apps/{}", a.app)
    ctx.say(f"{a.app} is no longer registered. Its App Model and Scripts stay in {rec['model_dir']}")
    return {"app": rec}


def sample(ctx, a) -> dict:
    rec = ctx.api.post("/api/apps/sample")
    ctx.say("added " + _line(rec))
    _warn(ctx, rec)
    return {"app": rec}
