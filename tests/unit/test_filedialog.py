"""The file name of a Windows file dialog (uiagent/filedialog.py). The Save As dialog shows a name written by UIA's
ValuePattern and then saves under its own (measured on Notepad++, ticket 06 of wait-for-the-app); typed characters are
used. A fake Windows layer stands in for the dialog: it keeps what its name box shows and what it would save as."""
import pytest

from uiagent import actions as A
from uiagent import filedialog as F
from uiagent import keymsg as K

from .fakes import app


class Dialog:
    """A file dialog: window 1 > combo 2 > edit 3; a plain dialog's edit is 9. Text typed counts, text written doesn't."""
    def __init__(self, shown="new 1", ctl=1001, host="FloatNotifySink", keeps=True, resets=0):
        self.shown, self.used, self.keeps, self.resets = shown, shown, keeps, resets
        self.ctl, self.host, self.selected, self.t, self.typed = ctl, host, False, 0.0, 0
        self.caret = len(shown)

    def cls(self, hwnd):
        return {1: "#32770", 2: "ComboBox", 3: "Edit", 4: self.host, 9: "Edit"}.get(hwnd, "")

    def parent(self, hwnd):
        return {3: 2, 2: 4, 4: 1, 9: 1}.get(hwnd, 0)

    def root(self, hwnd):
        return 1

    def control_id(self, hwnd):
        return {3: self.ctl, 9: 77}.get(hwnd, 0)

    def edit_in(self, hwnd):
        return 3 if hwnd in (2, 4) else 0

    def post(self, hwnd, msg, wparam, lparam):
        assert hwnd == 3
        if msg == F.EM_SETSEL:
            self.selected = True
            self.typed += 1
            return True
        old, at = ("", 0) if self.selected else (self.shown, self.caret)
        self.selected = False
        ch = "" if wparam == 8 else chr(wparam)
        new, self.caret = old[:at] + ch + old[at:], at + len(ch)
        if self.keeps:
            self.shown = self.used = new
        return True

    def text(self, hwnd):
        if self.resets and self.t > 0.02:                  # the dialog puts its own name back while it loads
            self.resets -= 1
            self.shown = self.used = "new 1"
        return self.shown

    def selection(self, hwnd):
        return (0, len(self.shown)) if self.selected else (self.caret, self.caret)

    def sleep(self, s):
        self.t += s

    def now(self):
        return self.t


def nodes(role="edit", hwnd=3):
    return app(("window", "Save As", {"hwnd": 1, "cls": "#32770"}, [
        ("combobox", "File name:", {"hwnd": 4, "patterns": ("value",)}, [
            (role, "File name:", {"hwnd": hwnd, "patterns": ("value",)})])]))


def target(role="edit", hwnd=3):
    return nodes(role, hwnd).children[0].children[0].children[0]


@pytest.mark.parametrize("value", ["C:\\tmp\\hello.txt", "hello.txt", ""])
@pytest.mark.parametrize("dialog", [{}, {"ctl": 1148, "host": "ComboBoxEx32"}, {"ctl": 1152, "host": ""}])
def test_the_name_is_typed_over_the_old_one_so_the_dialog_uses_it(value, dialog):
    d = Dialog(**dialog)
    assert F.set_name(target(), value, win=d) == "wm_char" and d.used == value


def test_the_combo_box_around_the_name_is_the_name_too():
    d = Dialog()
    assert F.set_name(nodes().children[0].children[0], "a.txt", win=d) == "wm_char" and d.used == "a.txt"


def test_another_control_is_not_a_file_name():
    d = Dialog()
    assert F.set_name(target(hwnd=9), "x", win=d) is None               # an edit of some dialog
    assert F.set_name(target(hwnd=0), "x", win=d) is None               # no window of its own
    d.cls = lambda h: "Edit" if h == 3 else "Notepad++"
    assert F.set_name(target(), "x", win=d) is None and d.used == "new 1"


