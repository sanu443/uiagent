"""`uiagent tree`: what UI Automation reports, all of it, and `--watch`. The command on a fake UI Automation."""
import json

import pytest

from uiagent import __main__ as M
from uiagent import background as B
from uiagent import snapshot, tree

from .fakeuia import Element as E
from .fakeuia import broken, install


@pytest.fixture
def run(monkeypatch, capsys):
    """run(top-level elements or a function that gives them, *arguments) -> (exit code, the lines it printed)."""
    def go(elements, *args):
        install(monkeypatch, elements if callable(elements) else lambda: elements)
        code = M.main(["tree", "--pid", "7", *args])
        return code, [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    return go


def walk(elements):
    for e in elements:
        yield e
        yield from walk(e["children"])


def names(line):
    return [e["name"] for e in walk(line["windows"])]


def test_every_element_is_there_once_in_order_and_whole(run):
    long = "first line\r\n" + "x" * 5000
    els = [E("window", "Main", E("pane", "", E("pane", "", E("edit", "Text", patterns=("Value", "Text", "ItemContainer"), value=long,
                                                          readonly=False, aid="1001", cls="Edit", hwnd=5, rect=(1, 2, 3, 4)))),
             E("treeitem", "leaf", patterns=("ExpandCollapse", "SelectionItem"), expand=3, selected=False),
             E("slider", "Size", patterns=("RangeValue",), range_value=0.123456789),
             E(59999, "new kind", offscreen=True, enabled=False),
             *[E("button", f"b{i}") for i in range(600)]),
           E("window", "Other")]
    code, [said] = run(els)
    assert code == 0 and said["event"] == "tree" and said["pid"] == 7 and said["process"] == "demo.exe"
    assert names(said) == ["Main", "", "", "Text", "leaf", "Size", "new kind", *[f"b{i}" for i in range(600)], "Other"]
    assert said["elements"] == 608
    by = {e["name"]: e for e in walk(said["windows"])}
    assert by["Text"] == {
        "role": "edit", "control_type": 50004, "name": "Text", "id": "1001", "class": "Edit", "title": None, "value": long,
        "range_value": None, "left_out": [],
        "states": {"enabled": True, "offscreen": False, "focused": False, "focusable": False, "readonly": False,
                   "toggle": None, "expand": None, "selected": None, "password": False},
        "patterns": ["ItemContainer", "Text", "Value"], "rect": [1, 2, 3, 4], "hwnd": 5, "pid": 7, "children": [],
        "children_error": None}
    assert by["leaf"]["states"]["expand"] == "leaf" and by["leaf"]["states"]["selected"] is False
    assert by["Size"]["range_value"] == 0.123456789 and by["Size"]["value"] is None
    assert by["new kind"]["control_type"] == 59999 and by["new kind"]["role"] == "unknown"
    assert by["new kind"]["states"]["offscreen"] and not by["new kind"]["states"]["enabled"]


def test_a_minimized_window_keeps_what_uia_says_about_off_screen(run, monkeypatch):
    class Iconic:
        IsIconic = staticmethod(lambda hwnd: True)
        GetWindowTextLengthW = staticmethod(lambda hwnd: 0)
        GetWindowTextW = staticmethod(lambda *a: 0)
    monkeypatch.setattr(snapshot, "_user32", Iconic)
    _, [said] = run([E("window", "Main", E("button", "OK", offscreen=True), offscreen=True, hwnd=5)])
    assert [e["states"]["offscreen"] for e in walk(said["windows"])] == [True, True]


def test_a_password_is_left_out_and_the_element_says_so(run):
    secret = "hunter2 & co"
    _, [said] = run([E("window", "Main", E("edit", "Password", E("text", secret), E("edit", "in", patterns=("Value",), value=secret),
                                           patterns=("Value",), value=secret, password=True))])
    assert secret not in json.dumps(said)
    field = said["windows"][0]["children"][0]
    assert field["value"] is None and field["left_out"] == ["value"] and field["states"]["password"]
    assert [c["left_out"] for c in field["children"]] == [["name", "value"], ["value"]]


def test_children_that_cannot_be_read_are_not_shown_as_a_leaf(run):
    _, [said] = run([E("window", "Main", E("list", "rows", unreadable=True))])
    assert said["windows"][0]["children"][0]["children_error"]


def test_a_dialog_uia_lists_twice_is_there_once_under_its_owner(run):
    """Toolbar buttons that share a runtime id are different elements and all stay."""
    def dialog():
        return E("window", "Dialog", E("button", "OK"), hwnd=2, rid=(42, 2))
    _, [said] = run([dialog(), E("window", "Main", dialog(), E("button", "a", rid=(1,)), E("button", "b", rid=(1,)), hwnd=1)])
    assert names(said) == ["Main", "Dialog", "OK", "a", "b"]


def test_the_output_survives_any_code_page(run, capsys, monkeypatch):
    install(monkeypatch, lambda: [E("window", "știință \ud800 日本")])
    assert M.main(["tree", "--pid", "7"]) == 0
    out = capsys.readouterr().out
    assert out.isascii() and json.loads(out)["windows"][0]["name"] == "știință \ud800 日本"


@pytest.mark.parametrize("args", [[], ["--pid", "7", "--seconds", "3"], ["--pid", "7", "--watch", "--seconds", "0"]])
def test_wrong_usage(args):
    with pytest.raises(SystemExit) as e:
        M.main(["tree", *args])
    assert e.value.code == 2


# ------------------------------------------------------------------ --watch

@pytest.fixture
def app(monkeypatch):
    """An app whose reads come from a list (an exception is raised, [] is no window); after the last it has closed."""
    def go(*reads):
        left = [reads[0], *reads]                           # attaching reads once
        monkeypatch.setattr(B, "running_since", lambda pid: 1 if left else None)

        def read():
            if not left:
                return []
            now = left.pop(0)
            if isinstance(now, BaseException):
                raise now
            return now
        return read
    return go


def test_watch_prints_the_first_tree_then_one_line_per_change_until_the_app_closes(run, app):
    def w(name):
        return [E("window", name)]
    code, said = run(app(w("a"), w("a"), w("b"), broken(), ValueError("NULL COM pointer access"), w("b"), [], w("c")),
                     "--watch", "--interval", "0")
    assert code == 0
    assert [names(x) for x in said[:-1]] == [["a"], ["b"], [], ["c"]]
    assert all(x["event"] == "tree" and x["time"] for x in said[:-1])
    assert {k: said[-1][k] for k in ("event", "reason", "trees", "reads", "unreadable")} == {
        "event": "end", "reason": "closed", "trees": 4, "reads": 9, "unreadable": 2}


def test_watch_ends_after_the_given_time(run):
    code, said = run([E("window", "a")], "--watch", "--seconds", "0.3", "--interval", "0.05")
    assert code == 0 and [x["event"] for x in said] == ["tree", "end"] and said[-1]["reason"] == "time"


def test_watch_stopped_with_ctrl_c_says_so(run, app):
    code, said = run(app([E("window", "a")], KeyboardInterrupt()), "--watch", "--interval", "0")
    assert code == 0 and [x["event"] for x in said] == ["tree", "end"] and said[-1]["reason"] == "stopped"


def test_watch_ends_when_nobody_reads_any_more(run, monkeypatch):
    monkeypatch.setattr(tree, "reader_gone", lambda: True)
    code, said = run([E("window", "a")], "--watch")
    assert code == 0 and [x["event"] for x in said] == ["tree"]


def test_a_tree_that_stays_unreadable_is_an_error(run, app, monkeypatch, capsys):
    monkeypatch.setattr(tree, "READ_SECONDS", 0.2)
    reads = iter([[E("window", "a")]])

    def read():
        for x in reads:
            return x
        raise broken("no answer")
    install(monkeypatch, read)
    assert M.main(["tree", "--pid", "7"]) == 1
    said = capsys.readouterr()
    assert said.out == "" and "could not be read" in said.err
