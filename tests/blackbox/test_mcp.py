"""Group "mcp": driving apps through the exe's MCP server (`mcp`, a scripted JSON-RPC client on its stdio, no LLM) and
through `call` with named sessions, as AGENT_MANUAL.md promises (`mcp`, `mcp-config`, `report`; COMMAND REFERENCE `call`
and `session`; CALL; MCP TOOLS). Exit codes of `call` and `session`: 0 done; 1 the tool failed, a check does not
hold, the session is over or unknown; 2 a question."""
import json
import queue
import re
import subprocess
import threading
import uuid

import pytest

from .box import ROOT, find, walk

NPP = "notepad-plus-plus"
PANE = 'pane[class="Scintilla"]:visible'                 # Notepad++'s text area; `type` works on it, its text is its name
MANUAL = (ROOT / "AGENT_MANUAL.md").read_text(encoding="utf-8")


def manual_tools() -> tuple:
    """The MCP tools the manual names: the `call` entries of COMMAND REFERENCE, and the table of MCP TOOLS."""
    reference = MANUAL.split("### `call`", 1)[1].split("### `session`", 1)[0]
    table = MANUAL.split("\n## MCP TOOLS\n", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"^call (ui_\w+)", reference, re.M)), set(re.findall(r"`(ui_\w+)`", table))


class Mcp:
    """A scripted MCP client on the stdio of `uiagent.exe mcp ARGS` started in the Box (or of COMMAND from a config
    entry). Every answer is waited for at most `seconds`, so a server that hangs fails the test instead of the run."""

    def __init__(self, box, *args, command=None, env=None, first: str = "", seconds=120):
        if command:
            self.p = subprocess.Popen(command, cwd=box.dir, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                      creationflags=subprocess.CREATE_NO_WINDOW)
            box.own(self.p.pid)
        else:
            self.p = box.popen("mcp", *args, stdin=subprocess.PIPE, env=env)
        self.seconds, self.n, self.used, self.lines = seconds, 0, set(), queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self.p.stderr.read, daemon=True).start()       # never let stderr fill up
        self.info = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "blackbox"}}, before=first)
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self):
        for line in self.p.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send(self, msg, before=""):
        self.p.stdin.write(before + json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def answer(self) -> dict:
        try:
            line = self.lines.get(timeout=self.seconds)
        except queue.Empty:
            raise AssertionError(f"the server did not answer in {self.seconds} s") from None
        assert line is not None, f"the server ended (exit {self.p.poll()})"
        return json.loads(line)

    def rpc(self, method, params=None, before=""):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}, before)
        m = self.answer()
        assert m["id"] == self.n and "result" in m, m
        return m["result"]

    def __call__(self, tool, error=False, **args):
        """Call a tool; asserts that it failed (`error=True`) or worked. The text of its answer (an image: the item)."""
        self.used.add(tool)
        r = self.rpc("tools/call", {"name": tool, "arguments": args})
        c = r["content"][0]
        assert r.get("isError", False) is error, (tool, args, c)
        return c.get("text") or c

    def close(self):
        """End the server as a client does: close its stdin. It must end with exit 0."""
        self.p.stdin.close()
        assert self.p.wait(60) == 0


def register_demo(box) -> str:
    """The demo app registered in the Box's workspace as `demo`, started by a .cmd (its process is powershell.exe, so it is
    known by its window title). Returns the title."""
    from .box import DEMO
    title = f"bb mcp demo {uuid.uuid4().hex[:6]}"
    d = box.workspace / "apps" / "demo"
    d.mkdir(parents=True)
    (d / "demo.cmd").write_text(f'@powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{DEMO}" -Title "{title}"\n',
                                encoding="utf-8")
    (d / "app.json").write_text(json.dumps({"id": "demo", "name": "Demo", "window": f"^{title}$", "exe": str(d / "demo.cmd")}),
                                encoding="utf-8")
    return title


def names(line) -> list:
    """The names of the top-level windows in a tree line."""
    return sorted(w["name"] for w in line["windows"])


def scintilla_text(line) -> list:
    return [e["name"] for e in walk(line["windows"]) if e["class"] == "Scintilla" and not e["states"]["offscreen"]]


