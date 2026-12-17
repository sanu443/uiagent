"""Sanitized run log: what a run did, in a form that may leave the PC it ran on.

uiagent is tested on PCs whose data must stay there (a company app on a work PC). A run there writes a
detailed log, but every string in it first goes through a `Sanitizer`, and the failure report built from it
(`report`) is short enough for a person to read before they pass it on. Nothing here sends anything anywhere.

Sanitizing (in this order, on every string of every event):
  0. secrets, in every mode: GitHub/API tokens, `password=…` / `token: …` values -> <SECRET>
  1. configured terms (`UIAGENT_REDACT_FILE`: one term per line, `term => <PLACEHOLDER>` to choose the
     placeholder, default <PROJECT>): project, vehicle, ECU, customer names the patterns can't know
  2. URLs -> <URL>, e-mail addresses -> <USER>, UNC and drive paths (quoted ones whole) and any token with a
     backslash -> <PATH>, file names with a data-file extension -> <FILE>
  3. this PC's user, computer and domain names -> <USER> / <HOST>
  4. IP addresses -> <IP>, GUIDs, MAC addresses, version strings (1.2.3), long digit runs and serial-like
     letter+digit tokens -> <ID>
  5. strict mode (`UIAGENT_LOG_STRICT=1`, `uiagent test --strict`): quoted UI text ("…" / '…') and every
     title/name/value field -> <UI TEXT>, unless it is a generic label (`GENERIC_UI`, plus `UIAGENT_LOG_ALLOW`:
     a file of extra allowed labels, one per line) or the name of a control the user commands (`COMMAND_ROLES`:
     button, menu item, tab, checkbox ... and a field's label=). So window titles, documents, fields, list/tree
     items and plain text go; the app's own button and menu words stay. Selectors keep their shape.
Names-only mode (`UIAGENT_LOG_NAMES_ONLY=1`, `uiagent test --names-only`): only steps 0 and 1 run. Paths, user and
host names, numbers and UI text stay, for a PC where only a project's names must not leave (docs/run-log.md).
The redact file defaults to %LOCALAPPDATA%\\uiagent\\local\\redact.txt when it exists (`default_redact_file`).

The log (`UIAGENT_LOG`: a .jsonl file, or a folder that gets one file per run) has one JSON object per line:
  {"t": "12:03:04.512", "s": 1.234, "src": "test" | "mcp" | "py", "kind": ..., ...fields}
Kinds: `run.start` (what ran, sanitize mode), `script.start` / `script.step` / `script.done` (step events of
uiagent/script.py, a failed step also carries `screen`: the app's controls at the failure), `py.step` (a
Python Script's `step()`), `mcp.init` / `mcp.call` (one per MCP tool call: tool, args, ok, seconds, result;
a failed call on the app also carries `screen`), `agent.plan` / `agent.step` / `agent.finding` / `agent.result`
(what an agent driving the app over MCP wrote with `ui_log`: its intent and its verdict), `run.error`.
`uiagent mcp` logs by default (`UIAGENT_LOG` unset: %LOCALAPPDATA%\\uiagent\\logs; `UIAGENT_LOG=off`: no log). `report(path)` turns a log into the Markdown failure report; `leaks(text)` lists what still looks
private (the self-check).
"""
from __future__ import annotations

import datetime as _dt
import getpass
import json
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Iterable, Optional

OFF = {"off", "0", "no", "none", "false"}   # UIAGENT_LOG values that switch the log off
MAX_TEXT = 4000           # one string in the log, longer ones are cut (`… N more chars`)

# Labels that say nothing about the user's data: kept in strict mode.
GENERIC_UI = {s.lower() for s in """
OK Cancel Close Yes No Apply Abort Retry Ignore Help Finish Next Back Previous Start Stop Pause Resume Run
Open Save Save As Save All New Delete Remove Add Edit Browse Browse... Select Select All Settings Options
Preferences Properties File Edit View Tools Window Help Project Projects Home Insert Data Format Search
Find Replace Refresh Reload Reset Clear Copy Cut Paste Undo Redo Print Exit Quit Minimize Maximize Restore
Name Value Type Status Progress Log Output Error Warning Info Information Details Summary Description
Connect Disconnect Connection Interface Channel Hardware Device Network Flash Flashing Program Programming
Download Upload Update Verify Check Configure Configuration Import Export Load Unload Add... Open...
Save... Recent Recent Files About License Language Help Topics Toolbar Menu Bar Status Bar Title Bar
System Application Desktop Untitled Tab Page Dialog General Advanced Filter Sort Up Down Left Right
""".replace("\n", " ").split()} | {"save as", "save all", "select all", "browse...", "add...", "open...",
                                   "save...", "recent files", "help topics", "menu bar", "status bar",
                                   "title bar", "tool bar", "scroll bar", "minimize", "maximize", "close"}

