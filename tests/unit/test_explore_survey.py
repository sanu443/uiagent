"""Survey (no agent): menus → structural graph + routing-only app index. Tickets 02, 03, 04."""
import json
import re

from uiagent.explore import Budget, explore

from .fakeapp import FakeApp, btn, dialog, edit, main_window, opens, page


def small_app(**kw):
    return FakeApp(
        main=main_window(btn("Save")),
        menus={"File > New Project...": "New Project", "Help > About...": "About", "Edit > Copy": None},
        dialogs={
            "New Project": dialog("New Project", edit("Project name"), ("edit", "", {"aid": "4711", "patterns": ("value",)})),
            "About": dialog("About", ("text", "Fake 1.0")),
        }, **kw)


def read(tmp_path, *parts):
    return (tmp_path.joinpath("fake", *parts)).read_text(encoding="utf-8")


def graph(tmp_path):
    return json.loads(read(tmp_path, "graph.json"))


def titles(g):
    return sorted(s["title"] for s in g["states"].values())


def test_survey_writes_graph_and_routing_index_without_an_agent(tmp_path):
    app = small_app()
    rep = explore("fake", app, models=tmp_path)
    g = graph(tmp_path)
    assert titles(g) == ["About", "Main", "New Project"]
    assert all(s["status"] == "seen" for s in g["states"].values())
    opened = [t for t in g["transitions"] if t["outcome"] == "opened"]
    assert {t["action"]["path"] for t in opened} == {"File > New Project...", "Help > About..."}
    assert all(t["status"] == "seen" for t in g["transitions"])
    assert app.open_names() == ["Main"]                      # every dialog dismissed
    assert "Edit > Copy" not in app.fired()                  # not a dialog item ("..." convention)
    assert rep["states_found"] == 3 and rep["actions"] >= 2 and rep["transitions"] >= 2
    assert "elapsed_s" in rep
    assert list(tmp_path.joinpath("fake", "runs").glob("*.json"))


def test_index_routes_only_and_model_has_no_pixels(tmp_path):
    explore("fake", small_app(), models=tmp_path)
    index = read(tmp_path, "index.md")
    assert "graph.json" in index
    assert not re.search(r'\b(button|edit|menuitem|treeitem) "', index)   # no control lists
    assert ">>" not in index and "#" + "4711" not in index                  # no selectors
    for f in tmp_path.joinpath("fake").rglob("*"):
        if f.is_file():
            assert '"rect"' not in f.read_text(encoding="utf-8")


def test_same_dialog_with_new_numeric_ids_is_one_state(tmp_path):
    app = small_app(renumber=True)
    explore("fake", app, models=tmp_path)
    app2 = small_app(renumber=True)
    explore("fake", app2, models=tmp_path / "again")
    a = graph(tmp_path)["states"]
    b = json.loads(tmp_path.joinpath("again", "fake", "graph.json").read_text(encoding="utf-8"))["states"]
    assert sorted(a) == sorted(b)


def test_second_run_continues_and_skips_known_transitions(tmp_path):
    explore("fake", small_app(), models=tmp_path)
    app = small_app()
    rep = explore("fake", app, models=tmp_path)
    assert app.fired() == [] and rep["actions"] == 0
    assert len(graph(tmp_path)["states"]) == 3


def test_budget_actions_limit(tmp_path):
    app = small_app()
    rep = explore("fake", app, models=tmp_path, budget=Budget(actions=1))
    assert len(app.log) <= 1 + 1           # one menu + its Cancel
    assert rep["stopped"] == "budget: actions"
    assert len([f for f in app.fired() if "..." in f]) == 1


def test_budget_time_limit(tmp_path):
    app = small_app()
    rep = explore("fake", app, models=tmp_path, budget=Budget(seconds=0.01))
    assert rep["stopped"] == "budget: time"
    assert not [f for f in app.fired() if "..." in f]


