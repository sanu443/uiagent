"""Long operations: work the engine holds, not the request that started it (http-api ticket 06, docs/api.md "Long
operations").

    GET  /api/operations                     the operations this engine holds, newest first
    GET  /api/operations/<oid>               one: {id, kind, title, app, state, result, events, started, ended}
    GET  /api/operations/<oid>/events?after=N   text/event-stream: every event after the N-th (also the header
                                             Last-Event-ID), each frame with `id: <n>`, then live until it ends
    POST /api/operations/<oid>/cancel        {cancelled}: true when it was running; it ends `cancelled`

An `Operation` is a buffer of events numbered from 1, a `state` (running, then done | failed | cancelled) and a
`result`. Any number of readers `follow` it from any point; a reader that goes away stops reading, the work goes on.
Only `cancel` stops it: it sets `cancelled` (the work checks it between steps) and calls the hooks the work gave
(`on_cancel`: kill a process, deny an Approval). `Operations` keeps them: running ones always, ended ones for KEEP_SECONDS
(at most KEEP of them). Instances: Script runs (`kind` run), Python Script runs (python), runs of a Script file
(file, studio/runfiles.py), chat turns (turn, studio/turns.py). Jobs (studio/jobs.py) keep their own registry and
routes in the same shape. `start` runs a work function on a thread inside `engine.working`.
"""
from __future__ import annotations

import secrets
import threading
import time
import traceback
from typing import Callable, Iterator, Optional

STATES = ("running", "done", "failed", "cancelled")
KEEP_SECONDS = 1800             # an ended operation and its events stay this long (30 min) ...
KEEP = 200                      # ... and at most this many ended ones


class Operation:
    def __init__(self, kind: str, title: str = "", app: Optional[str] = None):
        self.id = "o" + secrets.token_hex(6)
        self.kind, self.title, self.app = kind, title, app
        self.events: list = []
        self.state = "running"
        self.result: Optional[dict] = None
        self.cancelled = False
        self.started, self.ended_at = time.time(), None
        self._hooks: list = []
        self._cond = threading.Condition()

    @property
    def running(self) -> bool:
        return self.state == "running"

    def emit(self, ev: dict) -> int:
        """Add an event; its number (its SSE `id`)."""
        with self._cond:
            self.events.append(ev)
            self._cond.notify_all()
            return len(self.events)

    def end(self, state: str, result: Optional[dict] = None) -> None:
        """The final state, once; the readers get the rest of the events and stop."""
        assert state in STATES[1:], state
        with self._cond:
            if self.state != "running":
                return
            self.state, self.result, self.ended_at = state, result, time.time()
            self._cond.notify_all()

    def on_cancel(self, hook: Callable[[], None]) -> None:
        with self._cond:
            self._hooks.append(hook)

    def cancel(self) -> bool:
        """Ask the work to stop; False when it had ended already."""
        with self._cond:
            if self.state != "running" or self.cancelled:
                return self.state == "running"
            self.cancelled = True
            hooks = list(self._hooks)
        for hook in hooks:
            try:
                hook()
            except Exception:  # noqa: BLE001 - a hook that fails must not keep the others from running
                traceback.print_exc()
        return True

    def follow(self, after: int = 0) -> Iterator[dict]:
        """Every event after the `after`-th, waiting for the next, until the operation has ended."""
        i = max(0, after)
        while True:
            with self._cond:
                while i >= len(self.events) and self.state == "running":
                    self._cond.wait(1)
                if i >= len(self.events):
                    return
                ev = self.events[i]
            i += 1
            yield ev

    def view(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "app": self.app, "state": self.state,
                "cancelled": self.cancelled, "result": self.result, "events": len(self.events),
                "started": _when(self.started), "ended": _when(self.ended_at)}


def _when(t) -> Optional[str]:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else None


class Operations:
    def __init__(self):
        self._items: dict = {}
        self._lock = threading.Lock()

    def add(self, op: Operation) -> Operation:
        with self._lock:
            self._items[op.id] = op
            self._prune()
        return op

    def _prune(self) -> None:
        now = time.time()
        ended = [o for o in self._items.values() if not o.running]
        for o in ended:
            if now - o.ended_at > KEEP_SECONDS:
                del self._items[o.id]
        ended = [o for o in self._items.values() if not o.running]
        for o in ended[:-KEEP] if len(ended) > KEEP else []:
            del self._items[o.id]

    def get(self, oid: str) -> Operation:
        with self._lock:
            self._prune()
            op = self._items.get(oid)
        if op is None:
            raise KeyError(f"no operation {oid!r} (an ended one is kept {KEEP_SECONDS // 60} minutes)")
        return op

    def list(self) -> list:
        with self._lock:
            self._prune()
            return list(reversed(self._items.values()))


OPERATIONS = Operations()


def registry(server) -> Operations:
    """The server's registry (tests give each server its own), else the module's."""
    ops = getattr(server, "operations", None)
    if ops is None:
        try:
            ops = server.operations = Operations()
        except AttributeError:
            ops = OPERATIONS
    return ops


def start(server, op: Operation, work: Callable[[Operation], Optional[dict]], what: str) -> Operation:
    """Register `op` and run `work(op)` on a thread, inside `engine.working(server, what)`. What `work` returns is the
    result; the state is `cancelled` when it was cancelled, else `done`; an exception ends it `failed`. `work` may end
    `op` itself."""
    from . import engine as E
    registry(server).add(op)

    def body():
        with E.working(server, what):
            try:
                result = work(op)
            except Exception as e:  # noqa: BLE001 - the operation says it; the details go to engine.log
                traceback.print_exc()
                op.end("failed", {"error": f"{type(e).__name__}: {e}"})
                return
            op.end("cancelled" if op.cancelled else "done", result)
    threading.Thread(target=body, daemon=True, name=f"operation {op.kind} {op.id}").start()
    return op


# ------------------------------------------------------------------------------------------------ HTTP

def after(h, q: dict) -> int:
    """Where a reader starts: `?after=N`, else the header Last-Event-ID, else 0 (from the start)."""
    raw = q.get("after") or h.headers.get("Last-Event-ID") or "0"
    try:
        return max(0, int(raw))
    except ValueError:
        raise ValueError(f"after must be an event number, not {raw!r}") from None


def stream(h, events: Iterator[dict], first: int = 1, started: bool = False) -> None:
    """Write `events` as a text/event-stream, numbered from `first` (`id:` lines). Stops when the reader goes away."""
    if not started:
        h._sse_start()
    n = first
    for ev in events:
        if not h._sse(ev, n):
            return
        n += 1


def route(h, method: str, rest: list, q: dict) -> None:
    ops = registry(h.server)
    if not rest and method == "GET":
        return h._json({"operations": [o.view() for o in ops.list()]})
    if not rest:
        raise KeyError("no such API: /api/operations")
    op = ops.get(rest[0])
    sub = rest[1:]
    if not sub and method == "GET":
        return h._json(op.view())
    if sub == ["events"] and method == "GET":
        n = after(h, q)
        return stream(h, op.follow(n), n + 1)
    if sub == ["cancel"] and method == "POST":
        return h._json({"cancelled": op.cancel(), "operation": op.view()})
    raise KeyError("no such API: /api/operations/" + "/".join(rest))