DATA_EXT = ("vflashpack|vflash|vfp|pack|hex|s19|s28|s37|srec|mot|bin|odx|odx-d|odx-c|odx-f|pdx|cdd|cdi|dbc|arxml|"
            "a2l|xml|json|ini|cfg|conf|log|txt|csv|xlsx|xls|docx|doc|pdf|zip|7z|kdbx|lic|key|pem|pfx|cer")

_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s'\"<>]+", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_QUOTED_PATH = re.compile(r"(?<=['\"])(?:[A-Za-z]:[\\/]|\\\\)[^'\"\n]*(?=['\"])")
_UNC = re.compile(r"\\\\[^\s'\"<>|]+")
_DRIVE = re.compile(r"\b[A-Za-z]:[\\/][^\s'\"<>|,;)\]]*")
_ENVPATH = re.compile(r"(?:%\w+%|~)[\\/][^\s'\"<>|,;)\]]*")
_BACKSLASH = re.compile(r"[^\s'\"<>|,;()\[\]]*\\[^\s'\"<>|,;()\[\]]*")
_ESCAPE = re.compile(r"^\\+[ntr]?$")       # a lone backslash (an escaped quote) or \n \t \r: not a path
_UNIXPATH =re.compile(r"(?<![\w<>.])/(?:[\w.-]+/)+[\w.-]*")
_FILE = re.compile(r"\b[\w.-]+\.(?:" + DATA_EXT + r")\b", re.I)
_IP4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
_IP6 = re.compile(r"\b(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}\b", re.I)
_GUID = re.compile(r"\{?\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b\}?", re.I)
_MAC = re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", re.I)
_VERSION = re.compile(r"\b[vV]?\d+(?:\.\d+){2,}\b")
_DIGITS = re.compile(r"\b\d{5,}\b")
_SERIAL = re.compile(r"\b(?=[A-Za-z0-9_-]*\d{3})(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{6,}\b")
_QUOTED = re.compile(r"(\"|')((?:(?!\1).){0,300}?)\1")   # {0,}: an empty '' keeps the pairs in step
_PLACEHOLDER = re.compile(r"^<[A-Z ]+>$")
_SECRET = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|xox[abp]-[\w-]{10,})\b")
_SECRET_KV = re.compile(r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|license[_ -]?key)(\s*[=:]\s*)"
                        r"(?!<SECRET>)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)")
_BEARER = re.compile(r"(?i)\b(bearer|token)\s+[A-Za-z0-9._~+/=-]{16,}")
UI_FIELDS = {"title", "name", "value", "window", "label", "help"}
RAW_FIELDS = {"commit", "kind", "src", "t"}   # written by uiagent itself: a git hash is not a serial number


def _identity() -> list:
    """(word, placeholder) for this PC's user, computer and domain names."""
    out = []
    for var, ph in (("USERNAME", "<USER>"), ("USER", "<USER>"), ("COMPUTERNAME", "<HOST>"),
                    ("USERDOMAIN", "<HOST>"), ("USERDNSDOMAIN", "<HOST>"), ("LOGONSERVER", "<HOST>")):
        v = (os.environ.get(var) or "").strip("\\")
        if v:
            out.append((v, ph))
    for get, ph in ((getpass.getuser, "<USER>"), (socket.gethostname, "<HOST>"), (socket.getfqdn, "<HOST>")):
        try:
            v = get()
        except Exception:  # noqa: BLE001 - no name to hide then
            v = ""
        if v:
            out.append((v, ph))
            if "." in v:
                out.append((v.split(".")[0], ph))
    seen, words = set(), []
    for w, ph in out:
        if len(w) >= 3 and w.lower() not in seen and w.lower() not in GENERIC_UI:
            seen.add(w.lower())
            words.append((w, ph))
    return words


def default_redact_file() -> Path:
    """The redact file of this PC when none is given: %LOCALAPPDATA%\\uiagent\\local\\redact.txt (outside any repo)."""
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "local" / "redact.txt"


