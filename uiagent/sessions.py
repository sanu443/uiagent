"""Named sessions: an attachment and its `[e12]` refs that last between commands (docs/terminal.md).

A session is a process (`uiagent session serve`) with one MCP `Server` in it, started by the first `ui_attach` on the
desktop its app is on. Commands send it a tool call and print the answer. It ends by itself when its app closes, when
no command came for `idle` minutes, or when its record is gone.

    attach(name, args, background, idle, ...)  `ui_attach` (or `ui_start`) in that session; starts its process when there is none
    call(name, tool, args) -> reply            the tool's MCP result: {content, isError, ended?, question?}
    ask(name, op, fields)                      any operation of `OPS` (`read`, `tree_changed`: the engine's reads)
    ensure(name, background, idle)             the session, started with no app when it isn't running
    kill(name)                                 end its process at once (a call that hangs); the app stays open
    record(name) / sessions()                  one / every session: {name, running, desktop, process, app_pid, window,
                                               ended: why}
    detach(name)                               end it; the app stays open
    serve(name, pipe, idle)                    the session's process

On disk, in `folder()`: <name>.json, the record, which outlives the process to say why it ended; <name>.log, the output
of that process.

Who may call: only this user on this PC. The process listens on a named pipe with a random name whose access list has
one entry, this user, and that refuses network clients. A command checks that the pipe belongs to the recorded process.
Messages are JSON, so a message can't run code by itself.
"""
from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import secrets
import threading
import time
from ctypes import wintypes as W
from multiprocessing import connection as C
from pathlib import Path
from typing import Callable, Optional

from . import background as B
from .runlog import OFF

IDLE = 120.0                # minutes without a command after which a session ends
TICK = 1.0                  # seconds between looks at the app while no command comes
START_TIMEOUT = 60          # a new install's first start is scanned by antivirus (docs/release.md, "Start time")

_adv = ctypes.WinDLL("advapi32", use_last_error=True)


class SessionError(RuntimeError):
    """There is no such session (any more), or it can't start."""


B.prototype(B.kernel32.CreateNamedPipeW, W.HANDLE, W.LPCWSTR, *[W.DWORD] * 6, ctypes.POINTER(B.SecurityAttributes))
B.prototype(B.kernel32.GetNamedPipeServerProcessId, W.BOOL, W.HANDLE, ctypes.POINTER(W.DWORD))
B.prototype(B.kernel32.LocalFree, ctypes.c_void_p, ctypes.c_void_p)
B.prototype(_adv.OpenProcessToken, W.BOOL, W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE))
B.prototype(_adv.GetTokenInformation, W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD))
B.prototype(_adv.ConvertSidToStringSidW, W.BOOL, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
B.prototype(_adv.ConvertStringSecurityDescriptorToSecurityDescriptorW, W.BOOL, W.LPCWSTR, W.DWORD,
         ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)


# ------------------------------------------------------------------ the pipe

def _ok(done):
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())


def user_sid() -> str:
    """The Windows id of the user this process runs as."""
    token, size, text = W.HANDLE(), W.DWORD(), ctypes.c_void_p()
    _ok(_adv.OpenProcessToken(B.kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)))      # TOKEN_QUERY
    try:
        buf = ctypes.create_string_buffer(256)                                             # TOKEN_USER
        _ok(_adv.GetTokenInformation(token, 1, buf, len(buf), ctypes.byref(size)))
    finally:
        B.kernel32.CloseHandle(token)
    _ok(_adv.ConvertSidToStringSidW(ctypes.c_void_p.from_buffer(buf), ctypes.byref(text)))
    sid = ctypes.wstring_at(text.value)
    B.kernel32.LocalFree(text)
    return sid


def address(pipe: str) -> str:
    return r"\\.\pipe\uiagent-" + pipe


