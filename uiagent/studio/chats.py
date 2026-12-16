"""Chat store: Studio's chats on disk with their full transcript, and what of them is sent to a provider.

    <model_dir>/chats/<cid>.json                  a chat not (yet) about a Script ("New chat", or "New script"
                                                  before the agent's first draft)
    <model_dir>/scripts/<sid>/chats/<cid>.json    a Script chat; a Script can have several

A chat file:

    {"id", "title", "script": sid | null, "provider", "model", "tools": [...], "background"?: true, "created", "updated",
     "messages": [{"role": "user", "text", "at"},
                  {"role": "assistant", "provider", "model", "parts": [{"t": "text"|"thought"|"error", "text"} |
                   {"t": "tool", "id", "name", "input", "status", "output"}], "stats", "script"?: {id, revision}}],
     "summary": {"text", "upto", "at"} | null}

`messages` is the whole transcript (what the user sees). `summary` condenses `messages[:upto]` for the model when
the chat grew past the context limit (`condense`); `history` is what a fresh provider conversation gets: the
summary, then the turns after it, with tool inputs/outputs shortened.

The agent hands over a Script as one fenced ```uiagent-script block holding the step-list JSON
(`extract_script`; the brief is `store.system_prompt`).

Every `cid` goes through `_check`, which refuses anything but a plain id.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .store import _read_json, _scripts_root, _write_json

ID = re.compile(r"[a-z0-9]{4,32}")
TOOL_CHARS = 300     # a tool's input/output is cut to this when earlier turns are sent again
EDITABLE = ("title", "provider", "model", "tools", "background")         # what the user can change (`patch`)
_LOCK = threading.Lock()

SUMMARY_SYSTEM = ("You condense a conversation between a user and the automation agent of uiagent Studio so the "
                  "agent can continue it later. Keep every decision, the values the user said should be Parameters, "
                  "the Script's current state and open questions; drop chit-chat and tool output details. "
                  "Answer with the summary only, as short bullet points.")


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _check(cid: str) -> str:
    if not ID.fullmatch(cid or ""):
        raise PermissionError(f"bad chat id {cid!r}")
    return cid


def _app_dir(a: dict) -> Path:
    return Path(a["model_dir"]) / "chats"


def _find(a: dict, cid: str) -> Path:
    _check(cid)
    p = _app_dir(a) / f"{cid}.json"
    if p.is_file():
        return p
    for p in _scripts_root(a).glob(f"*/chats/{cid}.json"):
        return p
    raise KeyError(f"no chat {cid!r}")


def _file(a: dict, chat: dict) -> Path:
    if chat.get("script"):
        return _scripts_root(a) / chat["script"] / "chats" / f"{chat['id']}.json"
    return _app_dir(a) / f"{chat['id']}.json"


def _brief(chat: dict) -> dict:
    from .turns import ending, last_turn
    return {**{k: chat.get(k) for k in ("id", "title", "script", "provider", "model", "created", "updated")},
            "ended": ending(last_turn(chat))}


# ---------------------------------------------------------------------------------- CRUD

def create(a: dict, cfg: dict, script: Optional[str] = None) -> dict:
    chat = {"id": secrets.token_hex(6), "title": (cfg.get("title") or "").strip() or "New chat",
            "script": script or None, "provider": cfg.get("provider"), "model": cfg.get("model"),
            "tools": cfg.get("tools"), "created": _now(), "updated": _now(), "messages": [], "summary": None}
    if cfg.get("background"):                       # its MCP server on the hidden desktop (approvals.py)
        chat["background"] = True
    save(a, chat)
    return chat


def get(a: dict, cid: str) -> dict:
    return _read_json(_find(a, cid), None) or {}


def save(a: dict, chat: dict) -> dict:
    with _LOCK:
        _write_json(_file(a, chat), chat)
    return chat


def patch(a: dict, cid: str, changes: dict) -> dict:
    with _LOCK:
        chat = get(a, cid)
        chat.update({k: changes[k] for k in EDITABLE if k in changes})
        _write_json(_file(a, chat), chat)
    return chat


def delete(a: dict, cid: str) -> None:
    with _LOCK:
        _find(a, cid).unlink()


def turn_saver(a: dict, chat: dict) -> Callable[[], bool]:
    """Save `chat` now, and return the `save()` of the turn that holds it. What the user changes meanwhile (`patch`) wins
    over the turn's copy, and a chat deleted meanwhile stays deleted: `save()` is then False."""
    save(a, chat)
    known = {k: chat.get(k) for k in EDITABLE}

    def again() -> bool:
        with _LOCK:
            try:
                now = get(a, chat["id"])
            except KeyError:
                return False
            for k in EDITABLE:
                if now.get(k) != known[k]:
                    chat[k] = known[k] = now.get(k)
            _write_json(_file(a, chat), chat)
        return True
    return again


def list_chats(a: dict, script: Optional[str] = None) -> list:
    """The app's own chats (script None) or one Script's chats, newest first, without their messages."""
    folder = _scripts_root(a) / script / "chats" if script else _app_dir(a)
    out = [(_brief(_read_json(p, {})), p.stat().st_mtime_ns) for p in folder.glob("*.json")]
    out.sort(key=lambda x: (x[0].get("updated") or "", x[1]), reverse=True)      # `updated` has whole seconds only
    return [c for c, _ in out if c.get("id")]


