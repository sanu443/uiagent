"""Reads and the tree through the engine (docs/sessions-api.md "Reads"; users: AGENT_MANUAL.md "Reads and the tree").

Every read is answered by a warm session process (uiagent/sessions.py), never by a process started for it: a process
sees only the apps of its own desktop, and only a process can be killed when UI Automation hangs. The answer is the JSON
of the matching command with `--json` (uiagent/reads.py, shared by both).

  POST /api/sessions/<name>/read/<what>   {args?, cwd?, timeout?} in that session (its refs) -> {ok, result | error}
  POST /api/read/<what>                   {window? | process? | pid?, background?, wait_window?, args?, timeout?}: the app's
                                          read session, opened when there is none and kept warm (READ_IDLE minutes)
                                          -> {ok, result | error, session}
  POST /api/read/tree/watch               the same body + {seconds?, interval?, wait?: false} -> a long operation
                                          (studio/operations.py): a `tree` event per change, then `done` {reason}

<what>: windows, snapshot, find, describe, menu, tree (`uiagent.reads.WHAT`); `windows` names no app (its session is the
desktop's). POST, not GET: a read may start a session's process.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from typing import Optional

from .. import background as B
from .. import reads as RD
from .. import sessions as S
from . import relay as R

READ_IDLE = 30.0                # minutes a read session stays warm without a read
PREFIX = "read-"                # the names of read sessions; `uiagent session list` shows them
_opening: dict = {}             # (desktop, the app as named) -> its lock: one read session per app, also when two
_openings = threading.Lock()    # reads come at once; a hung attach holds up only the reads that name that app


def _opening_lock(key: tuple) -> threading.Lock:
    with _openings:
        return _opening.setdefault(key, threading.Lock())


def _what(what: str) -> str:
    if what not in RD.WHAT:
        raise KeyError(f"no read {what!r} (reads: {', '.join(RD.WHAT)})")
    return what


def in_session(h, name: str, what: str, b: dict, named: bool = False):
    """A read in the named session, with its refs (`find` and `snapshot` give the refs its tool calls use). `named`:
    the read named the app, so the answer says which read session answered (`session`, as an attach does)."""
    _what(what)
    if not R.running(h, name):
        return
    return R.relay(h, name, f"read {what}", b, lambda caller, timeout: S.ask(name, "read", {"what": what,
                                                                                          "args": R.args_of(b)},
                                                                            False, caller, timeout), opened=named)


def route(h, method: str, rest: list, q: dict):
    if method != "POST" or not rest:
        raise KeyError(f"no such API: {method} /api/read/{'/'.join(rest)}")
    what = _what(rest[0])
    b = h._body()
    if rest[1:] == ["watch"] and what == "tree":
        from . import treewatch
        return treewatch.start(h, b)
    if rest[1:]:
        raise KeyError(f"no such API: POST /api/read/{'/'.join(rest)}")
    try:
        name = session_for(b, what)
    except NotOpened as e:
        return h._json({"ok": False, "error": str(e)})
    return in_session(h, name, what, b, named=True)


class NotOpened(Exception):
    """The app the read names could not be attached (no such window, process or pid): `{ok: false, error}`."""


# ------------------------------------------------------------------ which session reads an app

def _app(b: dict) -> dict:
    app = {k: b[k] for k in ("window", "process", "pid") if b.get(k) not in (None, "")}
    if "pid" in app and not isinstance(app["pid"], int):
        raise ValueError(f"pid is a number (not {app['pid']!r})")
    return app


def _desktop(b: dict) -> str:
    return B.name() if b.get("background") else B.USER_DESKTOP


def _matches(rec: dict, app: dict) -> bool:
    if "pid" in app:
        return rec.get("app_pid") == app["pid"]
    if "process" in app and (rec.get("process") or "").lower() != app["process"].lower():
        return False
    if "window" in app:
        try:
            return bool(re.search(app["window"], rec.get("window") or "", re.I))
        except re.error as e:
            raise ValueError(f"window is a regular expression: {e}") from None
    return True


def session_for(b: dict, what: str) -> str:
    """The running read session for the app the body names on its desktop; one is opened (attached) when there is
    none. `windows` names no app: the desktop's own read session."""
    app, desktop = _app(b), _desktop(b)
    if what != "windows" and not app:
        raise ValueError("which app? window, process or pid (or read in a session: POST /api/sessions/<name>/read/"
                         f"{what})")
    with _opening_lock((desktop, "windows" if what == "windows" else tuple(sorted(app.items())))):
        for rec in S.sessions():
            if not (rec["running"] and rec["name"].startswith(PREFIX) and rec.get("desktop") == desktop):
                continue
            if rec.get("app_pid") and B.running_since(rec["app_pid"]) is None:
                continue                                # its app has closed; the session ends as soon as it notices
            if what == "windows" or (rec.get("app_pid") and _matches(rec, app)):
                return rec["name"]
        name = _name(app, desktop)
        if what == "windows":
            S.ensure(name, desktop == B.name(), READ_IDLE)
            return name
        args = {**app, "timeout": _wait(b)}
        out = S.attach(name, args, desktop == B.name(), READ_IDLE, caller=R.caller_of(b), timeout=R.timeout_of(b))
    if out.get("isError"):
        raise NotOpened(R.reply_of(out)["error"])
    return name


def _wait(b: dict) -> float:
    w = b.get("wait_window", 5)
    if not isinstance(w, (int, float)) or w < 0:
        raise ValueError(f"wait_window is seconds, a number (not {w!r})")
    return float(w)


def _name(app: dict, desktop: str) -> str:
    what = str(app.get("process") or app.get("window") or app.get("pid") or "desktop")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", what).strip("_")[:32] or "app"
    return f"{PREFIX}{slug}-{'bg' if desktop != B.USER_DESKTOP else 'user'}-{secrets.token_hex(3)}"
