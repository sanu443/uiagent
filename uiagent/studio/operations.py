"""Long operations: work the engine holds, not the request that started it (http-api ticket 06, docs/api.md "Long
operations").

    GET  /api/operations                     the operations this engine holds, newest first
    GET  /api/operations/<oid>               one: {id, kind, title, app, state, result, events, started, ended}
    GET  /api/operations/<oid>/events?after=N   text/event-stream: every event after the N-th (also the header
                                             Last-Event-ID), each frame with `id: <n>`, then live until it ends
    POST /api/operations/<oid>/cancel        {cancelled}: true when it was running; it ends `cancelled`

An `Operation` is a buffer of events numbered from 1, a `state` (running, then done | failed | cancelled) and a
`result`. Any number of readers `follow` it from any point; a reader that goes away stops reading, the work goes on.
The buffer keeps the last MAX_EVENTS events and at most MAX_BYTES of them (as JSON; the newest is always kept): older
ones are dropped (`dropped`), their numbers stay. A reader from before the kept ones gets one `gap` event first,
numbered as the last dropped one: `{type: gap, missed, first}` (`first`: the number of the oldest kept event).
Only `cancel` stops it: it sets `cancelled` (the work checks it between steps) and calls the hooks the work gave
(`on_cancel`: kill a process, deny an Approval). `Operations` keeps them: running ones always, ended ones for KEEP_SECONDS
(at most KEEP of them, and at most KEEP_BYTES of
events in all: the oldest ended ones go first). Instances: Script runs (`kind` run), Python Script runs (python), runs of a Script file
(file, studio/runfiles.py), chat turns (turn, studio/turns.py). Jobs (studio/jobs.py) keep their own registry and
routes in the same shape. `start` runs a work function on a thread inside `engine.working`.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import traceback
from typing import Callable, Iterator, Optional

STATES = ("running", "done", "failed", "cancelled")
KEEP_SECONDS = 1800             # an ended operation and its events stay this long (30 min) ...
KEEP = 200                      # ... and at most this many ended ones
KEEP_BYTES = 200_000_000        # ... holding at most this much of events (JSON) in all (running ones always stay)
MAX_EVENTS = 10_000             # an operation keeps its last this many events ...
MAX_BYTES = 20_000_000          # ... and at most this much of them (JSON): a tree watch's `tree` events are whole trees


class Operation:
    def __init__(self, kind: str, title: str = "", app: Optional[str] = None):
        self.id = "o" + secrets.token_hex(6)
        self.kind, self.title, self.app = kind, title, app
        self.events: list = []          # the kept events: numbers dropped + 1 ..
        self.dropped = 0                # events dropped from the front (MAX_EVENTS, MAX_BYTES)
        self.size = 0                   # the kept events' size (JSON)
        self._sizes: list = []
        self.state = "running"
        self.result: Optional[dict] = None
        self.cancelled = False
        self.started, self.ended_at = time.time(), None
        self._hooks: list = []
        self._cond = threading.Condition()
        self.pid: Optional[int] = None          # the app process it works on, when known (background close asks first)
        self.key: Optional[tuple] = None        # what it runs ((kind, app, script)): a second one is refused meanwhile
        self.request_id: Optional[str] = None   # the caller's id for the request that started it (sent again: this one)

    @property
    def running(self) -> bool:
        return self.state == "running"

    def emit(self, ev: dict) -> int:
        """Add an event; its number (its SSE `id`)."""
        with self._cond:
            self._add(ev)
            self._cond.notify_all()
            return self.dropped + len(self.events)

    def _add(self, ev: dict) -> None:
        """Keep `ev`; drop the oldest events beyond MAX_EVENTS or MAX_BYTES (never the newest). Under the lock."""
        n = len(json.dumps(ev, ensure_ascii=False, default=str))
        self.events.append(ev)
        self._sizes.append(n)
        self.size += n
        k = 0
        while len(self.events) - k > 1 and (len(self.events) - k > MAX_EVENTS or self.size > MAX_BYTES):
            self.size -= self._sizes[k]
            k += 1
        if k:
            del self.events[:k]
            del self._sizes[:k]
            self.dropped += k

    def end(self, state: str, result: Optional[dict] = None, last: Optional[dict] = None) -> None:
        """The final state, once; the readers get the rest of the events and stop. `last`, a closing event, is added in
        the same step: a reader that gets it finds the operation ended (no longer `running`)."""
        assert state in STATES[1:], state
        with self._cond:
            if self.state != "running":
                return
            self.state, self.result, self.ended_at = state, result, time.time()
            if last is not None:
                self._add(last)
            self._cond.notify_all()

    def on_cancel(self, hook: Callable[[], None]) -> None:
        """Call `hook` on cancel; at once when the operation was cancelled already (before the work could give it)."""
        with self._cond:
            if not self.cancelled:
                self._hooks.append(hook)
                return
        _call([hook])

    def cancel(self) -> bool:
        """Ask the work to stop; False when it had ended already."""
        with self._cond:
            if self.state != "running" or self.cancelled:
                return self.state == "running"
            self.cancelled = True
            hooks = list(self._hooks)
        _call(hooks)
        return True

    def numbered(self, after: int = 0) -> Iterator[tuple]:
        """(number, event) for every event after the `after`-th, waiting for the next, until the operation has ended.
        Events dropped meanwhile (MAX_EVENTS, MAX_BYTES) come as one `gap` event, numbered as the last dropped one."""
        i = max(0, after)
        while True:
            with self._cond:
                while i >= self.dropped + len(self.events) and self.state == "running":
                    self._cond.wait(1)
                if i < self.dropped:
                    n, ev = self.dropped, {"type": "gap", "missed": self.dropped - i, "first": self.dropped + 1}
                elif i >= self.dropped + len(self.events):
                    return
                else:
                    n, ev = i + 1, self.events[i - self.dropped]
            i = n
            yield n, ev

    def so_far(self, after: int = 0) -> dict:
        """The events after the `after`-th that are there now, without waiting: {state, events: [{id, event}], next (the
        number to pass as `after` next time)}; a `gap` first as in `numbered`. The number is beside the event, never in
        it: a chat's `script` event has an `id` of its own."""
        with self._cond:
            i, out = max(0, after), []
            if i < self.dropped:
                out.append({"id": self.dropped, "event": {"type": "gap", "missed": self.dropped - i, "first": self.dropped + 1}})
                i = self.dropped
            out += [{"id": n, "event": ev} for n, ev in enumerate(self.events[i - self.dropped:], i + 1)]
            return {"state": self.state, "events": out, "next": self.dropped + len(self.events)}

    def follow(self, after: int = 0) -> Iterator[dict]:
        """`numbered` without the numbers."""
        return (ev for _, ev in self.numbered(after))

    def view(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "app": self.app, "state": self.state,
                "cancelled": self.cancelled, "result": self.result,
                "events": self.dropped + len(self.events), "dropped": self.dropped,
                "last": self.events[-1] if self.events else None, "pid": self.pid, "request_id": self.request_id,
                "started": _when(self.started), "ended": _when(self.ended_at)}


