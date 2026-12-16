"""Trees with many elements: refs, selectors, map learning and diffs stay near-linear, and the faster paths give the
same answers as the plain tree walk. The limits are far above a normal run (tens of ms) and far below the quadratic
versions they replaced (seconds to tens of seconds)."""
import random
import time

import pytest
from .fakes import app

from uiagent.explore.crawler import change_lines
from uiagent.guimap import controls_of
from uiagent.model import Node, infer_labels, stable_selector
from uiagent.selector import Index, select
from uiagent.session import RefRegistry, Session, TargetError, diff


def big(n=20_000):
    """A toolbar with twin names, a flat list of n rows and n/4 labelled fields."""
    root = Node("app", "big.exe")
    w = root.add(Node("window", "Main", hwnd=0))
    bar = w.add(Node("toolbar", "tools"))
    for i in range(150):
        bar.add(Node("button", f"cmd {i % 75}", patterns=("invoke",)))
    rows, form = w.add(Node("list", "rows")), w.add(Node("pane", "form"))
    for i in range(n):
        rows.add(Node("listitem", f"row {i}", runtime_id=(1, i), patterns=("select",)))
    for i in range(n // 4):
        form.add(Node("text", f"Field {i}:"))
        form.add(Node("edit", "", runtime_id=(2, i), patterns=("value",), value=""))
    return root


def test_a_tree_of_30000_elements_is_processed_in_seconds():
    a, b = big(), big()
    t = time.perf_counter()
    reg = RefRegistry()
    for tree in (a, b):
        infer_labels(tree)
        reg.assign(tree)
    assert diff(a, b) == ["no visible change in the UI tree"]
    assert len(controls_of(a.children[0], a)) == 200
    assert change_lines(a.children[0], b.children[0]) == []
    assert time.perf_counter() - t < 8


def random_tree(rng):
    root = Node("app", "x")
    nodes = [root.add(Node("window", "W", hwnd=0))]
    for _ in range(60):
        nodes.append(rng.choice(nodes).add(Node(rng.choice(["pane", "button", "edit"]), rng.choice(["", "A", "&A", "B"]),
                                                aid=rng.choice(["", "", "x", "12"]), enabled=rng.random() > .3)))
    return root


def test_index_gives_the_same_matches_and_selectors_as_the_tree_walk():
    sels = ["button", '"A"', "#x", 'pane >> button "A"', 'pane >> pane >> edit', "pane > button", 'pane "A" >> #x',
            "button:nth(1)", "pane:nth(-1) >> button", '[name*="a"]:enabled', 'pane >> *']
    rng = random.Random(7)
    for _ in range(40):
        root = random_tree(rng)
        idx = Index(root)
        for s in sels:
            assert [id(n) for n in select(root, s, index=idx)] == [id(n) for n in select(root, s)], s
        for n in root.descendants():
            assert stable_selector(n, root, idx) == stable_selector(n, root)


def rows(*ids):
    return app(("window", "W", {"hwnd": 0, "runtime_id": (9,)}, [("list", "l", {"runtime_id": (8,)}, [
        ("listitem", "row", {"runtime_id": (i,)}) for i in ids])]))


def test_a_twin_inserted_above_does_not_take_the_ref():
    reg = RefRegistry()
    before, after = rows(1), rows(2, 1)
    reg.assign(before)
    reg.assign(after)
    of = {n.runtime_id: n.ref for n in after.walk()}
    assert of[(1,)] == before.children[0].children[0].children[0].ref
    assert of[(2,)] != of[(1,)]


def test_the_ref_map_does_not_grow_without_end_and_never_reuses_a_ref():
    reg = RefRegistry()
    reg.KEEP = 50
    seen = set()
    for k in range(100):                        # a virtualized list scrolled 100 times: new ids, new rows
        t = app(("window", "W", {"hwnd": 0}, [("listitem", f"r{k}-{i}", {"runtime_id": (k, i)}) for i in range(10)]))
        reg.assign(t)
        new = {n.ref for n in t.walk() if n.role == "listitem"}
        assert not new & seen
        seen |= new
    assert len(reg._map) <= 100


def session(tree, counter=None):
    s = Session(learn=False, settle=0)
    s.pid = 1

    def snap():
        if counter is not None:
            counter.append(1)
        s.last = tree
        return tree
    s.snap = snap
    return s


def test_a_bad_selector_fails_at_once_and_candidates_are_computed_once(monkeypatch):
    tree = app(("window", "W", {}, [("button", "OK"), ("button", "OK")]))
    snaps, suggested = [], []
    s = session(tree, snaps)
    with pytest.raises(TargetError, match="bad selector"):
        s.resolve('button "OK', timeout=5)
    assert s.expect([{"target": 'button "OK'}], timeout=5)["ok"] is False
    assert len(snaps) <= 1
    monkeypatch.setattr(s, "_suggest", lambda *a: suggested.append(1) or "")
    with pytest.raises(TargetError, match="nothing matches"):
        s.resolve('button "Nope"', timeout=0.6)
    assert len(suggested) == 1 and len(snaps) > 2
