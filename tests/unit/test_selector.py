import pytest

from uiagent.model import infer_labels
from uiagent.selector import SelectorError, parse, select

from .fakes import wizard


@pytest.fixture
def t():
    root = wizard()
    infer_labels(root)
    return root


def names(nodes):
    return [n.name for n in nodes]


def test_role_and_exact_name(t):
    assert names(select(t, 'button "Finish"')) == ["Finish"]


def test_snapshot_line_is_a_selector(t):
    # a snapshot line without its [ref] must parse and match
    assert len(select(t, 'checkbox "Use default location"')) == 1


def test_mnemonic_and_padding_are_ignored_for_exact_name(t):
    assert names(select(t, 'button "Next"')) == ["&Next  "]


def test_descendant_and_child_combinators(t):
    assert len(select(t, 'button "OK"')) == 2
    assert names(select(t, 'window "New Project" >> button "OK"')) == ["OK"]
    assert names(select(t, 'menubar > menuitem')) == ["File", "Edit"]
    assert select(t, 'window "Main" > treeitem') == []
    assert names(select(t, 'window "Main" >> treeitem')) == ["src", "test"]


def test_automation_id(t):
    assert names(select(t, "button#okButton")) == ["OK"]
    assert names(select(t, '[id="okButton"]')) == ["OK"]


def test_numeric_ids_still_matchable_but_hidden_from_lines(t):
    pane = select(t, "pane#4711")[0]
    assert "#4711" not in pane.line()


def test_operators(t):
    assert names(select(t, 'button[name*="ANC"]')) == ["Cancel"]
    assert names(select(t, 'button[name^="fin"]')) == ["Finish"]
    assert names(select(t, 'button[name$="cel"]')) == ["Cancel"]
    assert names(select(t, 'treeitem[name~="^s.c$"]')) == ["src"]
    assert "Finish" not in names(select(t, 'window "New Project" >> button[name!="Finish"]'))


def test_label_relation(t):
    e = select(t, 'edit[label="Project name"]')
    assert len(e) == 1 and e[0].value == ""
    assert select(t, 'edit[label="Location"]')[0].value == "C:\\ws"


def test_pseudos(t):
    assert names(select(t, "window \"New Project\" >> button:disabled")) == ["&Next  ", "Finish"]
    assert names(select(t, 'button:enabled[name="OK"]')) == ["OK", "OK"]
    assert names(select(t, "treeitem:nth(1)")) == ["test"]
    assert names(select(t, "treeitem:last")) == ["test"]
    assert names(select(t, "treeitem:nth(-2)")) == ["src"]
    assert select(t, "treeitem:nth(9)") == []
    assert names(select(t, "checkbox:checked")) == ["Use default location"]
    assert names(select(t, "treeitem:collapsed")) == ["src"]


def test_role_aliases(t):
    assert len(select(t, "textbox")) == 2
    assert names(select(t, 'dialog "New Project" >> btn "Cancel"')) == ["Cancel"]


def test_quoting():
    s = parse(r'button "say \"hi\""')
    assert s.steps[0][1].attrs[0].value == 'say "hi"'
    assert parse("button 'single'").steps[0][1].attrs[0].value == "single"


@pytest.mark.parametrize("bad", ["", ">> button", "button >>", 'button "x" button', "button[name=", ":nth", "button:bogus",
                                 '[nosuch="x"]'])
def test_bad_selectors_raise(t, bad):
    with pytest.raises(SelectorError):
        select(t, bad)


def test_document_order_and_dedupe(t):
    # both windows contain buttons; descendant search must not return duplicates
    res = select(t, "window >> button")
    assert len(res) == len(set(map(id, res))) == 5


def test_a_pseudo_right_after_an_automation_id_is_a_pseudo():
    # the ambiguity error tells agents to add :nth(k); after #id it was read as part of the id (Excel, ticket 07)
    s = parse("button#FileTabButton:nth(0)")
    comp = s.steps[0][1]
    assert [(a.key, a.value) for a in comp.attrs] == [("id", "FileTabButton")] and comp.pseudos == [("nth", 0)]
    assert parse("#A1:last").steps[0][1].pseudos == [("last", None)]
    assert parse("#ns:part.x").steps[0][1].attrs[0].value == "ns:part.x"          # a colon inside an id stays


# ------------------------------------------------------------------ wildcards in a window's quoted name
def titled(*titles):
    from .fakes import app
    return app(*[("window", t, {"hwnd": i}, [("button", "Save", {})]) for i, t in enumerate(titles, 1)])