# ------------------------------------------------------------------ the MCP server


def test_the_server_lists_the_manuals_tools_and_each_one_works(box):
    reference, table = manual_tools()
    title = register_demo(box)
    mcp = Mcp(box, "--background")
    listed = {t["name"] for t in mcp.rpc("tools/list")["tools"]}
    assert listed == reference, f"server only: {listed - reference}, manual only: {reference - listed}"
    assert listed == table, f"not in the table of MCP TOOLS: {listed - table}; not a tool: {table - listed}"
    assert "hidden desktop" in mcp.info["instructions"]
    mcp("ui_log", kind="plan", text="call every tool once")
    assert title not in mcp("ui_windows")
    asked = json.loads(mcp("ui_start", app="demo"))
    assert "explore=true" in asked["app_model"]                        # started, and the user is to be asked
    assert "ask the user" in mcp("ui_explore", error=True).lower()
    assert json.loads(mcp("ui_start", app="demo", explore=True))["started"] is False      # the answer, kept; it runs
    assert title in mcp("ui_windows")
    mcp("ui_attach", window=f"^{title}$")
    assert "#add" in mcp("ui_snapshot", interactive_only=True)
    assert "button#add" in mcp("ui_find", selector="button#add")
    assert "click" in mcp("ui_describe", target="button#add")
    mcp("ui_recipe_start", name="add")
    mcp("ui_act", action="set_value", target='edit[label="Project name"]', value="Delta",
        expect=[{"target": "button#add", "state": "enabled"}])
    mcp("ui_act", action="click", target="button#add")
    recipe = box.dir / "add.recipe.json"
    mcp("ui_recipe_save", path=str(recipe))
    assert recipe.exists()
    mcp("ui_wait", target="button#add", state="disabled")
    assert json.loads(mcp("ui_verify", checks=[{"target": "text#status", "name": "Added Delta"}]))["ok"]
    assert "Added Delta" in mcp("ui_read", target="text#status")
    mcp("ui_recipe_run", recipe=str(recipe))
    assert "Clear list" in mcp("ui_menu", path="File")
    mcp("ui_batch", steps=[{"do": "menu", "value": "Help > About..."},
                           {"do": "click", "target": 'window "About demo" >> button "OK"'}])
    mcp("ui_explore")
    assert "About demo" in mcp("ui_map")
    mcp("ui_goto", screen="About demo")
    assert mcp("ui_screenshot")["mimeType"] == "image/png"
    mcp("ui_act", action="close", target='window "About demo"')
    mcp("ui_park", on=True)
    mcp("ui_park", on=False)
    assert mcp("ui_capability", query="add a project").startswith("none")
    assert "UIAGENT_AGENT" in mcp("ui_learn", error=True, goal="add a project")
    # a Screen card needs a screen that an Exploration recorded, not one of ui_explore's map
    assert "never recorded" in mcp("ui_note_screen", error=True, screen="About demo", purpose="Shows the version")
    mcp("ui_note_capability", capability={"name": "add", "goal": "add a project", "steps": [
        {"do": "click", "target": "button#add"}], "postcondition": [{"target": "text#status", "state": "exists"}]})
    mcp("ui_note_online", topic="demo", summary="a demo app")
    mcp("ui_note_project", project="p", entries=[{"name": "n", "kind": "text", "value": "v"}])
    mcp("ui_policy", policy="no-input")
    mcp("ui_log", kind="result", ok=True, text="every tool called")
    assert mcp.used == listed
    mcp.close()
    with box.witness(window=f"^{title}$") as w:                  # what the tools did is still there
        w.until(lambda x: find(x, role="listitem", name="Delta (Library)"))


