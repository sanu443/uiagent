"""LLM providers for uiagent Studio: GitHub Copilot CLI and Claude Code, each as one warm process.

Both run with the App Model folder as their working folder and the uiagent MCP server attached,
so the agent reads the knowledge base with its own file tools and drives the live app through MCP.
No API keys pass through Studio: each CLI keeps its own sign-in (system credential store).

  CopilotConversation  `copilot --acp` (Agent Client Protocol, JSON-RPC over stdio). Works with
                       github.com, GitHub Enterprise Cloud (same host) and data-residency hosts
                       (https://<org>.ghe.com, via COPILOT_GH_HOST). Models come from the account's
                       policy (session/new returns them).
  ClaudeConversation   `claude -p --input-format stream-json` (Claude Code, the user's plan or the
                       API key Claude Code is configured with).

Every conversation yields the same events (dicts), which the server forwards as SSE:
  {"type": "text", "text"}            answer text delta
  {"type": "thought", "text"}         reasoning delta (shown folded)
  {"type": "tool", "id", "name", "input", "status": "running"|"done"|"failed", "output"?}
  {"type": "permission", "tool", "decision": "allowed"|"denied"}
  {"type": "mcp", "servers": [{"name", "status"}]}
  {"type": "error", "text"}
  {"type": "done", "stats"?: {...}}
Event formats of the two CLIs are documented in home-repo voice-assistant/docs/llm-streaming.md.
"""
from __future__ import annotations

import itertools
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterator, Optional

from .. import copilotcli
from ..background import outside

_DONE = object()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
NEW_CONSOLE = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0

# uiagent tools that start the app or attach to it (ui_start, ui_attach) and read it or the App Model, never pressing anything
# in it: what a new chat has. Every other uiagent tool acts on the app.
READ_TOOLS = ("ui_windows", "ui_attach", "ui_start", "ui_snapshot", "ui_find", "ui_describe", "ui_menu", "ui_wait",
              "ui_verify", "ui_read", "ui_map", "ui_capability", "ui_log")   # ui_log: the run log, not the app
# uiagent tools that write what the agent learned into the App Model (structured entries; never the app).
LEARN_TOOLS = ("ui_note_screen", "ui_note_capability", "ui_note_online", "ui_note_project")
_FALLBACK_ACT = ("ui_act", "ui_batch", "ui_goto", "ui_explore", "ui_learn", "ui_park", "ui_policy",
                 "ui_screenshot", "ui_recipe_start", "ui_recipe_save", "ui_recipe_run")


def all_tools() -> list:
    """Every uiagent MCP tool as {name, description, kind: read|learn|act}, from mcp_server.TOOLS (the one source)."""
    try:
        from ..mcp_server import TOOLS
        items = [(t[0], t[1]) for t in TOOLS]
    except Exception:  # pywinauto missing: names only
        items = [(n, "") for n in READ_TOOLS + LEARN_TOOLS + _FALLBACK_ACT]
    return [{"name": n, "description": d,
             "kind": "read" if n in READ_TOOLS else "learn" if n in LEARN_TOOLS else "act"} for n, d in items]


def tool_names() -> list:
    return [t["name"] for t in all_tools()]
FILE_READ_WORDS = ("view", "read", "glob", "grep", "list", "search")

REPO_ROOT = Path(__file__).resolve().parents[2]


def exe(name: str) -> Optional[str]:
    return shutil.which(name)


def mcp_server_spec(extra_env: Optional[dict] = None) -> dict:
    """How to start the uiagent MCP server: this Python (or the exe), plus the chat's own variables (App Model
    folder, safety mode, approvals folder: studio/approvals.py). From source the repo goes on PYTHONPATH; the
    exe carries its code, so PYTHONPATH is left out (REPO_ROOT is the build's `_internal` folder, not a repo)."""
    from ..frozen import FROZEN, self_command
    cmd = self_command("mcp")
    env = {"PYTHONIOENCODING": "utf-8", **(extra_env or {})}
    if not FROZEN:
        env = {"PYTHONPATH": str(REPO_ROOT), **env}
    return {"command": cmd[0], "args": cmd[1:], "env": env}


