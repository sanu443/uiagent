"""The sanitized run log (uiagent/runlog.py) and the test commands (uiagent/headless.py):
what is hidden, the failure report, `uiagent test` on the fake Script app, and the MCP call log."""
import json
import os
import subprocess
import sys
from pathlib import Path

from uiagent import runlog as L
from uiagent.mcp_server import Server

ROOT = Path(__file__).resolve().parents[2]
WIZ = 'window "New Project"'
CREATE = {
    "title": "Create a project", "group": "Projects",
    "app": {"window": "Main", "process": "fake.exe"},
    "params": [{"name": "name", "label": "Project name", "default": "Demo"}],
    "steps": [{"do": "menu", "value": "File > New Project..."},
              {"do": "wait", "target": WIZ},
              {"do": "set_value", "target": f'{WIZ} >> edit[label="Name"]', "value": "${name}"},
              {"do": "click", "target": f'{WIZ} >> button "Finish"'},
              {"do": "wait", "target": WIZ, "state": "gone"}],
    "postcondition": [{"target": 'treeitem "${name}"', "state": "exists"}],
}
ME = [("jdoe", "<USER>"), ("WORKPC-0042", "<HOST>"), ("CORP", "<HOST>")]


def san(strict=False, terms=()):
    return L.Sanitizer(terms, strict=strict, identity=ME)


def test_paths_identity_network_and_ids_are_replaced():
    s = san(terms=[("Falcon", "<PROJECT>"), ("ECU-X", "<PROJECT>")])
    text = (r"opened C:\Users\jdoe\proj\Falcon.vflashpack on WORKPC-0042 (CORP\jdoe) from \\fs01\share\x "
            r"at 10.1.2.3:8080, mail jdoe@corp.example, SN 4711234567, part A2C1234567, "
            r"version 21.3.104, id {12345678-1234-1234-1234-123456789abc}, ECU-X ready, see https://corp/x")
    out = s.text(text)
    for leak in ("jdoe", "WORKPC", "CORP", "fs01", "10.1.2.3", "4711234567", "A2C1234567", "21.3.104",
                 "12345678-", "Falcon", "ECU-X", "https", "Users"):
        assert leak not in out, (leak, out)
    assert "<PATH>" in out and "<HOST>" in out and "<IP>" in out and "<ID>" in out and "<URL>" in out


def test_quoted_paths_with_spaces_go_whole_and_selectors_keep_their_shape():
    s = san()
    assert s.text('window "Open" >> edit[label="File name"] = "C:\\Program Files\\Vendor\\x.exe"') == \
        'window "Open" >> edit[label="File name"] = "<PATH>"'
    assert s.text('menu "File > New > Project"; e42; edit1; F12') == 'menu "File > New > Project"; e42; edit1; F12'
    assert s.text('button \\"OK\\"') == 'button \\"OK\\"'          # an escaped quote is not a path


def test_strict_hides_ui_text_but_keeps_generic_labels():
    s = san(strict=True)
    assert s.text('window "Flash Tool - Customer Alpha" >> button "OK"') == 'window "<UI TEXT>" >> button "OK"'
    assert s.text('menu "File > Save As"') == 'menu "File > Save As"'
    # command controls and field labels are the app's vocabulary; items, fields and titles may be the user's data
    assert s.text('window "Customer Alpha" >> button "Flash now"; treeitem "Customer Alpha"; '
                  'edit[label="Project name"] value="Customer Alpha"; tabitem "Diagnostics"') == \
        'window "<UI TEXT>" >> button "Flash now"; treeitem "<UI TEXT>"; ' \
        'edit[label="Project name"] value="<UI TEXT>"; tabitem "Diagnostics"'
    assert s.value({"title": "Customer Alpha", "name": "Cancel", "seconds": 1.5}) == \
        {"title": "<UI TEXT>", "name": "Cancel", "seconds": 1.5}
    assert san().value({"title": "Customer Alpha"}) == {"title": "Customer Alpha"}   # standard keeps it


def test_strict_hides_every_title_of_a_window_list_with_an_empty_one():
    # a "no window matches" error lists the open windows; an empty title must not shift the quote pairs
    out = san(strict=True).text("Open windows: ['', 'Customer Alpha - Tool', 'Untitled - Notepad']")
    assert out == "Open windows: ['', '<UI TEXT>', '<UI TEXT>']", out


def test_redact_file_terms_and_placeholders(tmp_path, monkeypatch):
    f = tmp_path / "redact.txt"
    f.write_text("# comment\nFalcon\nBMW-ish => VEHICLE\nAcme => <CUSTOMER>\n", encoding="utf-8")
    s = L.Sanitizer.from_env(redact_file=str(f))
    assert s.text("Falcon for Acme in BMW-ish") == "<PROJECT> for <CUSTOMER> in <VEHICLE>"


