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
