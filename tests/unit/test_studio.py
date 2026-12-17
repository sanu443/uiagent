"""uiagent Studio: Script headers, the app/Script store, the HTTP API, and how CLI events become chat events.

No GUI and no LLM: the server runs on a free port against temp folders, the providers are fed
recorded CLI lines.
"""
import json
from pathlib import Path
import re
import queue
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from uiagent import script as SC
from uiagent.studio import providers as P


# ---------------------------------------------------------------------------- Script header / params

def test_script_header_roundtrip():
    code = "print('hi')\n"
    out = SC.with_header(code, {"title": "Make X", "group": "Projects", "params": {"name": "A"}})
    assert SC.header(out) == {"title": "Make X", "group": "Projects", "params": {"name": "A"}}
    again = SC.with_header(out, {"title": "Make Y"})
    assert SC.header(again) == {"title": "Make Y"} and again.endswith("print('hi')\n")
    assert SC.header("# not a header\n") == {} and SC.header('# uiagent-script: {broken\n') == {}


def test_script_params_env_then_args(monkeypatch):
    monkeypatch.setenv("UIAGENT_PARAMS", json.dumps({"a": "env", "b": "env"}))
    assert SC.params({"a": "d", "b": "d", "c": "d"}, ["--param", "b=arg", "--param", "x=1=2"]) == \
        {"a": "env", "b": "arg", "c": "d", "x": "1=2"}


def test_script_step_reports_and_exits(capsys):
    with SC.step("good"):
        pass
    with pytest.raises(SystemExit) as e:
        with SC.step("bad"):
            raise RuntimeError("boom")
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("::step ok ") and out[0].endswith(" good")
    assert out[1].startswith("::step fail ") and out[2] == "::error RuntimeError: boom" and e.value.code == 1


# ---------------------------------------------------------------------------- store

@pytest.fixture
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("UIAGENT_DOCS_ROOT", str(tmp_path / "docs"))
    monkeypatch.setenv("UIAGENT_MODEL_DIR", str(tmp_path / "models"))
    return tmp_path


def test_docs_live_in_one_folder_and_sidebar_is_left(dirs, monkeypatch):
    from uiagent.studio import store as S
    assert S.settings()["sidebar"] == "left"
    a = S.save_app({"name": "Docs App", "docs_dir": r"C:\elsewhere"})          # a picked folder is ignored
    assert a["docs_dir"] == str(dirs / "docs" / "docs-app") and (dirs / "docs" / "docs-app").is_dir()
    monkeypatch.delenv("UIAGENT_DOCS_ROOT")
    S.save_settings({"docs_root": str(dirs / "mydocs")})
    assert S.save_app({"name": "Other"})["docs_dir"] == str(dirs / "mydocs" / "other")


def test_a_program_that_was_only_unpacked_somewhere_is_found_on_disk(dirs, monkeypatch, tmp_path):
    """Eclipse from a zip or its installer: in no Start menu, registry or PATH."""
    from uiagent.studio import store as S
    for f in ("tools/fancyide/fancyide.exe", "fancyide/java-2026/fancyide/fancyide.exe", "deep/a/b/c/d/fancyide.exe",
              "tools/fancyide/jre/bin/java.exe", ".cache/fancyide/fancyide.exe", "AppData/Local/fancyide/fancyide.exe"):
        (tmp_path / f).parent.mkdir(parents=True)
        (tmp_path / f).write_text("")
    monkeypatch.setattr(S, "_start_menu_dirs", lambda: [])
    monkeypatch.setattr(S, "_app_paths", lambda: [])
    monkeypatch.setattr(S, "_store_apps", lambda: [])
    monkeypatch.setattr(S, "_unpacked_dirs", lambda: [tmp_path])
    found = S.find_programs("fancyide")
    assert {p["exe"] for p in found} == {str(tmp_path / "tools" / "fancyide" / "fancyide.exe"),
                                         str(tmp_path / "fancyide" / "java-2026" / "fancyide" / "fancyide.exe")}
    assert found[0]["source"] == "on disk" and found[0]["process"] == "fancyide.exe"


def test_a_found_programs_window_pattern_matches_its_name(dirs, monkeypatch, tmp_path):
    """The window is a regular expression: "Notepad++" as it is would also match Notepad."""
    from uiagent.studio import store as S
    exe = tmp_path / "fancy++.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("PATH", str(tmp_path))
    [found] = S.find_programs("fancy++")
    assert re.search(found["window"], "a.txt - Fancy++", re.I) and not re.search(found["window"], "a.txt - Fancy", re.I)