def test_long_strings_are_cut():
    out = san().value("x " * 5000)
    assert len(out) < L.MAX_TEXT + 40 and out.endswith("more chars")


def test_report_and_self_check(tmp_path):
    log = L.RunLog(tmp_path / "r.jsonl", san(), "test")
    log.event("run.start", goal="Open the flash dialog", commit="abc123 Fix wait")
    log.event("script.start", total=3, title="t")
    log.event("script.step", index=0, text="Choose File > Open", ok=True, seconds=0.1)
    log.event("script.step", index=1, text="Click Start", ok=False, expected='button "Start" exists (to click it)',
              found=r"target not found: button 'Start'; open windows now: 'Main - C:\Users\jdoe\a.vflash'",
              change=["+ window 'Busy'", "open windows now: 'Main'"], screen='window "Main"\n  button "Stop"')
    text = L.report(log.path)
    assert "- Failed stage: GUI step 2 of 3: Click Start" in text and "- Error type: element not found" in text
    assert "- Commit: abc123 Fix wait" in text and "- Test goal: Open the flash dialog" in text
    assert 'button "Stop"' in text and "+ window 'Busy'" in text
    assert "jdoe" not in text and "C:\\" not in text
    assert L.leaks(text, san()) == []
    assert L.leaks("see C:\\x and jdoe", san()) == ["line 1: path separator", "line 1: a word for <USER>"]


def _test(tmp_path, script, *args):
    f = tmp_path / "s" / "script.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(script), encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(ROOT), UIAGENT_SCRIPT_BACKEND="tests.unit.scriptapp:backend")
    env.pop("UIAGENT_LOG", None)
    p = subprocess.run([sys.executable, "-m", "uiagent", "test", str(f), "--log", str(tmp_path / "log.jsonl"), *args],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, encoding="utf-8")
    return p, L.read(tmp_path / "log.jsonl")


def test_a_test_run_passes_with_a_log(tmp_path):
    p, ev = _test(tmp_path, CREATE, "--param", "name=Gamma", "--goal", "Make a project")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "::done PASSED" in p.stdout and "# Failure report" not in p.stdout
    kinds = [e["kind"] for e in ev]
    assert kinds[0] == "run.start" and kinds[1] == "script.start" and kinds[-1] == "script.done"
    assert sum(k == "script.step" for k in kinds) == 6 and ev[-1]["ok"] is True


def test_a_test_run_failure_prints_the_sanitized_report(tmp_path):
    wrong = dict(CREATE, steps=CREATE["steps"][:3] + [{"do": "click", "target": f'{WIZ} >> button "Finsh"',
                                                        "timeout": 0.5}])
    p, ev = _test(tmp_path, wrong, "--param", r"name=C:\Users\someone\secret", "--strict")
    assert p.returncode == 1
    assert "# Failure report" in p.stdout and "GUI step 4 of 5" in p.stdout
    assert "element not found" in p.stdout and "## Controls on screen at the failure" in p.stdout
    assert 'button "Finish"' in p.stdout                     # generic label kept in strict mode
    log_text = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    assert "someone" not in log_text and "secret" not in p.stdout
    fail = next(e for e in ev if e["kind"] == "script.step" and not e["ok"])
    assert fail["screen"]


def test_a_test_run_missing_script_exits_2(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, "-m", "uiagent", "test", "nope/nothing", "--log", str(tmp_path / "l.jsonl")],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert p.returncode == 2 and "Failed stage: load" in p.stdout


class _Session:
    pid = 1

    def windows(self, flt=None):
        return [{"process": "x.exe", "pid": 1, "title": r"Tool - C:\Users\jdoe\Falcon.vflashpack"}]

    def find(self, sel, limit=20):
        raise LookupError(f"no element matches {sel}")


def test_mcp_calls_are_logged_sanitized(tmp_path):
    log = L.RunLog(tmp_path / "m.jsonl", san(terms=["Falcon"]), "mcp")
    srv = Server(session=_Session(), log=log)
    srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "copilot"}}})
    srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "ui_windows", "arguments": {}}})
    r = srv.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "ui_find", "arguments": {"selector": 'button "Falcon"'}}})
    assert r["result"]["isError"] is True
    ev = L.read(log.path)
    assert [e["kind"] for e in ev] == ["mcp.init", "mcp.call", "mcp.call"]
    assert ev[1]["ok"] is True and ev[1]["result"][0]["title"] == "Tool - <PATH>"
    assert ev[2]["ok"] is False and ev[2]["args"] == {"selector": 'button "<PROJECT>"'}
    text = L.report(log.path)
    assert "MCP tool call 2 of 2: ui_find" in text and "element not found" in text and "Falcon" not in text


class _Attached(_Session):
    """An attached app whose tree reads as one window with one button."""

    def snap(self):
        from uiagent.model import Node
        return Node(role="window", name="Main", children=[Node(role="button", name="Start")])


