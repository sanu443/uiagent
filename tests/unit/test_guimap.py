from uiagent.guimap import GuiMap, controls_of, screen_name, window_of
from uiagent.session import _nm, diff

from .fakes import app


def sample():
    return app(
        ("window", "Main", {"hwnd": 1}, [
            ("button", "New", {"patterns": ("invoke",)}),
            ("tree", "", {}, [("treeitem", "row1", {"patterns": ("select",)})]),
            ("edit", "", {"aid": "search", "patterns": ("value",)}),
        ]),
        ("window", "Settings", {"hwnd": 2}, [
            ("button", "OK", {"patterns": ("invoke",)}),
            ("button", "Cancel", {"patterns": ("invoke",)}),
        ]),
    )


def test_controls_skip_data_rows_and_carry_selectors():
    root = sample()
    ctl = controls_of(root.children[0], root)
    sels = [c["selector"] for c in ctl]
    assert 'button "New"' in sels and "edit#search" in sels
    assert not any("row1" in s for s in sels)   # tree rows are data, not layout
    assert window_of(root.children[1].children[0]) is root.children[1]
    assert screen_name(root.children[1]) == "Settings"


def test_map_learns_paths_and_survives_reload(tmp_path):
    root = sample()
    m = GuiMap("demo.exe", tmp_path / "demo.json")
    m.record_screen(root.children[0], root, main=True)
    m.record_screen(root.children[1], root)
    m.record_transition("Main", "Settings", {"do": "menu", "value": "Tools > Settings..."})
    m.record_transition("Main", "Settings", {"do": "menu", "value": "Tools > Settings..."})
    m.record_transition("Settings", "Advanced", {"do": "click", "target": 'button "Advanced..."'})
    m.save()
    m2 = GuiMap.load("demo.exe", tmp_path / "demo.json")
    assert m2.data["transitions"][0]["count"] == 2
    path = m2.path_to("Advanced", ["Main"])
    assert [t["to"] for t in path] == ["Settings", "Advanced"]
    assert m2.path_to("settings", ["Main", "Settings"]) == []      # already open, case-insensitive
    assert m2.path_to("Nowhere", ["Main"]) is None
    ov = m2.overview()
    assert 'screen "Main" (main window' in ov and "menu 'Tools > Settings...'" in ov
    assert 'button "OK"' in m2.screen_text("Settings")


def test_broken_map_file_is_not_fatal(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{not json", encoding="utf-8")
    assert GuiMap.load("x.exe", p).data["screens"] == {}


def test_keybinding_suffix_flips_are_not_reported_as_changes():
    assert _nm("Save (Ctrl+S)") == "Save" and _nm("Back (Alt+←)") == "Back" and _nm("Foo (bar)") == "Foo (bar)"
    a = sample()
    b = sample()
    b.children[0].children[0].name = "New (Ctrl+N)"
    assert diff(a, b) == ["no visible change in the UI tree"]