class _Proc:
    """A child process whose stdout lines are parsed as JSON on a reader thread."""

    def __init__(self, args: list, cwd: str, on_line, env: Optional[dict] = None, whole: bool = False):
        """env: variables on top of this process's own, or with whole=True the whole environment."""
        full_env = dict(env or {}) if whole else {**os.environ, **(env or {})}
        with outside() as flags:
            self.p = subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                      bufsize=1, creationflags=NO_WINDOW | flags, env=full_env)
        self.stderr_tail: list = []
        self._lock = threading.Lock()
        threading.Thread(target=self._read, args=(on_line,), daemon=True).start()
        threading.Thread(target=self._err, daemon=True).start()

    def _read(self, on_line):
        for line in self.p.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                on_line(msg)
            except Exception as e:  # a parser bug must not kill the reader
                print(f"studio: event handler failed: {e!r}", file=sys.stderr)
        on_line(None)

    def _err(self):
        for line in self.p.stderr:
            self.stderr_tail = (self.stderr_tail + [line.rstrip()])[-20:]

    def send(self, obj: dict):
        with self._lock:
            self.p.stdin.write(json.dumps(obj) + "\n")
            self.p.stdin.flush()

    def alive(self) -> bool:
        return self.p.poll() is None

    def kill(self):
        if self.alive():
            self.p.kill()


def _iterate(q: queue.Queue, idle_timeout: float = 600) -> Iterator[dict]:
    while True:
        try:
            item = q.get(timeout=idle_timeout)
        except queue.Empty:
            yield {"type": "error", "text": f"no answer for {idle_timeout:.0f} s"}
            return
        if item is _DONE:
            return
        yield item


def _drain(q: queue.Queue):
    while not q.empty():
        q.get_nowait()


def _short(obj, limit: int = 4000) -> str:
    s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1)
    return s if len(s) <= limit else s[:limit] + f"\n… ({len(s) - limit} more characters)"


def _tool_name(raw: str) -> str:
    """mcp__uiagent__ui_snapshot / uiagent-ui_snapshot / 'ui_snapshot (MCP)' -> ui_snapshot."""
    m = re.search(r"(ui_[a-z_]+)", raw or "")
    return m.group(1) if m else (raw or "tool")


# =========================================================================== Copilot

