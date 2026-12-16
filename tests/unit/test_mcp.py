import json
import os
import subprocess
import sys
from pathlib import Path

from uiagent.mcp_server import TOOLS, Server

ROOT = Path(__file__).resolve().parents[2]


class FakeSession:
    policy = "no-input"

    def snapshot(self, root=None, **kw):
        return '[app] app "x"\n  [e1] window "W"'

    def act(self, action, target, value, **kw):
        if target == "missing":
            raise LookupError("nothing matches 'missing'. Did you mean: ...")
        return {"ok": True, "method": "invoke", "changes": ["~ x"]}

    def screenshot(self, target=None):
        return b"\x89PNG fake"


def rpc(srv, method, params=None, id_=1):
    return srv.handle({"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


def test_initialize_negotiates_version_and_sends_instructions():
    srv = Server(FakeSession())
    r = rpc(srv, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in r["result"]["capabilities"]
    assert "no-input" in r["result"]["instructions"]
    r = rpc(srv, "initialize", {"protocolVersion": "1999-01-01"})
    assert r["result"]["protocolVersion"] >= "2025"


def test_notifications_get_no_reply():
    assert Server(FakeSession()).handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_tools_list_has_valid_schemas():
    r = rpc(Server(FakeSession()), "tools/list")
    tools = r["result"]["tools"]
    assert {t["name"] for t in tools} == {t[0] for t in TOOLS}
    for t in tools:
        assert t["inputSchema"]["type"] == "object" and t["description"]


def test_tool_call_success_and_error_go_back_as_content():
    srv = Server(FakeSession())
    ok = rpc(srv, "tools/call", {"name": "ui_act", "arguments": {"action": "click", "target": "e1"}})
    assert ok["result"]["isError"] is False
    assert json.loads(ok["result"]["content"][0]["text"])["method"] == "invoke"
    bad = rpc(srv, "tools/call", {"name": "ui_act", "arguments": {"action": "click", "target": "missing"}})
    assert bad["result"]["isError"] is True and "Did you mean" in bad["result"]["content"][0]["text"]
    unknown = rpc(srv, "tools/call", {"name": "nope", "arguments": {}})
    assert unknown["result"]["isError"] is True


def test_snapshot_is_plain_text_and_screenshot_is_image():
    srv = Server(FakeSession())
    snap = rpc(srv, "tools/call", {"name": "ui_snapshot", "arguments": {}})
    assert snap["result"]["content"][0]["text"].startswith("[app]")
    img = rpc(srv, "tools/call", {"name": "ui_screenshot", "arguments": {}})
    assert img["result"]["content"][0]["type"] == "image"


def test_unknown_method_is_jsonrpc_error():
    r = rpc(Server(FakeSession()), "resources/list")
    assert r["error"]["code"] == -32601


def test_stdio_server_process_handshake():
    """The real entry point: python -m uiagent mcp, speaking newline-delimited JSON-RPC."""
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "ui_windows", "arguments": {}}},
    ]
    p = subprocess.run([sys.executable, "-m", "uiagent", "mcp"], cwd=ROOT,
                       env=dict(os.environ, UIAGENT_LOG="off"),   # the server logs by default (test_runlog.py)
                       input="\n".join(json.dumps(m) for m in msgs) + "\n",
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    assert [m["id"] for m in lines] == [1, 2, 3], p.stdout + p.stderr
    assert lines[0]["result"]["serverInfo"]["name"] == "uiagent"
    assert len(lines[1]["result"]["tools"]) == len(TOOLS)
    windows = json.loads(lines[2]["result"]["content"][0]["text"])
    assert lines[2]["result"]["isError"] is False
    assert isinstance(windows, list) and all("title" in w for w in windows)     # none on a desktop without windows


def test_a_leading_byte_order_mark_is_skipped(monkeypatch):
    """Windows PowerShell sends a UTF-8 BOM first on redirected stdin (code page 65001): the first message still counts."""
    import io

    from uiagent import mcp_server
    monkeypatch.setenv("UIAGENT_LOG", "off")
    monkeypatch.setattr(mcp_server.sys, "stdout", mcp_server.sys.stdout)       # serve() points sys.stdout at stderr
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "id": 2, "method": "ping"}]
    out = io.StringIO()
    mcp_server.serve(io.StringIO("\ufeff" + "\n".join(json.dumps(m) for m in msgs) + "\n"), out)
    assert [json.loads(x) for x in out.getvalue().splitlines()] == [{"jsonrpc": "2.0", "id": 1, "result": {}},
                                                                     {"jsonrpc": "2.0", "id": 2, "result": {}}]
