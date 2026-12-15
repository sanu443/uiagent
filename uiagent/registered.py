"""Registered apps for an agent on MCP: find one by name and start or attach to it (the tool `ui_start`), and the
background side of `ui_attach(launch=…)`.

    find(name) -> the app (app.json / Studio's entry), KeyError naming the registered ones
    start(session, app, new_instance=False) -> {pid, process, window, started}
    launch(session, command, window, timeout, new_instance)
    attached(found) -> the registered app an attached window belongs to, else a record made from its process

Registered: the apps of this PC's Studio, then the workspace's `apps/<id>/app.json`. A Studio chat's server knows one
app only, the chat's (UIAGENT_APP_*: studio/approvals.py). The already-open rule is background.py's; its question is put
here in the words of the tool, since the agent has to ask the user.
"""
from __future__ import annotations

import json
import os
import re

from . import background as B


SECOND = ("new_instance=true starts a second one here (an app that allows only one may hand that start over to the open "
          "one); ")


def _all() -> list:
    from .headless import _workspace
    from .studio.store import apps
    out = list(apps())
    known = {a["id"] for a in out}
    for f in sorted(_workspace(None).glob("apps/*/app.json")):
        try:
            a = {"id": f.parent.name, "model_dir": str(f.parent), **json.loads(f.read_text(encoding="utf-8-sig"))}
        except (OSError, ValueError):
            continue
        if a["id"] not in known:                    # Studio's own entry comes first: it knows the App Model's folder
            out.append({**a, "workspace": True})
    return out


def _chats() -> dict:
    """The app of the Studio chat this server works for, {} outside one."""
    from .studio.store import slug
    chat = {k: os.environ.get("UIAGENT_APP_" + v, "") for k, v in
            (("id", "ID"), ("name", "NAME"), ("exe", "EXE"), ("process", "PROCESS"), ("window", "WINDOW"),
             ("model_dir", "MODEL"))}
    chat["id"] = chat["id"] or slug(chat["name"])
    return chat if chat["exe"] or chat["process"] or chat["window"] else {}


def _process(app: dict) -> str:
    return app.get("process") or ("" if app.get("window") else os.path.basename((app.get("exe") or "").strip('"')))


def attached(found: dict) -> dict:
    """`found`: what an attach returned ({process, window})."""
    from .explore.appmodel import models_dir
    from .explore.appmodel import slug as folder
    from .studio.store import slug
    if chat := _chats():
        return chat
    process, title = (found.get("process") or "").lower(), found.get("window") or ""

    def shows(pattern) -> bool:
        try:
            return bool(re.search(pattern, title, re.I))
        except re.error:
            return False
    for a in _all():
        ours, window = _process(a).lower(), a.get("window")
        if (ours or window) and ours in ("", process) and (not window or shows(window)):
            return a
    name = process[:-4] if process.endswith(".exe") else process
    return {"id": slug(name), "name": found.get("process") or "this app", "model_dir": str(models_dir() / folder(name)),
            "unregistered": True}


def find(name: str) -> dict:
    if chat := _chats():
        return chat
    apps = _all()
    for a in apps:
        if name and name.lower() in (str(a.get("id", "")).lower(), str(a.get("name", "")).lower()):
            return a
    raise KeyError(f"no registered app {name!r}. Registered: " + (", ".join(dict.fromkeys(a["id"] for a in apps)) or "none"))


def _asked(e: B.AlreadyOpen, second: str) -> B.AlreadyOpen:
    how = "without --background (in Studio: the chat's background switch)" if B.here() == B.name() else "with --background"
    return B.AlreadyOpen(e.fact, f"Ask the user what to do: close it and you try again; {second}or work in the open one, "
                                 f"for which this MCP server has to be started {how}")


def start(session, app: dict, new_instance: bool = False) -> dict:
    """Attach to `app` on this desktop, started first when it isn't running here."""
    from .script import AppNotRunning
    from .session import TargetError
    from .studio.runs import start_or_attach
    process = _process(app)

    def attach(_app, _script):
        try:
            return session.attach(window=app.get("window") or None, process=process or None, timeout=0)
        except TargetError as e:
            raise AppNotRunning(str(e)) from None

    def launch_(a):
        if os.environ.get("UIAGENT_SAFETY") == "sandbox":
            raise RuntimeError("the app that showed the playground is gone, and a new one may open a real Project. Tell the "
                               "user: Studio starts it on the playground at the next message")
        _track()
        B.start(a, new_instance)
    try:
        found, started = start_or_attach(app, {}, attach, launch_)
    except B.AlreadyOpen as e:
        raise _asked(e, SECOND) from None
    B.save()                                        # what a launcher started meanwhile
    return {**found, "started": started}


def launch(session, command: str, window=None, timeout: float = 60, new_instance: bool = False) -> dict:
    """`Session.launch`; in the background under the already-open rule, and remembered for `uiagent background close`."""
    if B.here() != B.name():
        return session.launch(command, window=window, timeout=timeout)
    m = re.match(r'\s*(?:"([^"]+)"|(.+?\.exe)(?=\s|$)|(\S+))', command, re.I)
    try:
        B.check_open({"exe": next(filter(None, m.groups())) if m else command}, new_instance)
    except B.AlreadyOpen as e:
        raise _asked(e, SECOND) from None
    _track()
    try:
        return session.launch(command, window=window, timeout=timeout)
    finally:
        B.save()


def _track() -> None:
    if B.here() == B.name():
        B.track()