class CopilotConversation:
    provider = "copilot"

    def __init__(self, cwd: str, system: str, model: Optional[str], tools,
                 host: Optional[str] = None, dirs: Optional[list] = None, mcp_env: Optional[dict] = None):
        self.cwd, self.system, self.model, self.host = cwd, system, model, host
        self.mcp_env = dict(mcp_env or {})
        self.tools = set(tools or ())
        self.dirs = [d for d in (dirs or []) if d and os.path.isdir(d)]
        self.proc: Optional[_Proc] = None
        self.session_id: Optional[str] = None
        self.models: list = []
        self.current_model: Optional[str] = None
        self._ids = itertools.count(1)
        self._pending: dict = {}
        self._q: queue.Queue = queue.Queue()
        self._prompt_id: Optional[int] = None
        self._primed = False
        self._tools: dict = {}

    # ---- JSON-RPC
    def _call(self, method: str, params: dict, wait: bool = True, timeout: float = 90):
        i = next(self._ids)
        box: queue.Queue = queue.Queue()
        self._pending[i] = box
        self.proc.send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        if not wait:
            return i
        try:
            msg = box.get(timeout=timeout)
        except queue.Empty:
            raise RuntimeError(f"{method}: no reply in {timeout:.0f} s") from None
        if msg is None:
            raise RuntimeError(f"{method}: copilot exited. {' '.join(self.proc.stderr_tail[-3:])}")
        if "error" in msg:
            err = msg["error"]
            raise RuntimeError(f"{method}: {err.get('message', err) if isinstance(err, dict) else err}")
        return msg.get("result")

    def _on_line(self, msg):
        if msg is None:
            for box in self._pending.values():
                box.put(None)
            self._q.put({"type": "error", "text": "copilot exited: " + " ".join(self.proc.stderr_tail[-3:])})
            self._q.put(_DONE)
            return
        if "id" in msg and "method" not in msg:
            box = self._pending.pop(msg["id"], None)
            if box:
                box.put(msg)
            if msg["id"] == self._prompt_id:
                if "error" in msg:
                    e = msg["error"]
                    self._q.put({"type": "error", "text": e.get("message", str(e)) if isinstance(e, dict) else str(e)})
                res = msg.get("result") or {}
                self._q.put({"type": "done", "stats": {"stopReason": res.get("stopReason")}})
                self._q.put(_DONE)
            return
        method = msg.get("method")
        if method == "session/update":
            self._on_update(msg["params"].get("update", {}))
        elif method == "session/request_permission":
            self._answer_permission(msg)
        elif "id" in msg:
            self.proc.send({"jsonrpc": "2.0", "id": msg["id"],
                            "error": {"code": -32601, "message": "not supported by uiagent Studio"}})

    def _on_update(self, up: dict):
        kind = up.get("sessionUpdate")
        if kind in ("agent_message_chunk", "agent_thought_chunk"):
            c = up.get("content", {})
            if c.get("type") == "text" and c.get("text"):
                self._q.put({"type": "text" if kind == "agent_message_chunk" else "thought", "text": c.get("text", "")})
        elif kind == "tool_call":
            tid = up.get("toolCallId")
            name = up.get("title") or up.get("kind") or "tool"
            self._tools[tid] = name
            self._q.put({"type": "tool", "id": tid, "name": name, "input": _short(up.get("rawInput", "")),
                         "status": _acp_status(up.get("status"))})
        elif kind == "tool_call_update":
            tid = up.get("toolCallId")
            out = []
            for c in up.get("content") or []:
                inner = c.get("content", c)
                if isinstance(inner, dict) and inner.get("type") == "text":
                    out.append(inner.get("text", ""))
            if not out and up.get("rawOutput") is not None:
                out.append(_short(up.get("rawOutput")))
            ev = {"type": "tool", "id": tid, "name": up.get("title") or self._tools.get(tid, "tool"),
                  "status": _acp_status(up.get("status"))}
            if "rawInput" in up:
                ev["input"] = _short(up["rawInput"])
            if out:
                ev["output"] = _short("\n".join(out))
            self._q.put(ev)

    def _answer_permission(self, msg):
        params = msg["params"]
        call = params.get("toolCall", {})
        text = json.dumps(call).lower()
        tool = _tool_name(call.get("title") or text)
        if tool.startswith("ui_"):
            ok = tool in self.tools
        else:
            ok = any(w in text for w in FILE_READ_WORDS) and "write" not in text and "shell" not in text
        kind = "allow_once" if ok else "reject_once"
        pick = next((o for o in params.get("options", []) if o.get("kind") == kind), None)
        result = ({"outcome": {"outcome": "selected", "optionId": pick["optionId"]}}
                  if pick else {"outcome": {"outcome": "cancelled"}})
        self.proc.send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        self._q.put({"type": "permission", "tool": call.get("title") or tool,
                     "decision": "allowed" if ok else "denied"})

    # ---- lifecycle
    def start(self):
        cli = copilotcli.find()                         # raises Missing / Refused with the fix in its text
        path = cli.path
        env = {**cli.environ(), **({"COPILOT_GH_HOST": self.host} if self.host else {})}
        # Rules are enforced by the CLI (deny wins over allow). The model never sees a shell, reads
        # files without asking, may call the selected uiagent tools without asking and is refused the
        # others. _answer_permission only handles what no rule covers.
        args = [path, "--acp", "--disable-builtin-mcps", "--no-color",
                "--excluded-tools", "powershell", "--excluded-tools", "bash",
                "--deny-tool", "shell", "--deny-tool", "write", "--allow-tool", "read"]
        for name in tool_names():
            args += ["--allow-tool" if name in self.tools else "--deny-tool", f"uiagent({name})"]
        for d in self.dirs:
            args += ["--add-dir", d]
        self.proc = _Proc(args, self.cwd, self._on_line, env, whole=True)
        self._call("initialize", {
            "protocolVersion": 1,
            "clientInfo": {"name": "uiagent-studio", "version": "0.1"},
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False,
                                   "_meta": {"github.com/copilot": {"interactive": True}}},
        })
        spec = mcp_server_spec(self.mcp_env)
        res = self._call("session/new", {"cwd": self.cwd, "mcpServers": [{
            "name": "uiagent", "command": spec["command"], "args": spec["args"],
            "env": [{"name": k, "value": v} for k, v in spec["env"].items()]}]})
        self.session_id = res["sessionId"]
        m = res.get("models") or {}
        seen = set()
        self.models = []
        for x in m.get("availableModels", []):
            if x["modelId"] in seen:
                continue
            seen.add(x["modelId"])
            meta = x.get("_meta") or {}
            self.models.append({"id": x["modelId"], "name": x.get("name", x["modelId"]),
                                "note": " · ".join(filter(None, [x.get("description"), meta.get("copilotUsage")]))})
        self.current_model = m.get("currentModelId")
        if self.model and self.model != self.current_model:
            try:
                self._call("session/set_config_option", {"sessionId": self.session_id, "configId": "model",
                                                         "value": self.model})
            except RuntimeError:
                self._call("session/set_model", {"sessionId": self.session_id, "modelId": self.model})
            self.current_model = self.model

    def send(self, text: str) -> Iterator[dict]:
        if not self.proc or not self.proc.alive():
            self.start()
        _drain(self._q)
        if not self._primed:  # ACP has no system prompt: state the role once per session
            text = f"<studio-instructions>\n{self.system}\n</studio-instructions>\n\n{text}"
            self._primed = True
        self._prompt_id = self._call("session/prompt", {"sessionId": self.session_id,
                                                        "prompt": [{"type": "text", "text": text}]}, wait=False)
        yield from _iterate(self._q)

    def cancel(self):
        if self.proc and self.proc.alive() and self.session_id:
            self.proc.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session_id}})

    def close(self):
        if self.proc:
            self.proc.kill()