def test_find_programs_by_name(dirs, monkeypatch, tmp_path):
    from uiagent.studio import store as S
    monkeypatch.setattr(S, "_unpacked_dirs", lambda: [])
    exe = tmp_path / "Tools" / "fancyedit.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(S, "_start_menu_dirs", lambda: [])
    monkeypatch.setattr(S, "_app_paths", lambda: [("fancyedit", str(exe)), ("gone", str(tmp_path / "gone.exe"))])
    monkeypatch.setattr(S, "_store_apps", lambda: [("Fancy Notes", "Vendor.FancyNotes_abc!App"), ("FancyEdit", "x!App")])
    found = S.find_programs("fancy")
    assert [(r["name"], r["source"]) for r in found] == [("Fancyedit", "App Paths"), ("Fancy Notes", "Store app")]
    assert found[0]["process"] == "fancyedit.exe" and found[1]["exe"] == r"shell:AppsFolder\Vendor.FancyNotes_abc!App"
    assert S.find_programs("settings")[0]["exe"] == "ms-settings:"      # Windows' own URI app
    assert S.find_programs("x") == []                                   # too short to search


def test_apps_scripts_and_path_guard(dirs):
    from uiagent.studio import store as S
    a = S.save_app({"name": "My App", "exe": r'"C:\x\myapp.exe"'})
    b = S.save_app({"name": "My App"})
    assert (a["id"], b["id"]) == ("my-app", "my-app-2") and a["process"] == "myapp.exe"
    assert a["model_dir"] == str(dirs / "models" / "my-app")

    f = S.save_script(a, 'print("x")\n', {"title": "Do Thing", "group": "Area One", "params": {"p": 1}})
    assert f["path"] == "area_one/do_thing.py" and f["meta"]["status"] == "draft"
    [listed] = S.scripts(a)
    assert (listed["title"], listed["group"], listed["params"]) == ("Do Thing", "Area One", {"p": 1})
    with pytest.raises(PermissionError):
        S.read_script(a, "../../studio/apps.json")
    with pytest.raises(PermissionError):
        S.read_page(a, "../other/index.md")
    S.delete_script(a, f["path"])
    assert S.scripts(a) == []
    S.delete_app(b["id"])
    assert [x["id"] for x in S.apps()] == ["my-app"]


def test_sample_summary_counts_statuses(dirs):
    from uiagent.studio import store as S
    a = S.add_sample()
    s = S.model_summary(a)
    assert s["states"] == 11 and s["state_status"]["verified"] == 1 and s["frontier_status"]["pruned"] == 3
    assert {c["name"] for c in s["capabilities"]} == {"create_java_project", "delete_project"}
    assert {"index.md", "areas/projects.md", "screens/new-java-project.md"} <= {p["path"] for p in s["pages"]}
    from uiagent.studio import scripts as SS
    [sample] = SS.list_scripts(a)
    assert sample["status"] == "verified" and S.scripts(a) == []           # a step list, no Python Script
    assert SS.get(a, sample["id"])["steps_text"][2] == "Type {project} into Project name"


def test_system_prompt_names_the_selected_tools(dirs):
    from uiagent.studio import store as S
    a = {"id": "calc", "name": "Calc", "exe": "calc.exe", "process": "calc.exe", "window": "Calculator", "docs_dir": r"C:\docs"}
    none, read, act = (S.system_prompt(a, t) for t in ([], ["ui_snapshot"], ["ui_snapshot", "ui_act"]))
    assert "No uiagent tool is enabled" in none
    assert "only reading tools: ui_snapshot" in read and "act on the live app with ui_act" in act
    assert r"C:\docs" in read and "```uiagent-script" in read and "never write Python" in read


def test_a_new_chat_may_start_its_app(dirs):
    from uiagent.studio import store as S
    a = {"id": "calc", "name": "Calc", "exe": "calc.exe", "docs_dir": ""}
    tools = S.settings()["tools"]
    assert "ui_start" in tools and "ui_act" not in tools
    assert "start it yourself with ui_start" in S.system_prompt(a, tools)
    assert "start it yourself" not in S.system_prompt(a, ["ui_attach"])
    assert "start it yourself" not in S.system_prompt({**a, "safety": "sandbox"}, tools)       # Studio starts it there


