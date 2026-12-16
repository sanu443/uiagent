from uiagent.model import Node, infer_labels, render, stable_selector
from uiagent.selector import select

from .fakes import app, wizard


def test_line_format_is_compact_and_informative():
    n = Node(role="edit", name="", aid="projectName", value="Demo", label="Project name", ref="e7",
             patterns=("value",))
    assert n.line() == '[e7] edit #projectName label="Project name" value="Demo"'
    b = Node(role="button", name="Finish", enabled=False, ref="e9")
    assert b.line() == '[e9] button "Finish" {disabled}'
    c = Node(role="checkbox", name="Tests", toggle="on", focused=True)
    assert c.line(with_ref=False) == 'checkbox "Tests" {focused, checked}'


def test_a_text_area_without_a_role_of_its_own_is_shown_and_found_by_its_class():
    """Notepad++'s editor is a nameless pane without actions; what it holds is its name, so neither can find it again."""
    root = app(("window", "Ed", {}, [("pane", "", {}), ("pane", "", {"cls": "Scintilla"})]))
    assert '[e3] pane [class="Scintilla"]' in render(root) and "[e2]" not in render(root)
    assert 'pane [class="Scintilla"]' in render(root, interactive_only=True)
    editor = root.children[0].children[1]
    editor.name = "some text"
    assert editor.line(with_ref=False) == 'pane "some text" [class="Scintilla"]'
    assert stable_selector(editor, root) == 'pane[class="Scintilla"]'
    assert select(root, editor.line(with_ref=False)) == select(root, 'pane[class="Scintilla"]') == [editor]


def test_password_value_is_never_rendered():
    n = Node(role="edit", name="Password", value="hunter2", password=True)
    assert "hunter2" not in n.line()


def test_long_and_multiline_text_is_clipped():
    n = Node(role="text", name="a\nb" + "x" * 200)
    line = n.line()
    assert "a↵b" in line and "\\" not in line and len(line) < 100


def test_render_folds_unnamed_wrappers_and_hides_offscreen():
    root = app(("window", "W", {}, [
        ("pane", "", {}, [("pane", "", {}, [("button", "Deep")])]),
        ("button", "Hidden", {"offscreen": True}),
    ]))
    out = render(root)
    assert "pane" not in out
    assert '    [e4] button "Deep"' in out  # hoisted to sit directly under the window
    assert "Hidden" not in out
    assert "Hidden" in render(root, include_offscreen=True)


def test_render_announces_truncation():
    kids = [("listitem", f"item{i}") for i in range(50)]
    root = app(("window", "W", {}, [("list", "L", {}, kids)]))
    out = render(root, max_nodes=10)
    assert "more children" in out and "item49" not in out


def test_render_depth_limit_is_announced():
    root = app(("window", "W", {}, [("group", "A", {}, [("group", "B", {}, [("button", "C")])])]))
    out = render(root, max_depth=2)
    assert "depth limit" in out and '"C"' not in out


def test_interactive_only():
    root = wizard()
    infer_labels(root)
    out = render(root, interactive_only=True)
    assert "text" not in out.split("\n", 2)[1]
    assert 'button "Finish"' in out and 'text "Location:"' not in out


def test_labels_inferred_from_preceding_text():
    root = wizard()
    infer_labels(root)
    edits = [n for n in root.walk() if n.role == "edit"]
    assert [e.label for e in edits] == ["Project name", "Location"]


def test_label_from_own_name_when_it_looks_like_a_label():
    root = app(("window", "W", {}, [("edit", "Module name:")]))
    infer_labels(root)
    assert select(root, 'edit[label="Module name"]')


def test_stable_selectors_are_unique_and_minimal():
    root = wizard()
    infer_labels(root)
    for n in root.descendants():
        if not n.is_interesting():
            continue
        sel = stable_selector(n, root)
        found = select(root, sel)
        assert found == [n], (n.line(), sel, [f.line() for f in found])
    finish = select(root, 'button "Finish"')[0]
    assert stable_selector(finish, root) == 'button "Finish"'
    ok2 = select(root, "button#okButton")[0]
    assert stable_selector(ok2, root) == "button#okButton"
    ok1 = select(root, 'window "Main" >> button "OK"')[0]
    assert stable_selector(ok1, root) == 'window "Main" >> button "OK"'
    edit = select(root, 'edit[label="Project name"]')[0]
    assert stable_selector(edit, root) == 'edit[label="Project name"]'


def test_actions_from_patterns():
    assert Node(role="button", patterns=("invoke",)).actions == ["click"]
    assert Node(role="edit", patterns=("value",), readonly=True).actions == []
    assert Node(role="treeitem", patterns=("expand", "select"), expand="expanded").actions == ["collapse", "select"]