def _acp_status(s) -> str:
    return {"completed": "done", "failed": "failed"}.get(s or "", "running")


# =========================================================================== Claude

CLAUDE_MODELS = [
    {"id": "sonnet", "name": "Sonnet (latest)", "note": "balanced"},
    {"id": "opus", "name": "Opus (latest)", "note": "most capable"},
    {"id": "haiku", "name": "Haiku (latest)", "note": "fastest"},
]


class ClaudeConversation:
    provider = "claude"

    def __init__(self, cwd: str, system: str, model: Optional[str], tools, host=None,
                 dirs: Optional[list] = None, mcp_env: Optional[dict] = None):
        self.cwd, self.system, self.model = cwd, system, model or "sonnet"
        self.mcp_env = dict(mcp_env or {})
        self.tools = set(tools or ())
        self.dirs = [d for d in (dirs or []) if d and os.path.isdir(d)]
        self.proc: Optional[_Proc] = None
        self.models = CLAUDE_MODELS
        self.current_model = self.model
        self._q: queue.Queue = queue.Queue()
        self._names: dict = {}

    def start(self):
        path = exe("claude")
        if not path:
            raise RuntimeError("Claude Code is not installed (claude not on PATH)")
        spec = mcp_server_spec(self.mcp_env)
        mcp = json.dumps({"mcpServers": {"uiagent": {"type": "stdio", **spec}}})
        names = tool_names()
        allowed = ["Read", "Glob", "Grep"] + [f"mcp__uiagent__{t}" for t in names if t in self.tools]
        hidden = [f"mcp__uiagent__{t}" for t in names if t not in self.tools]  # not even shown to the model
        args = [path, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--include-partial-messages", "--verbose", "--model", self.model,
                "--mcp-config", mcp, "--strict-mcp-config",
                "--tools", "Read,Glob,Grep", "--allowedTools", ",".join(allowed),
                *(["--disallowedTools", ",".join(hidden)] if hidden else []),
                "--append-system-prompt", self.system, "--no-session-persistence"]
        for d in self.dirs:
            args += ["--add-dir", d]
        self.proc = _Proc(args, self.cwd, self._on_line)

    def _on_line(self, msg):
        if msg is None:
            tail = " ".join(self.proc.stderr_tail[-3:])
            self._q.put({"type": "error", "text": "claude exited" + (f": {tail}" if tail else "")})
            self._q.put(_DONE)
            return
        t = msg.get("type")
        if t == "stream_event":
            ev = msg.get("event", {})
            if ev.get("type") == "content_block_delta":
                d = ev.get("delta", {})
                if d.get("type") == "text_delta":
                    self._q.put({"type": "text", "text": d.get("text", "")})
                elif d.get("type") == "thinking_delta" and d.get("thinking"):
                    self._q.put({"type": "thought", "text": d.get("thinking", "")})
        elif t == "assistant":
            for b in (msg.get("message") or {}).get("content") or []:
                if b.get("type") == "tool_use":
                    self._names[b["id"]] = b.get("name", "")
                    self._q.put({"type": "tool", "id": b["id"], "name": _pretty(b.get("name", "")),
                                 "input": _short(b.get("input", {})), "status": "running"})
        elif t == "user":
            content = (msg.get("message") or {}).get("content")
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_result":
                    c = b.get("content")
                    txt = "\n".join(x.get("text", "") for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c or "")
                    self._q.put({"type": "tool", "id": b.get("tool_use_id"),
                                 "name": _pretty(self._names.get(b.get("tool_use_id"), "")),
                                 "status": "failed" if b.get("is_error") else "done", "output": _short(txt)})
        elif t == "system" and msg.get("subtype") == "init":
            self.current_model = msg.get("model", self.current_model)
            self._q.put({"type": "mcp", "servers": msg.get("mcp_servers", []), "model": self.current_model})
        elif t == "result":
            for d in msg.get("permission_denials") or []:
                self._q.put({"type": "permission", "tool": _pretty(d.get("tool_name", "")), "decision": "denied"})
            if msg.get("is_error"):
                self._q.put({"type": "error", "text": str(msg.get("result") or msg.get("subtype"))})
            self._q.put({"type": "done", "stats": {"seconds": round((msg.get("duration_ms") or 0) / 1000, 1),
                                                   "turns": msg.get("num_turns"),
                                                   "cost_usd": msg.get("total_cost_usd")}})
            self._q.put(_DONE)

    def send(self, text: str) -> Iterator[dict]:
        if not self.proc or not self.proc.alive():
            self.start()
        _drain(self._q)
        self.proc.send({"type": "user", "message": {"role": "user", "content": text}})
        yield from _iterate(self._q)

    def cancel(self):
        if self.proc and self.proc.alive():
            self.proc.send({"type": "control_request", "request_id": f"cancel-{time.time()}",
                            "request": {"subtype": "interrupt"}})

    def close(self):
        if self.proc:
            self.proc.kill()