def test_budget_depth_limit(tmp_path):
    app = FakeApp(main=main_window(), menus={"Tools > Settings...": "Settings"},
                  dialogs={"Settings": dialog("Settings", btn("Advanced...")),
                           "Advanced": dialog("Advanced", ("text", "deep"))},
                  rules={("Settings", "Advanced..."): lambda a, w, n, act, v: a.open("Advanced")})
    explore("fake", app, models=tmp_path, budget=Budget(depth=1))
    assert "Advanced..." not in app.fired()
    g = graph(tmp_path)
    assert "Advanced" not in titles(g)
    left = [f for f in g["frontier"].values() if f["label"] == "Advanced..."]
    assert left and left[0]["status"] == "unknown"
    explore("fake", app, models=tmp_path, budget=Budget(depth=2))
    assert "Advanced" in titles(graph(tmp_path))


# ------------------------------------------------------------------ ticket 03: safety rails
from .fakeapp import page  # noqa: E402

NEVER = {"ok", "finish", "apply", "apply and close"}


def pressed(app):
    return {e["target"].lower() for e in app.log if e.get("action") == "invoke"}


def test_deny_listed_menu_items_are_reported_and_never_fired(tmp_path):
    app = FakeApp(main=main_window(),
                  menus={"Edit > Delete...": "Confirm", "File > Exit...": "Bye", "Window > Preferences...": "Preferences"},
                  dialogs={"Confirm": dialog("Confirm"), "Bye": dialog("Bye"),
                           "Preferences": dialog("Preferences", btn("Remove Entry..."), btn("OK"), btn("Apply"))})
    rep = explore("fake", app, models=tmp_path)
    fired = app.fired()
    assert "Edit > Delete..." not in fired and "File > Exit..." not in fired and "Remove Entry..." not in fired
    skipped = {s["label"] for s in rep["skipped"]}
    assert {"Edit > Delete...", "File > Exit...", "Remove Entry..."} <= skipped
    assert not pressed(app) & NEVER


def test_system_file_dialog_is_closed_untouched_and_not_recorded(tmp_path):
    app = FakeApp(main=main_window(), menus={"File > Open File...": "Open"},
                  dialogs={"Open": ("window", "Pick a file", {"cls": "#32770"}, [
                      ("pane", "", {"cls": "DUIViewWndClassName"}),
                      ("tree", "Navigation", {}, [("treeitem", "Documents", {"patterns": ("select",)})]),
                      *edit("File name"), btn("Open"), btn("Cancel")])})
    rep = explore("fake", app, models=tmp_path)
    acts_in_open = [e for e in app.log if e.get("window") == "Open"]
    assert [e["action"] for e in acts_in_open] == ["close"]          # only the window's own close
    assert "Pick a file" not in titles(graph(tmp_path))
    assert any("system dialog" in s["why"] for s in rep["skipped"])
    assert app.open_names() == ["Main"]


def test_stuck_dialog_stops_the_run_and_nothing_fires_after(tmp_path):
    app = FakeApp(main=main_window(),
                  menus={"A > First...": "Sticky", "B > Second...": "Other"},
                  dialogs={"Sticky": dialog("Sticky", btn("Close")), "Other": dialog("Other")},
                  stuck={"Sticky"})
    rep = explore("fake", app, models=tmp_path)
    assert rep["stuck"] == "Sticky" and "stuck dialog" in rep["stopped"]
    assert "B > Second..." not in app.fired()
    after = app.log[app.log.index({"menu": "A > First..."}) + 1:]
    assert all(e.get("window") == "Sticky" for e in after)            # only dismissal attempts
    assert graph(tmp_path)["stuck"][0]["title"] == "Sticky"


def test_loading_screen_is_not_recorded_only_the_settled_state(tmp_path):
    app = FakeApp(main=main_window(), menus={"Help > Search...": "Search"},
                  dialogs={"Search": dialog("Search", *edit("Find"))}, loading={"Search": 3})
    explore("fake", app, models=tmp_path)
    g = graph(tmp_path)
    assert titles(g) == ["Main", "Search"]
    search = next(s for s in g["states"].values() if s["title"] == "Search")
    assert any(c["label"] == "Find" for c in search["controls"])
    assert not any("Loading" in json.dumps(s) for s in g["states"].values())