@pytest.mark.parametrize("sel, title, hit", [
    ('window "*new* - Notepad++*"', "new 1 - Notepad++", True),
    ('window "*new* - Notepad++*"', "*new 6 - Notepad++ [Administrator]", True),
    ('window "*new* - Notepad++*"', "hello.txt - Notepad++", False),
    ('window "new * - Notepad++"', "new 1 - Notepad++", True),
    ('window "new * - Notepad++"', "*new 1 - Notepad++", False),         # no star in front: none is guessed
    ('dialog "Save*"', "Save As", True),
    ('window "save*"', "Save As", False),                                # exact names are case-sensitive; so are these
    # a star in front alone is Notepad++'s and Eclipse's mark for unsaved text
    ('window "*new 1 - Notepad++"', "*new 1 - Notepad++", True),
    ('window "*new 1 - Notepad++"', "new 1 - Notepad++", False),
    # spelled as an attribute a name stays literal, stars and all
    ('window[name="a*c"]', "a*c", True),
    ('window[name="a*c"]', "abc", False),
])
def test_a_star_in_a_windows_quoted_name_stands_for_any_text_unless_it_is_only_the_first_character(sel, title, hit):
    from uiagent import scope
    from uiagent.selector import Index
    root = titled(title)
    want = [title] if hit else []
    assert names(select(root, sel)) == want
    assert names(select(root, sel, index=Index(root))) == want
    assert scope.window_step(sel).match(root.children[0]) is hit
    assert len(select(root, sel + ' >> button "Save"')) == len(want)


def test_a_star_in_any_other_controls_name_is_itself():
    from .fakes import app
    root = app(("window", "Open", {}, [("listitem", "All files (*.*)", {}), ("listitem", "All files (a.b)", {}),
                                       ("tabitem", "*new 1", {}), ("tabitem", "new 1", {})]))
    assert names(select(root, 'listitem "All files (*.*)"')) == ["All files (*.*)"]
    assert names(select(root, 'tabitem "*new 1"')) == ["*new 1"]


def test_the_colon_after_a_label_may_be_there_or_not(t):
    assert select(t, 'edit[label="Project name:"]') == select(t, 'edit[label="Project name"]') != []
    t2 = titled("W")
    t2.children[0].children[0].label = "File name:"                      # a Backend that keeps the colon
    assert len(select(t2, 'button[label="File name"]')) == 1
    assert select(t2, 'button[label="File"]') == []


def test_a_label_of_only_a_colon_is_not_every_control_without_a_label(t):
    assert select(t, 'pane[label=":"]') == []


def test_a_stable_selector_of_a_title_with_a_star_in_it_stays_literal():
    from uiagent.model import stable_selector
    root = titled("a*c", "abc")
    assert names(select(root, stable_selector(root.children[0], root))) == ["a*c"]


# ------------------------------------------------------------------ a selector that matches nothing
def test_the_nearest_controls_are_those_of_its_role_in_the_window_it_names_most_alike_first(t):
    from uiagent.selector import nearest
    assert nearest(t, 'window "New Project" >> button "Finsh"')[0] == 'button "Finish"'
    assert len(nearest(t, 'window "New Project" >> button "Finsh"')) == 3
    assert nearest(t, 'window "New Project" >> edit[label="Projekt"]') == ['edit[label="Project name"]', 'edit[label="Location"]']
    assert nearest(t, 'window "New Projekt" >> button "OK"') == ['window "New Project"', 'window "Main"']
    assert nearest(t, 'window "Main" >> slider "Zoom"') == [] == nearest(t, 'button "Finish"')


def test_the_nearest_controls_never_show_a_value():
    from .fakes import app
    from uiagent.selector import nearest
    root = app(("window", "W", {}, [("edit", "Key", {"value": "s3cret", "patterns": ("value",)})]))
    assert nearest(root, 'edit "Kay"') == ['edit "Key"']


@pytest.mark.parametrize("sel, warned", [
    ('button "*Save*"', True), ('window "Save*" >> button "Sa*ve"', True), ('edit[label="*name*"]', True),
    ('window[name="*new*"]', True),
    ('window "*Save*"', False), ('listitem "All files (*.*)"', False), ('listitem "Text (*.txt;*.log)"', False),
    ('tabitem "*new 1"', False), ('edit "Password*"', False), ('button[name*="Save"]', False), ('text "2 * 3"', False),
])
def test_a_star_that_can_only_be_meant_as_a_wildcard_but_is_not_one_is_told(sel, warned):
    from uiagent.selector import literal_star
    assert bool(literal_star(sel)) is warned