def _pretty(name: str) -> str:
    return name.replace("mcp__uiagent__", "") if name else "tool"


CONVERSATIONS = {"copilot": CopilotConversation, "claude": ClaudeConversation}


# =========================================================================== sign-in

def status(provider: str, deep: bool = False, host: Optional[str] = None) -> dict:
    """Sign-in state. Copilot: from its config; deep=True also opens an ACP session to prove it works."""
    if provider == "claude":
        path = exe("claude")
        if not path:
            return {"installed": False, "signed_in": False, "detail": "Install Claude Code: https://claude.com/claude-code"}
        try:
            out = subprocess.run([path, "auth", "status"], capture_output=True, text=True, encoding="utf-8",
                                 timeout=30, creationflags=NO_WINDOW).stdout
            d = json.loads(out)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            return {"installed": True, "signed_in": False, "detail": f"claude auth status failed: {e}"}
        method = d.get("authMethod") or ""
        return {"installed": True, "signed_in": bool(d.get("loggedIn")),
                "account": d.get("email") or d.get("orgName"),
                "plan": d.get("subscriptionType") or ("API key" if "api" in method.lower() else method),
                "detail": f"{method} via {d.get('apiProvider', '')}".strip(),
                "expires": d.get("loginExpiresAt")}
    found = copilotcli.status()                       # which program (source, path, version), or what is missing
    if not found["installed"]:
        return {**found, "signed_in": False}
    from . import connect as K
    cfg = K.config(found["copilot_home"])
    last = cfg.get("lastLoggedInUser") or {}
    chosen = copilotcli.token_env()
    chosen = chosen if os.environ.get(chosen or "-") else ""
    ignored = [k for k in copilotcli.env_tokens() if k != chosen]   # names only, never a value
    host = host or last.get("host") or None
    try:
        host = K.host_of(host)                         # None for github.com
    except ValueError:
        pass                                           # a host saved before it was checked: shown as it is
    notes = [f"signed in with the token in {chosen} (setting copilot_token_env)"] if chosen else []
    if ignored:
        notes.append(f"{', '.join(ignored)} {'is' if len(ignored) == 1 else 'are'} set in your environment; uiagent does "
                     f"not pass {'it' if len(ignored) == 1 else 'them'} to Copilot (to sign in with one: uiagent provider "
                     f"connect copilot --use-env {ignored[0]})")
    res = {**found, "signed_in": bool(last or chosen), "connected": bool(last or chosen), "account": last.get("login"),
           "host": host or "https://github.com", "kind": K.kind(host), "token_env": chosen or None,
           "env_tokens": copilotcli.env_tokens(),
           "users": [{"login": u.get("login"), "host": u.get("host")} for u in cfg.get("loggedInUsers", [])],
           "detail": "; ".join(notes)}
    if deep:
        conv = CopilotConversation(str(Path.home()), "", None, (), host=host)
        try:
            conv.start()
            res.update(signed_in=True, connected=True, verified=True, models=len(conv.models),
                       model_ids=[m["id"] for m in conv.models])
        except RuntimeError as e:
            res.update(signed_in=False, connected=False, verified=False, detail=K.explain(str(e)))
        finally:
            conv.close()
    return res