def test_toolkit_dialogs_with_the_system_dialog_class_are_explored(tmp_path):
    """SWT builds its own dialogs as #32770: only a shell file view makes one a system dialog."""
    app = FakeApp(main=main_window(), menus={"File > New...": "New Java Project"},
                  dialogs={"New Java Project": dialog("New Java Project", *edit("Project name"), cls="#32770")})
    explore("fake", app, models=tmp_path)
    assert "New Java Project" in titles(graph(tmp_path))


def test_survey_never_presses_ok_finish_apply(tmp_path):
    app = FakeApp(main=main_window(), menus={"File > New...": "Wizard", "Help > About...": "About"},
                  dialogs={"Wizard": dialog("Wizard", *edit("Name"), btn("Finish"), btn("OK"), btn("Apply")),
                           "About": ("window", "About", {}, [("text", "v1"), btn("OK")])})
    rep = explore("fake", app, models=tmp_path)
    assert not pressed(app) & NEVER
    assert app.open_names() == ["Main"] and rep["stuck"] is None    # About closed by its window, not OK


# ------------------------------------------------------------------ ticket 04: inside dialogs
from .fakeapp import enables  # noqa: E402


def wizard_app():
    page1 = dialog("New Java Project", *edit("Project name"), btn("Next >", enabled=False), btn("Finish", enabled=False))
    page2 = dialog("New Java Project", ("tab", "", {}, [("tabitem", "Source", {"patterns": ("select",)}),
                                                       ("tabitem", "Libraries", {"patterns": ("select",)})]),
                   btn("< Back"), btn("Finish"))
    return FakeApp(main=main_window(), menus={"File > New > Java Project...": "New Java Project",
                                              "Help > About...": "About"},
                   dialogs={"New Java Project": page1, "About": dialog("About", ("text", "v1"))},
                   rules={("New Java Project", "Project name"): enables("Next >"),
                          ("New Java Project", "Next >"): page(page2)})


def states_titled(g, title):
    return [sid for sid, s in g["states"].items() if s["title"] == title]


def test_wizard_two_pages_become_states_joined_by_next(tmp_path):
    app = wizard_app()
    explore("fake", app, models=tmp_path)
    g = graph(tmp_path)
    pages = states_titled(g, "New Java Project")
    assert len(pages) == 2
    nxt = [t for t in g["transitions"] if t["action"].get("label") == "Next >"]
    assert nxt and nxt[0]["outcome"] == "changed_state" and {nxt[0]["from"], nxt[0]["to"]} == set(pages)
    assert "Finish" not in app.fired()
    assert app.open_names() == ["Main"]
    assert app.log[-1]["target"] == "Cancel"


def test_preference_tree_pages_become_states_reached_by_select(tmp_path):
    def pref(page_name, *content):
        return dialog("Preferences", ("tree", "", {}, [
            ("treeitem", "General", {"patterns": ("select",)}),
            ("treeitem", "Java", {"patterns": ("select",)}),
            ("treeitem", "Languages", {"patterns": ("select",)})]), *content)
    rules = {("Preferences", n): page(pref(n, ("checkbox", f"{n} option", {"patterns": ("toggle",)})))
             for n in ("General", "Java", "Languages")}
    app = FakeApp(main=main_window(), menus={"Window > Preferences...": "Preferences"},
                  dialogs={"Preferences": pref("start")}, rules=rules)
    explore("fake", app, models=tmp_path)
    g = graph(tmp_path)
    assert len(states_titled(g, "Preferences")) == 4                     # first view + 3 pages
    sel = [t for t in g["transitions"] if t["action"]["do"] == "select"]
    assert {t["action"]["label"] for t in sel} == {"General", "Java", "Languages"}
    assert all(t["outcome"] == "changed_state" for t in sel)