def hide_secrets(s: str) -> str:
    s = _SECRET.sub("<SECRET>", s)
    s = _BEARER.sub(lambda m: m.group(1) + " <SECRET>", s)
    return _SECRET_KV.sub(lambda m: m.group(1) + m.group(2) + "<SECRET>", s)


def _read_lines(path: Optional[str]) -> list:
    if not path:
        return []
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


class Sanitizer:
    """Replaces private details in text with placeholders (module docstring). `terms`: [(text, placeholder)]."""

    def __init__(self, terms: Iterable = (), *, strict: bool = False, allow: Iterable[str] = (),
                 identity: Optional[list] = None, names_only: bool = False):
        self.names_only = names_only
        self.strict = strict and not names_only
        self.allow = GENERIC_UI | {a.lower() for a in allow}
        pairs = [(x, "<PROJECT>") if isinstance(x, str) else tuple(x) for x in terms]
        if not names_only:
            pairs += identity if identity is not None else _identity()
        pairs = sorted({(t, p) for t, p in pairs if t}, key=lambda tp: -len(tp[0]))
        self._words = [(re.compile(r"(?<![\w])" + re.escape(t) + r"(?![\w])", re.I), p) for t, p in pairs]

    @classmethod
    def from_env(cls, strict: Optional[bool] = None, redact_file: Optional[str] = None,
                 names_only: Optional[bool] = None) -> "Sanitizer":
        terms = []
        for line in _read_lines(redact_file or os.environ.get("UIAGENT_REDACT_FILE") or str(default_redact_file())):
            t, sep, p = line.partition("=>")
            p = p.strip() if sep and p.strip() else "<PROJECT>"
            terms.append((t.strip(), p if p.startswith("<") else f"<{p.upper()}>"))
        if strict is None:
            strict = os.environ.get("UIAGENT_LOG_STRICT", "").lower() in ("1", "true", "yes", "on")
        if names_only is None:
            names_only = os.environ.get("UIAGENT_LOG_NAMES_ONLY", "").lower() in ("1", "true", "yes", "on")
        return cls(terms, strict=strict, allow=_read_lines(os.environ.get("UIAGENT_LOG_ALLOW")), names_only=names_only)

    # ---- strings
    def text(self, s: str, *, ui: bool = False) -> str:
        """`s` with private details replaced. `ui`: the whole string is a UI text (a title/name/value field)."""
        if not isinstance(s, str) or not s:
            return s
        s = hide_secrets(s)
        if self.names_only:
            for rx, ph in self._words:
                s = rx.sub(ph, s)
            return s
        s = _URL.sub("<URL>", s)                   # whole URLs, mails and paths first: a name inside them goes too
        s = _EMAIL.sub("<USER>", s)
        s = _QUOTED_PATH.sub("<PATH>", s)
        for rx in (_UNC, _DRIVE, _ENVPATH):
            s = rx.sub("<PATH>", s)
        s = _FILE.sub(lambda m: m.group(0) if m.group(0).lower() in self.allow else "<FILE>", s)
        for rx, ph in self._words:
            s = rx.sub(ph, s)
        s = s.replace("\\\"", "\x00").replace("\\'", "\x01")     # escaped quotes are not paths
        s = _BACKSLASH.sub(lambda m: m.group(0) if _ESCAPE.match(m.group(0)) else "<PATH>", s)
        s = s.replace("\x00", "\\\"").replace("\x01", "\\'")
        s = _UNIXPATH.sub("<PATH>", s)
        s = _GUID.sub("<ID>", s)
        s = _MAC.sub("<ID>", s)
        s = _IP6.sub("<IP>", s)
        s = _IP4.sub("<IP>", s)
        s = _VERSION.sub("<ID>", s)
        s = _DIGITS.sub("<ID>", s)
        s = _SERIAL.sub(lambda m: m.group(0) if _keep_token(m.group(0)) else "<ID>", s)
        if self.strict:
            if ui and not self._generic(s):
                return "<UI TEXT>"
            s = _QUOTED.sub(lambda m: m.group(0) if self._generic(m.group(2)) or _command(s, m.start())
                            else f"{m.group(1)}<UI TEXT>{m.group(1)}", s)
        return s

    def _generic(self, s: str) -> bool:
        t = s.strip().rstrip(":").replace("&", "").strip()
        return not t or bool(_PLACEHOLDER.match(t)) or t.lower() in self.allow \
            or all(w.lower() in self.allow or _PLACEHOLDER.match(w) for w in re.split(r"\s*>\s*|\s+", t) if w)

    def value(self, obj, key: str = ""):
        """`obj` (str / list / dict / number) with every string sanitized; long strings cut to MAX_TEXT."""
        if isinstance(obj, str):
            out = self.text(obj, ui=key in UI_FIELDS)
            if len(out) > MAX_TEXT:
                out = out[:MAX_TEXT] + f" … {len(out) - MAX_TEXT} more chars"
            return out
        if isinstance(obj, dict):
            return {k: (v if k in RAW_FIELDS and isinstance(v, str) else self.value(v, k)) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.value(v, key) for v in obj]
        if obj is None or isinstance(obj, (bool, int, float)):
            return obj
        return self.value(str(obj), key)


