"""The Studio engine (the server behind Studio and these commands): status, start, stop."""
from __future__ import annotations

import time

from . import Failed, Question
from ..background import USER_DESKTOP
from ..studio import engine as E
from ..studio.client import ApiError, Client, EngineError


def register(group) -> None:
    group.command("status", status, "is an engine running for this data folder, where, and does a Studio window use it?")
    c = group.command("start", start, "start it without a window, if it isn't running (other commands do this themselves)")
    c.add_argument("--background", action="store_true",
                   help="on the hidden desktop: the apps it starts never show on the user's screen")
    c = group.command("stop", stop, "end it; asks first when a Studio window uses it or the user started it")
    c.add_argument("--force", action="store_true", help="end it anyway, with the chats and runs in it")


def _find(a):
    if not a.url:
        return E.running()
    try:
        return {"url": a.url, **Client(a.url).get("/api/engine")}
    except EngineError:
        return None


def _line(info: dict) -> str:
    desktop = info.get("desktop") or USER_DESKTOP
    where = "your desktop" if desktop == USER_DESKTOP else f"the hidden desktop {desktop!r}"
    return (f"running on {info['url']} (pid {info.get('pid')}, started by a {info.get('started_by')}, "
            f"{info.get('windows', 0)} Studio window(s), on {where})\n"
            f"data folder: {info.get('data_dir')}\n{info.get('version')}")


def status(ctx, a) -> dict:
    info = _find(a)
    ctx.say(_line(info) if info else "not running")
    return {"running": bool(info), **(info or {})}


def start(ctx, a) -> dict:
    if a.url and not _find(a):
        raise Failed(f"no engine at {a.url}; without --url this command starts one for this data folder")
    info = _find(a)
    started = not info
    if not info or (a.background and not a.url):
        try:
            info = E.ensure(say=lambda text: None, background=a.background)
        except EngineError as e:
            raise Failed(str(e), **(info or {})) from None
    ctx.say(_line(info))
    return {"started": started, **info}


def stop(ctx, a) -> dict:
    info = _find(a)
    if not info:
        ctx.say("not running")
        return {"stopped": False}
    try:
        Client(info["url"]).post("/api/engine/stop", body={"force": a.force})
    except ApiError as e:
        if e.status == 409:
            raise Question(e.data["error"], "--force", **{k: v for k, v in e.data.items() if k != "error"}) from None
        raise
    end = time.time() + 15
    while _find(a):
        if time.time() > end:
            raise Failed(f"the engine on {info['url']} (pid {info.get('pid')}) did not end")
        time.sleep(0.1)
    ctx.say("stopped")
    return {"stopped": True}