def test_tabs_become_states(tmp_path):
    def props(tab):
        return dialog("Properties", ("tab", "", {}, [("tabitem", "Info", {"patterns": ("select",)}),
                                                    ("tabitem", "Builders", {"patterns": ("select",)})]),
                      ("checkbox", f"{tab} setting", {"patterns": ("toggle",)}))
    app = FakeApp(main=main_window(), menus={"File > Properties...": "Properties"},
                  dialogs={"Properties": props("Info")},
                  rules={("Properties", "Info"): page(props("Info")), ("Properties", "Builders"): page(props("Builders"))})
    explore("fake", app, models=tmp_path)
    g = graph(tmp_path)
    assert len(states_titled(g, "Properties")) == 2


def test_menus_are_all_recorded_before_any_input_or_next(tmp_path):
    app = wizard_app()
    explore("fake", app, models=tmp_path)
    first_input = next(i for i, e in enumerate(app.log) if e.get("action") == "set_value" or e.get("target") == "Next >")
    menus_before = {e["menu"] for e in app.log[:first_input] if "menu" in e}
    assert menus_before == {"File > New > Java Project...", "Help > About..."}
    g = graph(tmp_path)
    first_menu_ts = [t for t in g["transitions"] if t["action"]["do"] == "menu"]
    assert len(first_menu_ts) == 2


def test_unreached_items_stay_in_the_frontier_as_unknown(tmp_path):
    app = wizard_app()
    rep = explore("fake", app, models=tmp_path, budget=Budget(actions=2))
    g = graph(tmp_path)
    unknown = [i for i in g["frontier"].values() if i["status"] == "unknown"]
    assert {i["kind"] for i in unknown} >= {"input", "next"}
    assert rep["frontier_left"] == len(unknown)


# ------------------------------------------------------------------ ticket 05: lessons from the Eclipse run
def test_dialogs_with_the_same_layout_but_different_titles_are_different_states(tmp_path):
    wiz = lambda t: dialog(t, ("edit", "", {"aid": "filter", "patterns": ("value",)}), btn("Next >"))  # noqa: E731
    app = FakeApp(main=main_window(), menus={"File > Find File...": "Find File", "File > Find Text...": "Find Text"},
                  dialogs={"Find File": wiz("Find File"), "Find Text": wiz("Find Text")})
    explore("fake", app, models=tmp_path)
    assert titles(graph(tmp_path)) == ["Find File", "Find Text", "Main"]


def test_data_in_a_title_does_not_split_a_state(tmp_path):
    from uiagent.explore.backend import fingerprint
    from .fakes import tree
    a = tree(dialog("Properties for Alpha", ("checkbox", "Read only", {"patterns": ("toggle",)})))
    b = tree(dialog("Properties for Beta", ("checkbox", "Read only", {"patterns": ("toggle",)})))
    c = tree(dialog("Customize Perspective - Java", ("checkbox", "x", {"patterns": ("toggle",)})))
    d = tree(dialog("Customize Perspective - Debug", ("checkbox", "x", {"patterns": ("toggle",)})))
    assert fingerprint(a) == fingerprint(b) and fingerprint(c) == fingerprint(d)


def test_a_tree_that_is_a_data_list_is_pruned_after_two_no_change_selects(tmp_path):
    views = [("treeitem", n, {"patterns": ("select",)}) for n in ("Ant", "Debug", "Git", "Java", "Maven", "Team")]
    app = FakeApp(main=main_window(), menus={"Window > Show View...": "Show View"},
                  dialogs={"Show View": dialog("Show View", ("tree", "", {}, views), btn("Open"))})
    explore("fake", app, models=tmp_path)
    selected = [e["target"] for e in app.log if e.get("action") == "select"]
    assert len(selected) == 2
    pruned = [i for i in graph(tmp_path)["frontier"].values() if i["kind"] == "page" and i["status"] == "pruned"]
    assert len(pruned) == 4 and all("data list" in i["reason"] for i in pruned)


def test_the_page_already_shown_is_not_clicked(tmp_path):
    def pref(sel):
        return dialog("Preferences", ("tree", "", {}, [
            ("treeitem", n, {"patterns": ("select",), "selected": n == sel}) for n in ("General", "Java")]),
            ("checkbox", f"{sel} option", {"patterns": ("toggle",)}))
    app = FakeApp(main=main_window(), menus={"Window > Preferences...": "Preferences"},
                  dialogs={"Preferences": pref("General")},
                  rules={("Preferences", n): page(pref(n)) for n in ("General", "Java")})
    explore("fake", app, models=tmp_path)
    assert [e["target"] for e in app.log if e.get("action") == "select"] == ["Java"]