def test_the_old_default_tools_saved_in_the_settings_get_ui_start_and_a_chosen_list_is_kept(dirs):
    """Up to 2026-12-17 the default had no ui_start, and any saved setting wrote that default into settings.json."""
    from uiagent.studio import store as S
    old, file = [t for t in P.READ_TOOLS if t != "ui_start"], S.studio_dir() / "settings.json"
    for saved in (old, [t for t in old if t != "ui_log"]):                  # the two defaults there were
        S._write_json(file, {"provider": "claude", "tools": saved})
        assert S.settings()["tools"] == list(P.READ_TOOLS) and S.settings()["provider"] == "claude"
    S._write_json(file, {"tools": ["ui_snapshot"]})
    assert S.settings()["tools"] == ["ui_snapshot"]                         # somebody's own list
    S.save_settings({"tools": old})                                         # ui_start unticked on purpose
    S.save_settings({"sidebar": "right"})
    assert S.settings()["tools"] == old and "tools_chosen" not in S.settings()
    S.save_settings({"tools": None})
    assert S.settings()["tools"] == list(P.READ_TOOLS)


def test_param_file_next_to_script(dirs, monkeypatch):
    from uiagent.studio import store as S
    a = S.save_app({"name": "P"})
    f = S.save_script(a, "x = 1\n", {"title": "T", "group": "G", "params": {"n": "1", "m": "2"}}, param_values={"n": "9"})
    assert f["param_values"] == {"n": "9", "m": "2"} and f["param_file"] == "t.params.json"
    f = S.save_param_file(a, f["path"], {"n": "5", "m": "6"})
    assert f["param_values"] == {"n": "5", "m": "6"}
    script = str(dirs / "models" / "p" / "scripts" / f["path"])
    monkeypatch.delenv("UIAGENT_PARAMS", raising=False)
    assert SC.params({"n": "1", "m": "2"}, ["--param", "m=7"], script=script) == {"n": "5", "m": "7"}
    S.delete_script(a, f["path"])
    assert not (dirs / "models" / "p" / "scripts" / "g" / "t.params.json").exists()


def test_scripts_saved_before_the_rename_still_list_and_run(dirs, server):
    # Studio used to call Scripts "Flows": <model_dir>/flows/, a `# uiagent-flow:` header, `from uiagent.flow import`.
    from uiagent.studio import store as S
    a = S.save_app({"name": "Old"})
    legacy = dirs / "models" / "old" / "flows" / "g"
    legacy.mkdir(parents=True)
    (legacy / "t.py").write_text(
        '# uiagent-flow: {"title": "Old one", "group": "G", "params": {"n": "1"}, "status": "verified"}\n'
        "from uiagent.flow import params, step\nP = params({'n': '1'})\n"
        "with step('say'):\n    print('n=' + P['n'])\n", encoding="utf-8")
    (legacy / "t.params.json").write_text('{"n": "4"}', encoding="utf-8")

    [listed] = S.scripts(a)
    assert (listed["path"], listed["title"], listed["status"]) == ("g/t.py", "Old one", "verified")
    assert S.read_script(a, "g/t.py")["param_values"] == {"n": "4"}
    assert not legacy.parent.exists()
    code, stream = call(server, "POST", f"/api/apps/{a['id']}/script/run", {"path": "g/t.py", "params": {}})
    events = [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]
    assert any(e.get("text") == "n=4" for e in events) and events[-1]["code"] == 0
    assert S.scripts(a) == [listed]  # idempotent


# ---------------------------------------------------------------------------- HTTP API

