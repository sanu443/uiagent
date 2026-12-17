"""Reading less per step (http-api ticket 10): an action without a change report, a ref read on its own, a selector
read from the windows it starts in. Whatever is read, the answer must be the one a whole read gives. The app is a fake
tree behind `snapshot`'s functions, the seam every read goes through."""
import copy

import pytest

from uiagent import actions as A
from uiagent import session as SM
from uiagent.session import Session

from .fakes import tree


class App:
    """A fake app behind `snapshot`: `now` is its current tree (runtime ids are the identities); counts every read."""

    def __init__(self, monkeypatch, now):
        self.now, self.whole, self.parts = now, 0, []
        monkeypatch.setattr(SM.S, "app_root", self.app_root)
        monkeypatch.setattr(SM.S, "refresh", self.refresh)
        monkeypatch.setattr(A, "click", lambda n, **kw: self.clicked.append(n.runtime_id) or "invoke")
        monkeypatch.setattr(A, "settle", lambda s: None)
        monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
        self.clicked = []

    def app_root(self, pid):
        self.whole += 1
        return copy.deepcopy(self.now)

    def refresh(self, node):
        """The element of `node` read again alone: None when it is gone."""
        self.parts.append(node.runtime_id)
        for n in self.now.walk():
            if n.runtime_id and n.runtime_id == node.runtime_id:
                out = copy.deepcopy(n)
                out.parent = None
                return out
        return None


def root(*windows):
    from uiagent.model import Node
    r = Node(role="app", name="demo.exe")
    for w in windows:
        tree(w, r)
    return r


def main_window(extra=()):
    return root(("window", "Main", {"hwnd": 1, "runtime_id": (42, 1)}, [
        ("button", "Save", {"patterns": ("invoke",), "runtime_id": (42, 1, 1)}),
        ("button", "Open", {"patterns": ("invoke",), "runtime_id": (42, 1, 2)}),
        *extra,
    ]))


def session():
    s = Session(learn=False)
    s.pid = 1
    return s


def test_an_action_without_a_change_report_reads_the_app_once(monkeypatch):
    app = App(monkeypatch, main_window())
    r = session().act("click", 'button "Save"', changes=False)
    assert r["ok"] and r["method"] == "invoke" and "changes" not in r
    assert app.whole == 1 and app.clicked == [(42, 1, 1)]


def test_the_change_report_is_still_there_by_default(monkeypatch):
    app = App(monkeypatch, main_window())
    r = session().act("click", 'button "Save"')
    assert r["changes"] == ["no visible change in the UI tree after watching it for 0.0 s"] and app.whole == 2


