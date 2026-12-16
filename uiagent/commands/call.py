"""Drive an app step by step: every MCP tool as a command, with the same name, arguments and result.

The commands are made from the one tool list (`mcp_server.TOOLS`), so a new tool or argument appears here by itself.
`ui_attach` or `ui_start` starts a session (uiagent/sessions.py) that keeps the attachment and the refs for the next commands."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional

from . import Failed, Question
from .explore import first
from .. import actions as A
from .. import background as B
from .. import registered as RG
from .. import sessions as S
from ..explore import first as EF
from ..frozen import FROZEN
from ..mcp_server import NOTE_TOOLS, TOOLS, Server

ALONE = NOTE_TOOLS + ("ui_windows",)        # work without an attached app, so without a session too
STARTS = ("ui_attach", "ui_start")          # attach, so start the session when there is none
SCHEMAS = {name: schema for name, _, schema in TOOLS}


def register(group) -> None:
    for tool, text, schema in TOOLS:
        c = group.command(tool, run, re.split(r"(?<=[.:;])\s", text)[0].rstrip(".:;").replace("%", "%%"), engine=False)
        c.description = text
        c.set_defaults(tool=tool)
        for name, kind in schema["properties"].items():
            c.add_argument("--" + name.replace("_", "-"), dest="arg_" + name, default=None, **_option(kind))
        c.add_argument("--args", metavar="JSON", help="the arguments as one JSON object, or @FILE, or - for stdin")
        c.add_argument("--session", default="default", metavar="NAME", help="which attachment (default: default)")
        c.add_argument("--background", action="store_true", help="the app is on the hidden desktop")
        if tool in STARTS:
            c.add_argument("--idle", type=float, default=S.IDLE, metavar="MINUTES",
                           help="a new session ends after this long without a command (default %(default)g)")
        if tool == "ui_screenshot":
            c.add_argument("--out", metavar="FILE", help="where to write the PNG (default: a new file in %%TEMP%%)")


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not JSON ({e}); in PowerShell use --args @file.json: {text[:80]}") from None


def _policy(text: str) -> str:
    """The policy's name of today, so that `choices` takes the old one; one nobody knows is left for `choices` to refuse."""
    try:
        return A.policy_name(text)
    except A.PolicyRefused:
        return text


def _option(kind: dict) -> dict:
    t = kind.get("type")
    if t == "boolean":
        return {"action": argparse.BooleanOptionalAction}
    if t in ("array", "object"):
        return {"type": _json, "metavar": "JSON"}
    if kind.get("enum") == list(A.POLICIES):
        return {"type": _policy, "choices": kind["enum"]}
    out = {"type": {"integer": int, "number": float}.get(t, str)}
    return {**out, "choices": kind["enum"]} if "enum" in kind else {**out, "metavar": (t or "value").upper()}


def _arguments(a) -> dict:
    schema, given = SCHEMAS[a.tool], {}
    if a.args:
        try:
            text = sys.stdin.read() if a.args == "-" else \
                Path(a.args[1:]).read_text(encoding="utf-8-sig") if a.args.startswith("@") else a.args
            given = json.loads(text.lstrip("\ufeff"))
        except ValueError as e:
            raise Failed(f"--args is not JSON: {e}") from None
        if not isinstance(given, dict):
            raise Failed("--args must be one JSON object: {\"name\": value, ...}")
    given.update({n: v for n in schema["properties"] if (v := getattr(a, "arg_" + n)) is not None})
    unknown = sorted(set(given) - set(schema["properties"]))
    if unknown:
        raise Failed(f"{a.tool} has no argument {', '.join(unknown)}; it has: {', '.join(schema['properties'])}")
    missing = [n for n in schema["required"] if n not in given]
    if missing:
        raise Failed(f"{a.tool} needs " + ", ".join("--" + n.replace("_", "-") for n in missing))
    return given


def _result(a, reply: dict):
    """The tool's result as data: parsed JSON, else its text; a screenshot's file."""
    part = (reply["content"] or [{"type": "text", "text": ""}])[0]
    if part["type"] == "image":
        out = Path(a.out or Path(tempfile.gettempdir()) / f"uiagent-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.png")
        out.write_bytes(base64.b64decode(part["data"]))
        return {"file": str(out.resolve())}
    try:
        return json.loads(part["text"])
    except ValueError:
        return part["text"]


def _explore_first(ctx, args: dict) -> Optional[dict]:
    """`ui_start` begins work on an app: the question "explore this app first?" (explore/first.py), before anything starts.
    A dict: the plan was shown instead."""
    try:
        app = RG.find(args.get("app") or "")
    except KeyError as e:
        raise Failed(e.args[0]) from None

    def add():                                      # an app of the workspace: the engine has to know it to explore it
        if app.get("workspace"):
            rec = {"name": app["id"], **{k: app[k] for k in ("id", "name", "exe", "process", "window") if app.get(k)}}
            if not FROZEN:                          # the exe's bundled workspace is replaced by the next build
                rec["model_dir"] = app["model_dir"]
            ctx.api.post("/api/apps", body=rec)
    return first(ctx, app["id"], app.get("name") or app["id"], args.pop("explore", None), EF.state(app),
                 lambda answer: EF.remember(app["id"], answer), add)


def run(ctx, a) -> dict:
    args = _arguments(a)
    if a.tool == "ui_start" and (shown := _explore_first(ctx, args)):
        return shown
    try:
        if a.tool in STARTS:
            reply = S.attach(a.session, args, a.background, a.idle, a.tool,
                             say=lambda text: print(text, file=sys.stderr, flush=True))
        elif a.tool in ALONE and not (S.record(a.session) or {}).get("running"):
            if a.background and not B.hidden():
                raise SystemExit(B.run(["call", a.tool, "--args", json.dumps(args), "--session", a.session,
                                        "--background", *(["--json"] if a.json else [])]))
            reply = Server()._tool(a.tool, args)
        else:
            reply = S.call(a.session, a.tool, args, a.background)
    except S.SessionError as e:
        raise Failed(str(e)) from None
    result = _result(a, reply)
    if reply.get("isError"):
        if reply.get("question"):
            raise Question(str(result), reply["question"])
        if reply.get("ended"):
            raise Failed(f"session {a.session!r} ended: {reply['ended']}. Attach again: {S.how_to_attach(a.session)}")
        raise Failed(str(result))
    ctx.say(result if isinstance(result, str) else json.dumps(result, indent=1, ensure_ascii=False))
    if isinstance(result, dict) and result.get("ok") is False or \
            a.tool == "ui_recipe_run" and re.match(r"recipe .*: FAIL \(", str(result)):
        raise Failed(f"{a.tool}: not as expected, see its result", result=result)
    return {"result": result}
