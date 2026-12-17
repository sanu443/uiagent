"""End-to-end against a classic WinForms app with a native menu bar.

Everything here runs with the default input policy no-input: UIA patterns and window
messages only. The mouse must never move and no step may fall back to input.
"""
import json
import re
import subprocess
import sys

import pytest

from uiagent import recipe as R
from uiagent.actions import ActionError
from uiagent.session import TargetError

from .conftest import ROOT, cursor

pytestmark = pytest.mark.desktop


def test_snapshot_is_compact_and_readable(demo):
    text = demo.snapshot()
    assert re.search(r'\[e\d+\] edit "Project name:" #projectName', text)
    assert 'button "Add" #add {disabled}' in text
    assert 'checkbox "Create tests" #createTests {unchecked}' in text
    assert "# native menu bar" in text
    assert len(text) < 3000


def test_no_input_form_flow_and_tree_verification(demo):
    mouse = cursor()
    r = demo.act("set_value", 'edit[label="Project name"]', "Alpha",
                 expect=[{"target": "button#add", "state": "enabled"}])
    assert r["ok"] and r["method"] == "value"
    assert any('button "Add"' in c and "->" in c for c in r["changes"])
    r = demo.act("select", "combobox#kind", "Plugin")
    assert r["method"].startswith("select_option")
    demo.act("check", "checkbox#createTests")
    r = demo.act("click", "button#add")
    assert r["method"] == "bm_click"
    assert any(c.startswith("+") and "Alpha (Plugin, tests)" in c for c in r["changes"])
    v = demo.expect([{"target": "text#status", "name": "Added Alpha"},
                     {"target": "edit#projectName", "value": ""},
                     {"target": "list#projects >> listitem", "count": 1}])
    assert v["ok"], v
    assert cursor() == mouse, "the mouse moved"


def test_native_menu_read_and_fire(demo):
    m = demo.menu()
    assert "File ›" in m["items"] and "Disabled item {disabled}" in m["items"]
    assert demo.menu("File > New")["items"] == "Project"
    r = demo.act("menu", None, "File > New > Project")
    assert r["method"] == "native_menu:wm_command"
    assert demo.expect([{"target": "edit#projectName", "value": "FromMenu"}])["ok"]
    with pytest.raises(LookupError, match="disabled"):
        demo.act("menu", None, "File > Disabled item", timeout=0.5)
    with pytest.raises(LookupError, match="available"):
        demo.act("menu", None, "File > Nope")


def test_clicking_menubar_under_no_input_lists_items_instead_of_opening(demo):
    r = demo.act("click", 'menubar "Application" > menuitem "File"')
    assert r["method"] == "native_menu:listed"
    assert "Clear list" in r["menu_items"]


def test_modal_dialog_via_menu(demo):
    r = demo.act("menu", None, "Help > About...")
    assert any('window "About demo"' in c for c in r["changes"])
    assert demo.expect([{"target": f'window "{demo.title}"', "state": "disabled"}])["ok"]
    assert "uiagent demo 1.0" in demo.snapshot(root='window "About demo"')
    demo.act("click", 'window "About demo" >> button "OK"')
    assert demo.expect([{"target": 'window "About demo"', "state": "gone"},
                        {"target": "text#status", "name": "About closed"}])["ok"]


def test_refs_are_stable_across_snapshots_and_actions(demo):
    tree1 = demo.snap()
    ref_add = demo._find_one(tree1, "button#add").ref
    ref_chk = demo._find_one(tree1, "checkbox#createTests").ref
    demo.act("set_value", ref_add.replace(ref_add, "edit#projectName"), "X")
    demo.act("toggle", ref_chk)  # act by ref
    tree2 = demo.snap()
    assert demo._find_one(tree2, "button#add").ref == ref_add
    assert demo._find_one(tree2, ref_chk).toggle == "on"


def test_errors_help_the_agent(demo):
    with pytest.raises(TargetError) as e:
        demo.act("click", 'button "Ad"')
    assert "Did you mean" in str(e.value) and 'button "Add"' in str(e.value)
    with pytest.raises(TargetError) as e:
        demo.resolve("button")
    assert "elements match" in str(e.value) and "selector:" in str(e.value)
    with pytest.raises(ActionError, match="disabled"):
        demo.act("click", "button#add", timeout=0.5)


def test_no_input_policy_refuses_physical_input(demo):
    with pytest.raises(ActionError, match="policy"):
        demo.act("keys", "edit#projectName", "ctrl+a")


def test_describe_gives_relations(demo):
    d = demo.describe("edit#projectName")
    assert d["label"] == "Project name"
    assert d["selector"] == "edit#projectName"
    assert any('text "Project name:"' in s for s in d["siblings"])
    assert d["window"] == demo.title and "set_value" in d["actions"]


def test_record_then_replay_recipe(demo, tmp_path):
    demo.record_start("add beta")
    demo.act("set_value", "edit#projectName", "Beta")
    demo.act("click", "button#add", expect=[{"target": "text#status", "name": "Added Beta"}])
    rec = demo.record_stop()
    assert [s["do"] for s in rec["steps"]] == ["set_value", "click"]
    assert rec["steps"][0]["target"] == "edit#projectName"
    path = R.save(rec, tmp_path / "beta.json")
    demo.act("menu", None, "File > Clear list")
    assert demo.expect([{"target": "listitem", "state": "gone"}])["ok"]
    rec2 = R.load(path)
    rec2.pop("app")  # replay in the already-attached session
    rep = R.run(rec2, demo)
    assert rep["ok"], R.format_report(rep)
    assert demo.expect([{"target": 'listitem[name^="Beta"]'}])["ok"]