def test_a_ref_is_read_alone_and_is_the_element_a_whole_read_finds(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    whole = app.whole
    app.now.children[0].children[1].enabled = True          # the app moved on: still the same element
    r = s.act("click", ref, changes=False)
    assert app.whole == whole and app.parts == [(42, 1, 2)] and app.clicked == [(42, 1, 2)]
    assert r["target"] == f'[{ref}] button "Open"' and r["selector"] == 'button "Open"'
    assert s.resolve(ref).runtime_id == (42, 1, 2)          # and a whole read agrees


def test_a_ref_read_alone_answers_with_its_state_now(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    app.now.children[0].children[1].enabled = False
    with pytest.raises(A.ActionError, match="disabled"):
        s.act("click", ref, changes=False, timeout=0.3)
    assert app.clicked == []


def test_a_ref_whose_element_is_gone_is_looked_up_in_a_whole_read(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    del app.now.children[0].children[1]
    whole = app.whole
    with pytest.raises(SM.TargetError, match="gone"):
        s.act("click", ref, changes=False, timeout=0.3)
    assert app.whole > whole and app.clicked == []


def test_a_ref_without_a_runtime_id_of_its_own_is_looked_up_in_a_whole_read(monkeypatch):
    """Toolbars that give several buttons one runtime id (MSAA proxies, SWT): only the whole tree tells which is which."""
    app = App(monkeypatch, main_window(extra=[("button", "Cut", {"runtime_id": (42, 1, 9), "patterns": ("invoke",)}),
                                              ("button", "Copy", {"runtime_id": (42, 1, 9), "patterns": ("invoke",)})]))
    s = session()
    s.snapshot()
    ref = s.resolve('button "Copy"').ref
    whole = app.whole
    s.act("click", ref, changes=False)
    assert app.whole == whole + 1 and app.parts == []


def test_without_an_earlier_read_a_ref_is_looked_up_in_a_whole_read(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.act("click", "e2", changes=False)
    assert app.whole == 1 and app.parts == [] and app.clicked == [(42, 1, 1)]


# ------------------------------------------------------------------ Script steps: the windows a selector names
from uiagent import scope  # noqa: E402
from uiagent import script  # noqa: E402
from uiagent import windowlist as WL  # noqa: E402
from uiagent.explore import backend as BK  # noqa: E402
from uiagent.selector import select  # noqa: E402


class WindowsApp(App):
    """`App`, plus the condition search for windows (`snapshot.window_elements`) and a whole read counted in elements."""

    def __init__(self, monkeypatch, now):
        super().__init__(monkeypatch, now)
        monkeypatch.setattr(SM.S, "window_elements", self.window_elements)
        monkeypatch.setattr(SM.S, "process_name", lambda pid: "demo.exe")
        self.searches = 0

    def window_elements(self, pid):
        self.searches += 1
        out = []
        for i, top in enumerate(self.now.children):
            for n in top.walk():
                if n.role == "window":
                    alone = copy.copy(n)
                    alone.children, alone.parent = [], None
                    out.append((i, alone, False))
        return out


def numbered(r):
    """Every element gets a runtime id of its own (UIA's identity), as a real read gives."""
    for i, n in enumerate(r.descendants(), 1):
        n.runtime_id = n.runtime_id or (42, i)
    return r


def big_app():
    """A main window with 1,200 rows; an About box nested in it (UIA nests owned dialogs); a top-level Find window and
    another window named Find nested in the main one (an MDI child, say)."""
    rows = [("listitem", f"Row {i}") for i in range(1200)]
    return numbered(root(
        ("window", "Main", {"hwnd": 1}, [
            ("list", "rows", {}, rows),
            ("button", "OK", {"patterns": ("invoke",)}),
            ("window", "About", {"hwnd": 2}, [("text", "demo 1.0"), ("button", "OK", {"patterns": ("invoke",)})]),
            ("window", "Find", {}, [("edit", "", {"patterns": ("value",)}), ("button", "Close")]),
        ]),
        ("window", "Find", {"hwnd": 3}, [("text", "Find what:"), ("edit", "", {"patterns": ("value",)}),
                                         ("button", "Next", {"patterns": ("invoke",)})]),
    ))


SELECTORS = ['window "About" >> button "OK"', 'window "About" > button "OK"', 'window "About" >> text',
             'window "Find" >> button "Next"', 'window "Find" >> edit', 'window "Find" >> button',
             'window "Main" >> button "OK"', 'window "Nope" >> button', 'window "About" >> button "Cancel"',
             'button "OK"', 'window[name*="Abo"] >> button', 'window "About":nth(0) >> button "OK"',
             'window "Find" >> edit[label="Find what"]']


def ids(nodes):
    return [n.runtime_id for n in nodes]


def test_a_scoped_read_finds_what_a_whole_read_finds(monkeypatch):
    app = WindowsApp(monkeypatch, big_app())
    b = BK.PywinautoBackend(7)
    whole = b.snapshot()
    scoped_answers = 0
    for sel in SELECTORS:
        part = b.snapshot_scope(sel)
        hits = scope.select_in(part, sel) if part is not None else None
        if hits is not None:
            scoped_answers += 1
            assert ids(hits) == ids(select(whole, sel)), sel
    assert scoped_answers == 7        # the rest: no named window, a window as big as half the app, or several matches


def test_selectors_that_dont_name_their_window_exactly_are_not_scoped():
    for sel in ('button "OK"', 'window[name*="Abo"] >> button', 'window "About":nth(0) >> button',
                'window "About":visible >> button', 'pane "About" >> button', 'window[label="About"] >> button'):
        assert scope.window_step(sel) is None, sel
    assert scope.window_step('window "About" >> button "OK"') is not None


def test_a_small_app_is_read_whole_when_windows_lists_no_window_of_that_name(monkeypatch):
    """Finding the windows through UIA costs most of a whole read there."""
    WindowsApp(monkeypatch, numbered(main_window()))
    b = BK.PywinautoBackend(7)
    b.snapshot()
    assert b.snapshot_scope('window "Main" >> button "Save"') is None


class ListedApp(WindowsApp):
    """`WindowsApp` whose windows with a handle are in Windows' own list too (`windowlist`); `inner`: captions inside
    the windows; `by_handle`: the windows read by their handle."""

    def __init__(self, monkeypatch, now, inner=()):
        super().__init__(monkeypatch, now)
        self.by_handle = []
        monkeypatch.setattr(WL, "windows", lambda pid: tuple(WL.Window(n.hwnd, n.title or n.name, n.enabled)
                                                             for n in self.now.descendants() if n.hwnd))
        monkeypatch.setattr(WL, "child_titles", lambda hwnd: set(inner))
        monkeypatch.setattr(SM.S, "window", self.window)

    def window(self, hwnd):
        self.by_handle.append(hwnd)
        n = next((copy.deepcopy(n) for n in self.now.descendants() if n.hwnd == hwnd), None)
        if n is not None:
            n.parent = None
        return n


def test_one_window_is_read_by_its_handle_at_any_app_size(monkeypatch):
    app = ListedApp(monkeypatch, numbered(main_window()))
    b = BK.PywinautoBackend(7)
    part = b.snapshot_scope('window "Main" >> button "Open"')           # the app was never read
    assert ids(scope.select_in(part, 'window "Main" >> button "Open"')) == [(42, 1, 2)]
    assert app.by_handle == [1] and app.whole == app.searches == 0


def test_a_window_read_by_its_handle_gives_what_a_whole_read_gives(monkeypatch):
    app = ListedApp(monkeypatch, big_app(), inner=["OK", "Find"])       # a window named Find is inside Main
    b = BK.PywinautoBackend(7)
    whole = b.snapshot()
    answers = 0
    for sel in SELECTORS + ['window "Main" >> button', 'window "About" >> *:nth(1)']:
        part = b.snapshot_scope(sel)
        hits = scope.select_in(part, sel) if part is not None else None
        if hits is not None:
            answers += 1
            assert ids(hits) == ids(select(whole, sel)), sel
    assert answers > 7 and set(app.by_handle) == {1, 2}                 # Find: two of them, so never by its handle


def test_a_window_named_with_a_wildcard_is_read_by_its_handle(monkeypatch):
    app = ListedApp(monkeypatch, numbered(main_window()))
    sel = 'window "M*n" >> button "Open"'
    part = BK.PywinautoBackend(7).snapshot_scope(sel)
    assert ids(scope.select_in(part, sel)) == [(42, 1, 2)] and app.by_handle == [1]


@pytest.mark.parametrize("change", ["two windows", "renamed for UIA", "gone"])
def test_a_window_that_the_list_cannot_tell_is_read_whole(monkeypatch, change):
    tops = [("window", "Main", {"hwnd": 1}, [("button", "Save")])]
    if change == "two windows":
        tops.append(("window", "Main", {"hwnd": 2}, [("button", "Save")]))
    app = ListedApp(monkeypatch, numbered(root(*tops)))
    if change == "renamed for UIA":                                     # its caption is Main, its UIA name isn't
        app.now.children[0].name, app.now.children[0].title = "Start", "Main"
    if change == "gone":
        monkeypatch.setattr(SM.S, "window", lambda hwnd: None)
    b = BK.PywinautoBackend(7)
    b.snapshot()
    assert b.snapshot_scope('window "Main" >> button "Save"') is None


def test_a_script_on_a_small_app_reads_only_the_windows_it_names(monkeypatch):
    app = ListedApp(monkeypatch, numbered(main_window()))
    steps = [{"do": "click", "target": 'window "Main" >> button "Save"'},
             {"do": "click", "target": 'window "Main" >> button "Open"'}]
    evs = list(script.run({"title": "t", "steps": steps}, {}, BK.PywinautoBackend(7), timeout=1, poll=0))
    assert all(e["ok"] for e in evs if e["type"] != "start"), evs
    assert app.clicked == [(42, 1, 1), (42, 1, 2)] and app.by_handle == [1, 1] and app.whole == 0


def test_a_script_step_in_a_dialog_of_a_big_app_reads_only_the_dialog(monkeypatch):
    app = WindowsApp(monkeypatch, big_app())
    steps = [{"do": "wait", "target": 'window "Main" >> button "OK"'},          # the first read is whole
             {"do": "click", "target": 'window "About" >> button "OK"',
              "expect": [{"target": 'window "About" >> text', "name_contains": "1.0"}]}]
    evs = list(script.run({"title": "t", "steps": steps}, {}, BK.PywinautoBackend(7), timeout=1, poll=0))
    assert all(e["ok"] for e in evs if e["type"] != "start"), evs
    assert app.whole == 1 and app.clicked and len(app.parts) == 1      # the expect: About alone (the click uses the wait's tree)


def test_a_failed_scoped_step_reports_the_open_windows_of_a_whole_read(monkeypatch):
    WindowsApp(monkeypatch, big_app())
    steps = [{"do": "wait", "target": 'window "Main" >> button "OK"'},
             {"do": "click", "target": 'window "About" >> button "Cancel"'}]
    evs = list(script.run({"title": "t", "steps": steps}, {}, BK.PywinautoBackend(7), timeout=0.2, poll=0))
    bad = evs[-2]
    assert not bad["ok"] and bad["change"][-1] == "open windows now: 'Main', 'Find'"


def test_a_wait_on_refs_reads_only_their_elements(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    whole = app.whole
    app.now.children[0].children[1].enabled = False
    r = s.expect([{"target": ref, "state": "disabled"}], timeout=0)
    assert r == {"ok": True, "results": [f'ok: [{ref}] button "Open" {{disabled}}']}
    assert app.whole == whole and app.parts == [(42, 1, 2)]


def test_a_wait_for_a_ref_to_be_gone_reads_the_whole_app(monkeypatch):
    """An element that no longer answers proves nothing alone (a read can fail while a window closes)."""
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    del app.now.children[0].children[1]
    whole = app.whole
    assert s.expect([{"target": ref, "state": "gone"}], timeout=0)["ok"]
    assert app.whole == whole + 1


def test_ui_act_takes_changes_false(monkeypatch):
    from uiagent.mcp_server import Server
    app = App(monkeypatch, main_window())
    srv = Server(session())
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "ui_act", "arguments": {"action": "click", "target": 'button "Save"', "changes": False}}})
    text = r["result"]["content"][0]["text"]
    assert not r["result"]["isError"] and "changes" not in text and app.whole == 1


# ------------------------------------------------------------------ a hung app fails fast in actions too (ticket 03)
from uiagent import _uia  # noqa: E402


def hung(monkeypatch):
    def check(pid):
        raise _uia.NotAnswering(f"the app (pid {pid}) does not answer")
    monkeypatch.setattr(SM.S, "check_answering", check)


def test_an_action_on_an_app_that_does_not_answer_is_refused_before_it_runs(monkeypatch):
    app = App(monkeypatch, main_window())
    s = session()
    s.snapshot()
    ref = s.resolve('button "Open"').ref
    hung(monkeypatch)
    for target, changes in ((ref, False), ('button "Save"', True), (ref, True)):
        with pytest.raises(_uia.NotAnswering):
            s.act("click", target, changes=changes, timeout=0)
    with pytest.raises(_uia.NotAnswering):
        s.act("menu", None, "File > New", changes=False)
    assert app.clicked == []


def test_a_script_step_on_an_app_that_does_not_answer_fails_in_words(monkeypatch):
    app = WindowsApp(monkeypatch, big_app())
    hung(monkeypatch)
    evs = list(script.run({"title": "t", "steps": [{"do": "click", "target": 'window "Main" >> button "OK"'}]}, {},
                          BK.PywinautoBackend(7), timeout=0.2, poll=0))
    assert not evs[1]["ok"] and "does not answer" in evs[1]["found"] and app.clicked == []