def test_decoration_windows_are_dropped_from_real_snapshots():
    from uiagent.explore.backend import flatten
    from uiagent.model import Node
    from .fakes import tree
    root = Node(role="app", name="eclipse.exe")
    root.add(tree(("window", "", {"cls": "SWT_WindowShadow0", "hwnd": 7})))
    root.add(tree(main_window(btn("Save"))))
    assert [w.name for w in flatten(root).children] == ["Main"]


def test_a_drop_shadow_window_is_dropped_even_when_uia_nests_something_in_it():
    from uiagent.explore.backend import flatten
    from uiagent.model import Node
    from .fakes import tree
    root = Node(role="app", name="eclipse.exe")
    root.add(tree(("window", "", {"cls": "SWT_WindowShadow0", "hwnd": 7}, [("button", "x", {"patterns": ("invoke",)})])))
    root.add(tree(main_window(btn("Save"))))
    assert [w.name for w in flatten(root).children] == ["Main"]


def test_a_snapshot_that_misses_the_main_window_once_is_retried(tmp_path):
    from uiagent.model import Node as _N
    app = FakeApp(main=main_window(), menus={"File > New...": "New", "Help > About...": "About"},
                  dialogs={"New": dialog("New", ("checkbox", "Opt", {"patterns": ("toggle",)})),
                           "About": dialog("About", ("text", "v1"))})
    real, n = app.snapshot, {"i": 0}

    def flaky():
        n["i"] += 1
        root = real()
        if n["i"] in (4, 9, 14):                       # the main window is missing from a few snapshots
            return _N(role="app", children=[w for w in root.children if w.name != "Main"])
        return root
    app.snapshot = flaky
    rep = explore("fake", app, models=tmp_path)
    assert rep["stopped"] is None and rep["states_found"] == 3


# ------------------------------------------------------------- ribbon apps (agent-authored-scripts ticket 05)

def ribbon(selected="Home"):
    tabs = [("tabitem", t, {"patterns": ("select",), "selected": t == selected}) for t in ("Home", "Insert", "Data")]
    groups = {"Home": [btn("Copy")], "Insert": [btn("Table"), btn("PivotTable")], "Data": [btn("Sort...")]}
    return ("window", "Book1 - Excel", {"cls": "XLMAIN"}, [*tabs, ("pane", "Lower Ribbon", {}, groups[selected])])


def ribbon_app():
    """A window with no native menu bar: a ribbon whose tab decides which buttons exist (Excel)."""
    def shows(tab):
        return lambda app, win, node, action, value: page(ribbon(tab))(app, win, node, action, value)
    return FakeApp(main=ribbon(), menus={},
                   dialogs={"Create Table": dialog("Create Table", edit("Where is the data for your table?"),
                                                   btn("OK")),
                            "Sort": dialog("Sort", btn("Add Level"), btn("OK"))},
                   rules={("Book1 - Excel", t, "select"): shows(t) for t in ("Home", "Insert", "Data")}
                   | {("Book1 - Excel", "Table"): opens("Create Table"), ("Book1 - Excel", "Sort..."): opens("Sort")})


def test_a_ribbon_app_is_surveyed_through_the_profiles_main_window_paths(tmp_path):
    """No menu bar: the profile's `main_controls` ("Insert > Table": select the tab, press the button) are the
    Frontier of the main window; a tab that changes the main window is a State of its own (a Screen card for the
    ribbon tab), and the dialogs a path opens are recorded and dismissed with Cancel, never OK."""
    app = ribbon_app()
    prof = {"main_controls": ["Insert", "Insert > Table", "Data", "Data > Sort...", "Home > Save"]}
    rep = explore("fake", app, models=tmp_path, profile=prof)
    g = graph(tmp_path)
    assert sorted(s["title"] for s in g["states"].values() if s["title"] != "Book1 - Excel") == ["Create Table", "Sort"]
    pages = [s for s in g["states"].values() if s["title"] == "Book1 - Excel"]
    assert len(pages) == 3                                    # home + the Insert and Data ribbon tabs
    assert "OK" not in app.fired() and app.open_names() == ["Book1 - Excel"]
    assert {"Table", "Sort..."} <= set(app.fired())
    assert "Save" not in app.fired() and any(s["label"] == "Home > Save" for s in rep["skipped"])
    assert explore("fake", ribbon_app(), models=tmp_path, profile=prof)["actions"] == 0   # nothing left to try


