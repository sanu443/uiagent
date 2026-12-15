from uiagent.model import Node
from uiagent.session import RefRegistry, diff

from .fakes import tree


def build(spec):
    root = Node(role="app")
    tree(spec, root)
    return root


def refs(root):
    return {n.name: n.ref for n in root.descendants()}


SPEC = ("window", "W", {"runtime_id": (1,)}, [
    ("toolbar", "T", {"runtime_id": (2,)}, [
        # MSAA-proxied toolbar buttons that share one runtime id
        ("button", "Save", {"runtime_id": (9,)}),
        ("button", "Save All", {"runtime_id": (9,)}),
    ]),
    ("splitbutton", "Run", {"runtime_id": (100,)}),
    ("button", "OK", {"runtime_id": (5,)}),
])


def test_refs_unique_within_snapshot_even_with_shared_runtime_ids():
    reg = RefRegistry()
    r = build(SPEC)
    reg.assign(r)
    all_refs = [n.ref for n in r.descendants()]
    assert len(all_refs) == len(set(all_refs))


def test_refs_stable_across_snapshots_when_runtime_ids_churn():
    reg = RefRegistry()
    a = build(SPEC)
    reg.assign(a)
    spec2 = ("window", "W", {"runtime_id": (1,)}, [
        ("toolbar", "T", {"runtime_id": (2,)}, [
            ("button", "Save", {"runtime_id": (9,)}),
            ("button", "Save All", {"runtime_id": (9,)}),
        ]),
        ("splitbutton", "Run", {"runtime_id": (777,)}),  # SWT mints a new id every query
        ("button", "OK", {"runtime_id": (5,)}),
    ])
    b = build(spec2)
    reg.assign(b)
    assert refs(a) == refs(b)


def test_new_element_gets_new_ref_and_old_refs_survive():
    reg = RefRegistry()
    a = build(SPEC)
    reg.assign(a)
    b = build(SPEC)
    tree(("window", "Dialog", {"runtime_id": (50,)}, [("button", "Close", {"runtime_id": (51,)})]), b)
    reg.assign(b)
    ra, rb = refs(a), refs(b)
    for k, v in ra.items():
        assert rb[k] == v
    assert rb["Dialog"] not in ra.values() and rb["Close"] not in ra.values()


def test_diff_reports_added_removed_changed():
    reg = RefRegistry()
    a = build(SPEC)
    reg.assign(a)
    spec2 = ("window", "W", {"runtime_id": (1,)}, [
        ("toolbar", "T", {"runtime_id": (2,)}, [
            ("button", "Save", {"runtime_id": (9,), "enabled": False}),
            ("button", "Save All", {"runtime_id": (9,)}),
        ]),
        ("splitbutton", "Run", {"runtime_id": (100,)}),
        ("window", "Dialog", {"runtime_id": (50,)}, [("button", "Close", {"runtime_id": (51,)})]),
    ])
    b = build(spec2)
    reg.assign(b)
    d = diff(a, b)
    assert any(x.startswith('+ ') and '"Dialog"' in x and "+1 inside" in x for x in d)
    assert any(x.startswith('- ') and '"OK"' in x for x in d)
    assert any(x.startswith('~ ') and '"Save"' in x and "{disabled}" in x for x in d)


def test_diff_ignores_rebuilt_identical_controls():
    a, b = Node(role="app", ref="app"), Node(role="app", ref="app")
    wa = a.add(Node(role="window", name="W", ref="e1"))
    wb = b.add(Node(role="window", name="W", ref="e1"))
    wa.add(Node(role="button", name="Collapse All", ref="e2"))
    wb.add(Node(role="button", name="Collapse All", ref="e9"))  # same control, rebuilt
    assert diff(a, b) == ["no visible change in the UI tree"]


def test_diff_is_bounded():
    a = Node(role="app", ref="app")
    w = a.add(Node(role="window", name="W", ref="e1"))
    b = Node(role="app", ref="app")
    w2 = b.add(Node(role="window", name="W", ref="e1"))
    for i in range(60):
        w2.add(Node(role="button", name=f"b{i}", ref=f"e{i + 10}"))
    d = diff(a, b, limit=25)
    assert len(d) == 26 and "more changes" in d[-1]


def test_a_ref_stays_on_its_element_when_a_lookalike_appears_before_it():
    # Notepad++: typing names the text pane after its text, and the completion list opens a nameless pane before it,
    # which looks like the text pane did
    reg = RefRegistry()
    a = build(("window", "W", {"runtime_id": (1,)}, [("pane", "", {"runtime_id": (5,)})]))
    reg.assign(a)
    b = build(("window", "W", {"runtime_id": (1,)}, [("pane", "", {"runtime_id": (8,)}),
                                                     ("pane", "typed", {"runtime_id": (5,)})]))
    reg.assign(b)
    ref = a.children[0].children[0].ref
    assert refs(b)["typed"] == ref and refs(b)[""] != ref
