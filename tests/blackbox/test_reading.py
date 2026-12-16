"""Group "reading": looking at an app through the engine's read routes (`POST /api/read/WHAT`: `windows`, `snapshot`,
`find`, `describe`, `menu`, `tree`) and the tree watch (`POST /api/read/tree/watch`, the Witness), on the demo app and
Notepad++ in the background, as AGENT_MANUAL.md promises (API REFERENCE, "Reads and the tree"; the answers are the
commands' `--json`, whose fields are in COMMANDS). 200 `{ok: true, result}` done; `{ok: false, error}` no window matches,
a wrong selector, nothing to describe, no such menu item. The commands' exit codes for the same: group "cli"."""
import hashlib
import os
import re
from pathlib import Path

import pytest

from .box import find, walk

SECRET = "demo-secret-4711"                 # what the demo app's password field holds
FIELDS = {"role", "control_type", "name", "id", "class", "title", "value", "range_value", "left_out", "states", "patterns",
          "rect", "hwnd", "pid", "children", "children_error"}
NOWHERE = "^no window has this title 7f3a$"


@pytest.fixture
def demo(box):
    return box.demo()


def read(box, what, app=None, ok=True, **args):
    """`POST /api/read/WHAT` of `app` (an App of the Box) on the hidden desktop; its `result`, or with `ok=False` its
    `error` (and the read must have failed)."""
    at = {"window": app.window} if app is not None else {}
    out = box.api.post(f"/api/read/{what}", {**at, "background": True, "args": args})
    assert out["ok"] is ok, out
    return out["result"] if ok else out["error"]


def lines(found) -> str:
    """A `find` answer as the command prints it: each match's line and selector."""
    return "\n".join(f"{m['line']}\n    selector: {m['selector']}" for m in found)


def test_windows_lists_the_app_only_on_its_hidden_desktop(box, demo):
    title = demo.window.strip("^$")
    listed = read(box, "windows")
    assert any(w["title"] == title and w["pid"] == demo.pid and w["process"] == "powershell.exe" for w in listed), listed
    assert [w["pid"] for w in read(box, "windows", filter=title[:8])] == [demo.pid]
    users = box.api.post("/api/read/windows", {"background": False, "args": {"filter": title}})
    assert users["ok"] and users["result"] == []                                      # not on the user's desktop
    assert read(box, "windows", filter="no window has this 7f3a") == []


def test_snapshot_is_an_outline_whose_lines_are_selectors(box, demo):
    out = read(box, "snapshot", demo)["snapshot"]
    for line in ('edit "Project name:" #projectName', 'button "Add" #add {disabled}', 'combobox "Kind:" #kind value="Library"',
                 'checkbox "Create tests" #createTests {unchecked}', 'menuitem "File" {collapsed}', 'text "Ready" #status'):
        assert line in out
    assert SECRET not in out
    interactive = read(box, "snapshot", demo, interactive=True)["snapshot"]
    assert "#projectName" in interactive and 'text "Ready"' not in interactive
    # a line of the outline, without its [ref], finds that control
    assert "button#add" in lines(read(box, "find", demo, selector='button "Add" #add'))


def test_find_and_describe(box, demo):
    found = lines(read(box, "find", demo, selector="button"))
    assert 'button "Add" #add {disabled}' in found and 'button "About..." #aboutButton' in found
    assert "selector: button#add" in found
    described = read(box, "describe", demo, selector="button#add")
    assert described["selector"] == "button#add" and described["states"] == ["disabled"] and "click" in described["actions"]
    assert any("#projectName" in s for s in described["siblings"])
    assert described["window"] == demo.window.strip("^$")
    password = box.api.post("/api/read/describe", {"window": demo.window, "background": True,
                                                   "args": {"selector": "edit#password"}})
    assert "password" in password["result"]["states"] and SECRET not in str(password)
    assert SECRET not in str(read(box, "find", demo, selector="edit"))


def test_a_selector_that_matches_nothing_or_is_wrong(box, demo):
    assert read(box, "find", demo, selector="button#nosuch") == []                     # find: no match, ok
    missing = read(box, "describe", demo, ok=False, selector="button#nosuch")
    assert "nothing matches" in missing and 'button "Add" #add' in missing             # with what is there
    for what in ("find", "describe"):
        assert "bad" in read(box, what, demo, ok=False, selector='button[[["')


def test_menu_reads_the_menu_bar_without_opening_it(box, demo):
    bar = read(box, "menu", demo)
    assert bar["items"].splitlines()[0] == "File ›" and "Disabled item {disabled}" in bar["items"]
    assert "About..." in bar["items"]
    file = read(box, "menu", demo, path="File")
    assert file["items"].splitlines() == ["New ›", "Clear list", "Disabled item {disabled}", "Exit"]
    assert "no menu item 'Nosuch'" in read(box, "menu", demo, ok=False, path="Nosuch")
    # nothing was opened: the menu is still collapsed
    assert 'menuitem "File" {collapsed}' in read(box, "snapshot", demo)["snapshot"]


