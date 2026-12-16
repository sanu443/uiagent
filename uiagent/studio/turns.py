"""A chat turn that belongs to the engine, not to the request that started it (exe-blackbox-tests ticket 08).

The server (`server.Handler._chat`) starts each turn in its own thread with a `Turn`, a long operation
(studio/operations.py): every event of the answer goes into the turn's buffer (`emit`), and any number of readers
follow it from any point (`follow`): the request that sent the message, `GET .../chat/events` (`uiagent chat wait`),
`GET /api/operations/<id>/events`, a reader that came back. A reader that goes away stops reading; the turn goes on.
Only cancel stops it: `POST .../chat/cancel` (`chat cancel`, the page's Stop) or `POST /api/operations/<id>/cancel`.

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
from typing import Optional

from . import operations as OP

ENDINGS = ("answered", "approval", "failed", "cancelled", "interrupted")


class Busy(RuntimeError):
    """A chat that is still answering gets no second message."""


class Turn(OP.Operation):
    """A chat turn as a long operation (studio/operations.py, `kind` turn): its events, readers from any point, cancel
    (the hooks the server adds stop the CLI conversation and deny a waiting Approval). Its state: `done` when it
    answered or waits for an Approval, `failed`, `cancelled`; the result `{ended, stats, script, script_error, text}`:
    the Script the answer saved (`{id, title, revision, created}`) or null, why a Script in it was not saved, and the
    answer's text, so a client that polls needs no stream."""
    STATE = {"answered": "done", "approval": "done", "failed": "failed", "cancelled": "cancelled",
             "interrupted": "failed"}

    def __init__(self, app_id: str, chat_id: str):
        super().__init__("turn", f"chat {chat_id}", app_id)
        self.app_id, self.chat_id = app_id, chat_id
        self.ended: Optional[str] = None
        self.script: Optional[dict] = None
        self.script_error: Optional[str] = None
        self.text: list = []
        self.lock = threading.RLock()          # the turn's message is changed by the turn and the approval watcher

    def emit(self, ev: dict) -> int:
        kind = ev.get("type")
        if kind == "script":
            self.script = {k: ev.get(k) for k in ("id", "title", "revision", "created")}
        elif kind == "script_error":
            self.script_error = ev.get("error")
        elif kind == "text":
            self.text.append(str(ev.get("text") or ""))
        return super().emit(ev)

    def finish(self, ended: str, stats: dict) -> None:
        """How the turn ended: its state and its last event, `done`, in one step (`Operation.end`'s `last`), so a
        reader that gets `done` finds the chat no longer answering."""
        self.ended = ended
        self.end(self.STATE.get(ended, "done"), {"ended": ended, "stats": stats, "script": self.script,
                                                 "script_error": self.script_error, "text": "".join(self.text)},
                 last={"type": "done", "stats": stats, "ended": ended})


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
