"""Studio's chats, named in each call: list, start, read, talk, change, cancel an answer, reset, delete."""
from __future__ import annotations

import argparse
import sys

from ..studio import chats as CH
from ..studio.author import Author, playground
from . import Failed
from .explore import ask_first, first_option

PROVIDERS = ("copilot", "claude")


def register(group) -> None:
    c = group.command("list", list_chats, "the app's chats, newest first; a Script's chats with --script")
    c.add_argument("app")
    c.add_argument("--script", metavar="SCRIPT", help="the chats about this Script")
    c = group.command("new", new, "start a chat")
    c.add_argument("app")
    about = c.add_mutually_exclusive_group()
    about.add_argument("--script", metavar="SCRIPT", help="a chat about this Script")
    about.add_argument("--project", metavar="PROJECT", help="a new Script on this Project")
    about.add_argument("--playground", action="store_true", help="a new Script on the app's playground Project")
    c.add_argument("--for-script", action="store_true",
                   help="a chat that makes a Script: it starts with every tool (as it does with --script)")
    _config(c)
    first_option(c)
    c = _chat(group.command("show", show, "a chat with everything said in it"))
    c = _chat(group.command("say", say, "send a message and print the answer as it comes"))
    c.add_argument("text", help='"" sends the failed run that waits in the chat')
    c = _chat(group.command("change", change, "rename a chat or change its provider, model or tools"))
    _config(c)
    _chat(group.command("cancel", cancel, "stop the answer in progress"))
    _chat(group.command("reset", reset, "end the chat's CLI conversation; the next message starts a fresh one that is "
                                        "told what was said"))
    _chat(group.command("delete", delete, "delete a chat"))


def _chat(c):
    c.add_argument("app")
    c.add_argument("chat", help="the chat's id")
    return c


def _config(c) -> None:
    c.add_argument("--title")
    c.add_argument("--provider", choices=PROVIDERS, help="default for a new chat: the setting")
    c.add_argument("--model", help='"" is the provider\'s own default; see `provider models`')
    c.add_argument("--tools", help="all, read, none, or names separated by commas (see `settings tools`)")
    c.add_argument("--background", action=argparse.BooleanOptionalAction,
                   help="the agent starts and drives the app on the hidden desktop, never on the screen")


def _get(ctx, a) -> dict:
    return ctx.api.get("/api/apps/{}/chats/{}", a.app, a.chat)


def _line(c: dict) -> str:
    return f"{c['id']}  {c.get('updated') or '':<19}  {c.get('provider')} {c.get('model') or 'default model'}  {c['title']}"


def _given(ctx, a) -> dict:
    out: dict = {}
    if a.title is not None:
        if not a.title.strip():
            raise Failed("a chat needs a title")
        out["title"] = a.title.strip()
    if a.provider:
        out["provider"] = a.provider
    if a.model is not None:
        out["model"] = a.model or None
    if a.tools is not None:
        out["tools"] = _tools(ctx, a.tools)
    if a.background is not None:
        out["background"] = a.background
    return out


def _tools(ctx, text: str) -> list:
    there = ctx.api.get("/api/tools")["tools"]
    groups = {"all": [t["name"] for t in there], "read": [t["name"] for t in there if t["kind"] == "read"], "none": []}
    if text in groups:
        return groups[text]
    chosen = [t.strip() for t in text.split(",") if t.strip()]
    unknown = [t for t in chosen if t not in groups["all"]]
    if unknown or not chosen:
        raise Failed(f"no such tool: {', '.join(unknown) or repr(text)} (uiagent settings tools)")
    return chosen


def list_chats(ctx, a) -> dict:
    if a.script:
        found = ctx.api.get("/api/apps/{}/scripts/{}/chats", a.app, a.script)["chats"]
    else:
        found = ctx.api.get("/api/apps/{}/chats", a.app)["chats"]
    for c in found:
        ctx.say(_line(c))
    if not found:
        ctx.say("no chats" + ("" if a.script else " (a chat that made a Script is listed with --script)"))
    return {"chats": found}


def new(ctx, a) -> dict:
    if not a.script and (shown := ask_first(ctx, a.app, a.explore)):
        return shown
    body = {**_given(ctx, a), "script": a.script, "for_script": a.for_script or a.playground or bool(a.project),
            "project": playground(ctx.api, a.app)["id"] if a.playground else a.project}
    chat = ctx.api.post("/api/apps/{}/chats", a.app, body=body)
    ctx.say(_line(chat))
    return {"chat": chat}


def show(ctx, a) -> dict:
    chat = _get(ctx, a)
    ctx.say(_line(chat) + (f"  (about Script {chat['script']})" if chat.get("script") else ""))
    for m in chat.get("messages") or []:
        ctx.say("\n" + CH.render(m))
        if m.get("script"):
            ctx.say(f"== Script {m['script']['id']} revision {m['script']['revision']}")
    if chat.get("pending"):
        ctx.say(f'\nWaiting to be sent (chat say {a.app} {a.chat} ""):\n{chat["pending"]}')
    return {"chat": chat}


def say(ctx, a) -> dict:
    return Author(ctx.api, {"app": a.app, "chat": a.chat}, sys.stdout, ctx.json).say(a)


def change(ctx, a) -> dict:
    body = _given(ctx, a)
    if not body:
        raise Failed("nothing to change: give --title, --provider, --model, --tools or --[no-]background")
    now = _get(ctx, a)
    if "provider" in body and body["provider"] != now.get("provider") and "model" not in body:
        body["model"] = (ctx.api.get("/api/state")["settings"].get("models") or {}).get(body["provider"])
    chat = ctx.api.post("/api/apps/{}/chats/{}", a.app, a.chat, body=body)
    ctx.say("changed " + _line(chat))
    return {"chat": chat}


def cancel(ctx, a) -> dict:
    _get(ctx, a)
    running = ctx.api.post("/api/apps/{}/chat/cancel", a.app, body={"chat_id": a.chat})["running"]
    ctx.say("asked the agent to stop" if running else "no answer is in progress")
    return {"running": running}


def reset(ctx, a) -> dict:
    _get(ctx, a)
    ctx.api.post("/api/apps/{}/chat/reset", a.app, body={"chat_id": a.chat})
    ctx.say("the next message starts a fresh conversation, with what was said so far")
    return {"chat": a.chat}


def delete(ctx, a) -> dict:
    ctx.api.delete("/api/apps/{}/chats/{}", a.app, a.chat)
    ctx.say(f"deleted chat {a.chat}")
    return {"chat": a.chat}