# Strict mode keeps the quoted name of a control the user commands (the app's own vocabulary) and a field's label;
# window titles, documents, fields, list/tree/grid items and plain text (where a user's data shows) are hidden.
COMMAND_ROLES = {"button", "splitbutton", "menuitem", "menu", "menubar", "tab", "tabitem", "checkbox", "radiobutton",
                 "hyperlink", "toolbar", "header", "headeritem", "group", "context_menu", "action", "step"}
_ROLE_BEFORE = re.compile(r"\b([a-z_]+)\s*(?:\[(label)[*^$~]?=\s*)?$")


def _command(s: str, at: int) -> bool:
    m = _ROLE_BEFORE.search(s[max(0, at - 40):at])
    return bool(m) and (m.group(2) == "label" or m.group(1) in COMMAND_ROLES)


_KEEP = re.compile(r"^(?:e\d+|[A-Za-z]+\d{1,2}|F\d{1,2}|utf-?8|x64|x86|win32|win64|amd64|arm64)$", re.I)


def _keep_token(tok: str) -> bool:
    """Tokens the serial-number rule must not hit: refs (e123), short names with a counter (edit1), keys."""
    return bool(_KEEP.match(tok))


# --------------------------------------------------------------------------------------------- the log

class RunLog:
    """Appends sanitized events to a .jsonl file. Thread-safe; a write error never breaks the run."""

    def __init__(self, path, sanitizer: Optional[Sanitizer] = None, src: str = "run"):
        self.path = Path(path)
        self.san = sanitizer or Sanitizer.from_env()
        self.src = src
        self.t0 = time.perf_counter()
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, src: str, path: Optional[str] = None, sanitizer: Optional[Sanitizer] = None
                 ) -> Optional["RunLog"]:
        """The log named by `path` or `UIAGENT_LOG` (a .jsonl file, else a folder: one new file per run), or
        None when neither is set or it says off (`UIAGENT_LOG=off`)."""
        target = path or os.environ.get("UIAGENT_LOG")
        if not target or str(target).strip().lower() in OFF:
            return None
        p = Path(os.path.expandvars(os.path.expanduser(target)))
        if p.suffix.lower() not in (".jsonl", ".log", ".json"):
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            p = p / f"uiagent-{stamp}-{src}-{os.getpid()}.jsonl"
        return cls(p, sanitizer, src)

    def event(self, kind: str, **fields) -> dict:
        ev = {"t": _dt.datetime.now().strftime("%H:%M:%S.%f")[:-3], "s": round(time.perf_counter() - self.t0, 3),
              "src": self.src, "kind": kind, **self.san.value(fields)}
        try:
            with self._lock, self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return ev


def read(path) -> list:
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def screen_of(backend, max_nodes: int = 120) -> str:
    """The app's interactive controls now, as the compact outline (`model.render`), for a failure's `screen`.
    Empty when the tree can't be read."""
    try:
        from .model import render
        root = backend.snapshot()
        return render(root, interactive_only=True, max_nodes=max_nodes, with_ref=False)
    except Exception:  # noqa: BLE001 - a diagnostic must never fail the run
        return ""


