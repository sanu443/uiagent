"""Runs of a Script file through the engine (http-api ticket 06): the commands `test`, `run-script` and `run-py` as a long
operation (studio/operations.py), so a caller needs no process of its own per run.

    POST /api/runs   {command: test | run-script | run-py, target, cwd?, params?: {name: value}, set?, background?,
                     new_instance?, use_open?, start?, goal?, strict?, names_only?, log?, wait?}
                     -> {id, operation} with `wait: false`, else the events as they come (header X-Operation)

The engine starts `uiagent <command> <target> ...` as a child process (frozen.self_command) in `cwd` (the caller's
folder; a relative target is read from there) and relays what it prints: `line {text}` per line, `step {index, ok,
seconds, name}` for a `::step` line, then `exit {code, seconds}`. The operation's result: `{code, ok, seconds, log?,
report?, question?}`: `log` the sanitized run log of `test`, `report` its failure report (runlog.report) when it
failed, `question` a `::question` line (exit 2). Cancel kills the child (and its re-start on the hidden desktop); an app
the Script started stays open.

Before anything starts, the already-open rule of the target's app (known for `test` and `run-script`; a `run-py`
file names none, so its child asks with exit 2 itself): with `background` the app open on another desktop than the
hidden one -> 409 `already_open` until `new_instance` or `use_open`; without it, on an engine on the user's desktop,
the app open there -> 409 `already_open` + `user_desktop` until `use_open` (runs.guard). `relay` is also the Python
Script run of `POST /api/apps/<id>/script/run`.
"""
from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from .. import background as B
from . import operations as OP
from .store import NO_WINDOW

COMMANDS = ("test", "run-script", "run-py")


def output(proc):
    """The lines a process prints, until it ends: a program it leaves running may hold its output pipe open."""
    lines: queue.Queue = queue.Queue()

    def read():
        for line in proc.stdout:
            lines.put(line.rstrip("\n"))
        lines.put(None)
    threading.Thread(target=read, daemon=True).start()
    while True:
        ended = proc.poll() is not None
        try:
            line = lines.get(timeout=1 if ended else 0.2)       # ended: what it printed last is still on its way
        except queue.Empty:
            if ended:
                return
            continue
        if line is None:
            return
        yield line


def stop(proc) -> None:
    """End a child and the copies of itself it started (a `--background` run starts itself again on the hidden
    desktop); the apps a Script started are other programs and stay."""
    try:
        name = B.process_name(proc.pid).lower()
        par, mine = B.parents(), {proc.pid}
        grew = True
        while grew:
            more = {p for p, pp in par.items() if pp in mine and p not in mine and B.process_name(p).lower() == name}
            mine |= more
            grew = bool(more)
        for pid in mine - {proc.pid}:
            B.kill(pid)
    except Exception:  # noqa: BLE001 - the child itself is still killed
        pass
    proc.kill()


def relay(op: "OP.Operation", cmd: list, cwd: str, env: dict, steps_only: bool = False) -> dict:
    """Run `cmd` and emit what it prints as events of `op`; cancel kills it. -> the result {code, ok, seconds, ...}."""
    t0 = time.time()
    with B.outside() as flags:                      # it isn't an app, and remembers the ones it starts (`run-py`)
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=env, creationflags=NO_WINDOW | flags)
    op.on_cancel(lambda: stop(proc))
    result: dict = {}
    n = 0
    for line in output(proc):
        if line.startswith("::step "):
            _, ok, secs, name = (line.split(" ", 3) + ["", ""])[:4]
            try:
                secs = float(secs or 0)
            except ValueError:
                secs = 0.0
            op.emit({"type": "step", "index": n, "ok": ok == "ok", "seconds": secs, "name": name})
            n += 1
            continue
        if line.startswith("::question "):
            result["question"] = line[len("::question "):]
        elif line.startswith("log: ") and "log" not in result:
            result["log"] = line[5:].strip()
        op.emit({"type": "line", "text": line})
    code = proc.wait()
    seconds = round(time.time() - t0, 1)
    op.emit({"type": "exit", "code": code, "seconds": seconds})
    return {"code": code, "ok": code == 0, "seconds": seconds, **result}


