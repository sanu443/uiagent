"""A fake `claude` for the LLM group's own checks (`--llm-fake`, and the group's test that must fail): it speaks the
stream-json that Studio's provider reads, starts the uiagent MCP server from `--mcp-config` as the real CLI does, and
answers each message from fixed rules instead of an LLM. Built into `claude.exe` by `llm.fake_bin` (a launcher with
this file appended, so arguments arrive unchanged) in `<folder>/bin/`. Never imports uiagent. Its drafts come from that
`<folder>` (`<process>.json`: notepad++.json, eclipse.json); every message it gets is appended to `messages.jsonl` there.

Rules, by the words of the message:
- "auth status" as arguments: signed in.
- "make a script" (any case): attach to the app over MCP, fire one menu entry (Notepad++: File > New; Eclipse: File >
  New > Project..., then close that wizard),
  then answer with the draft in a uiagent-script block. "without trying": the draft without any tool call.
- anything else: a short answer naming the message's number in this conversation.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

FAKE = Path(sys.argv[0]).resolve().parent.parent       # the launcher runs this as `python claude.exe ARGS`


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def say(text):
    for i in range(0, len(text), 200):
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                               "delta": {"type": "text_delta", "text": text[i:i + 200]}}})


class Mcp:
    """The uiagent MCP server named in --mcp-config, as a JSON-RPC client over stdio."""

    def __init__(self, config: str):
        spec = json.loads(config)["mcpServers"]["uiagent"]
        self.p = subprocess.Popen([spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  env={**os.environ, **spec.get("env", {})}, text=True, encoding="utf-8",
                                  creationflags=0x08000000)
        self.n = 0
        self.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                    "clientInfo": {"name": "fake-claude", "version": "1"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()

    def request(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        while True:
            m = json.loads(self.p.stdout.readline())
            if m.get("id") == self.n:
                return m.get("result") or {"isError": True, "content": [{"type": "text", "text": str(m.get("error"))}]}

    def call(self, name, args):
        """One tool call, shown as the real CLI shows it: a tool_use, then its tool_result."""
        tid = f"toolu_{self.n + 1}_{int(time.time() * 1000) % 100000}"
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": f"mcp__uiagent__{name}",
                                                           "input": args}]}})
        r = self.request("tools/call", {"name": name, "arguments": args})
        text = "\n".join(c.get("text", "") for c in r.get("content", []))
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text,
                                                      "is_error": bool(r.get("isError"))}]}})
        return text


def main():
    args = sys.argv[1:]
    if args[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True, "authMethod": "fake", "email": "fake@example.invalid"}))
        return
    if "--version" in args:
        print("0.0.0 (fake Claude Code)")
        return
    config = args[args.index("--mcp-config") + 1] if "--mcp-config" in args else None
    chat = json.loads(config)["mcpServers"]["uiagent"].get("env", {}) if config else {}    # the chat's app, as the server gets it
    mcp = None
    count = 0
    out({"type": "system", "subtype": "init", "model": "fake", "mcp_servers": [{"name": "uiagent", "status": "connected"}]})
    for line in sys.stdin:
        msg = json.loads(line)
        if msg.get("type") != "user":
            continue
        content = msg["message"]["content"]
        text = content if isinstance(content, str) else " ".join(c.get("text", "") for c in content)
        count += 1
        with open(FAKE / "messages.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), "n": count, "text": text}) + "\n")
        low = text.lower()
        started = time.time()
        if "make a script" in low:
            app = chat.get("UIAGENT_APP_ID", "")
            if "without trying" not in low and config:
                mcp = mcp or Mcp(config)
                mcp.call("ui_attach", {"process": chat.get("UIAGENT_APP_PROCESS", "")})
                if "notepad" in app:
                    mcp.call("ui_act", {"action": "menu", "value": "File > New"})
                else:
                    mcp.call("ui_act", {"action": "menu", "value": "File > New > Project..."})
                    mcp.call("ui_wait", {"target": 'window "New Project"', "timeout": 30})
                    mcp.call("ui_act", {"action": "close", "target": 'window "New Project"'})
            process = chat.get("UIAGENT_APP_PROCESS", "").lower().removesuffix(".exe")
            draft = (FAKE / f"{process}.json").read_text(encoding="utf-8")
            say(f"I tried the steps. Here is the Script:\n\n```uiagent-script\n{draft}\n```\n")
        else:
            say(f"Message {count} of this conversation: noted.")
        out({"type": "result", "subtype": "success", "is_error": False, "result": "",
             "duration_ms": int((time.time() - started) * 1000), "num_turns": 1, "total_cost_usd": 0})


if __name__ == "__main__":
    main()