def commit(repo: Optional[Path] = None) -> str:
    """`<short hash> <subject>` of the uiagent this code is: the exe's baked-in build info (`build-exe.ps1` writes
    `uiagent/_buildinfo.py`), else the git checkout it runs from, else ""."""
    from .frozen import build_info
    if repo is None and build_info().get("commit"):
        return build_info()["commit"]
    repo = repo or Path(__file__).resolve().parent.parent
    try:
        out = subprocess.run(["git", "-C", str(repo), "-c", f"safe.directory={repo.as_posix()}",
                              "log", "-1", "--format=%h %s"], capture_output=True, text=True, timeout=10,
                             encoding="utf-8", errors="replace")
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ------------------------------------------------------------------------------------------ the report

def _error_type(found: str) -> str:
    f = (found or "").lower()
    m = re.match(r"^([A-Z]\w*(?:Error|Exception|Failed|Refused|NotRunning|Timeout)\w*):", found or "")
    if "not running" in f or "notrunning" in f:
        return "app not running"
    if "no window" in f or "window not found" in f or "no application attached" in f:
        return "window not found"
    if "target not found" in f or f.startswith("not found") or "no element" in f or "no control" in f:
        return "element not found"
    if "timed out" in f or "timeout" in f:
        return "timeout"
    if "refused" in f or "permission" in f:
        return "refused by a safety rule"
    if "could not be read" in f or "comerror" in f:
        return "UI tree unreadable"
    if f.startswith("it is ") or f.startswith("its value"):
        return "wrong control state"
    if m:
        return m.group(1)
    return "step failed"


def _first(events, kind, pred=lambda e: True):
    return next((e for e in events if e.get("kind") == kind and pred(e)), None)


def names_only_log(path) -> bool:
    """Whether a log was written in names-only mode (its `run.start` or `mcp.init` says so)."""
    return any(e.get("names_only") for e in read(path) if e.get("kind") in ("run.start", "mcp.init"))