def test_tree_is_every_element_whole(box, demo):
    raw = box.api.call("POST", "/api/read/tree", {"window": demo.window, "background": True}, raw=True)
    assert raw.isascii() and SECRET.encode() not in raw
    line = read(box, "tree", demo)
    assert line["event"] == "tree" and line["process"] == "powershell.exe" and line["pid"] == demo.pid
    elements = list(walk(line["windows"]))
    assert line["elements"] == len(elements)
    assert all(set(e) >= FIELDS for e in elements)
    assert find(line, id="note")[0]["name"] == "A long note: " + "0123456789" * 12 + " end"        # not shortened
    [password] = find(line, id="password")
    assert password["states"]["password"] and password["value"] is None and password["left_out"] == ["value"]
    [add] = find(line, role="button", id="add")
    assert add["states"]["enabled"] is False and add["patterns"] and "Invoke" in add["patterns"]
    assert add["rect"] == read(box, "describe", demo, selector="button#add")["rect"]   # the same control as describe's
    assert find(line, id="kind")[0]["value"] == "Library" and find(line, id="createTests")[0]["states"]["toggle"] == "off"
    assert find(line, role="menuitem", name="File")[0]["states"]["expand"] == "collapsed"
    [window] = find(line, role="window", name=demo.window.strip("^$"))
    assert window["title"] == window["name"] and window["hwnd"]


def call(box, session, tool, **args):
    out = box.api.post(f"/api/sessions/{session}/call/{tool}", {"args": args})
    assert out["ok"], out
    return out["result"]


def test_the_witness_sees_another_process_change_the_app_and_the_app_end(box, demo):
    with box.witness(window=demo.window) as w:
        first = w.until(lambda x: find(x, id="status") and find(x, id="status")[0]["name"] == "Ready")
        assert box.api.post("/api/sessions/s/attach", {"args": {"window": demo.window, "explore": False},
                                                       "background": True})["ok"]
        call(box, "s", "ui_act", action="set_value", target="edit#projectName", value="Saturn")
        enabled = w.until(lambda x: find(x, id="add")[0]["states"]["enabled"])
        call(box, "s", "ui_act", action="click", target="button#add")
        added = w.until(lambda x: find(x, role="listitem", name="Saturn (Library)"))
        box.api.delete("/api/sessions/s")
        assert first < enabled < added
        assert find(w.lines[added], id="status")[0]["name"] == "Added Saturn"
        box.api.post("/api/background/close", {"force": True})
        end = w.ended()
    assert end["type"] == "done" and end["reason"] == "closed"
    assert end["trees"] == len(w.trees())
    assert all(a["windows"] != b["windows"] for a, b in zip(w.trees(), w.trees()[1:]))      # a line only on a change
    assert Path(w.file).read_text(encoding="utf-8").count("\n") == len(w.lines)          # kept as it came


def test_the_witness_can_say_no(box, demo):
    """The group's test that must fail: waiting for a state the app never shows is a failure, not a pass."""
    with box.witness(window=demo.window) as w:
        w.until(lambda x: find(x, id="add"))
        with pytest.raises(AssertionError, match="saw no such tree"):
            w.until(lambda x: find(x, role="listitem", name="never added"), seconds=3)


@pytest.mark.parametrize("what", ["snapshot", "find", "describe", "menu", "tree"])
def test_no_matching_window_is_not_ok(box, what):
    out = box.api.post(f"/api/read/{what}", {"window": NOWHERE, "background": True, "wait_window": 1,
                                             "args": {"selector": "button"}})
    assert out["ok"] is False and "no window" in out["error"].lower() and "result" not in out, out


def _user_npp():
    """The user's own Notepad++ settings and session: they must not change."""
    d = Path(os.environ["APPDATA"]) / "Notepad++"
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (d / "config.xml", d / "session.xml") if f.exists()}


def test_notepad_plus_plus(box):
    before = _user_npp()
    npp = box.notepad_pp()
    listed = read(box, "windows", filter="Notepad++")
    assert any(w["process"] == "notepad++.exe" and w["pid"] == npp.pid and w["title"] == "new 1 - Notepad++"
               for w in listed), listed
    by = {"process": "notepad++.exe", "window": npp.window, "background": True}

    def at(what, **args):
        out = box.api.post(f"/api/read/{what}", {**by, "args": args})
        return out
    snap = at("snapshot")["result"]["snapshot"]
    assert 'menuitem "File"' in snap and 'tabitem "new 1" {selected}' in snap
    assert 'tabitem "new 1"' in lines(at("find", selector="tab >> tabitem")["result"])
    children = [re.sub(r"^\[e\d+\] ", "", c) for c in at("describe", selector="tab")["result"]["children"]]
    assert [c for c in children if "tabitem" in c] == ['tabitem "new 1" {selected}']
    items = at("menu", path="File")["result"]["items"].splitlines()
    assert items[0] == "New <Ctrl+N>" and any(i.startswith("Save As...") for i in items)
    assert "nothing matches" in at("describe", selector='button "No such button 7f3a"')["error"]
    with box.witness(process="notepad++.exe", pid=npp.pid) as w:
        w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1"])
        assert box.api.post("/api/sessions/n/attach", {"args": {"pid": npp.pid, "explore": False},
                                                       "background": True})["ok"]
        call(box, "n", "ui_act", action="menu", value="File > New")
        box.api.delete("/api/sessions/n")
        two = w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1", "new 2"])
        assert find(w.lines[two], role="window", name="new 2 - Notepad++")
        line = w.lines[two]
    assert line["process"] == "notepad++.exe" and line["pid"] == npp.pid and line["elements"] == len(list(walk(line["windows"])))
    box.api.post("/api/background/close", {"force": True})
    assert _user_npp() == before