def test_a_name_the_dialog_resets_while_it_opens_is_typed_again():
    d = Dialog(resets=1)
    F.set_name(target(), "a.txt", win=d)
    assert d.used == "a.txt" and d.typed == 2


def test_a_name_that_does_not_hold_fails_and_says_what_is_there():
    d = Dialog(keeps=False)
    with pytest.raises(A.ActionError, match="file name.*'new 1'"):
        F.set_name(target(), "a.txt", win=d)
    assert d.t < 10


def test_set_value_uses_it_on_every_way_to_act(monkeypatch):
    d = Dialog()
    monkeypatch.setattr(F, "Win32", lambda: d)
    monkeypatch.setattr(A, "W", lambda n: pytest.fail("the ValuePattern the dialog ignores"))
    assert A.set_value(target(), "a.txt") == "wm_char" and d.used == "a.txt"
    from uiagent.explore.bridge import BridgeBackend
    b = BridgeBackend.__new__(BridgeBackend)
    b.call = lambda **kw: pytest.fail("the ValuePattern the dialog ignores")
    assert b.act(target(), "set_value", "b.txt") == "held" and d.used == "b.txt"


def test_a_script_step_does_not_write_a_name_again_that_the_dialog_already_holds(monkeypatch):
    """The combo box of an Open dialog shows no value in the tree, though its name is set."""
    from uiagent import script
    from uiagent.explore.backend import PywinautoBackend
    d, b = Dialog(ctl=1148), PywinautoBackend(1)
    monkeypatch.setattr(F, "Win32", lambda: d)
    b.snapshot, b.menu_items, b.sleep = nodes, lambda w: [], d.sleep
    steps = [{"do": "set_value", "target": 'combobox "File name:"', "value": "a.txt"}]
    assert list(script.run({"title": "t", "steps": steps}, {}, b))[-1]["ok"]
    assert d.used == "a.txt" and d.typed == 1


# ------------------------------------------------------------------ typing into the name box
def typed(monkeypatch, d, text):
    from uiagent.explore.backend import PywinautoBackend
    monkeypatch.setattr(F, "Win32", lambda: d)
    monkeypatch.setattr(K, "Win32", lambda: d)
    d.scan_code = lambda vk: 0
    return PywinautoBackend(1).act(target(), "type", text)


def test_a_name_typed_before_the_dialog_selected_its_own_replaces_that_one(monkeypatch):
    """Seen on Notepad++ 2026-12-17, once Scripts got fast: "hello0.txtnew 2" was saved and every step said ok."""
    d = Dialog("new 2")
    d.caret = 0                                             # filled in, not selected yet
    assert typed(monkeypatch, d, "a.txt") == "held" and d.used == "a.txt"


def test_a_name_typed_over_the_selected_one_is_read_back_too(monkeypatch):
    d = Dialog(resets=1)
    d.selected = True
    assert typed(monkeypatch, d, "a.txt") == "held" and d.used == "a.txt"


def test_text_typed_behind_what_is_there_is_added_to_it(monkeypatch):
    d = Dialog("")
    typed(monkeypatch, d, "C:/tmp/")
    assert typed(monkeypatch, d, "a.txt") is None and d.used == "C:/tmp/a.txt"


def test_keys_after_the_name_are_sent_once_it_holds(monkeypatch):
    d, keys = Dialog("new 2"), []
    d.caret, chars = 0, d.post
    d.post = lambda h, m, w, l: keys.append((m, w, d.used)) or True if m in (K.WM_KEYDOWN, K.WM_KEYUP) else chars(h, m, w, l)
    assert typed(monkeypatch, d, "a{{1}}.txt\n") is None       # something was sent after it: no promise about the app
    assert keys == [(K.WM_KEYDOWN, 13, "a{1}.txt"), (K.WM_KEYUP, 13, "a{1}.txt")]
