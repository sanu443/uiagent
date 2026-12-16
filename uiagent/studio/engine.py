"""The engine: Studio's server as a process. One per data folder (`studio_dir()`), found or started by the commands.

On disk, in the data folder:
  engine.lock   locked by the engine for as long as it lives (Windows frees it when the process dies), so two
                commands started together, or a command and Studio, never serve the same folder twice
  engine.json   {url, pid, data_dir, started_by, version, desktop}: where it is; may be stale, so `running` asks the address
  engine.log    the output of the last engine that a command started

Commands use `ensure()` (through studio/client.py). `uiagent studio --auto` is the process it starts: no window, and a
free port when the usual one is taken. `ensure(background=True)` starts it on the hidden desktop: the apps, provider
CLIs and MCP servers it starts are then there too (docs/background.md); a provider's login console is not.

Routes (`route`, called by server.py):
  GET  /api/engine            the record plus `api` (studio/api.py), `windows`: how many Studio pages are open, and `busy`: what it is doing
                              (runs, chat turns: `working`; Explorations and other jobs). As an EventSource it stays
                              open; the page holds one (app.js), and that is how its window is counted
  POST /api/engine/stop       {force?} -> 409 while a Studio window is open, while it is busy, or when the user started this
                              engine, until force (the question `in_use`); else the engine ends
"""
from __future__ import annotations

import contextlib
import json
import os
import select
import socket
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.request import ProxyHandler, build_opener

from .client import Client, EngineError
from .store import _read_json, _write_json, studio_dir

PORT = 8770
START_TIMEOUT = 60          # ~4.5 s from a new install here, more where antivirus is slow (docs/release.md, "Start time")
_LOCK = threading.Lock()    # of the server's `windows` and `work`


# ------------------------------------------------------------------------------------------- the engine's side

class Server(ThreadingHTTPServer):
    """Takes its port alone: http.server's default on Windows lets a second server bind the same port unnoticed."""
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def default_port() -> int:
    return int(os.environ.get("UIAGENT_STUDIO_PORT") or PORT)


def claim(wait: float = 2):
    """The data folder's lock as an open file (keep it), or None when another engine has it. `wait`: an engine that
    was just stopped may still be letting go. Once the other one answers, stop waiting: else this process would
    take over when that engine is stopped a moment later."""
    import msvcrt
    f = open(studio_dir() / "engine.lock", "a+b")
    end = time.time() + wait
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return f
        except OSError:
            if time.time() > end or running():
                f.close()
                return None
            time.sleep(0.1)


def bind(port: int, handler, auto: bool) -> Server:
    try:
        return Server(("127.0.0.1", port), handler)
    except OSError:
        if not auto:
            raise
        return Server(("127.0.0.1", 0), handler)


def announce(httpd, auto: bool) -> dict:
    """Write down where this engine is."""
    from ..background import here
    from ..frozen import version_line
    httpd.engine = {"url": f"http://127.0.0.1:{httpd.server_address[1]}", "pid": os.getpid(),
                    "data_dir": str(studio_dir().resolve()), "started_by": "command" if auto else "user",
                    "version": version_line(), "desktop": here()}
    _write_json(studio_dir() / "engine.json", httpd.engine)
    return httpd.engine


def retire(lock) -> None:
    """The record and the lock go when the engine ends."""
    (studio_dir() / "engine.json").unlink(missing_ok=True)
    lock.close()


def route(h, method: str, rest: list):
    from .jobs import busy
    from .api import VERSION
    info = {**getattr(h.server, "engine", {}), "api": VERSION, "windows": getattr(h.server, "windows", 0),
            "busy": [*getattr(h.server, "work", []), *busy(h)]}
    if rest == [] and method == "GET":
        if "text/event-stream" in (h.headers.get("Accept") or ""):
            return _window(h, info)
        return h._json(info)
    if rest == ["stop"] and method == "POST":
        if not h._body().get("force"):
            why = [*([f"{info['windows']} Studio window(s) use this engine"] if info["windows"] else []),
                   *([f"it is working on {', '.join(info['busy'])}"] if info["busy"] else []),
                   *(["the user started this Studio, not a command"] if info.get("started_by") == "user" else [])]
            if why:
                return h._json({"error": f"{'; '.join(why)}: stopping it also ends its chats and runs",
                                "in_use": True, **info}, 409)
        h._json({"stopping": True, **info})
        threading.Thread(target=h.server.shutdown, daemon=True).start()
        return None
    raise KeyError("no such API: engine/" + "/".join(rest))


