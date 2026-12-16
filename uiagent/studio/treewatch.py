"""The tree watch through the engine: `POST /api/read/tree/watch` (studio/reads.py routes it; users: AGENT_MANUAL.md
"Reads and the tree"). What `uiagent tree --watch` prints, as a long operation (studio/operations.py, kind `watch`).

The engine asks the app's warm read session (uiagent/sessions.py, op `tree_changed`) for the tree every `interval`
seconds; the session answers with the whole tree only when it differs from the last one sent (a digest), so an app that
doesn't change costs one small message per read. Each change is a `tree` event (the `tree` command's line plus `type`);
the end is a `done` event {reason: closed | time | cancelled | ended, trees, reads, unreadable[, why]}, also the
operation's `result`. A moment in which the tree can't be read (a window opening, an app that doesn't answer) is counted
as `unreadable` and the watch goes on; it ends when the app's process ends, not on one empty read.
"""
from __future__ import annotations

import json
import time

from .. import sessions as S
from . import operations as OP
from . import relay as R
from . import reads as RD

INTERVAL = 0.2                  # seconds between two reads (body `interval`)


def _seconds(b: dict, key: str, default):
    x = b.get(key, default)
    if x is None:
        return None
    if not isinstance(x, (int, float)) or not 0 <= x < 1e9 or (key == "seconds" and x == 0):
        raise ValueError(f"{key} is seconds, a number {'more than' if key == 'seconds' else 'of at least'} 0 (not {x!r})")
    return float(x)


def start(h, b: dict):
    seconds, interval, timeout = _seconds(b, "seconds", None), _seconds(b, "interval", INTERVAL), R.timeout_of(b)
    try:
        name = RD.session_for(b, "tree")
    except RD.NotOpened as e:
        return h._json({"ok": False, "error": str(e)})
    rec = S.record(name) or {}
    op = OP.Operation("watch", f"the tree of {rec.get('process') or name} (pid {rec.get('app_pid')})")
    OP.start(h.server, op, lambda op: watch(op, name, seconds, interval, timeout), f"a watch of {name}")
    return h._started(op, b, session=name)


def watch(op, name: str, seconds, interval: float, timeout) -> dict:
    """Read until the app closes, the time is up or the operation is cancelled; emit a `tree` event per change."""
    end = None if seconds is None else time.monotonic() + seconds
    seen, n, trees, unreadable, reason, why = "", 0, 0, 0, "", ""
    while not op.cancelled:
        n += 1
        try:
            reply = S.ask(name, "tree_changed", {"seen": seen}, timeout=timeout)
        except TimeoutError:                            # the session is stuck in a read: it is killed by hand
            reply = {"isError": True, "unreadable": True, "content": []}
        except S.SessionError as e:                     # it ended between two reads: its record says why
            why = (S.record(name) or {}).get("ended") or str(e)
            reason = "closed" if why.startswith("its app was closed") else "ended"
            break
        if reply.get("ended"):
            reason = "closed" if reply["ended"].startswith("its app was closed") else "ended"
            why = reply["ended"]
            break
        if reply.get("isError"):
            unreadable += 1
        else:
            got = json.loads(reply["content"][0]["text"])
            if got["changed"]:
                op.emit({"type": "tree", **got["tree"]})
                seen, trees = got["digest"], trees + 1
        left = None if end is None else end - time.monotonic()
        if left is not None and left <= 0:
            reason = "time"
            break
        pause = time.monotonic() + (interval if left is None else min(interval, left))
        while time.monotonic() < pause and not op.cancelled:
            time.sleep(min(0.05, max(0.0, pause - time.monotonic())))
    result = {"reason": reason or "cancelled", "trees": trees, "reads": n, "unreadable": unreadable,
              **({"why": why} if why and reason != "closed" else {})}
    op.end("cancelled" if op.cancelled else "done", result, last={"type": "done", **result})   # one step: see Operation.end
    return result
