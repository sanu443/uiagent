"""Sessions on target apps through the engine (docs/sessions-api.md; users: AGENT_MANUAL.md "Sessions").

A session is the process of `uiagent/sessions.py` (`uiagent session serve`), the same one `uiagent call` uses: the engine
starts it, relays each tool call over its pipe (one connection per call, no process start) and can kill it. A UIA call
that hangs hangs that session's process only; this request gives up after its `timeout` (504) and the session can then
be killed. Sessions opened here and by `uiagent call` are the same records, so each side sees the other's.

  GET    /api/sessions                    {sessions: [record]}: also ones that ended, with `ended` (why)
  GET    /api/sessions/<name>             one record {name, running, desktop, process?, app_pid?, window?, ended?}
  POST   /api/sessions/<name>/attach      {args (ui_attach's), background?, idle?, policy?, cwd?, cap?, timeout?}
  POST   /api/sessions/<name>/start       {args (ui_start's: app, new_instance?, explore?), the same options}
                                          -> {ok, result | error, session}; starts the session's process when none runs
  POST   /api/sessions/<name>/call/<tool> {args, cwd?, cap?, timeout?} -> {ok, result | error, ended?}
  POST   /api/sessions/<name>/read/<what> {args?, timeout?} a reading command's JSON (studio/reads.py)
  DELETE /api/sessions/<name>             close: ends it (kills it when it doesn't answer); the app stays open
  POST   /api/sessions/<name>/kill        end its process at once; the record stays with `ended: "killed"`

A tool's result is 200 with `ok` false and `error` when the tool failed (as in MCP); 409 `already_open` (answered by
`args.new_instance`) when it asks; 504 `{error, timed_out, session}` past `timeout`; 404 for an unknown session or tool.
"""
from __future__ import annotations

import json
import os
from typing import Optional

from .. import actions as A
from .. import sessions as S
from ..mcp_server import TOOLS
from . import engine as E

TIMEOUT = 300.0                 # seconds a tool call may take before the request gives up (body `timeout`)
SHOWN = ("name", "running", "desktop", "process", "app_pid", "window", "ended")
NAMES = {name for name, _, _ in TOOLS}


def route(h, method: str, rest: list, q: dict):
    if not rest:
        if method == "GET":
            return h._json({"sessions": [_shown(r) for r in S.sessions()]})
        raise KeyError(f"no such API: {method} /api/sessions")
    name, sub = rest[0], rest[1:]
    if not sub and method == "GET":
        return h._json(_shown(known(name)))
    if not sub and method == "DELETE":
        rec = known(name)
        S.detach(name)
        return h._json({"closed": name, "app_open": bool(rec["running"] and rec.get("process"))})
    if sub == ["kill"] and method == "POST":
        known(name)
        rec = S.kill(name)
        return h._json({"killed": name, "was_running": rec["running"]})
    if sub in (["attach"], ["start"]) and method == "POST":
        return _open(h, name, "ui_" + sub[0], h._body())
    if len(sub) == 2 and sub[0] == "read" and method == "POST":   # the reading commands' JSON (studio/reads.py)
        from . import reads
        return reads.in_session(h, name, sub[1], h._body())
    if len(sub) == 2 and sub[0] == "call" and method == "POST":
        if sub[1] not in NAMES:
            raise KeyError(f"no tool {sub[1]!r}")
        b = h._body()
        if not running(h, name):
            return
        return relay(h, name, sub[1], b, lambda caller, timeout: S.call(name, sub[1], args_of(b), False, caller, timeout))
    raise KeyError(f"no such API: {method} /api/sessions/{'/'.join(rest)}")


def known(name: str) -> dict:
    rec = S.record(name)
    if not rec:
        running = ", ".join(r["name"] for r in S.sessions() if r["running"])
        raise KeyError(f"no session {name!r} (running: {running or 'none'}); open one: POST /api/sessions/{name}/attach")
    return rec


def running(h, name: str) -> bool:
    """Whether the known session `name` runs; when it ended, answers `{ok: false, ended, error}` (False)."""
    rec = known(name)
    if not rec["running"]:
        h._json({"ok": False, "ended": rec["ended"], "error": f"session {name!r} ended: {rec['ended']}"})
    return bool(rec["running"])


def _shown(rec: dict) -> dict:
    return {k: rec[k] for k in SHOWN if k in rec}


def args_of(b: dict) -> dict:
    args = b.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("args must be one JSON object: {\"name\": value, ...}")
    return args


def caller_of(b: dict) -> dict:
    """The client's folder for relative paths ("" = none: the session's own) and its policy cap, never above the
    engine's own (UIAGENT_MAX_POLICY)."""
    cwd = b.get("cwd") or ""
    if cwd and not os.path.isabs(cwd):
        raise ValueError(f"cwd must be an absolute folder (not {cwd!r})")
    return {"cwd": cwd, "cap": A.lower_cap(os.environ.get("UIAGENT_MAX_POLICY", ""), str(b.get("cap") or ""))}


def timeout_of(b: dict) -> Optional[float]:
    t = b.get("timeout", TIMEOUT)
    if t is None or t == 0:
        return None
    if not isinstance(t, (int, float)) or t < 0:
        raise ValueError(f"timeout is seconds, a number (not {t!r})")
    return float(t)


def _open(h, name: str, tool: str, b: dict):
    args = args_of(b)
    idle = float(b.get("idle") or S.IDLE)

    def go(caller, timeout):
        out = S.attach(name, args, bool(b.get("background")), idle, tool, caller=caller, timeout=timeout)
        if not out.get("isError") and b.get("policy"):
            out = S.call(name, "ui_policy", {"policy": b["policy"]}, False, caller, timeout)
        return out
    return relay(h, name, tool, b, go, opened=True)


def relay(h, name: str, tool: str, b: dict, go, opened: bool = False):
    caller, timeout = caller_of(b), timeout_of(b)
    try:
        with E.working(h.server, f"session {name}: {tool}"):
            reply = go(caller, timeout)
    except TimeoutError:
        return h._json({"error": f"session {name!r} did not answer {tool} within {timeout:g} s; it is still working on "
                                 f"it. Wait and call again, or kill it: POST /api/sessions/{name}/kill",
                        "timed_out": True, "session": name}, 504)
    out = reply_of(reply)
    asked = (reply.get("_meta") or {}).get("question")
    if asked == "new_instance":
        return h._json({**out, "already_open": True, "session": name}, 409)
    if opened:
        rec = S.record(name)
        if rec:
            out["session"] = _shown(rec)
    return h._json(out)


def reply_of(reply: dict) -> dict:
    """An MCP result as the API gives it: {ok, result} or {ok: false, error}; `ended` when the app closed."""
    part = (reply.get("content") or [{"type": "text", "text": ""}])[0]
    if part.get("type") == "image":
        value = {"image": part["data"], "mime_type": part.get("mimeType", "image/png")}
    else:
        try:
            value = json.loads(part["text"])
        except ValueError:
            value = part["text"]
    out = {"ok": False, "error": value if isinstance(value, str) else json.dumps(value)} if reply.get("isError") \
        else {"ok": True, "result": value}
    if reply.get("ended"):
        out["ended"] = reply["ended"]
    return out
