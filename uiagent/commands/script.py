"""Make a Script: list, show, save from JSON, revisions, Test run, repair, Publish; app and Script named in each call."""
from __future__ import annotations

import json
import sys

from ..studio.author import Author, test_run_options
from ..studio.client import ApiError
from . import Failed, read_json, script_args
from .chat import PROVIDERS


def register(group) -> None:
    c = group.command("list", list_scripts, "the app's Scripts")
    c.add_argument("app")
    c = script_args(group.command("show", show, "steps in plain words, Parameters, revision, published"))
    c.add_argument("--revision", type=int, metavar="N", help="this revision (default: the current draft)")
    c.add_argument("--out", metavar="FILE", help="write the Script's JSON there, to edit and `save` again")
    c = script_args(group.command("code", code, "the Script as Python"))
    c.add_argument("--out", metavar="FILE", help="write it there instead")
    c = group.command("save", save, "a new Script, or the next revision of one, from a JSON file (no LLM)")
    c.add_argument("app")
    c.add_argument("file", help="the Script's JSON: title, params, steps, postcondition (- for stdin)")
    c.add_argument("--id", metavar="SCRIPT", help="save it as this Script's next revision")
    script_args(group.command("delete", delete, "delete a Script with its revisions; its chats move to the app's chats"))
    script_args(group.command("revisions", revisions, "every saved version, newest first"))
    c = script_args(group.command("compare", compare, "what changed from revision A to B"))
    c.add_argument("a", type=int, metavar="A")
    c.add_argument("b", type=int, nargs="?", metavar="B", help="default: the current draft")
    c = script_args(group.command("rollback", rollback, "save an old revision's content again as the newest revision"))
    c.add_argument("revision", type=int, metavar="N")
    c = script_args(group.command("publish", publish, "make a revision the one Operators run"))
    c.add_argument("--revision", type=int, metavar="N", help="default: the current draft")
    c = script_args(group.command("test-run", test_run, "run the draft on the playground Project, step by step"))
    c.add_argument("--project", metavar="PROJECT", help="run on this Project (a real one asks first)")
    test_run_options(c)
    c = script_args(group.command("repair", repair, "put a failed run into a new chat, for the agent to repair the Script"))
    c.add_argument("run_id", metavar="RUN", help="the run's id, as the run printed it")
    c.add_argument("--provider", choices=PROVIDERS,
                   help="who repairs it (default: the provider of the Script's last chat, else the setting)")


def _author(ctx, a, **state) -> Author:
    return Author(ctx.api, {"app": a.app, "script": a.script, **state}, sys.stdout, ctx.json)


def _write(ctx, path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:      # an OSError is a failure: commands.finish
        f.write(text)
    ctx.say(f"wrote {path}")


def list_scripts(ctx, a) -> dict:
    found = ctx.api.get("/api/apps/{}/scripts", a.app)["scripts"]
    for s in found:
        if s["kind"] == "python":
            ctx.say(f"{s.get('path') or s.get('id')}  {s.get('title', '')}  (Python Script)")
        else:
            ctx.say(f"{s['id']:<32} {s['title']}  (revision {s['revision']}, "
                    f"{'published ' + str(s['published']) if s['published'] else 'not published'})")
    if not found:
        ctx.say("no Scripts")
    return {"scripts": found}


def show(ctx, a) -> dict:
    if a.revision is None:
        data = ctx.api.get("/api/apps/{}/scripts/{}", a.app, a.script) if a.out else _author(ctx, a).show()
    else:
        data = ctx.api.get("/api/apps/{}/scripts/{}/revisions/{}", a.app, a.script, a.revision)
        if not a.out:
            ctx.say(f"{data['script']['title']}  [{a.script}, revision {data['revision']}, {data['at']}, {data['source']}]")
            for i, line in enumerate(data["steps_text"], 1):
                ctx.say(f"{i:>3}. {line}")
    if a.out:
        _write(ctx, a.out, json.dumps(data["script"], indent=1, ensure_ascii=False) + "\n")
    return {"script": data}


def code(ctx, a) -> dict:
    text = ctx.api.get("/api/apps/{}/scripts/{}/code", a.app, a.script)["code"]
    if a.out:
        _write(ctx, a.out, text)
    else:
        ctx.say(text)
    return {"code": text}


def save(ctx, a) -> dict:
    body = {"script": read_json(a.file, "a Script")}
    if a.id:
        view = ctx.api.post("/api/apps/{}/scripts/{}", a.app, a.id, body=body)
    else:
        view = ctx.api.post("/api/apps/{}/scripts", a.app, body=body)
    return _saved(ctx, view)


def _saved(ctx, view: dict) -> dict:
    ctx.say(f"saved {view['id']} revision {view['revision']} ({view['script']['title']})")
    for w in view.get("warnings") or []:
        ctx.say(f"warning: {w}")
    return {"script": view}


def delete(ctx, a) -> dict:
    ctx.api.delete("/api/apps/{}/scripts/{}", a.app, a.script)
    ctx.say(f"deleted {a.script}")
    return {"script": a.script}


def revisions(ctx, a) -> dict:
    found = ctx.api.get("/api/apps/{}/scripts/{}/revisions", a.app, a.script)["revisions"]
    for r in found:
        source = r["source"] + (f" from {r['from']}" if r.get("from") else "") + (f" chat {r['chat']}" if r.get("chat") else "")
        ctx.say(f"{r['revision']:<4} {r['at']}  {source}  {r['title']}{'  (published)' if r['published'] else ''}")
    if not found:
        ctx.say("no revisions yet")
    return {"revisions": found}


def compare(ctx, a) -> dict:
    data = ctx.api.get("/api/apps/{}/scripts/{}/compare", a.app, a.script, query={"a": a.a, "b": a.b})
    ctx.say(f"revision {data['a']} (-) and {data['b']} (+)")
    for line in data["diff"]:
        ctx.say(f"{line['op']} {line['text']}")
    return data


def rollback(ctx, a) -> dict:
    return _saved(ctx, ctx.api.post("/api/apps/{}/scripts/{}/rollback", a.app, a.script, body={"revision": a.revision}))


def publish(ctx, a) -> dict:
    return _author(ctx, a).publish(a)


def test_run(ctx, a) -> dict:
    return _author(ctx, a, project=a.project).test_run(a)


def repair(ctx, a) -> dict:
    try:
        chat = ctx.api.post("/api/apps/{}/scripts/{}/runs/{}/repair", a.app, a.script, a.run_id,
                            body={"provider": a.provider} if a.provider else {})
    except ApiError as e:
        if e.status == 409:                         # no App Model here: nothing a flag could answer
            raise Failed(e.data["error"], **{k: v for k, v in e.data.items() if k != "error"}) from None
        raise
    ctx.say(f'the failure waits in chat {chat["id"]} ({chat["provider"]}); send it to the agent with: chat say {a.app} {chat["id"]} ""')
    return {"chat": chat}
