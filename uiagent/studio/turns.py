"""A chat turn that belongs to the engine, not to the request that started it (exe-blackbox-tests ticket 08).

The server (`server.Handler._chat`) starts each turn in its own thread with a `Turn`: every event of the answer goes
into the turn's buffer (`emit`), and any number of readers follow it from the start (`follow`): the request that sent
the message, `GET .../chat/events` (`uiagent chat wait`), a reader that came back. A reader that goes away stops
reading; the turn goes on. Only `POST .../chat/cancel` (`chat cancel`, the page's Stop) stops it.

How a turn ended is stored on its assistant message as `ended` (chats.py), and sent as `ended` of the last event,
`done`:

    answered      the agent finished its answer
    approval      the agent waits for an Approval: the turn still runs (event `approval`, `answering` true) until the
                  user answers or the wait runs out; a stored `approval` is a turn that ended with a request open
    failed        an error ended it (event `error`)
    cancelled     the user stopped it
    interrupted   the engine stopped in the middle of it (the message has no `ended`: `ending`)

`replay(chat)`: the events of a chat's last turn rebuilt from disk, for a reader when the engine no longer holds the
turn (it was restarted). `Busy`: a second message to a chat that is still answering.
"""
from __future__ import annotations

import threading
from typing import Iterator, Optional

ENDINGS = ("answered", "approval", "failed", "cancelled", "interrupted")


class Busy(RuntimeError):
    """A chat that is still answering gets no second message."""


class Turn:
    def __init__(self, app_id: str, chat_id: str):
        self.app_id, self.chat_id = app_id, chat_id
        self.events: list = []
        self.ended: Optional[str] = None
        self.cancelled = False
        self.lock = threading.RLock()          # the turn's message is changed by the turn and the approval watcher
        self._cond = threading.Condition()

    @property
    def running(self) -> bool:
        return self.ended is None

    def emit(self, ev: dict) -> bool:
        with self._cond:
            self.events.append(ev)
            self._cond.notify_all()
        return True

    def end(self, ended: str, stats: dict) -> None:
        with self._cond:
            self.ended = ended
            self.events.append({"type": "done", "stats": stats, "ended": ended})
            self._cond.notify_all()

    def follow(self, start: int = 0) -> Iterator[dict]:
        """Every event from `start`, waiting for the next until `done`."""
        i = start
        while True:
            with self._cond:
                while i >= len(self.events):
                    self._cond.wait(1)
                ev = self.events[i]
            i += 1
            yield ev
            if ev.get("type") == "done":
                return


def ending(m: Optional[dict]) -> Optional[str]:
    """How the turn of this assistant message ended (None: no turn yet)."""
    if not m or m.get("role") != "assistant":
        return None
    return m.get("ended") or "interrupted"


def last_turn(chat: dict) -> Optional[dict]:
    msgs = chat.get("messages") or []
    return msgs[-1] if msgs and msgs[-1].get("role") == "assistant" else None


def replay(chat: dict, pending: list) -> list:
    """The events a reader gets of the chat's last turn when no turn is held: its text, tools, errors, Script draft,
    the Approval requests still open (`pending`), and `done` with how it ended."""
    m = last_turn(chat)
    if m is None:
        return [{"type": "done", "stats": {}, "ended": None}]
    out = []
    for p in m.get("parts") or []:
        if p["t"] == "text":
            out.append({"type": "text", "text": p["text"]})
        elif p["t"] == "tool":
            out.append({"type": "tool", **{k: v for k, v in p.items() if k != "t"}})
        elif p["t"] == "error":
            out.append({"type": "error", "text": p["text"]})
    if m.get("script"):
        out.append({"type": "script", **m["script"], "created": False})
    out += [{"type": "approval", "request": r} for r in pending]
    out.append({"type": "done", "stats": m.get("stats") or {}, "ended": ending(m)})
    return out

