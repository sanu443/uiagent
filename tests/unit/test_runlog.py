"""The sanitized run log (uiagent/runlog.py) and the headless test commands (uiagent/headless.py):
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


def test_headless_test_passes_with_a_log(tmp_path):
    p, ev = _test(tmp_path, CREATE, "--param", "name=Gamma", "--goal", "Make a project")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "::done PASSED" in p.stdout and "# Failure report" not in p.stdout
    kinds = [e["kind"] for e in ev]
    assert kinds[0] == "run.start" and kinds[1] == "script.start" and kinds[-1] == "script.done"
    assert sum(k == "script.step" for k in kinds) == 6 and ev[-1]["ok"] is True


def test_headless_test_failure_prints_the_sanitized_report(tmp_path):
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


def test_headless_test_missing_script_exits_2(tmp_path):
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


def test_mcp_config_turns_the_log_on(tmp_path):
    from uiagent.headless import mcp_config
    c = mcp_config(str(tmp_path), strict=True)["mcpServers"]["uiagent"]
    assert c["type"] == "local" and c["args"][-1] == "mcp" and c["tools"] == ["*"]
    assert c["env"]["UIAGENT_LOG"] == str(tmp_path) and c["env"]["UIAGENT_LOG_STRICT"] == "1"
