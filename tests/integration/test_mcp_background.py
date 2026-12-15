"""`uiagent mcp --background` on a real hidden desktop (UIAGENT_BACKGROUND=1; `UIAGENT_EXE`: the built exe): every tool
over stdio on the WinForms demo app, the already-open question, and a Studio chat of the engine on the user's desktop.
UIAGENT_BACKGROUND_CHAT=1 also asks the signed-in Claude Code to work in Notepad++ (one short chat with the config entry
of `mcp-config --background`, one through Studio). Nothing may show on the user's screen."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

import pytest

from uiagent import background as B
from uiagent.mcp_server import TOOLS

from .conftest import DEMO, ROOT
from .test_background import DESKTOP, EXE, Watch, cli, hidden, need_closed, npp_session, npp_settings, until  # noqa: F401 - hidden: autouse

pytestmark = pytest.mark.skipif(not os.environ.get("UIAGENT_BACKGROUND"), reason="set UIAGENT_BACKGROUND=1")
UIAGENT = [EXE] if EXE else [sys.executable, "-m", "uiagent"]


class Mcp:
    """An MCP client on the server's stdio."""

    def __init__(self, env):
        self.p = subprocess.Popen([*UIAGENT, "mcp", "--background"], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n, self.used = 0, set()
        self.info = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "pytest"}})

    def rpc(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        m = json.loads(self.p.stdout.readline())
        assert m["id"] == self.n
        return m["result"]

    def __call__(self, tool, error=False, **args):
        self.used.add(tool)
        r = self.rpc("tools/call", {"name": tool, "arguments": args})
        c = r["content"][0]
        assert r.get("isError", False) is error, (tool, c)
        return c.get("text") or c

    def close(self):
        self.p.stdin.close()
        assert self.p.wait(30) == 0


@pytest.fixture
def demo_app(tmp_path):
    """The demo app registered in a workspace as a program of its own, and the server's environment."""
    title = f"mcp demo {uuid.uuid4().hex[:6]}"
    d = tmp_path / "apps" / "demo"
    d.mkdir(parents=True)
    (d / "demo.cmd").write_text(f'@powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{DEMO}" -Title "{title}"\n')
    (d / "app.json").write_text(json.dumps({"id": "demo", "name": "Demo", "window": f"^{title}$",
                                            "exe": str(d / "demo.cmd")}), encoding="utf-8")
    env = dict(os.environ, UIAGENT_WORKSPACE=str(tmp_path), UIAGENT_STUDIO_DIR=str(tmp_path / "studio"),
               UIAGENT_LOG=str(tmp_path / "run.jsonl"), UIAGENT_MAP_DIR=str(tmp_path / "maps"),
               UIAGENT_APP_MODEL=str(d), UIAGENT_DESKTOP=DESKTOP)
    env.pop("UIAGENT_AGENT", None)
    return title, env


def test_every_tool_works_over_stdio_on_the_hidden_desktop(demo_app, tmp_path):
    title, env = demo_app
    with Watch() as seen:
        mcp = Mcp(env)
        assert "hidden desktop" in mcp.info["instructions"]
        assert len(mcp.rpc("tools/list")["tools"]) == len(TOOLS)
        assert title not in mcp("ui_windows")
        mcp("ui_log", kind="plan", text="look at every tool")
        assert "explore=true" in json.loads(mcp("ui_start", app="demo"))["app_model"]      # started, and to be asked about
        assert "ask the user" in mcp("ui_explore", error=True).lower()
        assert cli("background", "close")
        assert json.loads(mcp("ui_start", app="demo", explore=True))["started"] is False
        at = json.loads(mcp("ui_start", app="demo"))
        assert at["started"] and at["window"] == title
        assert {w["desktop"] for w in B.windows() if w["title"] == title} == {DESKTOP}
        assert json.loads(mcp("ui_start", app="Demo"))["started"] is False
        mcp("ui_attach", window=f"^{title}$")
        assert "#add" in mcp("ui_snapshot", interactive_only=True)
        assert "add" in mcp("ui_find", selector="button#add")
        mcp("ui_describe", target="button#add")
        mcp("ui_recipe_start", name="add")
        mcp("ui_act", action="set_value", target='edit[label="Project name"]', value="Delta",
            expect=[{"target": "button#add", "state": "enabled"}])
        mcp("ui_act", action="click", target="button#add")
        mcp("ui_recipe_save", path="add.json")
        mcp("ui_wait", target="button#add", state="disabled")
        assert json.loads(mcp("ui_verify", checks=[{"target": "text#status", "name": "Added Delta"}]))["ok"]
        assert "Added Delta" in mcp("ui_read", target="text#status")
        mcp("ui_recipe_run", recipe=str(tmp_path / "apps" / "demo" / "recipes" / "add.json"))
        assert "Clear list" in mcp("ui_menu", path="File")
        mcp("ui_batch", steps=[{"do": "menu", "value": "Help > About..."},
                               {"do": "click", "target": 'window "About demo" >> button "OK"'}])
        mcp("ui_explore")
        assert "About demo" in mcp("ui_map")
        mcp("ui_goto", screen="About demo")
        assert mcp("ui_screenshot")["mimeType"] == "image/png"
        mcp("ui_act", action="click", target='window "About demo" >> button "OK"')
        mcp("ui_park", on=True)
        mcp("ui_park", on=False)
        assert mcp("ui_capability", query="add a project").startswith("none")
        assert "UIAGENT_AGENT" in mcp("ui_learn", error=True, goal="add a project")
        assert "never recorded" in mcp("ui_note_screen", error=True, screen="Nowhere")
        mcp("ui_note_capability", capability={"name": "add", "goal": "add a project", "steps": [
            {"do": "click", "target": "button#add"}], "postcondition": [{"target": "text#status", "state": "exists"}]})
        mcp("ui_note_online", topic="demo", summary="a demo")
        mcp("ui_note_project", project="p", entries=[{"name": "n", "kind": "text", "value": "v"}])
        mcp("ui_policy", policy="headless")
        assert "hidden desktop" in mcp("ui_policy", error=True, policy="mouse")
        mcp("ui_act", error=True, action="click", target='button "Nowhere"')
        mcp("ui_log", kind="result", ok=False, text="stopped on purpose")
        assert mcp.used == {t[0] for t in TOOLS}
        mcp.close()
        report = cli("report", str(tmp_path / "run.jsonl"))
        assert "stopped on purpose" in report and "look at every tool" in report and "Nowhere" in report
        assert title in json.dumps(json.loads(cli("background", "list", "--json")))     # it stays open, and is known
        assert "closed" in cli("background", "close")
    seen.check("\0")


def test_the_server_ends_with_its_client(demo_app):
    """A client that ends the process it started (the one on the user's desktop) leaves none behind."""
    _, env = demo_app
    mcp = Mcp(env)
    mine = [p for p, parent in B._parents().items() if parent == mcp.p.pid]
    assert mine
    mcp.p.kill()
    mcp.p.stdin.close()
    until(lambda: not any(B.running_since(p) for p in mine), 20)


def test_an_app_open_elsewhere_is_a_question(demo_app, tmp_path):
    """Open on a second hidden desktop, which the rule treats as it does the user's."""
    title, env = demo_app
    (tmp_path / "apps" / "open").mkdir()                # known by its title: its process is powershell.exe
    (tmp_path / "apps" / "open" / "app.json").write_text(json.dumps({"name": "Demo", "window": f"^{title}$"}))
    first, second = Mcp(dict(env, UIAGENT_DESKTOP=DESKTOP + "-other")), Mcp(env)
    try:
        first("ui_start", app="demo")
        said = second("ui_start", error=True, app="open")
        assert "already open" in said and "new_instance=true" in said
        assert {w["desktop"] for w in B.windows() if w["title"] == title} == {DESKTOP + "-other"}
    finally:
        first.close()
        second.close()
        cli("background", "close", "--force", desktop=DESKTOP + "-other")


# ------------------------------------------------------------------ Claude Code and Notepad++

chat = pytest.mark.skipif(not os.environ.get("UIAGENT_BACKGROUND_CHAT"), reason="set UIAGENT_BACKGROUND_CHAT=1")
TASK = ("Use only the uiagent tools. Start the registered app notepad-plus-plus with ui_start. Open a new tab with the menu "
        "File > New, type the text {text} into the text area (a pane of class Scintilla, action type) and read it back. "
        "Then close that tab with File > Close and answer No to saving. Don't touch other tabs. "
        "Answer with one line: READ: <the text you read back>.")


@pytest.fixture
def npp(tmp_path):
    """Notepad++ registered as a separate instance with its own settings folder, so the user's tabs, notes and settings are
    never involved. Skipped while the user has it open: the already-open rule would ask."""
    need_closed("notepad++.exe")
    before = npp_session()
    d = tmp_path / "apps" / "notepad-plus-plus"
    npp_settings(d / "settings")
    app = json.loads((ROOT / "workspace" / "apps" / "notepad-plus-plus" / "app.json").read_text(encoding="utf-8"))
    (d / "npp.cmd").write_text(f'@start "" "{app["exe"]}" -multiInst -nosession "-settingsDir={d / "settings"}"\n')
    app = {**app, "exe": str(d / "npp.cmd")}
    (d / "app.json").write_text(json.dumps(app), encoding="utf-8")
    with Watch() as seen:
        yield app
        if B.started():
            cli("background", "close")
    seen.check("notepad++.exe")
    assert npp_session() == before


@chat
def test_claude_code_types_and_reads_in_notepad_plus_plus(npp, tmp_path):
    (tmp_path / "studio").mkdir()
    (tmp_path / "studio" / "explore-first.json").write_text('{"notepad-plus-plus": "no"}')     # the user's answer
    config, text = tmp_path / "mcp.json", f"uiagent-{uuid.uuid4().hex[:8]}"
    cli("mcp-config", "--background", "--log", str(tmp_path / "log"), "--out", str(config))
    p = subprocess.run([shutil.which("claude"), "-p", TASK.format(text=text), "--mcp-config", str(config),
                        "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__uiagent", "--model", "sonnet",
                        "--no-session-persistence"], cwd=tmp_path, env=dict(os.environ, UIAGENT_WORKSPACE=str(tmp_path),
                                                                UIAGENT_STUDIO_DIR=str(tmp_path / "studio")), capture_output=True, text=True, encoding="utf-8",
                       timeout=400, stdin=subprocess.DEVNULL)
    assert f"READ: {text}" in p.stdout.replace("`", ""), p.stdout + p.stderr
    log = next((tmp_path / "log").glob("*.jsonl")).read_text(encoding="utf-8")
    assert "ui_start" in log and "mcp.init" in log
    print(p.stdout, sorted(set(re.findall(r'"tool": "(\w+)"', log))))


@chat
def test_a_studio_chat_works_in_the_background_and_asks_for_approval(npp, tmp_path):
    """The engine is on this desktop; only the chat's server is on the hidden one."""
    from uiagent.studio.client import Client
    env = dict(os.environ, UIAGENT_STUDIO_DIR=str(tmp_path / "studio"), UIAGENT_STUDIO_PORT="0", UIAGENT_DESKTOP=DESKTOP,
               UIAGENT_MODEL_DIR=str(tmp_path / "models"), UIAGENT_DOCS_ROOT=str(tmp_path / "docs"),
               UIAGENT_LOG=str(tmp_path / "logs"))
    env.pop("UIAGENT_STUDIO_URL", None)

    def ui(*args):
        p = subprocess.run([*UIAGENT, *args, "--json"], cwd=ROOT, env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=500)
        assert p.returncode == 0, p.stdout + p.stderr
        return json.loads(p.stdout)
    text = f"uiagent-{uuid.uuid4().hex[:8]}"
    try:
        assert ui("engine", "start")["desktop"] != DESKTOP
        a = Client(ui("engine", "status")["url"]).post("/api/apps", body={k: npp[k] for k in ("name", "exe", "process", "window")})
        ui("author", "new", a["id"], "--provider", "claude", "--model", "sonnet", "--background", "--no-explore")
        said = ui("author", "say", f"Start the app, open a new tab (menu File > New) and type {text} into its text area. Then "
                                   "run the menu entry Run > Run... once; if it needs approval, stop and tell me. No Script.")
        tools = [e.get("name") for e in said["events"] if e.get("type") == "tool"]
        assert "ui_start" in tools
        windows = [w for w in B.windows() if w["process"].lower() == "notepad++.exe" and w["visible"]]
        assert windows and {w["desktop"] for w in windows} == {DESKTOP}
        assert text in cli("snapshot", "--process", "notepad++.exe", "--background")
        assert [r for r in said["approvals"] if "Run" in r["text"]], said
        ui("author", "deny")
        ui("author", "say", "I said no. Close the new tab with File > Close and answer No to saving. Nothing else.")
        until(lambda: text not in cli("snapshot", "--process", "notepad++.exe", "--background"), 10)
    finally:
        ui("engine", "stop", "--force")
