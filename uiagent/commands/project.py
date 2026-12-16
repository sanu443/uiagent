"""An app's Projects (the documents or workspaces it opens): list, import, show, change, explore, forget."""
from __future__ import annotations

import argparse
import os

from . import Failed
from .explore import ended, follow, say_started


def register(group) -> None:
    c = group.command("list", list_projects, "the app's Projects")
    c.add_argument("app")
    c = group.command("import", import_project, "register the folder or file PATH as a Project, and read it")
    c.add_argument("app")
    c.add_argument("path")
    c.add_argument("--name", help="what to call it (default: the folder's or file's name)")
    c.add_argument("--playground", action="store_true",
                   help="a throwaway copy that the agent and Test runs may change freely (one per app)")
    c.add_argument("--follow", action="store_true", help="wait until it is read")
    c = group.command("show", show, "a Project: its Scripts, the general ones used on it, what was read in it")
    _ids(c)
    c = group.command("change", change, "rename a Project, or make it the app's playground")
    _ids(c)
    c.add_argument("--name")
    c.add_argument("--playground", action=argparse.BooleanOptionalAction, default=None,
                   help="the copy that the agent and Test runs may change freely (one per app)")
    c = group.command("explore", explore, "read the Project's lists again in the running app (read-only, no LLM)")
    _ids(c)
    c.add_argument("--follow", action="store_true", help="wait until it ends; exit 1 when it failed")
    c = group.command("forget", forget, "remove a Project from Studio; its files stay")
    _ids(c)


def _ids(c) -> None:
    c.add_argument("app")
    c.add_argument("project", help="the Project's id (uiagent project list APP)")


def _line(p: dict) -> str:
    return f"{p['id']:<24} {p['name']}  {p['path']}{'  (playground)' if p['playground'] else ''}"


def list_projects(ctx, a) -> dict:
    items = ctx.api.get("/api/apps/{}/projects", a.app)["projects"]
    for p in items:
        ctx.say(_line(p))
    if not items:
        ctx.say(f"no Projects (uiagent project import {a.app} PATH)")
    return {"projects": items}


def import_project(ctx, a) -> dict:
    body = {"path": os.path.abspath(a.path.strip('"'))}     # the engine runs in another folder
    if a.name:
        body["name"] = a.name
    if a.playground:
        body["playground"] = True
    rec = ctx.api.post("/api/apps/{}/projects", a.app, body=body)
    job = rec.pop("job")
    ctx.say("imported " + _line(rec))
    if a.follow:
        job = follow(ctx, a.app, job["id"])         # a failed reading is said; the Project is imported anyway
    else:
        say_started(ctx, job)
    return {"project": rec, "job": job}


def show(ctx, a) -> dict:
    page = ctx.api.get("/api/apps/{}/projects/{}", a.app, a.project)
    profile = ctx.api.get("/api/apps/{}/projects/{}/profile", a.app, a.project)
    ctx.say(_line(page["project"]))
    for title, scripts in (("Scripts", page["scripts"]), ("Recently used here", page["recent"])):
        if scripts:
            ctx.say(f"{title}:")
            for s in scripts:
                ctx.say(f"  {s['id']:<24} {s['title']}")
    if profile["entries"]:
        ctx.say(f"Read {profile.get('explored') or 'by the agent'}:")
        for name, e in profile["entries"].items():
            value = e.get("value")
            ctx.say(f"  {name}: {', '.join(map(str, value)) if isinstance(value, list) else value}")
    return {**page, "profile": profile}


def change(ctx, a) -> dict:
    body = {k: getattr(a, k) for k in ("name", "playground") if getattr(a, k) is not None}
    if not body:
        raise Failed("nothing to change: give --name, --playground or --no-playground")
    rec = ctx.api.post("/api/apps/{}/projects/{}", a.app, a.project, body=body)
    ctx.say("changed " + _line(rec))
    return {"project": rec}


def explore(ctx, a) -> dict:
    job = ctx.api.post("/api/apps/{}/projects/{}/explore", a.app, a.project)["job"]
    if a.follow:
        return ended(ctx, follow(ctx, a.app, job["id"]))
    say_started(ctx, job)
    return {"job": job}


def forget(ctx, a) -> dict:
    rec = ctx.api.get("/api/apps/{}/projects/{}", a.app, a.project)["project"]
    ctx.api.delete("/api/apps/{}/projects/{}", a.app, a.project)
    ctx.say(f"{a.project} is no longer registered. Its files stay in {rec['path']}")
    return {"project": rec}