def list_all(a: dict) -> list:
    """Every chat of the app, its own and its Scripts', newest first, without their messages."""
    out = [(_brief(_read_json(p, {})), p.stat().st_mtime_ns)
           for p in [*_app_dir(a).glob("*.json"), *_scripts_root(a).glob("*/chats/*.json")]]
    out.sort(key=lambda x: (x[0].get("updated") or "", x[1]), reverse=True)
    return [c for c, _ in out if c.get("id")]


def attach(a: dict, chat: dict, sid: str) -> dict:
    """Move a chat under a Script (its first draft was just made from it)."""
    old = _file(a, chat)
    chat["script"] = sid
    save(a, chat)
    if old != _file(a, chat):
        old.unlink(missing_ok=True)
    return chat


def detach_all(a: dict, sid: str) -> None:
    """A Script is deleted: its chats go back to the app's own chats, so no conversation is lost."""
    for p in (_scripts_root(a) / sid / "chats").glob("*.json"):
        chat = _read_json(p, None)
        if chat:
            chat["script"] = None
            save(a, chat)
        p.unlink()
    try:
        (_scripts_root(a) / sid / "chats").rmdir()
    except OSError:
        pass


# ------------------------------------------------------------------- transcript building

def assistant_message(provider: str, model) -> dict:
    return {"role": "assistant", "provider": provider, "model": model, "parts": [], "at": _now()}


def add_event(m: dict, ev: dict) -> None:
    """Fold one provider event into the assistant message, as the chat view shows it."""
    t = ev.get("type")
    parts = m["parts"]
    if t in ("text", "thought"):
        if parts and parts[-1]["t"] == t:
            parts[-1]["text"] += ev.get("text", "")
        else:
            parts.append({"t": t, "text": ev.get("text", "")})
    elif t == "tool":
        part = next((p for p in parts if p["t"] == "tool" and p.get("id") == ev.get("id")), None)
        if not part:
            part = {"t": "tool", "id": ev.get("id")}
            parts.append(part)
        part.update({k: v for k, v in ev.items() if v is not None and k != "type"})
    elif t == "error":
        parts.append({"t": "error", "text": ev.get("text", "")})
    elif t == "mcp" and ev.get("model"):
        m["model"] = ev["model"]
    elif t == "done":
        m["stats"] = ev.get("stats") or {}


def finish(m: dict) -> None:
    for p in m["parts"]:
        if p["t"] == "tool" and p.get("status") == "running":
            p["status"] = "done"


def text_of(m: dict) -> str:
    return m.get("text", "") if m["role"] == "user" else "".join(p["text"] for p in m.get("parts", []) if p["t"] == "text")


def _cut(s, n: int) -> str:
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n] + f"… [{len(s) - n} more characters]"


def render(m: dict) -> str:
    """One message as plain text for a provider; tool calls kept as short lines."""
    if m["role"] == "user":
        return "User: " + m.get("text", "")
    out = []
    for p in m.get("parts", []):
        if p["t"] == "text":
            out.append(p["text"])
        elif p["t"] == "tool":
            line = f"[tool {p.get('name', '?')} {_cut(p.get('input') or '', TOOL_CHARS)} -> {p.get('status', '')}"
            out.append(line + (f": {_cut(p['output'], TOOL_CHARS)}]" if p.get("output") else "]"))
        elif p["t"] == "error":
            out.append(f"[error: {_cut(p['text'], TOOL_CHARS)}]")
    return "Assistant: " + "\n".join(out).strip()


def history(chat: dict) -> str:
    """What a fresh provider conversation gets of this chat: the summary, then every later turn."""
    s = chat.get("summary") or {}
    head = [f"Summary of the earlier conversation:\n{s['text']}"] if s.get("text") else []
    return "\n\n".join(head + [render(m) for m in chat["messages"][s.get("upto", 0):]])


# ------------------------------------------------------------------------- condensation

def condense(chat: dict, limit: int, summarise: Callable[[str], str]) -> bool:
    """When `history` is longer than `limit` characters, fold the older turns into the summary.

    Keeps the most recent messages that fit in half the limit (at least the last turn), and asks `summarise`
    (one provider call) for a summary of the previous summary plus the turns being folded. Returns True when
    the summary changed; the transcript itself is never shortened.
    """
    if len(history(chat)) <= limit:
        return False
    msgs, start = chat["messages"], (chat.get("summary") or {}).get("upto", 0)
    keep, size = len(msgs), 0
    while keep > start and (len(msgs) - keep < 2 or size + len(render(msgs[keep - 1])) <= limit // 2):
        keep -= 1
        size += len(render(msgs[keep]))
    if keep - start < 1:
        return False
    old = chat.get("summary") or {}
    text = "\n\n".join(([f"Summary so far:\n{old['text']}"] if old.get("text") else [])
                       + [render(m) for m in msgs[start:keep]])
    summary = summarise("Condense this conversation so it can be continued:\n\n" + text).strip()
    if not summary:
        return False
    chat["summary"] = {"text": summary, "upto": keep, "at": _now()}
    return True


# ------------------------------------------------------------------------ Script hand-over

_BLOCK = re.compile(r"```uiagent-script[ \t]*\r?\n(.*?)```", re.S)


def extract_script(text: str) -> Optional[dict]:
    """The last ```uiagent-script block of an answer as a dict; None when there is none. ValueError if broken."""
    blocks = _BLOCK.findall(text or "")
    if not blocks:
        return None
    try:
        obj = json.loads(blocks[-1])
    except ValueError as e:
        raise ValueError(f"the uiagent-script block is not valid JSON: {e}") from None
    if not isinstance(obj, dict):
        raise ValueError("the uiagent-script block must be one JSON object")
    return obj


def title_from(text: str) -> str:
    return (" ".join(text.split())[:48] or "New chat")

