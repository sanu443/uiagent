import pytest

from uiagent import inputs, nativemenu


@pytest.mark.parametrize("spec,expected", [
    ("ctrl+s", "^s"), ("ctrl+shift+s", "^+s"), ("alt+f n", "%fn"), ("enter", "{ENTER}"),
    ("ctrl+a delete", "^a{DELETE}"), ("f5", "{F5}"), ("shift+tab", "+{TAB}"), ("+", "{+}"),
])
def test_key_spec_translation(spec, expected):
    assert inputs.to_pywinauto(spec) == expected


@pytest.mark.parametrize("bad", ["", "hyper+x", "ctrl+nosuchkey"])
def test_bad_key_specs(bad):
    with pytest.raises(ValueError):
        inputs.to_pywinauto(bad)


def test_text_escaping_for_send_keys():
    assert inputs.escape_text("a+b {x}\n") == "a{+}b {{}x{}}{ENTER}"


def test_menu_text_cleanup_and_matching():
    assert nativemenu.clean("&New\tAlt+Shift+N") == ("New", "Alt+Shift+N")
    assert nativemenu.clean("Fish && &Chips") == ("Fish & Chips", "")
    assert nativemenu.norm("Open File&...") == "open file"
    assert nativemenu.norm("Other…") == "other"
    assert nativemenu.split_path("File > New > Java Project") == ["File", "New", "Java Project"]
    assert nativemenu.split_path("File->New") == ["File", "New"]
    items = [nativemenu.Item(t, "", i, True, False, False) for i, t in enumerate(["Project...", "Package", "Class"])]
    assert nativemenu._match(items, "project").text == "Project..."
    assert nativemenu._match(items, "Pack").text == "Package"
    with pytest.raises(nativemenu.MenuError):
        nativemenu._match(items, "P")
    with pytest.raises(nativemenu.MenuError, match="available"):
        nativemenu._match(items, "Interface")


def test_menu_match_ignores_numbered_prefix():
    items = [nativemenu.Item(t, "", i, True, False, False)
             for i, t in enumerate(["1 Java Application", "2 JUnit Test", "Run Configurations..."])]
    assert nativemenu._match(items, "Java Application").text == "1 Java Application"
    assert nativemenu._match(items, "1 Java Application").text == "1 Java Application"
    assert nativemenu._match(items, "JUnit").text == "2 JUnit Test"


def test_a_reading_command_says_what_it_did_not_find_without_a_traceback(monkeypatch, capsys):
    from uiagent.__main__ import main
    from uiagent.session import Session
    monkeypatch.setattr(Session, "windows", lambda self, text=None: [])
    assert main(["snapshot", "--window", "No such app 4711"]) == 1
    said = capsys.readouterr()
    assert said.out == "" and said.err.startswith("no window matches") and "Traceback" not in said.err