class _Listener(C.PipeListener):
    """multiprocessing's pipe listener, for this user on this PC only (its own pipes are readable by everyone)."""

    def _new_handle(self, first=False):
        sd = ctypes.c_void_p()
        _ok(_adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(f"D:P(A;;GA;;;{user_sid()})", 1,
                                                                      ctypes.byref(sd), None))
        try:
            sa = B.SecurityAttributes(ctypes.sizeof(B.SecurityAttributes), sd, False)
            flags = 0x3 | 0x40000000 | (0x80000 if first else 0)    # DUPLEX | OVERLAPPED | FIRST_PIPE_INSTANCE
            mode = 0x4 | 0x2 | 0x8                                  # message type, message read, REJECT_REMOTE_CLIENTS
            h = B.kernel32.CreateNamedPipeW(self._address, flags, mode, 255, 8192, 8192, 0, ctypes.byref(sa))
            _ok(h and h != W.HANDLE(-1).value)
            return h
        finally:
            B.kernel32.LocalFree(sd)


def _server_pid(conn) -> int:
    pid = W.DWORD()
    B.kernel32.GetNamedPipeServerProcessId(conn.fileno(), ctypes.byref(pid))
    return pid.value


# ------------------------------------------------------------------ records

def folder() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "uiagent" / "sessions"


def _file(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][\w-]{0,63}", name):
        raise SessionError(f"a session name is letters, digits, - and _ (not {name!r})")
    return folder() / f"{name}.json"


def record(name: str) -> Optional[dict]:
    """What is known about the session: None when there is none, `running` False (and `ended`: why) when it ended."""
    from .studio.store import _read_json
    rec = _read_json(_file(name), None)
    if not isinstance(rec, dict) or "pid" not in rec:
        return None
    rec["running"] = not rec.get("ended") and B.running_since(rec["pid"]) == rec["since"]
    if not rec["running"]:
        rec.setdefault("ended", "its process is gone (ended from outside, or the PC restarted)")
    return rec


def sessions() -> list:
    return [r for r in (record(f.stem) for f in sorted(folder().glob("*.json"))) if r]


def how_to_attach(name: str) -> str:
    return "uiagent call ui_attach" + (f" --session {name}" if name != "default" else "")


def _live(name: str) -> dict:
    """The running session `name`, or SessionError saying why there is none."""
    rec = record(name)
    if rec and rec["running"]:
        return rec
    if rec:
        raise SessionError(f"session {name!r} ended: {rec['ended']}. Attach again: {how_to_attach(name)}")
    raise _unknown(name)


def _unknown(name: str) -> "SessionError":
    others = ", ".join(r["name"] for r in sessions() if r["running"])
    return SessionError(f"no session {name!r} (running: {others or 'none'}). Attach first: {how_to_attach(name)}")


# ------------------------------------------------------------------ the commands' side

def _caller() -> dict:
    """What a call takes from the command that makes it: its folder (relative paths) and its input policy cap. The
    engine relays for an HTTP client and passes that client's instead (`caller`)."""
    return {"cwd": os.getcwd(), "cap": os.environ.get("UIAGENT_MAX_POLICY", "")}


def _ask(rec: dict, msg: dict, timeout: Optional[float] = None, caller: Optional[dict] = None) -> dict:
    """The session's answer. It handles one message at a time, in order. TimeoutError after `timeout` seconds."""
    end = None if timeout is None else time.monotonic() + timeout
    try:
        conn = C.Client(address(rec["pipe"]), family="AF_PIPE")
        try:
            if _server_pid(conn) != rec["pid"]:
                raise SessionError(f"session {rec['name']!r} does not answer: its pipe belongs to another process")
            conn.send_bytes(json.dumps({**msg, **(caller or _caller())}).encode())
            while not conn.poll(0.5):
                if end is not None and time.monotonic() > end:
                    raise TimeoutError
                if not (record(rec["name"]) or {}).get("running") and not conn.poll(2):
                    raise EOFError                      # it ended just as this message came in; without those 2 s also
                                                        # one that ends with this answer: its record goes first (`serve`)
            return json.loads(conn.recv_bytes())
        finally:
            conn.close()
    except TimeoutError:
        raise
    except (EOFError, OSError):                         # it ended before it answered
        end = time.monotonic() + 3
        while (record(rec["name"]) or {}).get("running") and time.monotonic() < end:
            time.sleep(0.05)                            # it is just writing down why
        _live(rec["name"])
        raise SessionError(f"session {rec['name']!r} did not answer; try again, or end it: uiagent session detach "
                           f"{rec['name']}") from None


