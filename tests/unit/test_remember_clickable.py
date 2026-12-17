"""A text whose message click changed something is remembered in the GUI map and marked `{clickable}`; one whose click changed
nothing is not, and the reply says so (ticket 04 of disguised-controls). At the `Session.act` seam on a fake app."""
import json

import pytest

from uiagent import actions as A
from uiagent import session as SM
from uiagent.guimap import GuiMap
from uiagent.selector import SelectorError, parse, select
from uiagent.session import Session

from .fakes import app

OPEN = "text#openProject"
CAPTION = 'text "Recent projects"'


class StartPage:
    """A start page with two texts: "Open ..." reacts to a click, the caption "Recent projects" doesn't. `title`: the
    window's name; `twins`: how many texts look like "Open ..."."""

    def __init__(self, monkeypatch, method="message:click", title="vFlash", twins=1):
        self.opened, self.method, self.title, self.twins = 0, method, title, twins
        monkeypatch.setattr(SM.S, "app_root", lambda pid: self.tree())
        monkeypatch.setattr(SM.S, "check_answering", lambda pid: None)
        monkeypatch.setattr(A, "click", self.click)
        monkeypatch.setattr(A, "settle", lambda s: None)
        monkeypatch.setattr(SM, "REACTION_SECONDS", 0)

    def click(self, node, **kw):
        self.opened += node.aid == "openProject"
        return self.method

    def tree(self):
        return app(("window", self.title, {"hwnd": 1}, [
            *[("text", "Open ...", {"aid": "openProject"})] * self.twins, ("text", "Recent projects"),
            ("button", "Help", {"patterns": ("invoke",)}), ("text", f"Opened {self.opened}", {"aid": "status"})]))


def session(path):
    s = Session(learn=False)
    s.pid = 1
    s.map = GuiMap.load("vflash.exe", path)
    return s


@pytest.fixture
def file(tmp_path):
    return tmp_path / "map.json"


def line(snapshot, name):
    return next(x.strip() for x in snapshot.splitlines() if f'"{name}"' in x)


def test_a_click_that_changed_something_is_remembered_also_by_a_new_session(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    assert "{clickable}" not in s.snapshot()
    s.act("click", OPEN)
    for again in (s, session(file)):
        text = again.snapshot()
        assert line(text, "Open ...").endswith('text "Open ..." #openProject {clickable}')
        assert text.count("{clickable}") == 1
        assert "Open ..." in again.snapshot(interactive_only=True)
        assert "text#openProject   [click] {clickable}" in again.gui_map("vFlash")
    entry = json.loads(file.read_text(encoding="utf-8"))["screens"]["vFlash"]["clickable"]
    assert [(e["selector"], e["by"]) for e in entry] == [(OPEN, "message")]
    s.act("click", OPEN)
    assert len(s.map.data["screens"]["vFlash"]["clickable"]) == 1


def test_the_marked_line_is_a_selector_and_the_role_stays_text(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    s.act("click", OPEN)
    text = line(s.snapshot(), "Open ...")
    ref, selector = text[1:].split("] ", 1)
    assert s.resolve(selector).ref == ref and s.resolve(selector).role == "text"
    assert s.act("click", selector)["ok"]
    assert s.find(OPEN)[0]["states"] == ["clickable"] and s.describe(OPEN)["states"] == ["clickable"]


def test_a_click_that_changed_nothing_says_so_and_marks_nothing(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    r = s.act("click", CAPTION)
    assert r["ok"] and len(r["changes"]) == 1
    assert r["changes"][0].startswith("message click sent, nothing changed") and "0.0 s" in r["changes"][0]
    assert "{clickable}" not in s.snapshot() and "{clickable}" not in s.gui_map("vFlash")


def test_only_message_clicks_are_remembered(monkeypatch, file):
    StartPage(monkeypatch, method="invoke")
    s = session(file)
    s.act("click", OPEN)
    assert "{clickable}" not in s.snapshot()
    StartPage(monkeypatch)
    s.act("click", OPEN, changes=False)                 # nobody looked whether it changed anything
    assert "{clickable}" not in s.snapshot()


def test_the_mark_itself_is_no_change(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    r = s.batch([{"do": "click", "target": OPEN}])
    assert r["changes"] == [c for c in r["changes"] if "Opened" in c] and "{clickable}" in s.snapshot()


def test_another_screen_or_a_look_alike_is_not_marked(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    s.act("click", OPEN)
    StartPage(monkeypatch, title="Options")
    assert "{clickable}" not in s.snapshot()
    StartPage(monkeypatch, twins=2)                     # which of the two it was can't be told
    assert "{clickable}" not in s.snapshot()


@pytest.mark.parametrize("content", ["[]", '{"screens": []}', '{"screens": {"vFlash": 3}}',
                                     '{"screens": {"vFlash": {"clickable": 5}}}',
                                     '{"screens": {"vFlash": {"clickable": [1, {"selector": "text \\"x"}]}}}', "{nope"])
def test_a_map_that_makes_no_sense_never_fails_an_action(monkeypatch, file, content):
    file.write_text(content, encoding="utf-8")
    StartPage(monkeypatch)
    s = session(file)
    assert s.act("click", OPEN)["ok"] and s.act("click", CAPTION)["ok"]
    assert "Open ..." in s.snapshot()


def test_a_map_that_cannot_be_written_never_fails_an_action(monkeypatch, file):
    StartPage(monkeypatch)
    s = session(file)
    monkeypatch.setattr(GuiMap, "save", lambda self: (_ for _ in ()).throw(PermissionError("read-only")))
    assert s.act("click", OPEN)["ok"] and "{clickable}" in s.snapshot()         # still known in this session


def test_states_copied_with_a_snapshot_line_select_nothing_by_themselves():
    tree = app(("window", "W", {"hwnd": 1}, [("button", "Go", {"enabled": False}), ("text", "Go")]))
    assert [n.role for n in select(tree, 'button "Go" {disabled, focused}')] == ["button"]
    assert [n.role for n in select(tree, 'window "W" {selected} >> text "Go" {clickable}')] == ["text"]
    for bad in ("{clickable}", 'button "Go" {', 'button "Go" {Flash now}'):
        with pytest.raises(SelectorError):
            parse(bad)


def test_the_mark_changes_nothing_a_survey_goes_by():
    tree = app(("window", "W", {"hwnd": 1}, [("text", "Open ...")]))
    text = tree.children[0].children[0]
    before = (text.is_interactive(), text.actions, text.states())
    text.clickable = True
    assert (text.is_interactive(), text.actions, text.states()) == before


def test_a_minimized_window_shown_for_the_click_is_no_proof(monkeypatch, file):
    page = StartPage(monkeypatch)
    real, up = page.tree, []

    def click(node, shown=None, **kw):
        up.append(1)
        shown()
        return "message:click"
    monkeypatch.setattr(A, "click", click)

    def tree():
        root = real()
        root.children[0].minimized = not up
        if not up:
            root.children[0].children.pop()
        return root
    page.tree = tree
    s = session(file)
    r = s.act("click", CAPTION)
    assert r["changes"][-1].startswith("message click sent, nothing changed"), r["changes"]
    assert "{clickable}" not in s.snapshot()
