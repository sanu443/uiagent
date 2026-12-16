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
    assert r["changes"] == ["no visible change in the UI tree"] and app.whole == 2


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
        s.act("click", ref, changes=False)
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
