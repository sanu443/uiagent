"""Goal-directed exploration with Triage. Ticket 09."""
import json

from uiagent.explore import explore

from .fakeapp import FakeApp, btn, dialog, main_window, page
from .stubagent import StubAgent

GOAL = "project management: create/remove projects"


def pref(sel):
    return dialog("Preferences", ("tree", "", {}, [
        ("treeitem", "General", {"patterns": ("select",)}),
        ("treeitem", "Languages", {"patterns": ("select",)}),
        ("treeitem", "Projects", {"patterns": ("select",)})]),
        ("checkbox", f"{sel} option", {"patterns": ("toggle",)}))


def app():
    return FakeApp(main=main_window(),
                   menus={"Window > Preferences...": "Preferences", "File > New Project...": "New Project",
                          "Help > About...": "About"},
                   dialogs={"Preferences": pref("start"), "New Project": dialog("New Project", btn("Finish")),
                            "About": dialog("About", ("text", "v1"))},
                   rules={("Preferences", n): page(pref(n)) for n in ("General", "Languages", "Projects")})


def skip_matching(*words):
    def triage(goal, items):
        skip = [{"id": i["id"], "reason": "not about projects"} for i in items if any(w in i["label"] for w in words)]
        return {"rank": [i["id"] for i in items if i["id"] not in {s["id"] for s in skip}], "skip": skip}
    return triage


def graph(tmp_path):
    return json.loads(tmp_path.joinpath("fake", "graph.json").read_text(encoding="utf-8"))


def test_without_a_goal_there_is_no_triage(tmp_path):
    agent = StubAgent()
    explore("fake", app(), agent=agent, models=tmp_path)
    assert "triage" not in agent.kinds()


def test_one_triage_call_per_new_frontier_and_each_item_triaged_once(tmp_path):
    agent = StubAgent()
    explore("fake", app(), agent=agent, models=tmp_path, goal=GOAL)
    calls = [c for k, c in agent.calls if k == "triage"]
    assert calls and all(c["goal"] == GOAL for c in calls)
    ids = [i["id"] for c in calls for i in c["items"]]
    assert len(ids) == len(set(ids))
    assert all(isinstance(i["label"], str) and "\n" not in i["label"] for c in calls for i in c["items"])
    assert len(calls[0]["items"]) == 3                       # the menu Frontier, in one call
    explorable = [i for i in graph(tmp_path)["frontier"].values() if i.get("reason") != "deny list"]
    assert set(ids) == {i["id"] for i in explorable}


def test_skipped_branch_is_never_clicked_and_recorded_as_pruned(tmp_path):
    fake = app()
    rep = explore("fake", fake, agent=StubAgent(triage=skip_matching("Languages", "About")), models=tmp_path, goal=GOAL)
    assert "Languages" not in fake.fired() and "Help > About..." not in fake.fired()
    assert "General" in fake.fired()
    pruned = [i for i in graph(tmp_path)["frontier"].values() if i["status"] == "pruned"]
    assert {i["label"] for i in pruned} == {"Languages", "Help > About..."}
    assert all(i["reason"] == "not about projects" and i["goal"] == GOAL for i in pruned)
    assert rep["items_pruned"] == 2
    guides = "".join(p.read_text(encoding="utf-8") for p in tmp_path.joinpath("fake", "areas").glob("*.md"))
    assert f"`Languages` in Preferences: `pruned` (not about projects; Goal: {GOAL})" in guides


def test_rank_orders_exploration_within_a_kind(tmp_path):
    fake = app()
    def reverse(goal, items):
        return {"rank": [i["id"] for i in reversed(items)], "skip": []}
    explore("fake", fake, agent=StubAgent(triage=reverse), models=tmp_path, goal=GOAL)
    menus = [e["menu"] for e in fake.log if "menu" in e]
    assert menus[:3] == ["Help > About...", "File > New Project...", "Window > Preferences..."]


def test_a_later_goal_can_explore_a_previously_pruned_item(tmp_path):
    explore("fake", app(), agent=StubAgent(triage=skip_matching("Languages")), models=tmp_path, goal=GOAL)
    fake = app()
    agent = StubAgent()
    explore("fake", fake, agent=agent, models=tmp_path, goal="language settings")
    assert "Languages" in fake.fired()
    item = next(i for i in graph(tmp_path)["frontier"].values() if i["label"] == "Languages")
    assert item["status"] == "seen"
    retriaged = [i["label"] for k, c in agent.calls if k == "triage" for i in c["items"]]
    assert any("Languages" in x for x in retriaged)