def end_when_unused(server, grace: float = 30, first: float = 300, poll: float = 1) -> None:
    """For uiagent-studio.exe, which has no console to stop it with: end this engine once no Studio window has been open
    for `grace` seconds (a reloaded page reconnects sooner) and it works on nothing, or when no window came at all within
    `first` seconds. Commands find it gone and start an engine of their own (`ensure`)."""
    from types import SimpleNamespace
    from .jobs import busy
    started = last_used = time.time()
    seen = False
    while True:
        time.sleep(poll)
        now = time.time()
        with _LOCK:
            used = getattr(server, "windows", 0) > 0 or bool(getattr(server, "work", []))
        used = used or bool(busy(SimpleNamespace(server=server)))
        if used:
            seen, last_used = True, now
        elif now - last_used >= grace if seen else now - started >= first:
            server.shutdown()
            return


def _count(server, change: int) -> None:
    with _LOCK:
        server.windows = getattr(server, "windows", 0) + change


@contextlib.contextmanager
def working(server, what: str):
    """Around a run or a chat turn: the engine is `busy` with it, so stopping it asks first."""
    with _LOCK:
        server.work = [*getattr(server, "work", []), what]
    try:
        yield
    finally:
        with _LOCK:
            left = list(server.work)
            left.remove(what)
            server.work = left


def _window(h, info: dict) -> None:
    """A Studio page's stream: counted until the page goes away."""
    _count(h.server, 1)
    try:
        h._sse_start()
        h._sse({"type": "engine", **info})
        select.select([h.connection], [], [])       # the page sends nothing more: readable means closed
    finally:
        _count(h.server, -1)


# ------------------------------------------------------------------------------------------- the commands' side

def ask(url: str) -> Optional[dict]:
    """What the engine at this address says about itself; None when none answers there."""
    try:
        with build_opener(ProxyHandler({})).open(url + "/api/engine", timeout=5) as r:
            return {"url": url, **json.loads(r.read().decode())}
    except (OSError, ValueError):
        return None


def running() -> Optional[dict]:
    """The engine of this data folder, None when it isn't running."""
    rec = _read_json(studio_dir() / "engine.json", {})
    info = ask(rec["url"]) if rec.get("url") else None
    return info if info and info.get("data_dir") == str(studio_dir().resolve()) else None


def stop(info: dict, force: bool = False) -> None:
    """End that engine and wait until it is gone. ApiError 409 (its `error`: why) when something uses it and not `force`."""
    Client(info["url"]).post("/api/engine/stop", body={"force": force})
    end = time.time() + 15
    while ask(info["url"]):
        if time.time() > end:
            raise EngineError(f"the engine on {info['url']} (pid {info.get('pid')}) did not end")
        time.sleep(0.1)


def out_of_sight(info: dict) -> bool:
    """That engine is on a hidden desktop and this process isn't there: what it opens would not be seen here."""
    from ..background import USER_DESKTOP, here
    return (info.get("desktop") or USER_DESKTOP) not in (USER_DESKTOP, here())


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def on_hidden(info: dict) -> dict:
    """`info` when that engine is on the hidden desktop, else EngineError."""
    from ..background import USER_DESKTOP, name
    on = info.get("desktop") or USER_DESKTOP
    if on != name():
        raise EngineError(f"the Studio engine on {info['url']} runs on "
                          f"{'your desktop' if on == USER_DESKTOP else f'the desktop {on!r}'}, not in the background, "
                          "and there is one engine per data folder: stop it first (uiagent engine stop)")
    return info


def ensure(say: Callable[[str], None] = _say, background: bool = False) -> dict:
    """The running engine of this data folder, started without a window if there is none. `background`: the one on the
    hidden desktop; EngineError when it already runs on another."""
    info = running()
    if info:
        return on_hidden(info) if background else info
    log = studio_dir() / "engine.log"
    proc = _spawn(log, background)
    end = time.time() + START_TIMEOUT
    while time.time() < end:
        info = running()
        if info:
            if background:
                on_hidden(info)
            _wait_if_second(proc, info)
            say(f"started the Studio engine without a window on {info['url']} (uiagent engine stop ends it)")
            return info
        if proc.poll():                             # 0: another command's engine came first, wait for that one
            break
        time.sleep(0.1)
    tail = log.read_text(encoding="utf-8", errors="replace").strip()[-600:] if log.exists() else ""
    raise EngineError(f"the Studio engine did not start (log: {log}): {tail}")


def _wait_if_second(proc, info: dict) -> None:
    """Commands started together each start an engine, and one wins. Wait until ours has given up: else it could take
    over when the winner is stopped a moment later."""
    from ..background import parents
    ours = proc.pid in (info["pid"], parents().get(info["pid"]))       # a one-file build: its unpacker is the parent
    end = time.time() + 15
    while not ours and proc.poll() is None and time.time() < end:
        time.sleep(0.05)


def _spawn(log: Path, background: bool):
    """Start the engine so that it outlives this command and holds none of its pipes or folders."""
    from .. import background as B
    return B.detach(["studio", "--auto"], B.name() if background else B.here(), log=log, cwd=studio_dir())