def call(name: str, tool: str, args: dict, background: bool = False, caller: Optional[dict] = None,
         timeout: Optional[float] = None) -> dict:
    """The MCP tool `tool` in the session `name`. `caller`: {cwd, cap} (default: this process's); `timeout`: seconds,
    else TimeoutError (the session goes on with the call: `kill` ends it)."""
    return ask(name, "call", {"tool": tool, "args": args}, background, caller, timeout)


def ask(name: str, op: str, fields: dict, background: bool = False, caller: Optional[dict] = None,
        timeout: Optional[float] = None) -> dict:
    """Any operation of the session's process (`OPS`) with its `fields`; `call` is the one for MCP tools."""
    rec = _live(name)
    if background and rec["desktop"] != B.name():
        raise SessionError(f"session {name!r} is not in the background but on "
                           f"{'your desktop' if rec['desktop'] == B.USER_DESKTOP else rec['desktop']}: detach it first, "
                           "or use another name with --session")
    return _ask(rec, {"op": op, **fields}, timeout, caller)


def attach(name: str, args: dict, background: bool = False, idle: float = IDLE, tool: str = "ui_attach",
           say: Callable[[str], None] = lambda text: None, caller: Optional[dict] = None,
           timeout: Optional[float] = None) -> dict:
    """`ui_attach` or `ui_start` with `args` in the session `name`, which is started when it isn't running."""
    rec = record(name)
    if not rec or not rec["running"]:
        rec = _start(name, B.name() if background else B.USER_DESKTOP, idle)
        new = True
    else:
        new = False
    out = call(name, tool, args, background, caller, timeout)
    if new and out.get("isError"):                      # the session is over already
        _drop_log(name)
    elif new:
        say(f"session {name!r} started{' in the background' if background else ''}; it ends when the app closes, after "
            f"{idle:g} minutes without a command, or with: uiagent session detach {name}")
    return out


def ensure(name: str, background: bool = False, idle: float = IDLE) -> dict:
    """The session `name`, started with no app when it isn't running (a read of the desktop's windows). Its record."""
    rec = record(name)
    return rec if rec and rec["running"] else _start(name, B.name() if background else B.USER_DESKTOP, idle)


def _start(name: str, desktop: str, idle: float) -> dict:
    _file(name).unlink(missing_ok=True)                 # one that ended
    folder().mkdir(parents=True, exist_ok=True)
    log = folder() / f"{name}.log"
    paths = {k: os.path.abspath(v) for k in ("UIAGENT_LOG", "UIAGENT_REDACT_FILE")     # it runs in another folder
             if (v := os.environ.get(k)) and v.strip().lower() not in OFF}
    proc = B.detach(["session", "serve", name, secrets.token_hex(16), str(idle)], desktop, log=log, cwd=folder(),
                    env=paths)
    end = time.monotonic() + START_TIMEOUT
    while time.monotonic() < end:
        over = proc.poll() is not None                  # asked first: a record written just before its end counts
        rec = record(name)
        if rec and rec["running"]:                      # also one that another command started at the same moment
            return rec
        if over:
            break
        time.sleep(0.05)
    tail = log.read_text(encoding="utf-8", errors="replace").strip()[-600:] if log.exists() else ""
    raise SessionError(f"the session did not start (log: {log}): {tail}")


def detach(name: str) -> dict:
    """End the session, also one in the middle of a call; its app stays open. Returns its record."""
    rec = record(name)
    if not rec:
        raise _unknown(name)
    if rec["running"]:
        try:
            _ask(rec, {"op": "end"}, timeout=10)
        except (TimeoutError, SessionError):
            pass
        end = time.monotonic() + 3
        while (running := (record(name) or {}).get("running")) and time.monotonic() < end:
            time.sleep(0.05)
        if running:
            B.kill(rec["pid"])
    _file(name).unlink(missing_ok=True)
    _drop_log(name)
    return rec


