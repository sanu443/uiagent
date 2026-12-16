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
import threading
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
        b = _answers_in_args(h._body())
        if sub == ["start"] and (asked := ask_before_start(name, b)):
            return h._json(asked, 409)
        return _open(h, name, "ui_" + sub[0], b)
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


ANSWERS = ("new_instance", "explore", "confirm_real")      # also taken at the top level of attach and start


def _answers_in_args(b: dict) -> dict:
    """The answers to the questions of attach and start belong to the tool (`args`); the top level of the body is
    taken too, where a 409's `answer_with` points. `confirm_real` is the engine's, not the tool's."""
    args = dict(args_of(b))
    for k in ANSWERS:
        if k in b and k not in args:
            args[k] = b[k]
    return {**b, "args": args}


def ask_before_start(name: str, b: dict) -> Optional[dict]:
    """What the engine asks before a session's `ui_start` may start the app (docs/sessions-api.md "Starting an app"),
    as a 409 body; None: go on. As at the commands: "explore this app first?" when the app has no App Model and nobody
    answered (`explore_first`). Then, when the app is not running on the session's desktop, it is started with settings
    of its own: an app that runs nowhere gets `new_instance` (the profile's own-settings command line, `runs.own_settings`);
    with no such command line it is `no_playground` until `confirm_real` (the user's own settings, only on their yes).
    An app open on another desktop is left to `ui_start` (`already_open`). `b["args"]` may be changed."""
    from .. import background as B
    from .. import registered as RG
    from ..explore import first as EF
    from . import runs as R
    args = b["args"]
    try:
        app = RG.find(str(args.get("app") or ""))
    except KeyError:
        return None                                     # ui_start says which apps there are
    state = EF.state(app)
    if not state["app_model"] and state["answer"] is None and args.get("explore") is None:
        return {"error": f"{app.get('name') or app['id']} has no App Model: uiagent has not explored it. Ask the user "
                         "whether to explore it first, then send explore: true (starts nothing; plan an Exploration) "
                         "or false (go on without). The answer is remembered for the app.",
                "explore_first": {"app": app["id"], "app_model": False}}
    if args.get("explore") is True or b.get("confirm_real"):
        return None
    rec = S.record(name)
    desktop = rec["desktop"] if rec and rec["running"] else (B.name() if b.get("background") else B.USER_DESKTOP)
    found = B.open_on(app)
    if desktop in found:
        return None                                     # attaches to it
    own = R.own_settings(app)
    if found:
        return None if own or not args.get("new_instance") else _no_own(app)
    if own:
        args["new_instance"] = True
        return None
    return _no_own(app)


def _no_own(app: dict) -> dict:
    name = app.get("name") or app["id"]
    warning = (f"{name}'s profile.json has no new_instance command line with settings of its own (or it says "
               "shares_user_settings), so starting it would use the user's own settings, and its exit may rewrite them. "
               f"Give <model_dir>\\profile.json a new_instance command line (POST /api/apps/{app['id']}/profile), or, "
               "only when the user says so, send confirm_real: true to start it as it is")
    return {"error": warning, "no_playground": {"warning": warning}}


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


_CALLS: dict = {}               # session -> its tool calls in flight here
_GAVE_UP: dict = {}             # session -> the tool it may still be working on (a 504), until a call answers again
_CALLS_LOCK = threading.Lock()


def busy() -> list:
    """(session, app pid, tool) of each running session with a call in flight, or one given up on (504) that no later
    call has seen answer: its app may still be doing it (`POST /api/background/close` asks first)."""
    with _CALLS_LOCK:
        names = {**{n: t for n, t in _GAVE_UP.items()}, **{n: t for n, t in _CALLS.items() if t}}
    out = []
    for name, tool in names.items():
        rec = S.record(name)
        if rec and rec.get("running") and rec.get("app_pid"):
            out.append((name, rec["app_pid"], tool))
        elif not (rec and rec.get("running")):
            with _CALLS_LOCK:
                _GAVE_UP.pop(name, None)            # the session ended: nothing of it is left working
    return out


def relay(h, name: str, tool: str, b: dict, go, opened: bool = False):
    caller, timeout = caller_of(b), timeout_of(b)
    with _CALLS_LOCK:
        _CALLS[name] = tool
    try:
        with E.working(h.server, f"session {name}: {tool}"):
            reply = go(caller, timeout)
        with _CALLS_LOCK:
            _GAVE_UP.pop(name, None)
    except TimeoutError:
        with _CALLS_LOCK:
            _GAVE_UP[name] = tool
        return h._json({"error": f"session {name!r} did not answer {tool} within {timeout:g} s; it is still working on "
                                 f"it. Wait and call again, or kill it: POST /api/sessions/{name}/kill",
                        "timed_out": True, "session": name}, 504)
    finally:
        with _CALLS_LOCK:
            _CALLS.pop(name, None)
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
