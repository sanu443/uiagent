"""Safety rails for an agent acting on the live app outside Exploration (a Studio chat's uiagent tools).

    gate = Gate(mode="ask", approvals=Path(...), model=AppModel(...))
    gate.check("ui_act", {"action": "click", "target": ...}, label="Finish")   # raises NeedsApproval

Modes (a Studio chat sets UIAGENT_SAFETY for its MCP server, see uiagent/mcp_server.py):

- `sandbox`: the chat works on a Sandbox (a playground Project): every action runs, except a **dangerous** one, which
  asks as in `ask`. The playground is a copy of the user's Project, not of the device the app writes to (vFlash
  flashes a real ECU from a copied `.vflashpack`).
- `ask`: a real Project. An action that changes state is refused until the user approves that exact action
  (tool, action, control, value). Studio shows the request and writes the decision; one approval allows the action
  once. `check` only reports which approval let the action through; the caller `spend`s it after the action ran,
  so an action that failed before touching the app (not attached, control not found) or a batch whose later step
  still waits keeps its approval for the next try.

An action **changes state** when it fires a menu entry or presses a control whose name is on the Survey's deny or
never-press lists (OK, Finish, Apply, Save, Delete, Run …; crawler.py) or on EXTRA (flash, erase, download …), or a
control the App Model's Screen cards list as dangerous; when it sends keys that commit (Enter, Ctrl/Alt chords,
Delete); when it types a line break; or when it is a whole tool that acts by itself: `ui_goto` (replays the
recorded clicks and menu entries to a screen) and `ui_learn` (explores and practises; actions `goto` / `learn`,
always gated in `ask`); or when it starts a second instance of an app the user has open (`new_instance`) or any command line (`ui_attach`, `launch`; the label is that command line). Typing into a field, selecting, expanding, closing a dialog and reading
never do.

An action is **dangerous** (`dangerous`; asked for in both modes) when it presses a control or fires a menu entry
named with a device word (crawler.DEVICE: flash, program, download, upload, erase, write, burn, unlock, calibrate),
matching the app profile's `deny` pattern (the App Model's profile.json, also Exploration's), or listed by a Screen
card's danger entries, or when its step carries `danger` (a `ui_batch` or recipe step, as in a Script).

With `wait` (a Studio chat: UIAGENT_APPROVAL_WAIT) `check` waits that long for the answer: the agent's tool call
stays open while Studio shows the request; approved passes, denied refuses, and no answer in time counts as a no
(status `expired`). Without it the action is refused at once and the agent tries again after the approval.

Approval requests are files in the approvals folder, `<id>.json` = `{id, tool, action, label, value, text, status:
pending|approved|denied|used|expired, at}`; `id` is a hash of the action, so asking again for the same action finds the
same request. `requests(folder)` lists them, `decide(folder, id, approve)` records the user's answer.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Optional

from .crawler import DENY, DEVICE, NEVER_IN_SURVEY

MODES = ("sandbox", "ask")
EXTRA = re.compile(r"flash|erase|download|upload|overwrite|program|burn|write|deploy|activate|confirm", re.I)
PRESSES = {"click", "double_click", "right_click", "invoke", "toggle", "check", "uncheck"}
COMMIT_KEYS = re.compile(r"enter|return|ctrl|control|alt|del\b|delete|\{enter\}|~", re.I)
POLL = 0.2         # seconds between two looks at a waiting request
QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')


class NeedsApproval(RuntimeError):
    def __init__(self, msg: str, request: Optional[dict] = None):
        super().__init__(msg)
        self.request = request


def label_from(target) -> str:
    """The control's name as a selector spells it: the last quoted string (`... >> button "Finish"` -> Finish)."""
    found = QUOTED.findall(str(target or ""))
    return found[-1].replace('\\"', '"') if found else str(target or "")


