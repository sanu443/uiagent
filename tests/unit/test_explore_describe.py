"""Describe: one call per Episode, Screen cards and area guides. Ticket 06."""
import json

from uiagent.explore import Budget, explore

from .fakeapp import FakeApp, btn, dialog, edit, main_window, page
from .stubagent import StubAgent


def three_chains():
    return FakeApp(main=main_window(),
                   menus={"File > New Project...": "New Project", "Help > About...": "About",
                          "Window > Settings...": "Settings"},
                   dialogs={"New Project": dialog("New Project", ("text", "Create a project"), btn("Finish")),
                            "About": dialog("About", ("text", "v1")),
                            "Settings": dialog("Settings", ("checkbox", "Autosave", {"patterns": ("toggle",)}))})


def model(tmp_path, name):
    return json.loads(tmp_path.joinpath("fake", name).read_text(encoding="utf-8"))


def test_one_describe_call_per_episode(tmp_path):
    agent = StubAgent()
    rep = explore("fake", three_chains(), agent=agent, models=tmp_path, budget=Budget(episodes="chain"))
    assert agent.kinds().count("describe") == 3
    assert rep["describe_calls"] == 3 and rep["tokens"] == 30


def test_describe_input_has_controls_once_and_steps_as_action_plus_change(tmp_path):
    agent = StubAgent()
    explore("fake", three_chains(), agent=agent, models=tmp_path)
    for kind, ep in agent.calls:
        assert set(ep) >= {"states", "steps"}
        for s in ep["states"].values():
            assert {"title", "controls"} <= set(s)
        for step in ep["steps"]:
            assert {"action", "change"} <= set(step) and "controls" not in step


def test_episode_cap_splits_a_long_chain(tmp_path):
    def tabs(sel):
        return dialog("Big", ("tab", "", {}, [("tabitem", f"T{i}", {"patterns": ("select",)}) for i in range(5)]),
                      ("checkbox", f"{sel} opt", {"patterns": ("toggle",)}))
    app = FakeApp(main=main_window(), menus={"Tools > Big...": "Big"}, dialogs={"Big": tabs("T0")},
                  rules={("Big", f"T{i}"): page(tabs(f"T{i}")) for i in range(5)})
    agent = StubAgent()
    explore("fake", app, agent=agent, models=tmp_path, budget=Budget(episode_actions=2))
    calls = [ep for k, ep in agent.calls if k == "describe"]
    assert len(calls) >= 2
    assert all(len(ep["steps"]) <= 2 for ep in calls)


def test_cards_and_area_guides_are_written_and_status_moves_to_described(tmp_path):
    explore("fake", three_chains(), agent=StubAgent(), models=tmp_path)
    g = model(tmp_path, "graph.json")
    dialogs = {sid: s for sid, s in g["states"].items() if s["title"] != "Main"}
    assert all(s["status"] == "described" for s in dialogs.values())
    assert g["states"][g["home"]]["status"] == "seen"
    cards = list(tmp_path.joinpath("fake", "screens").glob("*.md"))
    assert len(cards) == 3
    np_card = next(c.read_text(encoding="utf-8") for c in cards if "New Project" in c.read_text(encoding="utf-8"))
    assert "purpose of New Project" in np_card and "Finish creates it" in np_card
    assert "`Main › menu File > New Project...`" in np_card          # reached by Transition name
    area = tmp_path.joinpath("fake", "areas", "projects.md").read_text(encoding="utf-8")
    assert "create and manage projects" in area and "New Project" in area
    index = tmp_path.joinpath("fake", "index.md").read_text(encoding="utf-8")
    assert "[Projects](areas/projects.md)" in index


def test_agent_prose_never_enters_the_graph(tmp_path):
    explore("fake", three_chains(), agent=StubAgent(), models=tmp_path)
    raw = tmp_path.joinpath("fake", "graph.json").read_text(encoding="utf-8")
    assert "purpose of" not in raw and "Finish creates it" not in raw


def test_card_answers_for_unknown_states_are_ignored(tmp_path):
    agent = StubAgent(describe=lambda ep: {"cards": [{"state": "made:up", "purpose": "hallucinated"}]})
    explore("fake", three_chains(), agent=agent, models=tmp_path)
    assert "hallucinated" not in tmp_path.joinpath("fake", "knowledge.json").read_text(encoding="utf-8")


