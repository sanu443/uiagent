"""Sessions: the apps that `uiagent call` is attached to (list, detach)."""
from __future__ import annotations

from . import Failed
from .. import sessions as S

SHOWN = ("name", "running", "process", "app_pid", "window", "desktop", "ended")


def register(group) -> None:
    group.command("list", list_sessions, "every session, its app and desktop; also ones that ended, and why", engine=False)
    c = group.command("detach", detach, "end a session; its app stays open", engine=False)
    c.add_argument("name", nargs="?", default="default")
    c = group.command("serve", serve, "internal: a session's process, started by `uiagent call ui_attach`", engine=False)
    c.add_argument("name")
    c.add_argument("pipe")
    c.add_argument("idle", type=float)


def _shown(rec: dict) -> dict:
    return {k: rec[k] for k in SHOWN if k in rec}


def _line(r: dict) -> str:
    if not r["running"]:
        return f"{r['name']:<12} ended: {r['ended']}"
    where = "" if r["desktop"] == S.B.USER_DESKTOP else f" (desktop {r['desktop']})"
    return f"{r['name']:<12} {r.get('process', '')} pid={r.get('app_pid', '?')} {r.get('window', '')}{where}"


def list_sessions(ctx, a) -> dict:
    found = [_shown(r) for r in S.sessions()]
    ctx.say("\n".join(map(_line, found)) or "no sessions")
    return {"sessions": found}


def detach(ctx, a) -> dict:
    try:
        rec = S.detach(a.name)
    except S.SessionError as e:
        raise Failed(str(e)) from None
    open_app = rec["running"] and rec.get("process")
    ctx.say(f"detached {a.name}" + (f"; {open_app} stays open" if open_app else ""))
    return {"detached": a.name, "app_open": bool(open_app)}


def serve(ctx, a) -> dict:
    S.serve(a.name, a.pipe, a.idle)
    return {}
