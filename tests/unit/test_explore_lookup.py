"""Authoring support: Capability lookup and targeted gap exploration. Ticket 11."""
import json

from uiagent.explore import Budget, explore, fill_gap, lookup
from uiagent.mcp_server import TOOLS, Server

from .fakeapp import FakeApp, btn, dialog, edit, main_window, page
from .stubagent import StubAgent
from .test_explore_practice import Sandbox, finish, good_cap


def areas_by_title(ep):
    cards = [{"state": sid, "purpose": f"purpose of {s['title']}",
              "area": "Projects" if "Project" in s["title"] else "Settings"} for sid, s in ep["states"].items()]
    return {"cards": cards, "areas": [{"name": "Projects", "summary": "projects"}, {"name": "Settings", "summary": "prefs"}]}


def settings(sel):
    return dialog("Settings", ("tree", "", {}, [("treeitem", n, {"patterns": ("select",)}) for n in ("Colors", "Fonts")]),
                  ("checkbox", f"{sel} opt", {"patterns": ("toggle",)}))


def make_app():
    return FakeApp(main=main_window(("tree", "Projects", {})),
                   menus={"File > New Project...": "New Project", "Window > Settings...": "Settings"},
                   dialogs={"New Project": dialog("New Project", *edit("Name"), btn("Finish")),
                            "Settings": settings("start")},
                   rules={("New Project", "Finish"): finish,
                          **{("Settings", n): page(settings(n)) for n in ("Colors", "Fonts")}})


def surveyed(tmp_path):
    explore("fake", make_app(), agent=StubAgent(describe=areas_by_title), models=tmp_path,
            budget=Budget(actions=2), probe=False)          # both dialogs seen, their insides left open


def test_lookup_says_none_and_points_to_the_nearest_area(tmp_path):
    surveyed(tmp_path)
    r = lookup("fake", "create a new project", models=tmp_path)
    assert r["found"] == [] and r["nearest"]["area"] == "Projects"
    assert r["nearest"]["title"] == "New Project"


def test_gap_exploration_explores_only_the_gap_and_writes_back_a_verified_capability(tmp_path):
    surveyed(tmp_path)
    app = make_app()
    agent = StubAgent(describe=areas_by_title, propose=good_cap)
    rep = fill_gap("fake", "create a new project", app, agent, sandbox=Sandbox(app), models=tmp_path)
    assert rep["explored"] and rep["capability"] == "create-project" and rep["status"] == "verified"
    assert "Colors" not in app.fired() and "Fonts" not in app.fired()
    g = json.loads(tmp_path.joinpath("fake", "graph.json").read_text(encoding="utf-8"))
    settings_items = [i for i in g["frontier"].values() if i["label"] in ("Colors", "Fonts")]
    assert settings_items and all(i["status"] == "unknown" for i in settings_items)
    found = lookup("fake", "create a new project", models=tmp_path)["found"]
    assert found[0]["name"] == "create-project" and found[0]["params"]["project"]["example"] == "Demo1"


def test_repeating_the_lookup_needs_no_exploration(tmp_path):
    surveyed(tmp_path)
    app = make_app()
    fill_gap("fake", "create a new project", app, StubAgent(describe=areas_by_title, propose=good_cap),
             sandbox=Sandbox(app), models=tmp_path)
    app2 = make_app()
    agent = StubAgent(propose=good_cap)
    rep = fill_gap("fake", "create a new project", app2, agent, sandbox=Sandbox(app2), models=tmp_path)
    assert rep["explored"] is False and app2.log == [] and agent.calls == []


class FakeSession:
    policy = "no-input"

    def app_name(self):
        return "fake"


def test_mcp_capability_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("UIAGENT_MODEL_DIR", str(tmp_path))
    surveyed(tmp_path)
    names = {t[0] for t in TOOLS}
    assert {"ui_capability", "ui_learn", "ui_map", "ui_explore", "ui_goto"} <= names
    srv = Server(FakeSession())
    out = srv._tool("ui_capability", {"query": "create a new project"})
    text = out["content"][0]["text"]
    assert not out["isError"] and "none" in text.lower() and "Projects" in text


def write_cap(tmp_path, name, goal):
    d = tmp_path / "fake" / "capabilities"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({**good_cap(), "name": name, "goal": goal, "status": "verified"}))


def test_one_shared_word_is_not_a_match(tmp_path):
    surveyed(tmp_path)
    write_cap(tmp_path, "create-java-project", "create a Java project")
    assert lookup("fake", "remove project", models=tmp_path)["found"] == []
    assert [c["name"] for c in lookup("fake", "new Java project", models=tmp_path)["found"]] == ["create-java-project"]


def test_nearest_area_is_the_best_matching_one(tmp_path):
    from uiagent.explore.appmodel import AppModel
    from uiagent.explore.lookup import nearest, words
    m = AppModel("fake", tmp_path)
    m.knowledge["areas"] = {"Projects": {"summary": "projects"}, "Settings": {"summary": "fonts and colors settings"}}
    assert nearest(m, words("project fonts colors"))["area"] == "Settings"


def test_a_registered_app_is_looked_up_in_its_own_app_model(tmp_path, monkeypatch):
    """Its folder need not be named after its process."""
    monkeypatch.setenv("UIAGENT_MODEL_DIR", str(tmp_path / "other"))
    monkeypatch.delenv("UIAGENT_APP_MODEL", raising=False)
    write_cap(tmp_path, "create-java-project", "create a Java project")
    srv = Server(FakeSession())
    assert "none" in srv._tool("ui_capability", {"query": "new Java project"})["content"][0]["text"]
    srv.app = {"id": "my-app", "model_dir": str(tmp_path / "fake")}
    assert "create-java-project" in srv._tool("ui_capability", {"query": "new Java project"})["content"][0]["text"]