def test_a_dialog_drawn_in_a_child_window_keeps_its_controls():
    """Office dialogs (Excel's Sort) put their content in a NetUIHWND child window: it belongs to the dialog."""
    from uiagent.explore.backend import controls_summary
    from .fakes import app as fake_root
    root = fake_root(("window", "Sort", {"hwnd": 0x7FFF0001, "cls": "NUIDialog"}, [
        ("window", "Sort", {"hwnd": 0x7FFF0002, "cls": "NetUIHWNDElement"}, [
            ("button", "Add Level", {"patterns": ("invoke",)}), ("button", "OK", {"patterns": ("invoke",)})])]))
    sort = root.children[0]
    assert [c["label"] for c in controls_summary(sort)] == ["Add Level", "OK"]


def test_a_ribbon_tab_already_shown_by_an_earlier_path_still_becomes_its_own_state(tmp_path):
    """Triage may run "Insert > Table" before "Insert": the tab is then already selected, and selecting it again
    changes nothing on screen; it is still a page other than home. Each path is its own Transition."""
    app = ribbon_app()
    explore("fake", app, models=tmp_path,
            profile={"main_controls": ["Insert > Table", "Insert", "Data > Sort...", "Data"]})
    g = graph(tmp_path)
    assert len([s for s in g["states"].values() if s["title"] == "Book1 - Excel"]) == 3
    paths = [t["action"]["path"] for t in g["transitions"] if t["action"]["do"] == "path"]
    assert sorted(paths) == ["Data", "Data > Sort...", "Insert", "Insert > Table"]


# ------------------------------------------------------------------ a just-started app that is busy for a moment
import pytest  # noqa: E402

from uiagent import _uia  # noqa: E402


class BusyAtFirst(FakeApp):
    """An app that answers no message for its first `busy` reads (Notepad++ just started): the Backend's read
    raises NotAnswering, as `PywinautoBackend.snapshot` does."""

    busy = 0

    def snapshot(self):
        if self.busy:
            self.busy -= 1
            self.t += 2.0                                   # check_answering waits its connection timeout
            raise _uia.NotAnswering("fake.exe (pid 1) does not answer")
        return super().snapshot()


def busy_app(busy):
    app = small_app()
    app.__class__ = BusyAtFirst
    app.busy = busy
    return app


def test_a_survey_waits_out_an_app_that_is_busy_for_a_moment(tmp_path):
    rep = explore("fake", busy_app(2), models=tmp_path)
    assert rep["states_found"] == 3 and titles(graph(tmp_path)) == ["About", "Main", "New Project"]


def test_a_survey_of_an_app_that_stays_busy_fails_in_words(tmp_path):
    with pytest.raises(_uia.NotAnswering, match="does not answer"):
        explore("fake", busy_app(10**6), models=tmp_path)


def test_commands_that_write_to_a_device_are_never_fired(tmp_path):
    """An ECU-flashing app (vFlash): a Survey must not flash, program, download to, erase or write the device
    (ticket 12), with no profile at all."""
    words = ("Flash", "Program ECU", "Download", "Erase Memory", "Write Data", "Reprogram", "Unlock ECU", "Burn")
    app = FakeApp(main=main_window(), menus={f"Device > {w}...": w for w in words},
                  dialogs={w: dialog(w, btn("Start")) for w in words})
    rep = explore("fake", app, models=tmp_path)
    assert not [f for f in app.fired() if f.startswith("Device >")]
    assert {f"Device > {w}..." for w in words} <= {s["label"] for s in rep["skipped"]}