def report(path, *, goal: str = "", commit_line: str = "", tree_lines: int = 60) -> str:
    """The Markdown failure report of a log (the template of the test loop: docs/run-log.md). Fields the log
    can't fill say so in angle brackets, for the person or agent writing the report to finish."""
    ev = read(path)
    start = _first(ev, "run.start") or {}
    names_only = names_only_log(path)
    goal = goal or start.get("goal") or "<TEST GOAL>"
    commit_line = commit_line or start.get("commit") or "<commit>"
    lines = ["# Failure report", f"- Commit: {commit_line}", f"- Test goal: {goal}"]
    fail = _first(ev, "script.step", lambda e: not e.get("ok")) or _first(ev, "py.step", lambda e: not e.get("ok"))
    if fail and fail.get("kind") == "py.step":
        fail = dict(fail, index=sum(1 for e in ev if e.get("kind") == "py.step" and e is not fail and e.get("ok")))
    done = _first(ev, "script.done") or {}
    err = _first(ev, "run.error") or (_first(ev, "script.done", lambda e: e.get("error")) or {})
    calls = [e for e in ev if e.get("kind") == "mcp.call"]
    bad = [e for e in calls if not e.get("ok")]
    notes = [e for e in ev if str(e.get("kind", "")).startswith("agent.")]
    verdict = next((e for e in reversed(notes) if e.get("kind") == "agent.result"), None)
    screen, windows = "", ""
    if fail:
        total = (_first(ev, "script.start") or {}).get("total") or "?"
        found = fail.get("found") or ""
        lines += [f"- Failed stage: GUI step {fail.get('index', 0) + 1} of {total}: {fail.get('text')}",
                  f"- Expected: {fail.get('expected')}",
                  f"- Actual: {found.split('; open windows now:')[0]}",
                  f"- Error type: {_error_type(found)}",
                  f"- Sanitized error message: {found}"]
        screen = fail.get("screen") or ""
        windows = next((c for c in reversed(fail.get("change") or []) if c.startswith("open windows now:")), "")
        change = [c for c in fail.get("change") or [] if not c.startswith("open windows now:")]
    elif err.get("error") or err.get("message"):
        msg = err.get("error") or err.get("message")
        lines += [f"- Failed stage: {err.get('stage') or 'launch'}", "- Expected: the app is running and attached",
                  f"- Actual: {msg}", f"- Error type: {_error_type(msg)}", f"- Sanitized error message: {msg}"]
        change = []
    elif verdict and not verdict.get("ok"):          # an agent over MCP said it could not reach the goal
        last = bad[-1] if bad else {}
        msg = str(last.get("error") or "")
        where = (f"; last failed tool call {calls.index(last) + 1} of {len(calls)}: {last.get('tool')} "
                 f"{json.dumps(last.get('args') or {}, ensure_ascii=False)}") if last else ""
        lines += [f"- Failed stage: agent run, after {len(calls)} tool calls ({len(bad)} failed){where}",
                  "- Expected: the agent reaches the test goal",
                  f"- Actual (the agent's verdict): {verdict.get('text')}",
                  f"- Error type: {_error_type(msg) if msg else 'goal not reached'}",
                  f"- Sanitized error message: {msg[:600] or '(no tool call failed)'}"]
        screen = verdict.get("screen") or last.get("screen") or ""
        change = []
    elif bad and not verdict:
        last = bad[-1]
        msg = str(last.get("error") or last.get("result") or "")
        lines += [f"- Failed stage: MCP tool call {calls.index(last) + 1} of {len(calls)}: {last.get('tool')} "
                  f"{json.dumps(last.get('args') or {}, ensure_ascii=False)} (the agent wrote no verdict)",
                  f"- Expected: {last.get('tool')} succeeds", f"- Actual: {msg.splitlines()[0] if msg else ''}",
                  f"- Error type: {_error_type(msg)}", f"- Sanitized error message: {msg[:600]}"]
        screen = last.get("screen") or ""
        change = []
    else:
        ok = done.get("ok") if done else (verdict.get("ok") if verdict else (bool(calls) and not bad))
        lines.append("- Result: PASSED" if ok else "- Result: no failure found in the log")
        if ok and verdict:
            lines.append(f"- The agent's verdict: {verdict.get('text')} ({len(calls)} tool calls, {len(bad)} failed)")
        return "\n".join(lines) + "\n"
    lines += ["- Likely cause: <two or three sentences: your best explanation>",
              "- What the screen looked like: " + (windows or "<one or two sentences, generic terms>")]
    if change:
        lines += ["", "## What changed during the failed step (sanitized)", *[f"- {c}" for c in change[:20]]]
    steps = [e for e in notes if e.get("kind") != "agent.result"]
    if steps:
        lines += ["", f"## The agent's own notes ({len(steps)}; last 15, sanitized)"]
        lines += [f"- {e.get('kind', '')[6:]}: {str(e.get('text') or '')[:300]}" for e in steps[-15:]]
    if calls:
        ids = Sanitizer(identity=[], names_only=names_only)   # pids, handles: <ID> (names-only: kept as logged)
        lines += ["", f"## MCP tool calls ({len(calls)}, {len(bad)} failed; last 15, sanitized)"]
        for e in calls[-15:]:
            r = e.get("error") or e.get("result") or ""
            res = ids.text(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)).splitlines()
            lines.append(f"- {'ok  ' if e.get('ok') else 'FAIL'} {e.get('tool')} "
                         f"{json.dumps(e.get('args') or {}, ensure_ascii=False)[:200]}"
                         + (f" -> {res[0][:160]}" if res else ""))
    if screen:
        rows = screen.splitlines()
        more = f"\n… {len(rows) - tree_lines} more lines in the log" if len(rows) > tree_lines else ""
        lines += ["", "## Controls on screen at the failure (sanitized)", "```", *rows[:tree_lines], "```" + more]
    return "\n".join(lines) + "\n"


_LEAK_CHECKS = [
    ("path separator", re.compile(r"[A-Za-z]:\\|\\\\|(?<![<\w])/[\w.-]+/")),
    ("@ sign", re.compile(r"@")),
    ("dotted number", re.compile(r"\b\d+\.\d+\.\d+\b")),
    ("long number", re.compile(r"\b\d{5,}\b")),
]


def leaks(text: str, sanitizer: Optional[Sanitizer] = None) -> list:
    """The self-check: lines of `text` that still look private (a path, @, a dotted or long number, a word this
    PC or the redact file names). Empty = nothing found; a person still reads the report."""
    san = sanitizer or Sanitizer.from_env()
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        line = re.sub(r"^- Commit: [0-9a-f]{7,40}\b", "- Commit:", line)      # a git hash can be digits only (`report`)
        if hide_secrets(line) != line:
            out.append(f"line {n}: a secret")
        for name, rx in ([] if san.names_only else _LEAK_CHECKS):
            if rx.search(line):
                out.append(f"line {n}: {name}")
        for rx, ph in san._words:
            if rx.search(line):
                out.append(f"line {n}: a word for {ph}")
    return out