def _env() -> dict:
    from . import providers as P
    return dict(os.environ, PYTHONPATH=str(P.REPO_ROOT), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")


def _target(b: dict) -> tuple:
    """(command, the target as given to the child, its folder, the target's app or None)."""
    command = b.get("command")
    if command not in COMMANDS:
        raise ValueError(f"command must be one of {', '.join(COMMANDS)}, not {command!r}")
    target = str(b.get("target") or "").strip()
    if not target:
        raise ValueError("target is missing: the Script file (or, for test, <app>/<script> in the workspace)")
    cwd = Path(b.get("cwd") or os.getcwd())
    if not cwd.is_dir():
        raise ValueError(f"cwd is not a folder: {cwd}")
    path = cwd / target
    if command == "test":
        from .. import headless as H
        try:
            _, found, app = H.resolve(str(path) if path.exists() else target)
        except FileNotFoundError as e:
            raise KeyError(str(e)) from None
        return command, str(path) if path.exists() else target, cwd, H.app_of(found, app)
    if not path.is_file():
        raise KeyError(f"no file {target!r} in {cwd}")
    if command == "run-script":
        from . import exchange as SX
        return command, str(path), cwd, (SX.read(path.read_bytes())["script"].get("app") or None)
    return command, str(path), cwd, None


def _already_open(h, app: dict, b: dict) -> bool:
    """The already-open rule before anything runs: True when it answered with a 409."""
    from . import runs as R
    if not app or not (app.get("process") or app.get("window") or app.get("exe")):
        return False
    if b.get("background"):
        found = B.open_on(app)
        if found and B.name() not in found and not (b.get("new_instance") or b.get("use_open")):
            d, w = next(iter(found.items()))
            where = "your desktop" if d == B.USER_DESKTOP else f"the desktop {d!r}"
            h._json({"error": f"{app.get('name') or w['process']} is already open on {where} ({w['process']}, pid "
                              f"{w['pid']}), so it was not started in the background: new_instance starts a second "
                              "one there, use_open works in the open one", "already_open": True}, 409)
            return True
        return False
    try:
        R.guard(app, b.get("use_open") is True)
    except R.UsersApp as e:
        h._json({"error": e.fact, "already_open": True, "user_desktop": True}, 409)
        return True
    return False


def command_line(command: str, target: str, b: dict) -> list:
    """The child's arguments after `uiagent`."""
    args = [command, target]
    if command == "run-script" and b.get("set"):
        args += ["--set", str(b["set"])]
    for k, v in (b.get("params") or {}).items():
        args += ["--param", f"{k}={v}"]
    if command == "test":
        args += ["--start"] if b.get("start") else []
        args += ["--strict"] if b.get("strict") else []
        args += ["--names-only"] if b.get("names_only") else []
        args += ["--goal", str(b["goal"])] if b.get("goal") else []
        args += ["--log", str(b["log"])] if b.get("log") else []
    if b.get("background"):
        args += ["--background"]
        if command == "test":
            args += ["--use-open"] if b.get("use_open") else ["--new-instance"] if b.get("new_instance") else []
    return args


def route(h, method: str, rest: list, q: dict) -> None:
    if rest or method != "POST":
        raise KeyError("no such API: /api/runs/" + "/".join(rest))
    from ..frozen import self_command
    b = h._body()
    command, target, cwd, app = _target(b)
    if _already_open(h, app, b):
        return
    args = command_line(command, target, b)
    op = OP.Operation("file", f"{command} {Path(target).name}", None)
    op.emit({"type": "line", "text": "> uiagent " + subprocess.list2cmdline(args)})

    def work(op):
        res = relay(op, self_command(*args), str(cwd), _env())
        if command == "test" and not res["ok"] and res.get("log") and not op.cancelled:
            try:
                from .. import runlog as L
                res["report"] = L.report(res["log"], goal=b.get("goal") or "")
            except Exception:  # noqa: BLE001 - the report is in the lines too
                pass
        return res
    OP.start(h.server, op, work, f"a run of {target}")
    h._started(op, b)
