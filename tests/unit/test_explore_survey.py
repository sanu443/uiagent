"""Survey (no agent): menus → structural graph + routing-only app index. Tickets 02, 03, 04."""
import json
import re

from uiagent.explore import Budget, explore

from .fakeapp import FakeApp, btn, dialog, edit, main_window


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
                  dialogs={"Open": ("window", "Open", {"cls": "#32770"}, [
                      ("tree", "Navigation", {}, [("treeitem", "Documents", {"patterns": ("select",)})]),
                      *edit("File name"), btn("Open"), btn("Cancel")])})
    rep = explore("fake", app, models=tmp_path)
    acts_in_open = [e for e in app.log if e.get("window") == "Open"]
    assert [e["action"] for e in acts_in_open] == ["close"]          # only the window's own close
    assert "Open" not in titles(graph(tmp_path))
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


def test_survey_never_presses_ok_finish_apply(tmp_path):
    app = FakeApp(main=main_window(), menus={"File > New...": "Wizard", "Help > About...": "About"},
                  dialogs={"Wizard": dialog("Wizard", *edit("Name"), btn("Finish"), btn("OK"), btn("Apply")),
                           "About": ("window", "About", {}, [("text", "v1"), btn("OK")])})
    rep = explore("fake", app, models=tmp_path)
    assert not pressed(app) & NEVER
    assert app.open_names() == ["Main"] and rep["stuck"] is None    # About closed by its window, not OK
