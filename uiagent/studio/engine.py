"""The engine: Studio's server as a process. One per data folder (`studio_dir()`), found or started by the commands.

On disk, in the data folder:
  engine.lock   locked by the engine for as long as it lives (Windows frees it when the process dies), so two
                commands started together, or a command and Studio, never serve the same folder twice
  engine.json   {url, pid, data_dir, started_by, version}: where it is; may be stale, so `running` asks the address
  engine.log    the output of the last engine that a command started

Commands use `ensure()` (through studio/client.py). `uiagent studio --auto` is the process it starts: no window, and a
free port when the usual one is taken.

Routes (`route`, called by server.py):
  GET  /api/engine            the record plus `windows`: how many Studio pages are open. As an EventSource it stays
                              open; the page holds one (app.js), and that is how its window is counted
  POST /api/engine/stop       {force?} -> 409 while a Studio window is open or when the user started this engine, until
                              force; else the engine ends
"""
from __future__ import annotations

import json
import os
import select
import socket
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.request import ProxyHandler, build_opener

from .client import EngineError
from .store import _read_json, _write_json, studio_dir

PORT = 8770
START_TIMEOUT = 60          # the one-file exe unpacks itself first
_WINDOWS_LOCK = threading.Lock()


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
    from ..frozen import version_line
    httpd.engine = {"url": f"http://127.0.0.1:{httpd.server_address[1]}", "pid": os.getpid(),
                    "data_dir": str(studio_dir().resolve()), "started_by": "command" if auto else "user",
                    "version": version_line()}
    _write_json(studio_dir() / "engine.json", httpd.engine)
    return httpd.engine


def retire(lock) -> None:
    """The record and the lock go when the engine ends."""
    (studio_dir() / "engine.json").unlink(missing_ok=True)
    lock.close()


def route(h, method: str, rest: list):
    info = {**getattr(h.server, "engine", {}), "windows": getattr(h.server, "windows", 0)}
    if rest == [] and method == "GET":
        if "text/event-stream" in (h.headers.get("Accept") or ""):
            return _window(h, info)
        return h._json(info)
    if rest == ["stop"] and method == "POST":
        if not h._body().get("force"):
            why = (f"{info['windows']} Studio window(s) use this engine" if info["windows"] else
                   "the user started this Studio, not a command" if info.get("started_by") == "user" else "")
            if why:
                return h._json({"error": f"{why}: stopping it also ends their chats and runs", **info}, 409)
        h._json({"stopping": True, **info})
        threading.Thread(target=h.server.shutdown, daemon=True).start()
        return None
    raise KeyError("no such API: engine/" + "/".join(rest))


def _count(server, change: int) -> None:
    with _WINDOWS_LOCK:
        server.windows = getattr(server, "windows", 0) + change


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


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def ensure(say: Callable[[str], None] = _say) -> dict:
    """The running engine of this data folder, started without a window if there is none."""
    info = running()
    if info:
        return info
    log = studio_dir() / "engine.log"
    proc = _spawn(log)
    end = time.time() + START_TIMEOUT
    while time.time() < end:
        info = running()
        if info:
            say(f"started the Studio engine without a window on {info['url']} (uiagent engine stop ends it)")
            return info
        if proc.poll():                             # 0: another command's engine came first, wait for that one
            break
        time.sleep(0.1)
    tail = log.read_text(encoding="utf-8", errors="replace").strip()[-600:] if log.exists() else ""
    raise EngineError(f"the Studio engine did not start (log: {log}): {tail}")


def _spawn(log: Path) -> subprocess.Popen:
    """Start the engine so that it outlives this command and holds none of its pipes or folders."""
    from ..frozen import FROZEN, self_command
    env = dict(os.environ)
    for k in ("UIAGENT_STUDIO_DIR", "UIAGENT_DOCS_ROOT", "UIAGENT_MODEL_DIR", "UIAGENT_WORKSPACE"):
        if env.get(k):
            env[k] = os.path.abspath(env[k])        # it runs in another working folder
    if FROZEN:
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # unpack its own files: this command's are deleted when it ends
    else:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).resolve().parents[2]),
                                                          env.get("PYTHONPATH")]))
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    with open(log, "wb") as out:
        def start(extra: int):
            return subprocess.Popen(self_command("studio", "--auto"), cwd=studio_dir(), env=env, stdout=out, stderr=out,
                                    stdin=subprocess.DEVNULL, creationflags=flags | extra)
        try:                                        # a caller that kills its whole job must not take the engine along
            return start(subprocess.CREATE_BREAKAWAY_FROM_JOB)
        except PermissionError:                     # the job forbids leaving it
            return start(0)
