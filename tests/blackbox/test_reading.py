"""Group "reading": looking at an app with `windows`, `snapshot`, `find`, `describe`, `menu` and `tree` (also `--watch`),
on the demo app and Notepad++ in the background, as AGENT_MANUAL.md promises (COMMANDS, COMMAND REFERENCE). Exit codes:
0 done; 1 no window matches, a wrong selector, nothing to describe, no such menu item; 2 wrong usage."""
import hashlib
import os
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


def at(app):
    return ("--window", app.window, "--background")


def test_windows_lists_the_app_only_on_its_hidden_desktop(box, demo):
    title = demo.window.strip("^$")
    listed = box.run("windows", "--background").out
    assert title in listed and f"pid={demo.pid}" in listed and "powershell.exe" in listed
    assert title in box.run("windows", title[:8], "--background").out
    assert box.run("windows", title).out.strip() == ""                    # not on the user's desktop
    assert box.run("windows", "no window has this 7f3a", "--background").out.strip() == ""


def test_snapshot_is_an_outline_whose_lines_are_selectors(box, demo):
    out = box.run("snapshot", *at(demo)).out
    for line in ('edit "Project name:" #projectName', 'button "Add" #add {disabled}', 'combobox "Kind:" #kind value="Library"',
                 'checkbox "Create tests" #createTests {unchecked}', 'menuitem "File" {collapsed}', 'text "Ready" #status'):
        assert line in out
    assert SECRET not in out
    interactive = box.run("snapshot", *at(demo), "--interactive").out
    assert "#projectName" in interactive and 'text "Ready"' not in interactive
    # a line of the outline, without its [ref], finds that control
    assert "button#add" in box.run("find", 'button "Add" #add', *at(demo)).out


def test_find_and_describe(box, demo):
    found = box.run("find", "button", *at(demo)).out
    assert 'button "Add" #add {disabled}' in found and 'button "About..." #aboutButton' in found
    assert "selector: button#add" in found
    described = box.run("describe", "button#add", *at(demo)).json()
    assert described["selector"] == "button#add" and described["states"] == ["disabled"] and "click" in described["actions"]
    assert any("#projectName" in s for s in described["siblings"])
    assert described["window"] == demo.window.strip("^$")
    password = box.run("describe", "edit#password", *at(demo))
    assert "password" in password.json()["states"] and SECRET not in password.out
    assert SECRET not in box.run("find", "edit", *at(demo)).out


def test_a_selector_that_matches_nothing_or_is_wrong(box, demo):
    nothing = box.run("find", "button#nosuch", *at(demo))
    assert nothing.out.strip() == ""                                       # find: no lines, exit 0
    missing = box.run("describe", "button#nosuch", *at(demo), ok=1)
    assert "nothing matches" in missing.err and 'button "Add" #add' in missing.err      # with what is there
    for command in ("find", "describe"):
        wrong = box.run(command, 'button[[["', *at(demo), ok=1)
        assert "bad" in wrong.err and wrong.out.strip() == ""


def test_menu_reads_the_menu_bar_without_opening_it(box, demo):
    bar = box.run("menu", *at(demo)).json()
    assert bar["items"].splitlines()[0] == "File ›" and "Disabled item {disabled}" in bar["items"]
    assert "About..." in bar["items"]
    file = box.run("menu", "File", *at(demo)).json()
    assert file["items"].splitlines() == ["New ›", "Clear list", "Disabled item {disabled}", "Exit"]
    assert "no menu item 'Nosuch'" in box.run("menu", "Nosuch", *at(demo), ok=1).err
    # nothing was opened: the menu is still collapsed
    assert 'menuitem "File" {collapsed}' in box.run("snapshot", *at(demo)).out


def test_tree_is_every_element_whole(box, demo):
    line = box.run("tree", *at(demo)).json()
    assert line["event"] == "tree" and line["process"] == "powershell.exe" and line["pid"] == demo.pid
    elements = list(walk(line["windows"]))
    assert line["elements"] == len(elements)
    assert all(set(e) >= FIELDS for e in elements)
    assert find(line, id="note")[0]["name"] == "A long note: " + "0123456789" * 12 + " end"        # not shortened
    [password] = find(line, id="password")
    assert password["states"]["password"] and password["value"] is None and password["left_out"] == ["value"]
    [add] = find(line, role="button", id="add")
    assert add["states"]["enabled"] is False and add["patterns"] and "Invoke" in add["patterns"]
    assert add["rect"] == box.run("describe", "button#add", *at(demo)).json()["rect"]   # the same control as describe's
    assert find(line, id="kind")[0]["value"] == "Library" and find(line, id="createTests")[0]["states"]["toggle"] == "off"
    assert find(line, role="menuitem", name="File")[0]["states"]["expand"] == "collapsed"
    [window] = find(line, role="window", name=demo.window.strip("^$"))
    assert window["title"] == window["name"] and window["hwnd"]
    raw = box.run("tree", *at(demo)).out
    assert raw.isascii() and SECRET not in raw and len(raw.splitlines()) == 1