def kill(name: str, why: str = "killed") -> dict:
    """End the session's process at once, also in the middle of a call that hangs; its app stays open. Its record
    stays and says `why`. Returns the record as it was."""
    rec = record(name)
    if not rec:
        raise _unknown(name)
    if rec["running"]:
        from .jsonfile import write_json as _write_json
        B.kill(rec["pid"])
        keep = {k: v for k, v in rec.items() if k != "running"}
        _write_json(_file(name), {**keep, "ended": why})
    return rec


def _drop_log(name: str) -> None:
    end = time.monotonic() + 3
    while time.monotonic() < end:
        try:
            return (folder() / f"{name}.log").unlink(missing_ok=True)
        except OSError:                                 # its process is just ending
            time.sleep(0.05)


# ------------------------------------------------------------------ the session's process

class _App:
    """The attached app's process, to know when it is gone."""

    def __init__(self, pid: int):
        self.pid, self.since, self.process = pid, B.running_since(pid), B.process_name(pid)

    def gone(self) -> bool:
        if self.since is None:                          # an elevated app tells a normal process nothing
            return self.pid not in B.parents()
        return B.running_since(self.pid) != self.since


def _listen(listener, inbox: queue.Queue) -> None:
    """Accept for ever; each client is read by its own thread, so a silent one holds up nobody."""
    def read(conn):
        try:
            if conn.poll(10):
                return inbox.put((conn, json.loads(conn.recv_bytes())))
        except (EOFError, OSError, ValueError):
            pass
        conn.close()
    while True:
        try:
            conn = listener.accept()
        except OSError:                                 # closed: the session ended
            return
        threading.Thread(target=read, args=(conn,), daemon=True).start()


def serve(name: str, pipe: str, idle: float = IDLE, server=None) -> int:
    """Run the session until it ends. `server`: an MCP Server (tests pass a fake one)."""
    from .jsonfile import write_json as _write_json
    hidden = B.hidden()
    if hidden:
        B.track()                                       # apps started from here can be closed with `background close`
    if server is None:
        from .mcp_server import Server, default_log
        server = Server(log=default_log())
    file, inbox = _file(name), queue.Queue()
    listener = _Listener(address(pipe))
    rec = {"name": name, "pid": os.getpid(), "since": B.running_since(os.getpid()), "pipe": pipe, "desktop": B.here()}
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "x", encoding="utf-8") as f:    # fails when another command's session came first
            f.write(json.dumps(rec))
    except FileExistsError:
        listener.close()
        return 0

    def mine() -> bool:
        return (record(name) or {}).get("pipe") == pipe

    threading.Thread(target=_listen, args=(listener, inbox), daemon=True).start()
    app, used, why = None, time.monotonic(), None
    try:
        while why is None:
            try:
                conn, msg = inbox.get(timeout=TICK)
            except queue.Empty:
                if app and app.gone():
                    why = _closed(app)
                elif time.monotonic() - used > idle * 60:
                    why = f"no command for {idle:g} minutes"
                elif not mine():
                    return 0
                continue
            if msg.get("op") == "end":
                file.unlink(missing_ok=True)
                _answer(conn, {})
                return 0
            if msg.get("op") not in OPS:
                _answer(conn, {"isError": True, "content": [{"type": "text", "text": f"unknown operation {msg.get('op')!r}"}]})
                continue
            if app and app.gone():                      # closed between two commands
                why = _closed(app)
                reply = {"isError": True, "content": [], "ended": why}
            else:
                reply = OPS[msg["op"]](server, msg)
                pid = getattr(server.s, "pid", None)
                if pid is None and msg["op"] != "call":     # a read with no app (windows): nothing to watch yet
                    _answer(conn, reply)
                    used = time.monotonic()
                    continue
                if pid is None:                         # the first attach failed: nothing to keep
                    file.unlink(missing_ok=True)
                    _answer(conn, reply)
                    return 0
                if not app or app.pid != pid:
                    app = _App(pid)
                if msg.get("tool") in ("ui_attach", "ui_start") and not reply["isError"]:
                    rec.update(app_pid=pid, process=app.process, window=_window(reply))
                    if mine():
                        _write_json(file, rec)
                if hidden:
                    B.save()
                if app.gone():
                    why = reply["ended"] = _closed(app)
            if why and mine():
                _write_json(file, {**rec, "ended": why})
            _answer(conn, reply)
            used = time.monotonic()
        if mine():
            _write_json(file, {**rec, "ended": why})
        return 0
    finally:
        listener.close()