def start_console(args: list, env: Optional[dict] = None) -> None:
    """Start a program in its own console on the user's desktop. A child inherits its parent's Win32 desktop, and
    the engine may run on a hidden one, where nobody could finish the sign-in. (subprocess can't name a desktop.)
    `env`: its whole environment (default: this process's)."""
    import win32process
    si = win32process.STARTUPINFO()
    si.lpDesktop = r"WinSta0\Default"
    with outside() as flags:
        win32process.CreateProcess(None, subprocess.list2cmdline(args), None, None, False, NEW_CONSOLE | flags,
                                   env, None, si)


def login(provider: str, host: Optional[str] = None) -> dict:
    """Open the CLI's own sign-in in a console window (browser/device flow). The user finishes there."""
    if provider == "claude":
        path = exe("claude")
        args = [path, "auth", "login"]
        if not path:
            raise RuntimeError("claude CLI is not installed")
        start_console(args)
    else:
        cli = copilotcli.find()
        args = [cli.path, "login"] + (["--host", host] if host else [])
        start_console(args, cli.environ())
    return {"started": " ".join(Path(args[0]).stem if i == 0 else a for i, a in enumerate(args))}


def login_with_token(token: str, host: Optional[str] = None) -> dict:
    """Copilot only: `copilot login --with-token` stores a fine-grained PAT (Copilot Requests permission)."""
    from . import connect as K
    from ..runlog import hide_secrets
    token = K.check_token(token)                                 # ValueError: none, or a classic ghp_ token
    cli = copilotcli.find()
    args = [cli.path, "login", "--with-token"] + (["--host", host] if host else [])
    p = subprocess.run(args, input=token + "\n", capture_output=True, text=True, encoding="utf-8",
                       timeout=60, creationflags=NO_WINDOW, env=cli.environ())
    if p.returncode != 0:
        said = hide_secrets((p.stderr or p.stdout or "copilot login failed").replace(token, "<SECRET>"))
        raise RuntimeError(K.explain(said.strip()[-400:]))
    return {"ok": True, "account": K.account(cli.env["COPILOT_HOME"])}


def logout(provider: str) -> dict:
    if provider != "claude":
        raise RuntimeError("Copilot CLI has no logout command (only /logout inside `copilot`). To remove uiagent's own "
                           "sign-in: uiagent provider disconnect copilot")
    subprocess.run([exe("claude"), "auth", "logout"], capture_output=True, timeout=30, creationflags=NO_WINDOW)
    return {"ok": True}