def test_the_witness_sees_another_process_change_the_app_and_the_app_end(box, demo):
    with box.witness(*at(demo)) as w:
        first = w.until(lambda x: find(x, id="status") and find(x, id="status")[0]["name"] == "Ready")
        box.run("call", "ui_attach", "--session", "s", "--window", demo.window, "--no-explore", "--background")
        box.run("call", "ui_act", "--session", "s", "--action", "set_value", "--target", "edit#projectName",
                "--value", "Saturn", "--background")
        enabled = w.until(lambda x: find(x, id="add")[0]["states"]["enabled"])
        box.run("call", "ui_act", "--session", "s", "--action", "click", "--target", "button#add", "--background")
        added = w.until(lambda x: find(x, role="listitem", name="Saturn (Library)"))
        box.run("session", "detach", "s")
        assert first < enabled < added
        assert find(w.lines[added], id="status")[0]["name"] == "Added Saturn"
        box.run("background", "close", "--force")
        end = w.ended()
    assert end["event"] == "end" and end["reason"] == "closed" and w.p.returncode == 0
    assert end["trees"] == len(w.trees())
    assert all(a["windows"] != b["windows"] for a, b in zip(w.trees(), w.trees()[1:]))      # a line only on a change
    assert Path(w.file).read_text(encoding="utf-8").count("\n") == len(w.lines)          # kept as it came


def test_the_witness_can_say_no(box, demo):
    """The group's test that must fail: waiting for a state the app never shows is a failure, not a pass."""
    with box.witness(*at(demo)) as w:
        w.until(lambda x: find(x, id="add"))
        with pytest.raises(AssertionError, match="saw no such tree"):
            w.until(lambda x: find(x, role="listitem", name="never added"), seconds=3)


@pytest.mark.parametrize("command", [("snapshot",), ("find", "button"), ("describe", "button"), ("menu",),
                                     ("tree", "--wait", "1")], ids=lambda c: c[0])
def test_no_matching_window_is_exit_1(box, command):
    r = box.run(*command, "--window", NOWHERE, "--background", ok=1)
    assert "no window matches" in r.err and r.out.strip() == ""


@pytest.mark.parametrize("args", [("tree", "--bogus"), ("find", "--background"), ("describe",), ("snapshot", "--interactive", "x")],
                         ids=lambda a: " ".join(a))
def test_wrong_usage_is_exit_2(box, args):
    assert "usage:" in box.run(*args, ok=2).err


def _user_npp():
    """The user's own Notepad++ settings and session: they must not change."""
    d = Path(os.environ["APPDATA"]) / "Notepad++"
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (d / "config.xml", d / "session.xml") if f.exists()}


def test_notepad_plus_plus(box):
    before = _user_npp()
    npp = box.notepad_pp()
    title = box.run("windows", "Notepad++", "--background").out
    assert "notepad++.exe" in title and f"pid={npp.pid}" in title and "new 1 - Notepad++" in title
    by = ("--process", "notepad++.exe", "--window", npp.window, "--background")
    snap = box.run("snapshot", *by).out
    assert 'menuitem "File"' in snap and 'tabitem "new 1" {selected}' in snap
    assert 'tabitem "new 1"' in box.run("find", "tab >> tabitem", *by).out
    assert [c for c in box.run("describe", "tab", *by).json()["children"] if "tabitem" in c] == ['[e7] tabitem "new 1" {selected}']
    items = box.run("menu", "File", *by).json()["items"].splitlines()
    assert items[0] == "New <Ctrl+N>" and any(i.startswith("Save As...") for i in items)
    assert "nothing matches" in box.run("describe", 'button "No such button 7f3a"', *by, ok=1).err
    with box.witness("--process", "notepad++.exe", "--pid", npp.pid) as w:
        w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1"])
        box.run("call", "ui_attach", "--session", "n", "--pid", npp.pid, "--no-explore", "--background")
        box.run("call", "ui_act", "--session", "n", "--action", "menu", "--value", "File > New", "--background")
        box.run("session", "detach", "n")
        two = w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1", "new 2"])
        assert find(w.lines[two], role="window", name="new 2 - Notepad++")
        line = w.lines[two]
    assert line["process"] == "notepad++.exe" and line["pid"] == npp.pid and line["elements"] == len(list(walk(line["windows"])))
    box.run("background", "close", "--force")
    assert _user_npp() == before