def _closed(app: _App) -> str:
    return f"its app was closed ({app.process or 'process'}, pid {app.pid})"


def _window(reply: dict) -> str:
    try:
        return json.loads(reply["content"][0]["text"]).get("window") or ""
    except (ValueError, LookupError, AttributeError):
        return ""


def _answer(conn, reply: dict) -> None:
    try:
        conn.send_bytes(json.dumps(reply).encode())
    except OSError:                                     # the command was stopped meanwhile
        pass
    conn.close()


def _cap(caller: str) -> str:
    """The lower of the two caps: this process's and the one of the command that calls."""
    from .actions import lower_cap
    return lower_cap(os.environ.get("UIAGENT_MAX_POLICY", ""), caller)


def _tool(server, msg: dict) -> dict:
    """The tool call's MCP result, run in the caller's folder and under its policy cap."""
    home, own = os.getcwd(), os.environ.get("UIAGENT_MAX_POLICY")
    try:
        os.environ["UIAGENT_MAX_POLICY"] = _cap(msg.get("cap") or "")
        if os.path.isdir(msg["cwd"]):
            os.chdir(msg["cwd"])
        reply = server._tool(msg["tool"], msg["args"])
        asked = (reply.get("_meta") or {}).get("question")      # the argument that answers it, as this command's option
        return {**reply, "question": "--" + asked.replace("_", "-")} if asked else reply
    finally:
        os.chdir(home)                                  # don't keep the caller's folder in use
        if own is None:
            os.environ.pop("UIAGENT_MAX_POLICY", None)
        else:
            os.environ["UIAGENT_MAX_POLICY"] = own


def _read(server, msg: dict) -> dict:
    """A reading command's answer (`reads.read`) as JSON text: msg {what, args}. Read-only, so no folder or cap."""
    from . import reads
    return _data(lambda: reads.read(server.s, msg.get("what", ""), msg.get("args") or {}))


def _tree_changed(server, msg: dict) -> dict:
    """One read of the watch on the tree (`reads.tree_if_changed`): msg {seen: digest of the last tree sent}."""
    from . import reads
    return _data(lambda: reads.tree_if_changed(server.s, msg.get("seen") or ""))


def _data(get) -> dict:
    """`get()` as an MCP-like reply; its error as text, with `unreadable` for a moment in which the tree can't be read."""
    import comtypes
    try:
        value = get()
    except (LookupError, ValueError, comtypes.COMError, OSError) as e:
        text = str(e) if _says_it_all(e) else f"{type(e).__name__}: {e}"
        return {"isError": True, "content": [{"type": "text", "text": text.strip("'\"")}],
                **({"unreadable": True} if _unreadable(e) else {})}
    return {"isError": False, "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}


def _unreadable(e: Exception) -> bool:
    """A moment in which the tree can't be read: UIA's COMError, an OSError (also NotAnswering, a TimeoutError), a NULL
    element (ValueError)."""
    import comtypes
    return isinstance(e, (comtypes.COMError, OSError)) or type(e) is ValueError and "NULL" in str(e)


def _says_it_all(e: Exception) -> bool:
    """An error whose message is the answer, without its type: a lookup or a value refused, a timeout (NotAnswering
    says what happened); not a COM error, another OSError or a NULL element, whose type tells what broke."""
    import comtypes
    if isinstance(e, comtypes.COMError) or not isinstance(e, (LookupError, ValueError, TimeoutError)):
        return False
    return not _unreadable(e) or isinstance(e, TimeoutError)


# What a session's process does with a message, by its `op` ("end" is the loop's own). Each takes the MCP `Server` and the
# message (with the caller's `cwd` and `cap`) and returns a reply {content, isError, ...}. A new operation is a row here
# and a function beside `_tool`. `read` and `tree_changed`: the engine's read routes (studio/reads.py).
OPS = {"call": _tool, "read": _read, "tree_changed": _tree_changed}