class Gate:
    def __init__(self, mode: str = "ask", approvals: Optional[Path] = None, model=None, wait: float = 0,
                 profile: Optional[dict] = None):
        if mode not in MODES:
            raise ValueError(f"safety mode must be one of {MODES}")
        self.mode, self.approvals, self.model = mode, Path(approvals) if approvals else None, model
        self.wait = wait            # seconds `check` waits for the user's answer; 0: refuse at once
        if profile is None and model is not None and getattr(model, "dir", None):
            from . import load_profile
            profile = load_profile(model, None)
        deny = (profile or {}).get("deny")
        try:
            self.deny = re.compile(deny, re.I) if deny else None
        except re.error:
            self.deny = None

    @classmethod
    def from_env(cls, model=None) -> Optional["Gate"]:
        """The gate a Studio chat asked for (UIAGENT_SAFETY, UIAGENT_APPROVALS), else None (plain MCP use)."""
        mode = os.environ.get("UIAGENT_SAFETY", "").lower()
        if not mode:
            return None
        try:
            wait = float(os.environ.get("UIAGENT_APPROVAL_WAIT") or 0)
        except ValueError:
            wait = 0
        return cls(mode, os.environ.get("UIAGENT_APPROVALS") or None, model, wait)

    # ------------------------------------------------------------------ classification
    def dangerous_names(self) -> list:
        if self.model is None:
            return []
        return [d.lower() for c in self.model.knowledge.get("cards", {}).values() for d in c.get("danger", [])]

    def changes_state(self, action: str, label: str = "", value=None) -> Optional[str]:
        """Why this action changes state, or None."""
        action, label = (action or "").lower(), (label or "").strip()
        if action == "goto":
            return f"opening screen {label!r} replays recorded clicks and menu entries"
        if action == "learn":
            return f"learning {label!r} explores the app and practises the workflow"
        if action == "new_instance":
            return f"starting a second {label} while one is open"
        if action == "launch":
            return f"starting {label}"
        if action == "menu":
            path = str(value or label)
            return f"menu {path}" if DENY.search(path) or EXTRA.search(path) else None
        if action == "context_menu":         # judged by the item chosen, like a menu entry
            path = str(value or "")
            return f"context menu {path} of {label}" if DENY.search(path) or EXTRA.search(path) else None
        if action in ("keys",):
            return f"keys {value}" if COMMIT_KEYS.search(str(value or "")) else None
        if action == "type":
            return "typing a line break" if re.search(r"[\r\n]|\{enter\}", str(value or ""), re.I) else None
        if action not in PRESSES:
            return None
        name = label.replace("&", "").rstrip(".…").strip()
        if NEVER_IN_SURVEY.match(name) or DENY.search(name) or EXTRA.search(name):
            return f"{action} {name}"
        low = name.lower()
        if low and any(re.search(rf"\b{re.escape(low)}\b", d) for d in self.dangerous_names()):
            return f"{action} {name} (a Screen card lists it as dangerous)"
        return None

    def dangerous(self, action: str, label: str = "", value=None, danger=None) -> Optional[str]:
        """Why the App Model marks this action dangerous (asked for even in a Sandbox), or None."""
        action, label = (action or "").lower(), (label or "").strip()
        name = label.replace("&", "").rstrip(".…").strip()
        if danger:
            return f"{action} {name or value}: marked dangerous" + (f" ({danger})" if isinstance(danger, str) else "")
        if action in ("menu", "context_menu"):
            text = str(value or label)
        elif action in PRESSES:
            text = name
        else:
            return None
        if not text:
            return None
        if DEVICE.search(text):
            return f"{action} {text}: dangerous, it may write to a device"
        if self.deny and self.deny.search(text):
            return f"{action} {text}: dangerous, on the app profile's deny list"
        low = name.lower()
        if action in PRESSES and low and any(re.search(rf"\b{re.escape(low)}\b", d) for d in self.dangerous_names()):
            return f"{action} {name}: a Screen card lists it as dangerous"
        return None

    # ------------------------------------------------------------------ the check
    def check(self, tool: str, action: str, label: str = "", value=None, danger=None) -> Optional[str]:
        """Pass (returning the id of the approval that allows it, else None), or raise NeedsApproval (writing the
        request for Studio to show). Nothing is spent here: `spend` the id once the action ran. A dangerous action
        (`dangerous`) asks in every mode; the rest only in `ask`."""
        why = self.dangerous(action, label, value, danger)
        if why is None and self.mode == "sandbox":
            return None
        why = why or self.changes_state(action, label, value)
        if why is None:
            return None
        rid = hashlib.sha1(json.dumps([tool, action, label, value], default=str).encode()).hexdigest()[:10]
        text = f"{tool}: {why}" + (f" = {value!r}" if value not in (None, "") and action != "menu" else "")
        if self.approvals is None:
            raise NeedsApproval(f"refused: {text} changes the app's state and this is not a Sandbox. Ask the user.")
        req = _read(self.approvals / f"{rid}.json")
        if req and req.get("status") == "approved":
            return rid
        if req and req.get("status") == "denied":
            raise NeedsApproval(f"refused: the user said no to {text}. Don't try it again; find another way or ask.")
        req = {"id": rid, "tool": tool, "action": action, "label": label, "value": value, "text": text,
               "status": "pending", "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        _write(self.approvals / f"{rid}.json", req)
        if self.wait > 0:
            return self._await(rid, text)
        where = ("; the App Model marks it dangerous, so it needs the user's approval even in a Sandbox"
                 if self.mode == "sandbox" else " changes the app's state on a real Project and needs the user's approval")
        raise NeedsApproval(f"refused for now: {text}{where} (request {rid}). Studio shows it to the user; tell the "
                            "user what you want to do and why, and try the same action again once they approve.", req)


    def _await(self, rid: str, text: str) -> str:
        """Wait for the user's answer to request `rid`: approved passes, denied refuses; no answer within `wait`
        seconds counts as a no (status `expired`)."""
        p = self.approvals / f"{rid}.json"
        end = time.monotonic() + self.wait
        while time.monotonic() < end:
            req = _read(p) or {}
            if req.get("status") == "approved":
                return rid
            if req.get("status") not in (None, "pending"):
                raise NeedsApproval(f"refused: the user said no to {text}. Don't try it again; find another way or ask.",
                                    req)
            time.sleep(POLL)
        req = _read(p) or {}
        if req.get("status") == "approved":
            return rid
        req.update(status="expired", decided=time.strftime("%Y-%m-%d %H:%M:%S"))
        _write(p, req)
        raise NeedsApproval(f"refused: the user did not answer the request for {text} within {self.wait:g} s, which "
                            "counts as a no. Tell the user what you wanted to do; they can approve it if you try again.",
                            req)

    def spend(self, rids) -> None:
        """Mark these approvals used: the actions they allowed ran (one approval, one action)."""
        for rid in rids or ():
            p = self.approvals / f"{rid}.json" if self.approvals else None
            req = _read(p) if p else None
            if req and req.get("status") == "approved":
                req.update(status="used", used=time.strftime("%Y-%m-%d %H:%M:%S"))
                _write(p, req)


def requests(folder) -> list:
    """Every approval request in `folder`, oldest first."""
    folder = Path(folder)
    out = [r for r in (_read(p) for p in sorted(folder.glob("*.json"))) if r] if folder.is_dir() else []
    return sorted(out, key=lambda r: r.get("at", ""))


def decide(folder, rid: str, approve: bool) -> dict:
    if not re.fullmatch(r"[0-9a-f]{10}", rid or ""):
        raise KeyError(f"unknown approval request {rid!r}")
    p = Path(folder) / f"{rid}.json"
    req = _read(p)
    if not req:
        raise KeyError(f"unknown approval request {rid!r}")
    if req.get("status") in ("used", "expired"):
        raise ValueError(f"approval request {rid} is {req['status']}: it no longer waits for an answer")
    req.update(status="approved" if approve else "denied", decided=time.strftime("%Y-%m-%d %H:%M:%S"))
    _write(p, req)
    return req


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.stem + ".", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(obj, indent=1, ensure_ascii=False))
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