def test_shipped_demo_recipe(demo):
    rep = R.run(ROOT / "recipes" / "demo_add_project.json", demo, params={"name": "Gamma", "kind": "Application"})
    assert rep["ok"], R.format_report(rep)
    assert all(not s.get("method", "").startswith("input:") for s in rep["steps"])


def test_screenshot_fallback_renders_offscreen_png(demo):
    png = demo.screenshot()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 1000
    part = demo.screenshot("button#add")
    assert part[:4] == b"\x89PNG" and len(part) < len(png)


def test_mcp_server_end_to_end(demo):
    calls = [
        ("ui_attach", {"window": "^" + demo.title + "$"}),
        ("ui_snapshot", {"interactive_only": True}),
        ("ui_act", {"action": "set_value", "target": 'edit[label="Project name"]', "value": "Delta",
                    "expect": [{"target": "button#add", "state": "enabled"}]}),
        ("ui_act", {"action": "click", "target": "button#add"}),
        ("ui_verify", {"checks": [{"target": "text#status", "name": "Added Delta"}]}),
        ("ui_menu", {"path": "File"}),
    ]
    msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}}]
    msgs += [{"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": a}}
             for i, (n, a) in enumerate(calls, 1)]
    p = subprocess.run([sys.executable, "-m", "uiagent", "mcp"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", input="\n".join(map(json.dumps, msgs)) + "\n", timeout=120)
    out = {m["id"]: m for m in map(json.loads, filter(str.strip, p.stdout.splitlines()))}
    for i in range(1, len(calls) + 1):
        assert out[i]["result"]["isError"] is False, (calls[i - 1], out[i], p.stderr[-2000:])
    text = lambda i: out[i]["result"]["content"][0]["text"]  # noqa: E731
    assert "edit" in text(2) and "#add" in text(2)
    assert json.loads(text(3))["verify"]["ok"]
    assert json.loads(text(5))["ok"]
    assert "Clear list" in json.loads(text(6))["items"]


# --------------------------------------------------------------- speed features
@pytest.fixture
def mapped(demo, tmp_path, monkeypatch):
    """The demo session with a fresh GUI map in a temp folder."""
    monkeypatch.setenv("UIAGENT_MAP_DIR", str(tmp_path))
    demo.attach(window="^" + demo.title + "$")
    return demo


def test_opened_dialog_comes_back_with_the_action_and_is_learned(mapped):
    r = mapped.act("menu", None, "Help > About...")
    assert 'button "OK"' in r["opened"]["About demo"]          # no extra snapshot needed
    mapped.act("click", 'window "About demo" >> button "OK"')
    ov = mapped.gui_map()
    assert 'screen "About demo"' in ov and "menu 'Help > About...'" in ov
    assert 'button "OK"' in mapped.gui_map("About demo")
    g = mapped.goto("About demo")                                 # replays the learned path
    assert 'button "OK"' in g["snapshot"] and "Help > About..." in g["steps"][0]
    mapped.act("click", 'window "About demo" >> button "OK"')
    assert mapped.map.path.exists()


def test_explore_maps_menus_and_dialogs_without_side_effects(mapped):
    mouse = cursor()
    mapped.act("set_value", "edit#projectName", "Keep me")
    mapped.act("click", "button#add")
    rep = mapped.explore(dialogs=True)
    assert any('Help > About... -> "About demo"' in d for d in rep["dialogs"]), rep
    assert "stopped" not in rep
    menus = mapped.gui_map("menus")
    assert "Clear list" in menus and "Exit" in menus
    assert mapped.expect([{"target": 'window "About demo"', "state": "gone"},
                          {"target": "list#projects >> listitem", "count": 1}])["ok"]   # nothing else fired
    assert cursor() == mouse


def test_batch_does_a_whole_form_in_one_call(mapped):
    r = mapped.batch([
        {"do": "set_value", "target": 'edit[label="Project name"]', "value": "Beta"},
        {"do": "select", "target": "combobox#kind", "value": "Plugin"},
        {"do": "check", "target": "checkbox#createTests"},
        {"do": "click", "target": "button#add"},
        {"do": "expect", "checks": [{"target": "text#status", "name": "Added Beta"}]},
    ])
    assert r["ok"], r["report"]
    assert any("Beta (Plugin, tests)" in c for c in r["changes"])


def test_park_moves_windows_off_screen_and_they_keep_working(mapped):
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    hwnd = mapped.snap().children[0].hwnd
    right = u.GetSystemMetrics(76) + u.GetSystemMetrics(78)
    rect = wintypes.RECT()
    try:
        mapped.park(True)
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        assert rect.left >= right
        r = mapped.act("menu", None, "Help > About...")               # new dialogs are parked too
        d = mapped._find_one(mapped.snap(), 'window "About demo"')
        u.GetWindowRect(d.hwnd, ctypes.byref(rect))
        assert rect.left >= right, r
        mapped.act("click", 'window "About demo" >> button "OK"')
        assert mapped.act("set_value", "edit#projectName", "Parked")["ok"]
    finally:
        mapped.park(False)
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    assert rect.left < right