def test_over_mcp_notepad_plus_plus_types_and_reads_back(box):
    box.notepad_pp_app()
    text = f"typed over mcp {uuid.uuid4().hex[:6]}"
    mcp = Mcp(box, "--background")
    started = json.loads(mcp("ui_start", app=NPP, new_instance=True, explore=False))
    assert started["started"] and "Notepad++" in started["window"]
    [npp] = [x for x in box.background() if x["process"].lower() == "notepad++.exe"]
    box.own(npp["pid"])
    with box.witness(process="notepad++.exe", pid=npp["pid"]) as w:
        empty = w.until(lambda x: scintilla_text(x) == [""])
        assert 'tabitem "new 1" {selected}' in mcp("ui_snapshot")
        mcp("ui_act", action="type", target=PANE, value=text)
        assert text in mcp("ui_read", target=PANE)
        typed = w.until(lambda x: scintilla_text(x) == [text])
        assert empty < typed
        assert find(w.lines[typed], role="window", name="*new 1 - Notepad++")      # the app marks the tab changed
    mcp.close()


def test_a_byte_order_mark_before_the_first_message_is_skipped(box):
    """Windows PowerShell sends a UTF-8 BOM first on redirected stdin (code page 65001); found by ticket 12."""
    mcp = Mcp(box, first="﻿")
    assert mcp.info["serverInfo"]["name"] == "uiagent"
    assert mcp.rpc("ping") == {}
    mcp.close()


def test_the_client_can_say_no(box):
    """The group's test that must fail: a tool that failed is not taken for one that worked."""
    mcp = Mcp(box)
    with pytest.raises(AssertionError, match="nothing matches|no app|attach"):
        mcp("ui_act", action="click", target='button "Nowhere 7f3a"')
    mcp.close()


def test_mcp_config_starts_the_server_and_report_describes_a_failed_call(box):
    config, log = box.dir / "mcp.json", box.dir / "mcp-logs"
    box.run("mcp-config", "--background", "--log", log, "--out", config)
    entry = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["uiagent"]
    assert entry["type"] == "stdio" and entry["args"] == ["mcp", "--background"]
    env = {**box.env(), **entry["env"]}                                  # as a client starts it: its env over the caller's
    mcp = Mcp(box, command=[entry["command"], *entry["args"]], env=env)
    assert {t["name"] for t in mcp.rpc("tools/list")["tools"]} == manual_tools()[0]
    title = box.demo().window
    mcp("ui_attach", window=title)
    mcp("ui_log", kind="plan", text="click a button that is not there")
    said = mcp("ui_act", error=True, action="click", target='button "Nowhere 7f3a"')
    assert "Nowhere 7f3a" in said
    mcp("ui_log", kind="result", ok=False, text="stopped: no such button")
    mcp.close()
    [file] = log.glob("*.jsonl")
    report = box.run("report", file).out
    assert "ui_act" in report and "Nowhere 7f3a" in report and "stopped: no such button" in report
    assert 'button "Add"' in report                                     # what the app showed instead


# ------------------------------------------------------------------ `call` and sessions


def call(box, session, tool, *args, ok=0):
    return box.run("call", tool, "--session", session, *args, ok=ok)


def test_call_keeps_the_attachment_and_refs_between_commands(box):
    box.notepad_pp_app()
    text = f"typed by call {uuid.uuid4().hex[:6]}"
    call(box, "n", "ui_start", "--app", NPP, "--new-instance", "--no-explore", "--background")
    [npp] = [x for x in box.background() if x["process"].lower() == "notepad++.exe"]
    box.own(npp["pid"])
    with box.witness(process="notepad++.exe", pid=npp["pid"]) as w:
        empty = w.until(lambda x: scintilla_text(x) == [""])
        [ref] = re.findall(r"\[(e\d+)\]", call(box, "n", "ui_find", "--selector", PANE).out)
        call(box, "n", "ui_act", "--action", "type", "--target", ref, "--value", text)      # the ref of another command
        assert text in call(box, "n", "ui_read", "--target", ref).out
        typed = w.until(lambda x: scintilla_text(x) == [text])
        assert empty < typed
    listed = box.run("session", "list", "--json").json()["sessions"]
    assert [s["name"] for s in listed if not s["name"].startswith("read-")] == ["n"]      # (read-: the Witness's)
    box.run("session", "detach", "n")