def test_without_agent_no_cards(tmp_path):
    rep = explore("fake", three_chains(), models=tmp_path)
    assert not tmp_path.joinpath("fake", "screens").exists()
    assert rep.get("describe_calls", 0) == 0


def test_describe_fields_from_inputs(tmp_path):
    app = FakeApp(main=main_window(), menus={"File > New...": "New"},
                  dialogs={"New": dialog("New", *edit("Project name"))})
    explore("fake", app, agent=StubAgent(), models=tmp_path)
    card = next(tmp_path.joinpath("fake", "screens").glob("*.md")).read_text(encoding="utf-8")
    assert "| Project name | the Project name |" in card


# ---- Episode batching (ticket 14) -------------------------------------------------------------------

def describe_calls(agent):
    return [ep for k, ep in agent.calls if k == "describe"]


def test_chains_batching_puts_several_dialog_chains_in_one_call(tmp_path):
    agent = StubAgent()
    rep = explore("fake", three_chains(), agent=agent, models=tmp_path,
                  budget=Budget(episodes="chains", episode_chains=2))
    calls = describe_calls(agent)
    assert [len(ep["states"]) for ep in calls] == [2, 1]       # 3 chains: 2 + the rest at the end
    assert rep["describe_calls"] == 2 and rep["states_described"] == 3 and rep["episodes"] == "chains"


def test_actions_batching_ignores_chain_ends_and_cuts_every_n_actions(tmp_path):
    agent = StubAgent()
    explore("fake", three_chains(), agent=agent, models=tmp_path, budget=Budget(episodes="actions", episode_actions=50))
    calls = describe_calls(agent)
    assert len(calls) == 1 and len(calls[0]["states"]) == 3   # the whole short run in one call


def test_chain_batching_is_one_dialog_chain_per_call(tmp_path):
    agent = StubAgent()
    explore("fake", three_chains(), agent=agent, models=tmp_path, budget=Budget(episodes="chain"))
    assert [len(ep["states"]) for ep in describe_calls(agent)] == [1, 1, 1]


def test_default_batching_is_three_dialog_chains_per_call(tmp_path):
    assert (Budget().episodes, Budget().episode_chains) == ("chains", 3)
    agent = StubAgent()
    explore("fake", three_chains(), agent=agent, models=tmp_path)
    assert [len(ep["states"]) for ep in describe_calls(agent)] == [3]


# ---- Area names (script-authoring ticket 02, Eclipse run) ---------------------------------------

def test_area_names_differing_only_in_case_are_one_area(tmp_path):
    names = iter(["Project Creation", "Project creation", "PROJECT CREATION"])

    def describe(ep):
        area = next(names)
        return {"cards": [{"state": sid, "purpose": "p", "area": area} for sid in ep["states"]],
                "areas": [{"name": area, "summary": "make projects"}]}
    explore("fake", three_chains(), agent=StubAgent(describe=describe), models=tmp_path,
            budget=Budget(episodes="chain"))
    index = tmp_path.joinpath("fake", "index.md").read_text(encoding="utf-8")
    assert index.lower().count("](areas/project-creation.md)") == 1
    area = tmp_path.joinpath("fake", "areas", "project-creation.md").read_text(encoding="utf-8")
    assert all(t in area for t in ("New Project", "About", "Settings"))


def test_describe_is_shown_the_known_areas_so_it_can_reuse_them(tmp_path):
    from uiagent.explore import seed
    docs = tmp_path / "docs.md"
    docs.write_text("Projects: create them with File > New Project.", encoding="utf-8")
    seeded = {"purpose": "an app", "areas": [{"name": "Project wizards", "open_when": "to create a project"}],
              "terms": [], "goals": []}
    seed("fake", docs, StubAgent(seed=lambda app, d: seeded), models=tmp_path)
    agent = StubAgent()
    explore("fake", three_chains(), agent=agent, models=tmp_path)
    ep = describe_calls(agent)[0]
    assert {"name": "Project wizards", "about": "to create a project"} in ep["areas"]