def _call(srv, i, name, **args):
    return srv.handle({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})


def test_agent_verdict_notes_and_failure_screen_make_the_report(tmp_path):
    log = L.RunLog(tmp_path / "a.jsonl", san(terms=["Falcon"]), "mcp")
    srv = Server(session=_Attached(), log=log)
    _call(srv, 1, "ui_log", kind="plan", text="Open the Falcon project, then press Start")
    _call(srv, 2, "ui_find", selector='button "Flash"')
    _call(srv, 3, "ui_log", kind="finding", text="there is no Flash button, only Start")
    r = _call(srv, 4, "ui_log", kind="result", ok=False, text="stuck: the flash button never appeared")
    assert r["result"]["content"][0]["text"] == "logged"
    ev = L.read(log.path)
    assert [e["kind"] for e in ev] == ["agent.plan", "mcp.call", "agent.finding", "agent.result"]
    assert 'button "Start"' in ev[1]["screen"] and 'button "Start"' in ev[3]["screen"]
    text = L.report(log.path, goal="Flash the unit")
    assert "- Failed stage: agent run, after 1 tool calls (1 failed); last failed tool call 1 of 1: ui_find" in text
    assert "- Actual (the agent's verdict): stuck: the flash button never appeared" in text
    assert "## The agent's own notes (2;" in text and "- plan: Open the <PROJECT> project" in text
    assert "## Controls on screen at the failure" in text and 'button "Start"' in text and "Falcon" not in text


def test_agent_success_verdict_is_a_pass(tmp_path):
    log = L.RunLog(tmp_path / "p.jsonl", san(), "mcp")
    srv = Server(session=_Attached(), log=log)
    _call(srv, 1, "ui_find", selector='button "Nope"')              # a miss on the way does not fail the run
    _call(srv, 2, "ui_log", kind="result", ok=True, text="done")
    text = L.report(log.path)
    assert "- Result: PASSED" in text and "- The agent's verdict: done (1 tool calls, 1 failed)" in text


def test_mcp_server_logs_by_default_and_off_turns_it_off(tmp_path):
    msgs = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "pytest"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "ui_log", "arguments": {"kind": "plan", "text": "try it"}}}]) + "\n"
    for value, want in (("", True), ("off", False)):
        home = tmp_path / (value or "default")
        env = dict(os.environ, PYTHONPATH=str(ROOT), LOCALAPPDATA=str(home), UIAGENT_LOG=value)
        p = subprocess.run([sys.executable, "-m", "uiagent", "mcp"], cwd=ROOT, env=env, input=msgs,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        logs = list((home / "uiagent" / "logs").glob("*-mcp-*.jsonl"))
        assert bool(logs) is want, (value, p.stdout + p.stderr)
        if want:
            assert [e["kind"] for e in L.read(logs[0])] == ["mcp.init", "agent.plan"]
        else:
            assert "not logged" in p.stdout


def test_mcp_config_turns_the_log_on(tmp_path):
    from uiagent.headless import mcp_config
    c = mcp_config(str(tmp_path), strict=True)["mcpServers"]["uiagent"]
    assert c["type"] == "stdio" and c["args"][-1] == "mcp" and c["tools"] == ["*"]
    assert c["env"]["UIAGENT_LOG"] == str(tmp_path) and c["env"]["UIAGENT_LOG_STRICT"] == "1"
    assert c["env"]["PYTHONPATH"] == str(ROOT)        # from source; the frozen exe leaves PYTHONPATH out


def test_mcp_config_frozen_exe_sets_no_pythonpath(monkeypatch):
    # The exe carries its code; REPO_ROOT would be the build's _internal folder, not a repo.
    from uiagent import frozen
    from uiagent.headless import mcp_config
    monkeypatch.setattr(frozen, "FROZEN", True)
    monkeypatch.setattr(frozen.sys, "executable", r"C:\bin\uiagent.exe")
    c = mcp_config()["mcpServers"]["uiagent"]
    assert "PYTHONPATH" not in c["env"] and c["command"].endswith("uiagent.exe") and c["args"] == ["mcp"]


# ---- names-only mode, secrets, the local redact file, --params-file, --version (the release loop: AGENT_MANUAL.md)

def test_names_only_hides_project_terms_and_secrets_but_keeps_paths_and_names():
    s = L.Sanitizer([("Falcon", "<PROJECT>")], identity=ME, names_only=True, strict=True)
    text = (r"opened C:\Users\jdoe\proj\Falcon.vflashpack on WORKPC-0042 v21.3.104, title 'Falcon - vFlash', "
            r"token=ghp_abcdefghijklmnopqrstuvwxyz0123 password: hunter2")
    out = s.text(text)
    assert "Falcon" not in out and "ghp_" not in out and "hunter2" not in out, out
    assert r"C:\Users\jdoe\proj\<PROJECT>.vflashpack" in out and "WORKPC-0042" in out and "21.3.104" in out
    assert "token=<SECRET>" in out and "password: <SECRET>" in out and s.strict is False
    assert L.leaks(out, s) == []                                   # paths are fine in this mode
    assert L.leaks("line with Falcon", s) and L.leaks("Bearer abcdefghijklmnopqrstuvwxyz", s)


def test_secrets_are_hidden_in_every_mode():
    assert "<SECRET>" in san().text("export GH_TOKEN; Authorization: Bearer abcdefghijklmnopqrstuvwxyz012345")
    assert "github_pat_" not in san(strict=True).text("key github_pat_11ABCDEFG0123456789_abcdefghij")


def test_default_redact_file_is_read_from_the_local_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("UIAGENT_REDACT_FILE", raising=False)
    f = L.default_redact_file()
    f.parent.mkdir(parents=True)
    f.write_text("# project names\nFalcon\nBR-7 => <VEHICLE>\n", encoding="utf-8")
    s = L.Sanitizer.from_env(names_only=True)
    assert s.text("Falcon on BR-7") == "<PROJECT> on <VEHICLE>"


def test_a_test_run_names_only_and_params_file(tmp_path):
    pf = tmp_path / "params.json"
    pf.write_text(json.dumps({"name": "Falcon"}), encoding="utf-8")
    red = tmp_path / "redact.txt"
    red.write_text("Falcon\n", encoding="utf-8")
    p, ev = _test(tmp_path, CREATE, "--params-file", str(pf), "--names-only", "--redact", str(red))
    assert p.returncode == 0, p.stdout + p.stderr
    assert ev[0]["names_only"] is True and "Falcon" not in json.dumps(ev) and "<PROJECT>" in json.dumps(ev)


def test_version_prints_the_commit():
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, "-m", "uiagent", "--version"], cwd=ROOT, env=env, capture_output=True,
                       text=True, timeout=60, encoding="utf-8")
    assert p.returncode == 0 and p.stdout.startswith("uiagent ") and "(source" in p.stdout, p.stdout + p.stderr


