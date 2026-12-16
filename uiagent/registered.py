"""Registered apps for an agent on MCP: find one by name and start or attach to it (the tool `ui_start`), and the
background side of `ui_attach(launch=…)`.

    find(name) -> the app (app.json / Studio's entry), KeyError naming the registered ones
    start(session, app, new_instance=False) -> {pid, process, window, started}
    launch(session, command, window, timeout, new_instance)     the program is read from the command line, also behind
                                                                `cmd /c start`; one that can't be known is a question
    attached(found) -> the registered app an attached window belongs to, else a record made from its process

Registered: the apps of this PC's Studio, then the workspace's `apps/<id>/app.json`. A Studio chat's server knows one
app only, the chat's (UIAGENT_APP_*: studio/approvals.py). The already-open rule is background.py's; its question is put
here in the words of the tool, since the agent has to ask the user.
"""
from __future__ import annotations

import json
import os
import re
import shutil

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
    how = "without --background (in Studio: the chat's background switch)" if B.hidden() else "with --background"
    return B.AlreadyOpen(e.fact, f"Ask the user what to do: close it and you try again; {second}or work in the open one, "
                                 f"for which this MCP server has to be started {how}")


def _not_in_sandbox() -> None:
    """Sandbox was decided for the instance that showed the playground: an agent there starts no other one."""
    if os.environ.get("UIAGENT_SAFETY") == "sandbox":
        raise RuntimeError("in a Sandbox chat you don't start the app: a new instance may open a real Project. Attach to the "
                           "one that shows the playground; if it is gone, tell the user: Studio starts it on the playground "
                           "at the next message")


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
        _not_in_sandbox()
        _track()
        B.start(a, new_instance)
    try:
        found, started = start_or_attach(app, {}, attach, launch_)
    except B.AlreadyOpen as e:
        raise _asked(e, SECOND) from None
    B.save()                                        # what a launcher started meanwhile
    return {**found, "started": started}


# Programs that only start others, as their arguments say.
SHELLS = {"cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe", "mshta.exe", "rundll32.exe", "conhost.exe",
          "wt.exe", "python.exe", "pythonw.exe", "py.exe", "pyw.exe"}


def _program(command: str) -> tuple:
    """(the program, the rest) of a command line, read as Windows reads it: unquoted, the shortest start that is a file."""
    command = command.strip()
    if m := re.match(r'"([^"]+)"(.*)', command, re.S):
        return m.groups()
    words = command.split(" ")
    for i in range(1, len(words) + 1):
        start = " ".join(words[:i])
        if any(os.path.isfile(f) or shutil.which(f) for f in (start, start + ".exe")):
            return start, " ".join(words[i:])
    m = re.match(r"(.+?\.(?:exe|cmd|bat|lnk)(?=\s|$)|\S*)(.*)", command, re.I | re.S)
    return m.groups()


def _in_cmd(rest: str) -> str:
    """The one program that `cmd <rest>` starts, as a command line; "" when it is more than that."""
    m = re.match(r"\s*(?:/[a-z](?::\w+)?\s+)*?/c\s+(.+)", rest, re.I | re.S)
    inner = m.group(1).strip() if m else ""
    if inner[:1] == inner[-1:] == '"' and inner.count('"') > 2 or re.match(r'"start\s[^"]*"$', inner, re.I):
        inner = inner[1:-1]
    if re.search(r"[&|<>^%!\r\n]|^\(", inner):
        return ""
    if m := re.match(r'start\s+(?:"[^"]*"\s*)?(?:/(?:b|i|min|max|wait|normal|low|high)\s+)*(.*)', inner, re.I | re.S):
        inner = m.group(1)
    program = _program(inner)[0] if inner else ""
    if program and not os.path.splitext(program)[1]:        # a bare word: a program, a document, a shortcut …
        found = shutil.which(program) or ""
        return inner if found.lower().endswith(".exe") or _uri(program) else ""
    return inner


def _uri(program: str) -> bool:
    from .studio.store import is_uri
    return is_uri(program)


def _starts(command: str) -> tuple:
    """(what `command` starts, its process name): the process is "" when that can't be known. RuntimeError for what the
    Windows shell would open on the user's desktop."""
    program, rest = _program(command)
    name = os.path.basename(program).lower()
    if _uri(program) or name in ("explorer", "explorer.exe"):
        raise RuntimeError(f"the Windows shell would open `{command}` on the user's desktop: it can't run in the background")
    if name.endswith(".lnk"):
        from .studio.store import _lnk_target
        target = os.path.basename(_lnk_target(program)).lower()
        return program, target if target.endswith(".exe") and target not in SHELLS else ""
    if not os.path.splitext(name)[1]:
        name += ".exe"
    if name == "cmd.exe" and (inner := _in_cmd(rest)):
        return _starts(inner)
    return program, name if name.endswith(".exe") and name not in SHELLS else ""


def _ask_before(command: str) -> None:
    """The already-open rule for a command line: raise `AlreadyOpen` when its app is open on another desktop, or when
    nobody can tell which app it is."""
    program, process = _starts(command)
    chat = _chats()
    apps = [a for a in ([chat] if chat else _all())
            if os.path.basename((a.get("exe") or "").strip('" ')).lower() in (os.path.basename(program).lower(), process or None)]
    if not process and not any(a.get("process") or a.get("window") for a in apps):
        raise B.AlreadyOpen(
            f"uiagent can't tell which program `{command}` starts, so not whether the user has it open; nothing was started",
            "Launch the program itself (its .exe), or ask the user: new_instance=true starts the command as it is (an app "
            "that allows only one instance may hand that start over to the one open on the user's desktop)")
    try:
        for a in apps + ([{"exe": process}] if process else []):
            B.check_open(a)
    except B.AlreadyOpen as e:
        raise _asked(e, SECOND) from None


def plain(command: str) -> bool:
    """`command` is only the chat's own app, without arguments: what `ui_start` starts."""
    exe = (os.environ.get("UIAGENT_APP_EXE") or "").strip('" ')
    return bool(exe) and os.path.normcase(command.strip().strip('"')) == os.path.normcase(exe)


def launch(session, command: str, window=None, timeout: float = 60, new_instance: bool = False) -> dict:
    """`Session.launch`; in the background under the already-open rule, and remembered for `uiagent background close`."""
    _not_in_sandbox()
    if not B.hidden():
        return session.launch(command, window=window, timeout=timeout)
    if new_instance:
        _starts(command)                            # what can't be in the background stays refused
    else:
        _ask_before(command)
    _track()
    try:
        return session.launch(command, window=window, timeout=timeout)
    finally:
        B.save()


def _track() -> None:
    if B.hidden():
        B.track()