def test_two_sessions_on_notepad_plus_plus_and_eclipse_at_once(box):
    eclipse = box.eclipse()
    box.notepad_pp_app()
    text = f"only in notepad++ {uuid.uuid4().hex[:6]}"
    call(box, "npp", "ui_start", "--app", NPP, "--new-instance", "--no-explore", "--background")
    call(box, "ecl", "ui_attach", "--pid", eclipse.pid, "--no-explore", "--background")
    listed = {s["name"]: s for s in box.run("session", "list", "--json").json()["sessions"]}
    assert set(listed) == {"npp", "ecl"}
    # interleaved: each command goes to its own session's app
    eclipse_before = call(box, "ecl", "ui_snapshot", "--interactive-only").out
    call(box, "npp", "ui_act", "--action", "type", "--target", PANE, "--value", text)
    assert "Notepad++" not in eclipse_before and "Eclipse" in eclipse_before
    assert "Window" in call(box, "ecl", "ui_menu").out and "Eclipse" not in call(box, "npp", "ui_snapshot").out
    about = 'window[name^="About Eclipse"]'
    call(box, "ecl", "ui_act", "--action", "menu", "--value", "Help > About Eclipse IDE")
    call(box, "ecl", "ui_wait", "--target", about, "--state", "exists", "--timeout", 30)
    assert "About Eclipse" not in call(box, "npp", "ui_snapshot").out
    assert text in call(box, "npp", "ui_read", "--target", PANE).out
    assert text not in call(box, "ecl", "ui_snapshot").out
    call(box, "ecl", "ui_act", "--action", "close", "--target", about)
    call(box, "ecl", "ui_wait", "--target", about, "--state", "gone", "--timeout", 30)
    box.run("session", "detach", "npp")
    assert "Eclipse" in call(box, "ecl", "ui_snapshot", "--interactive-only").out        # the other one goes on
    assert "session" in call(box, "npp", "ui_snapshot", ok=1).err.lower()
    box.run("session", "detach", "ecl")


def test_an_action_above_the_allowed_policy_is_refused_and_the_app_is_unchanged(box):
    """Two caps: this PC's (`UIAGENT_MAX_POLICY`), and the hidden desktop's, where only `no-input` works."""
    capped = box.env(UIAGENT_MAX_POLICY="no-input")
    mcp = Mcp(box, env=capped)                                           # no app: the refusal comes before any
    for policy in ("keyboard", "mouse"):
        assert "UIAGENT_MAX_POLICY=no-input" in mcp("ui_policy", error=True, policy=policy)
    assert mcp("ui_policy", policy="no-input") == "policy = no-input"
    mcp.close()
    demo = box.demo()
    before = box.run("tree", "--window", demo.window, "--background").json()
    box.run("call", "ui_attach", "--session", "c", "--window", demo.window, "--no-explore", "--background", env=capped)
    refused = box.run("call", "ui_policy", "--session", "c", "--policy", "mouse", ok=1, env=capped)
    assert "PolicyRefused" in refused.err and "hidden desktop" in refused.err
    # each of these would open the About dialog, which stays open: so it is enough to compare the tree afterwards
    above = box.run("call", "ui_act", "--session", "c", "--action", "click", "--target", "button#aboutButton",
                    "--policy", "keyboard", ok=1, env=capped)
    assert "PolicyRefused" in above.err
    physical = box.run("call", "ui_act", "--session", "c", "--action", "double_click", "--target", "button#aboutButton",
                       ok=1, env=capped)
    assert "no-input" in physical.err
    box.run("session", "detach", "c")
    after = box.run("tree", "--window", demo.window, "--background").json()
    assert names(after) == names(before)
    assert [(e["name"], e["value"]) for e in walk(after["windows"])] == [(e["name"], e["value"]) for e in walk(before["windows"])]


def test_a_closed_app_and_an_unknown_session_are_exit_1(box):
    unknown = box.run("call", "ui_snapshot", "--session", "nosuch-7f3a", ok=1)
    assert "nosuch-7f3a" in unknown.err
    assert "nosuch-7f3a" in box.run("session", "detach", "nosuch-7f3a", ok=1).err
    demo = box.demo()
    box.run("call", "ui_attach", "--session", "d", "--window", demo.window, "--no-explore", "--background")
    box.api.post("/api/background/close", {"force": True})
    closed = box.run("call", "ui_snapshot", "--session", "d", ok=1)
    assert "closed" in closed.err.lower()