def _call(hooks: list) -> None:
    for hook in hooks:
        try:
            hook()
        except Exception:  # noqa: BLE001 - a hook that fails must not keep the others from running
            traceback.print_exc()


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
        ended = [o for o in self._items.values() if not o.running]
        total = sum(o.size for o in ended)
        for o in ended:
            if total <= KEEP_BYTES:
                break
            total -= o.size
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

    def running_with(self, key: tuple) -> Optional[Operation]:
        """The running operation that runs `key` (a Script of an app), if any."""
        return next((o for o in self.list() if o.running and o.key == key), None)

    def requested(self, kind: str, request_id) -> Optional[Operation]:
        """The operation of `kind` that a request with this `request_id` started, running or kept after its end."""
        if not request_id:
            return None
        return next((o for o in self.list() if o.kind == kind and o.request_id == request_id), None)


OPERATIONS = Operations()
_REGISTRY = threading.Lock()


def registry(server) -> Operations:
    """The server's registry (tests give each server its own), else the module's. Made once, under a lock: two first
    requests get the same one."""
    ops = getattr(server, "operations", None)
    if ops is not None:
        return ops
    with _REGISTRY:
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


def stream_op(h, op: Operation, after: int = 0, started: bool = False) -> None:
    """Write `op`'s events after the `after`-th as a text/event-stream, each with its own number (`Operation.numbered`:
    a `gap` for dropped ones). Stops when the reader goes away."""
    if not started:
        h._sse_start()
    for n, ev in op.numbered(after):
        if not h._sse(ev, n):
            return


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
        if q.get("follow") == "0":                  # the events so far, as JSON, at once (a shell that polls)
            return h._json(op.so_far(after(h, q)))
        return stream_op(h, op, after(h, q))
    if sub == ["cancel"] and method == "POST":
        return h._json({"cancelled": op.cancel(), "operation": op.view()})
    raise KeyError("no such API: /api/operations/" + "/".join(rest))
