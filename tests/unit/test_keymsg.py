"""Typing without the real keyboard by window messages (uiagent/keymsg.py) with a fake Windows layer: text is posted as WM_CHAR to
the control's window (its own handle, else its nearest ancestor's), line breaks, tabs and {Named} keys as
WM_KEYDOWN/WM_KEYUP with a pause after each so the app can move between fields, the target is selected through UIA
first, and chords that need a held modifier are refused (ticket 02 of agent-authored-scripts: Excel ignores
ValuePattern writes into cells, the Save As file name box ignores WM_SETTEXT, but both take posted characters)."""
import pytest

from uiagent import keymsg as K
from uiagent import script as SC

from .fakeapp import FakeApp
from .fakes import app


class FakeWin:
    def __init__(self):
        self.log, self.t = [], 0.0

    def post(self, hwnd, msg, wparam, lparam):
        self.log.append((hwnd, {K.WM_CHAR: "char", K.WM_KEYDOWN: "down", K.WM_KEYUP: "up"}[msg], wparam))
        return True

    def scan_code(self, vk):
        return 0

    def sleep(self, s):
        self.log.append(("pause", s))
        self.t += s


def sent(win):
    """The log without pauses, as readable tokens: characters joined, keys by name."""
    out = []
    for e in win.log:
        if e[0] == "pause":
            continue
        _, kind, w = e
        if kind == "char":
            if out and isinstance(out[-1], str) and not out[-1].startswith("<"):
                out[-1] += chr(w)
            else:
                out.append(chr(w))
        elif kind == "down":
            out.append(f"<{w:#x}>")
    return out


def test_text_is_posted_as_characters_and_line_breaks_as_enter_with_a_pause():
    win = FakeWin()
    K.post(500, "Ana\tSales\n", win=win)
    assert sent(win) == ["Ana", f"<{K.VK['tab']:#x}>", "Sales", f"<{K.VK['enter']:#x}>"]
    downs = [i for i, e in enumerate(win.log) if e[0] != "pause" and e[1] == "down"]
    for i in downs:                                   # key down, key up, then a pause before the next character
        assert win.log[i + 1][1] == "up" and win.log[i + 2][0] == "pause"
    assert all(e[0] == 500 for e in win.log if e[0] != "pause")


def test_named_keys_in_braces_and_literal_braces():
    win = FakeWin()
    K.post(7, "{F12}{{x}}{Escape}", win=win)
    assert sent(win) == [f"<{K.VK['f12']:#x}>", "{x}", f"<{K.VK['escape']:#x}>"]


def test_an_unknown_key_name_or_a_chord_is_refused_before_anything_is_sent():
    win = FakeWin()
    with pytest.raises(ValueError, match="unknown key"):
        K.post(7, "abc{Nope}", win=win)
    with pytest.raises(ValueError, match="modifier"):
        K.keys(7, "ctrl+s", win=win)
    assert win.log == []


def test_keys_takes_the_friendly_key_spec():
    win = FakeWin()
    K.keys(7, "f12", win=win)
    K.keys(7, "down down enter", win=win)
    assert sent(win) == [f"<{K.VK[k]:#x}>" for k in ("f12", "down", "down", "enter")]


def test_the_target_is_selected_first_and_the_message_goes_to_its_nearest_window():
    root = app(("window", "Book1 - Excel", {"hwnd": 10}, [
        ("pane", "", {"hwnd": 20}, [("datagrid", "Grid", {}, [
            ("dataitem", "A1", {"aid": "A1", "patterns": ("select", "value")})])]),
        ("edit", "File name:", {"hwnd": 30, "patterns": ("value",)}),
    ]))
    cell = next(n for n in root.walk() if n.aid == "A1")
    box = next(n for n in root.walk() if n.name == "File name:")
    picked, win = [], FakeWin()
    assert K.type_into(cell, "Name", select=picked.append, win=win) == "wm_char"
    assert picked == [cell] and {e[0] for e in win.log if e[0] != "pause"} == {20}
    win2 = FakeWin()
    K.type_into(box, "C:\\a.xlsx", select=picked.append, win=win2)
    assert picked == [cell] and {e[0] for e in win2.log if e[0] != "pause"} == {30}


def test_a_control_with_no_window_anywhere_up_its_tree_is_an_error():
    root = app(("window", "X", {}, [("edit", "Name", {})]))
    with pytest.raises(K.KeyMessageError, match="window handle"):
        K.type_into(next(n for n in root.walk() if n.role == "edit"), "x", select=lambda n: None, win=FakeWin())


def test_script_type_and_keys_steps_go_to_the_backend():
    fake = FakeApp(main=("window", "Book1 - Excel", {}, [("dataitem", "A1", {"aid": "A1"})]))
    script = {"title": "t", "steps": [{"do": "type", "target": "dataitem#A1", "value": "Name\n"},
                                      {"do": "keys", "target": "dataitem#A1", "value": "f12"}]}
    events = list(SC.run(script, {}, fake))
    assert events[-1]["ok"], events
    assert [(e["action"], e["value"]) for e in fake.log] == [("type", "Name\n"), ("keys", "f12")]
    assert SC.say({"do": "type", "target": "dataitem#A1", "value": "Ana"}) == "Type Ana into dataitem#A1"
    assert SC.say({"do": "keys", "target": 'edit "File name:"', "value": "enter"}) == "Press enter in File name:"


def test_type_and_keys_steps_need_a_target_and_a_value():
    for do in ("type", "keys"):
        with pytest.raises(ValueError, match="value"):
            SC.normalize({"title": "x", "steps": [{"do": do, "target": "edit"}]})


# ------------------------------------------------------------------ typing into a window as a whole
class FocusWin(FakeWin):
    """`focus`: the window of the thread that has the keyboard focus; `inside`: the windows inside window 10."""
    def __init__(self, focus):
        super().__init__()
        self.focus, self.inside = focus, {20}

    def focused_in(self, hwnd):
        return self.focus if hwnd == 10 and self.focus in self.inside | {10} else 0

    def is_top(self, hwnd):
        return hwnd == 10


def editor_window():
    return app(("window", "new 1 - Notepad++", {"hwnd": 10}, [("pane", "", {"hwnd": 20, "cls": "Scintilla"})])).children[0]


def test_text_for_a_window_goes_to_the_control_in_it_that_has_the_keyboard_focus():
    win = FocusWin(20)
    K.type_into(editor_window(), "Hello", select=None, win=win)
    assert sent(win) == ["Hello"] and {e[0] for e in win.log} == {20}


@pytest.mark.parametrize("focus", [0, 99])              # none, or in another window of the app (a dialog)
def test_text_for_a_window_where_nothing_has_the_focus_is_refused_and_not_sent(focus):
    win = FocusWin(focus)
    with pytest.raises(K.KeyMessageError, match="name the control"):
        K.type_into(editor_window(), "Hello", select=None, win=win)
    assert win.log == []


def test_a_control_of_its_own_gets_the_text_wherever_the_focus_is():
    win = FocusWin(0)
    K.type_into(editor_window().children[0], "Hello", select=None, win=win)
    assert {e[0] for e in win.log} == {20}