def test_version_says_which_of_the_two_exes_it_is(monkeypatch):
    from uiagent import frozen as F
    monkeypatch.setattr(F, "build_info", lambda: {"commit": "abc1234 x", "built": "2026-12-16 09:00 UTC"})
    monkeypatch.setattr(F, "FROZEN", True)
    monkeypatch.setattr("uiagent.runlog.commit", lambda: "abc1234 x")
    console = F.version_line()
    monkeypatch.setattr(F, "STUDIO_EXE", True)
    assert console == "uiagent abc1234 x (exe, built 2026-12-16 09:00 UTC)"
    assert F.version_line() == "uiagent abc1234 x (studio exe, built 2026-12-16 09:00 UTC)"


def test_the_window_exe_can_print_with_no_console(monkeypatch):
    """Double-clicked, uiagent-studio.exe has no standard streams: Python gives None, and a write would fail."""
    from uiagent import frozen as F
    for name in ("stdin", "stdout", "stderr"):
        monkeypatch.setattr(sys, name, None)
    F.windowed_stdio()
    sys.stdout.write("opened\n")
    sys.stderr.write("note\n")
    sys.stdout.flush()
    assert sys.stdin.read() == ""


def test_a_step_that_showed_no_change_is_marked_in_the_log_and_the_run_record(tmp_path):
    silent = {"title": "t", "steps": [{"do": "click", "target": 'tree "Projects"'}, CREATE["steps"][0]]}
    p, ev = _test(tmp_path, silent)
    assert p.returncode == 0, p.stdout + p.stderr
    steps = [e for e in ev if e["kind"] == "script.step"]
    assert [e.get("no_reaction") for e in steps] == [True, None] and "no visible change" in steps[0]["note"]
    from uiagent.studio.runs import Recorder
    rec = Recorder.__new__(Recorder)
    rec.rec = {"steps": []}
    rec.event({"type": "step", **{k: v for k, v in steps[0].items() if k != "kind"}})
    assert rec.rec["steps"][0]["no_reaction"] is True


def test_a_commit_hash_of_digits_only_is_no_private_number(tmp_path):
    """HEAD was 1288834 once; any other long number is still found, also on that line."""
    log = L.RunLog(tmp_path / "r.jsonl", san(), "test")
    log.event("script.step", index=0, text="Click", ok=False, expected="x", found="y")
    text = L.report(log.path, commit_line="1288834")
    assert "- Commit: 1288834" in text and L.leaks(text, san()) == []
    assert L.leaks("- Commit: 1288834 of 4711471", san()) == L.leaks("serial 4711471", san()) == ["line 1: long number"]
