"""The Script/Practice Runner: reads of the app per step, wait states, three-state checkboxes; and menu bars an app
draws itself."""
import pytest
from .fakes import app

from uiagent import actions as A
from uiagent import script
from uiagent.explore.practice import Runner, StepFailed
from uiagent import session as SM
from uiagent.session import Session


class Backend:
    """A static screen on a fake clock; counts the reads, keeps the actions."""
    def __init__(self):
        self.reads, self.did, self.t = 0, [], 0.0
        self.tree = app(("window", "W", {"hwnd": 1}, [
            ("button", "Go", {"enabled": False, "patterns": ("invoke",)}),
            ("edit", "Name", {"value": "Ana", "patterns": ("value",)}),
            ("checkbox", "Mixed", {"toggle": "mixed", "patterns": ("toggle",)}),
            ("checkbox", "Off", {"toggle": "off", "patterns": ("toggle",)})]))

    def snapshot(self):
        self.reads += 1
        return self.tree

    def menu_items(self, w):
        return []

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def act(self, node, action, value=None):
        self.did.append((node.name, action, value))


def test_a_step_whose_target_is_there_reads_the_app_once():
    b = Backend()
    Runner(b).run_step({"do": "click", "target": 'edit "Name"'})
    assert b.reads == 1
    b.reads = 0
    Runner(b).run_step({"do": "set_value", "target": 'edit "Name"', "value": "x"})
    assert b.reads == 2                     # the write, then one read back (a lost write is written again)
    b.reads = 0
    list(script.run({"title": "t", "steps": [{"do": "expect", "target": 'edit "Name"', "value": "Ana"}]}, {}, b))
    assert b.reads == 1


def test_wait_honours_enabled_and_value():
    r = Runner(Backend(), timeout=1)
    assert not r.wait('button "Go"', "enabled")
    assert r.wait('button "Go"', "disabled")
    with pytest.raises(StepFailed, match="timed out"):
        r.run_step({"do": "wait", "target": 'button "Go"', "state": "enabled"})
    assert r.check([{"target": 'edit "Name"', "value": "Ana"}]) is None
    assert "with value 'Bob'" in r.check([{"target": 'edit "Name"', "value": "Bob"}])
    assert "unknown state" in r.check([{"target": 'edit "Name"', "state": "shiny"}])
    with pytest.raises(ValueError, match="unknown state"):
        script.normalize({"title": "t", "steps": [{"do": "wait", "target": "edit", "state": "shiny"}]})


def test_check_and_uncheck_say_which_state_they_want():
    b = Backend()
    r = Runner(b)
    for do, name in (("check", "Mixed"), ("uncheck", "Mixed"), ("check", "Off"), ("uncheck", "Off")):
        r.run_step({"do": do, "target": f'checkbox "{name}"'})
    assert b.did == [("Mixed", "toggle", "on"), ("Mixed", "toggle", "off"), ("Off", "toggle", "on")]


def drawn_menu_session(monkeypatch, expands):
    tree = app(("window", "W", {"hwnd": 0}, [("menubar", "m", {}, [
        ("menuitem", "File", {"patterns": ("expand",), "expand": "collapsed"})])]))
    monkeypatch.setattr(SM, "REACTION_SECONDS", 0)
    s = Session(learn=False)
    s.pid = 1

    def snap():
        s.last = tree
        return tree
    s.snap = snap

    def submenu(n, policy):
        if not expands:
            raise A.ActionError("no")
        return "expand"
    monkeypatch.setattr(A, "open_submenu", submenu)
    return s


def test_a_drawn_menu_item_with_only_invoke_is_invoked(monkeypatch):
    s = drawn_menu_session(monkeypatch, True)
    item = s.snap().children[0].children[0].children[0]
    item.patterns = ("invoke",)
    pressed = []
    monkeypatch.setattr(A, "W", lambda n: type("W", (), {"invoke": lambda self: pressed.append(n.name)})())
    assert s.act("click", 'menuitem "File"')["method"] == "invoke" and pressed == ["File"]


@pytest.mark.parametrize("policy", ["no-input", "keyboard"])
def test_a_menu_bar_the_app_draws_itself_opens_through_uia(monkeypatch, policy):
    assert drawn_menu_session(monkeypatch, True).act("click", 'menuitem "File"', policy=policy)["method"] == "expand"


def test_a_drawn_menu_that_ignores_expand_names_the_policy_it_needs(monkeypatch):
    with pytest.raises(A.PolicyRefused, match="keyboard"):
        drawn_menu_session(monkeypatch, False).act("click", 'menuitem "File"')


class SwappingEditor(Backend):
    """Windows 11 Notepad right after "Add New Tab": for a moment the tree still shows the old tab's editor, so
    the first write lands on a control that is going away and the new editor stays empty."""
    def __init__(self, lost=1, normalizes=False):
        super().__init__()
        self.lost, self.normalizes = lost, normalizes
        self.editor = self.tree.children[0].children[1]
        self.editor.value = ""

    def act(self, node, action, value=None):
        super().act(node, action, value)
        if action == "set_value":
            if self.lost:
                self.lost -= 1
            else:
                self.editor.value = value.replace("\n", "\r") if self.normalizes else value


def test_a_lost_write_is_written_again():
    b = SwappingEditor(lost=1)
    Runner(b).run_step({"do": "set_value", "target": 'edit "Name"', "value": "a\nb"})
    assert b.editor.value == "a\nb" and [d[1] for d in b.did] == ["set_value", "set_value"]


def test_a_write_that_shows_another_form_is_not_repeated():
    b = SwappingEditor(lost=0, normalizes=True)                 # RichEdit reads "a\nb" back as "a\rb"
    Runner(b).run_step({"do": "set_value", "target": 'edit "Name"', "value": "a\nb"})
    assert len(b.did) == 1


def test_clearing_a_field_is_not_checked():
    b = SwappingEditor(lost=0)
    Runner(b).run_step({"do": "set_value", "target": 'edit "Name"', "value": ""})
    assert b.reads == 1 and len(b.did) == 1


def test_a_write_that_never_sticks_gives_up_and_lets_the_step_pass():
    b = SwappingEditor(lost=99)                                 # the step's own expect, if any, then says why
    Runner(b, timeout=2).run_step({"do": "set_value", "target": 'edit "Name"', "value": "x"})
    assert 2 <= len(b.did) <= 4


def test_a_capability_evaluates_every_key_of_a_check_and_refuses_one_nobody_knows():
    r = Runner(Backend(), timeout=1)
    assert r.check([{"target": "checkbox", "count": 2}, {"target": 'edit "Name"', "value_contains": "an"}]) is None
    assert "count 9" in r.check([{"target": "checkbox", "count": 9}])
    assert "'valeu' is not a check" in r.check([{"target": 'edit "Name"', "valeu": "Ana"}])
    with pytest.raises(StepFailed, match="timed out"):
        r.run_step({"do": "wait", "target": "checkbox", "count": 9})
