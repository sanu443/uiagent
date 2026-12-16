r"""End-to-end against Eclipse IDE (SWT): only the test target, nothing in uiagent is Eclipse-specific.

Run with: python -m pytest tests/integration/test_eclipse.py
Eclipse is found via UIAGENT_ECLIPSE (default C:\Users\Administrator\tools\eclipse\eclipse.exe);
a running instance is reused.
"""
import time
import uuid

import pytest

from uiagent import recipe as R

from .conftest import ROOT, cursor

pytestmark = [pytest.mark.desktop, pytest.mark.eclipse]

WIZ = 'window "New Java Project"'


@pytest.fixture(autouse=True)
def no_dialogs_left(eclipse):
    yield
    # leave Eclipse clean even when a test fails half-way
    for title in ("New Java Project", "Delete Resources"):
        try:
            eclipse.act("close", f'window "{title}"')
        except Exception:  # noqa: BLE001
            pass


def test_snapshot_is_fast_and_compact(eclipse):
    t = time.time()
    text = eclipse.snapshot()
    took = time.time() - t
    assert took < 5, took
    assert 'menubar "Application"' in text and "# native menu bar" in text
    import re
    assert not [l for l in text.splitlines() if re.fullmatch(r"\s*\[e\d+\] pane", l)], "unnamed panes leaked"
    assert len(text) < 20000


def test_native_menu_shows_dynamic_submenus(eclipse):
    m = eclipse.menu("File > New")
    assert "Java Project" in m["items"] and "Other..." in m["items"]
    top = eclipse.menu()["items"]
    for name in ("File", "Edit", "Navigate", "Search", "Project", "Run", "Window", "Help"):
        assert f"{name} ›" in top


def test_wizard_relations_and_ambiguity(eclipse):
    eclipse.act("menu", None, "File > New > Java Project")
    assert eclipse.wait_for(WIZ, timeout=30)["ok"]
    d = eclipse.describe(f'{WIZ} >> edit[label="Project name"]')
    assert d["window"] == "New Java Project" and "set_value" in d["actions"]
    with pytest.raises(LookupError, match="selector:"):
        eclipse.resolve(f'{WIZ} >> button[name*="e"]')  # Browse..., Cancel, Finish, ...
    assert eclipse.expect([{"target": f'{WIZ} >> button "Finish"', "state": "disabled"}])["ok"]
    eclipse.act("click", f'{WIZ} >> button "Cancel"')
    assert eclipse.wait_for(WIZ, "gone", timeout=20)["ok"]


def test_refs_survive_snapshots(eclipse):
    def by_path(tree):
        out = {}
        for n in tree.walk():
            path = tuple((x.role, x.name) for x in reversed([n, *n.ancestors()]))
            out.setdefault(path, []).append(n.ref)
        return out
    a, b = by_path(eclipse.snap()), by_path(eclipse.snap())
    common = [k for k in a if len(a[k]) == 1 and len(b.get(k, [])) == 1]
    assert len(common) > 50
    moved = [k for k in common if a[k] != b[k]]
    assert not moved, moved[:5]


def test_create_and_delete_project_by_recipe_without_input(eclipse):
    name = "UiAgentTest" + uuid.uuid4().hex[:6]
    mouse = cursor()
    rep = R.run(ROOT / "recipes" / "eclipse_new_java_project.json", eclipse, params={"project": name})
    assert rep["ok"], R.format_report(rep)
    assert all(not s.get("method", "").startswith("input:") for s in rep["steps"]), R.format_report(rep)
    assert eclipse.find(f'treeitem "{name}"')
    rep = R.run(ROOT / "recipes" / "eclipse_delete_project.json", eclipse, params={"project": name})
    assert rep["ok"], R.format_report(rep)
    assert not eclipse.find(f'treeitem "{name}"')
    assert cursor() == mouse, "the mouse moved"


def test_create_project_add_class_and_run_it_without_input(eclipse):
    """Create a project, write a main class, run it, and read its output from the Console."""
    name = "UiAgentRun" + uuid.uuid4().hex[:6]
    msg = "hello-" + uuid.uuid4().hex[:8]
    mouse = cursor()
    rep = R.run(ROOT / "recipes" / "eclipse_new_java_project.json", eclipse, params={"project": name})
    assert rep["ok"], R.format_report(rep)
    try:
        rep = R.run(ROOT / "recipes" / "eclipse_run_java_class.json", eclipse,
                    params={"project": name, "message": msg})
        assert rep["ok"], R.format_report(rep)
        assert all(not s.get("method", "").startswith("input:") for s in rep["steps"]), R.format_report(rep)
        console = eclipse.read('pane "Console" >> edit')
        assert f"{msg}, Java " in console
    finally:
        eclipse.act("menu", None, value="File > Close All Editors")
        rep = R.run(ROOT / "recipes" / "eclipse_delete_project.json", eclipse, params={"project": name})
        assert rep["ok"], R.format_report(rep)
    assert cursor() == mouse, "the mouse moved"