@pytest.fixture
def server(dirs):
    from uiagent.studio.server import Handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def call(base, method, path, body=None, headers=None):
    h = {"Content-Type": "application/json", "X-Studio": "1", **(headers or {})}
    req = urllib.request.Request(base + path, method=method, headers=h,
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            return r.status, raw if r.headers.get_content_type() == "text/event-stream" else json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def test_api_guards(server):
    assert call(server, "POST", "/api/apps/sample", {}, {"X-Studio": ""})[0] == 403
    assert call(server, "GET", "/api/state", headers={"Host": "evil.example"})[0] == 403
    assert call(server, "GET", "/api/nope")[0] == 404
    assert call(server, "GET", "/api/apps/missing/model")[0] == 404


def test_api_app_script_run_and_explore_stub(server):
    code, a = call(server, "POST", "/api/apps", {"name": "Demo"})
    assert code == 200
    script = ("from uiagent.script import params, step\nP = params({'n': '1'})\n"
              "with step('first'):\n    print('n=' + P['n'])\nwith step('second'):\n    raise ValueError('nope')\n")
    code, f = call(server, "POST", f"/api/apps/{a['id']}/script", {"code": script, "meta": {"title": "T", "group": "G"}})
    assert code == 200 and f["meta"]["title"] == "T"
    code, stream = call(server, "POST", f"/api/apps/{a['id']}/script/run", {"path": f["path"], "params": {"n": "7"}})
    events = [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]
    steps = [(e["name"], e["ok"]) for e in events if e["type"] == "step"]
    assert steps == [("first", True), ("second", False)]
    assert any(e.get("text") == "n=7" for e in events) and events[-1] == {**events[-1], "type": "exit", "code": 1}
    code, r = call(server, "POST", f"/api/apps/{a['id']}/explore", {"mode": "survey"})
    assert code == 200 and r["job"]["status"] == "awaiting_ok"   # a plan only; runs after the OK (test_studio_jobs.py)
    code, r = call(server, "GET", "/api/tools")
    kinds = {t["name"]: t["kind"] for t in r["tools"]}
    assert kinds["ui_snapshot"] == "read" and kinds["ui_act"] == "act"


# ---------------------------------------------------------------------------- provider event parsing

def drain(q):
    out = []
    while not q.empty():
        x = q.get_nowait()
        out.append(x if isinstance(x, dict) else "DONE")
    return out


def test_claude_stream_json_becomes_events():
    c = P.ClaudeConversation("C:/m", "sys", "haiku", ["ui_windows"])
    lines = [
        {"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "mcp_servers": [{"name": "uiagent", "status": "connected"}]},
        {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}}},
        {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": ""}}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "mcp__uiagent__ui_windows", "input": {"filter": "x"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "[]"}]}]}},
        {"type": "result", "duration_ms": 2500, "num_turns": 2, "total_cost_usd": 0.01,
         "permission_denials": [{"tool_name": "mcp__uiagent__ui_act"}]},
    ]
    for m in lines:
        c._on_line(m)
    ev = drain(c._q)
    assert ev[0]["type"] == "mcp" and ev[1] == {"type": "text", "text": "Hi"}
    assert ev[2] == {"type": "tool", "id": "t1", "name": "ui_windows", "input": '{\n "filter": "x"\n}', "status": "running"}
    assert ev[3]["status"] == "done" and ev[3]["output"] == "[]" and ev[3]["name"] == "ui_windows"
    assert ev[4] == {"type": "permission", "tool": "ui_act", "decision": "denied"}
    assert ev[5]["type"] == "done" and ev[5]["stats"]["seconds"] == 2.5 and ev[6] == "DONE"


class FakeProc:
    def __init__(self):
        self.sent = []
        self.stderr_tail = []

    def send(self, obj):
        self.sent.append(obj)


READ = list(P.READ_TOOLS)


@pytest.mark.parametrize("title,tools,expected", [
    ("uiagent-ui_snapshot", READ, "allow_once"),
    ("uiagent-ui_snapshot", [], "reject_once"),
    ("uiagent-ui_act", READ, "reject_once"),
    ("uiagent-ui_act", READ + ["ui_act"], "allow_once"),
    ("Viewing index.md", [], "allow_once"),
    ("Run shell: rm -rf", READ + ["ui_act"], "reject_once"),
])
def test_copilot_permission_answers(title, tools, expected):
    c = P.CopilotConversation("C:/m", "", None, tools)
    c.proc = FakeProc()
    c._on_line({"jsonrpc": "2.0", "id": 9, "method": "session/request_permission", "params": {
        "toolCall": {"title": title}, "options": [{"optionId": "a", "kind": "allow_once"}, {"optionId": "r", "kind": "reject_once"}]}})
    reply = c.proc.sent[-1]
    assert reply["id"] == 9 and reply["result"]["outcome"]["optionId"] == {"allow_once": "a", "reject_once": "r"}[expected]


def test_copilot_updates_become_events():
    c = P.CopilotConversation("C:/m", "", None, READ)
    c.proc = FakeProc()
    c._prompt_id = 5
    for up in ({"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "ok"}},
               {"sessionUpdate": "tool_call", "toolCallId": "x", "title": "uiagent-ui_map", "status": "pending", "rawInput": {}},
               {"sessionUpdate": "tool_call_update", "toolCallId": "x", "status": "completed",
                "content": [{"type": "content", "content": {"type": "text", "text": "screens"}}]}):
        c._on_line({"jsonrpc": "2.0", "method": "session/update", "params": {"update": up}})
    c._on_line({"jsonrpc": "2.0", "id": 5, "result": {"stopReason": "end_turn"}})
    ev = drain(c._q)
    assert ev[0] == {"type": "text", "text": "ok"}
    assert ev[1]["status"] == "running" and ev[2] == {"type": "tool", "id": "x", "name": "uiagent-ui_map", "status": "done", "output": "screens"}
    assert ev[3] == {"type": "done", "stats": {"stopReason": "end_turn"}} and ev[4] == "DONE"


def test_cli_flags_follow_the_selected_tools(monkeypatch):
    started = {}

    class Grab:
        def __init__(self, args, cwd, on_line, env=None, **kw):
            started["args"] = args
    monkeypatch.setattr(P, "_Proc", Grab)
    monkeypatch.setattr(P, "exe", lambda name: name)
    monkeypatch.setenv("UIAGENT_COPILOT", sys.executable)          # any program that exists
    P.ClaudeConversation("C:/m", "s", "haiku", ["ui_snapshot"]).start()
    a = started["args"]
    allowed, hidden = a[a.index("--allowedTools") + 1], a[a.index("--disallowedTools") + 1]
    assert "mcp__uiagent__ui_snapshot" in allowed and "mcp__uiagent__ui_act" not in allowed
    assert "mcp__uiagent__ui_act" in hidden and "mcp__uiagent__ui_snapshot" not in hidden

    c = P.CopilotConversation("C:/m", "s", None, ["ui_snapshot"])
    monkeypatch.setattr(c, "_call", lambda *a, **k: {"sessionId": "s1"})
    c.start()
    a = started["args"]
    pairs = {a[i + 1]: a[i] for i in range(len(a) - 1) if a[i] in ("--allow-tool", "--deny-tool") and a[i + 1].startswith("uiagent(")}
    assert pairs["uiagent(ui_snapshot)"] == "--allow-tool" and pairs["uiagent(ui_act)"] == "--deny-tool"


def test_conversations_one_per_chat_and_capped(dirs, monkeypatch):
    from uiagent.studio import server, store as S

    class Conv:
        closed = 0

        def __init__(self, *a, **k):
            self.tools = a[3]

        def close(self):
            Conv.closed += 1
    monkeypatch.setitem(P.CONVERSATIONS, "claude", Conv)
    a = S.save_app({"name": "C"})
    reg = server.Conversations()
    one = reg.get(a, "chat1", "claude", None, ["ui_map"])
    assert reg.get(a, "chat1", "claude", None, ["ui_map"]) is one
    assert reg.get(a, "chat1", "claude", None, ["ui_map", "ui_act"]) is not one  # tools changed: new CLI
    for i in range(2, 7):
        reg.get(a, f"chat{i}", "claude", None, [])
    assert len(reg._items) == reg.MAX and reg.peek(a["id"], "chat1") is None and Conv.closed == 3


def test_a_file_that_is_being_read_is_written_a_moment_later(tmp_path):
    """Windows refuses to replace an open file: an engine died of it when the command waiting for it read its record."""
    import threading
    from uiagent.studio import store as S
    f = tmp_path / "engine.json"
    f.write_text("{}")
    reader = open(f, encoding="utf-8")
    threading.Timer(0.3, reader.close).start()
    S._write_json(f, {"pid": 1})
    assert json.loads(f.read_text()) == {"pid": 1} and list(tmp_path.iterdir()) == [f]


def test_a_wrong_setting_is_refused_by_the_route_and_changes_nothing(server):
    """POST /api/settings checks what `settings set` checks (found by the black-box suite, http-api ticket 05): an
    unknown key, a value outside a setting's choices or a number that isn't one is a 400, and nothing is saved."""
    status, before = call(server, "POST", "/api/settings", {"provider": "claude", "models": {"claude": "opus"}})
    assert status == 200 and before["provider"] == "claude" and before["models"]["claude"] == "opus"
    for wrong, named in (({"provider": "nobody"}, "provider"), ({"no_such_key": 1}, "no_such_key"),
                         ({"sidebar": "middle"}, "sidebar"), ({"approval_wait": "soon"}, "approval_wait"),
                         ({"models": {"nobody": "x"}}, "models.nobody"), ({"provider": "copilot", "x": 1}, "x")):
        status, said = call(server, "POST", "/api/settings", wrong)
        assert status == 400 and named in said["error"], (wrong, said)
    assert call(server, "GET", "/api/state")[1]["settings"] == before


def test_a_chat_read_while_it_is_being_replaced_is_read_whole(dirs, monkeypatch):
    """Found by the black-box suite (http-api 07, about 1 run in 2): `GET .../chat/events` right after a cancel read the
    chat while the turn replaced its file; Windows refuses that open for an instant, the read gave {} and the route a
    404 "id". A read that is refused for an instant tries again."""
    from pathlib import Path
    from uiagent.studio import chats as CH, store as S
    a = S.save_app({"name": "Racy", "exe": r"C:\fake\racy.exe"})
    chat = CH.create(a, {})
    real, refused = Path.read_text, []

    def busy(self, *args, **kw):
        if self.name == f"{chat['id']}.json" and len(refused) < 3:
            refused.append(self)
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(self, *args, **kw)
    monkeypatch.setattr(Path, "read_text", busy)
    assert CH.get(a, chat["id"])["id"] == chat["id"] and len(refused) == 3


def test_an_app_and_its_profile_over_http(server):
    """An agent with only HTTP registers an app, reads where its things are, and writes its profile.json (gap 1)."""
    code, a = call(server, "POST", "/api/apps", {"name": "Notepad++", "exe": r"C:\npp\notepad++.exe"})
    assert code == 200 and a["id"] == "notepad" and a["model_dir"] and a["docs_dir"]
    code, listed = call(server, "GET", "/api/apps")
    assert code == 200 and [x["id"] for x in listed["apps"]] == ["notepad"]
    code, one = call(server, "GET", "/api/apps/notepad")
    assert code == 200 and one["model_dir"] == a["model_dir"] and one["profile"] == {}
    assert one["explore_first"] == {"app_model": False, "answer": None}
    prof = {"new_instance": ["${app_exe}", "-multiInst", "-settingsDir=${own_settings}"], "deny": "(?i)flash"}
    code, out = call(server, "POST", "/api/apps/notepad/profile", {"profile": prof})
    assert code == 200 and out["profile"] == prof
    assert json.loads((Path(a["model_dir"]) / "profile.json").read_text(encoding="utf-8")) == prof
    assert call(server, "GET", "/api/apps/notepad/profile")[1]["profile"] == prof
    assert call(server, "GET", "/api/apps/notepad")[1]["profile"] == prof
    code, out = call(server, "POST", "/api/apps/notepad/profile", {"profile": ["not", "an", "object"]})
    assert code == 400 and "object" in out["error"]
    code, out = call(server, "POST", "/api/apps/notepad/profile", {"profile": {"new_instance": "notepad++.exe -x"}})
    assert code == 400 and "new_instance" in out["error"]
    assert call(server, "GET", "/api/apps/nobody")[0] == 404


def test_a_byte_order_mark_is_accepted_in_a_json_file_and_a_body(server):
    """Windows PowerShell 5.1 writes UTF-8 with a BOM (`Set-Content -Encoding utf8`): uiagent reads it (gap 14)."""
    a = call(server, "POST", "/api/apps", {"name": "Vflash", "exe": r"C:\v\vflash.exe"})[1]
    (Path(a["model_dir"]) / "profile.json").write_text('{"deny": "(?i)flash|löschen"}', encoding="utf-8-sig")
    assert call(server, "GET", "/api/apps/vflash/profile")[1]["profile"] == {"deny": "(?i)flash|löschen"}
    req = urllib.request.Request(server + "/api/apps/vflash/profile", method="POST", headers={
        "X-Studio": "1", "Content-Type": "application/json"},
        data='\ufeff{"profile": {"deny": "Ä"}}'.encode("utf-8"))
    with urllib.request.urlopen(req) as r:
        assert json.loads(r.read())["profile"] == {"deny": "Ä"}
