"""Knowledge seed from docs. Ticket 07."""
import json
import re

from uiagent.explore import explore, seed

from .stubagent import StubAgent
from .test_explore_describe import three_chains


def canned(app, docs):
    return {"purpose": "An IDE for Java", "areas": [
                {"name": "Projects", "open_when": "creating, opening or removing projects"},
                {"name": "Preferences", "open_when": "changing settings"}],
            "terms": [{"term": "Workspace", "meaning": "folder holding projects"}],
            "goals": ["create a Java project"]}


def docs(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "guide.md").write_text("# Eclipse\nA workspace holds projects.", encoding="utf-8")
    (d / "help.html").write_text("<html><body><p>Preferences let you change settings</p></body></html>", encoding="utf-8")
    return d


def index(tmp_path):
    return tmp_path.joinpath("fake", "index.md").read_text(encoding="utf-8")


def test_seed_reads_docs_and_writes_a_routing_index_marked_unverified(tmp_path):
    agent = StubAgent(seed=canned)
    rep = seed("fake", docs(tmp_path), agent, models=tmp_path / "m")
    got = agent.calls[0][1]["docs"]
    assert "A workspace holds projects." in got and "Preferences let you change settings" in got and "<p>" not in got
    ix = tmp_path.joinpath("m", "fake", "index.md").read_text(encoding="utf-8")
    assert "Purpose: An IDE for Java" in ix
    assert "| [Projects](areas/projects.md) | creating, opening or removing projects | unverified |" in ix
    assert "**Workspace**: folder holding projects `unverified`" in ix
    assert "- create a Java project `unverified`" in ix
    assert not re.search(r'\b(button|edit|menuitem) "', ix)
    for a in ("projects", "preferences"):
        assert tmp_path.joinpath("m", "fake", "areas", f"{a}.md").exists()
    assert rep["areas"] == 2 and rep["tokens"] == 10


def test_reseed_keeps_observed_items(tmp_path):
    explore("fake", three_chains(), agent=StubAgent(), models=tmp_path)     # Projects becomes described
    k0 = json.loads(tmp_path.joinpath("fake", "knowledge.json").read_text(encoding="utf-8"))
    assert k0["areas"]["Projects"]["status"] == "described"
    seed("fake", docs(tmp_path), StubAgent(seed=canned), models=tmp_path)
    k = json.loads(tmp_path.joinpath("fake", "knowledge.json").read_text(encoding="utf-8"))
    assert k["areas"]["Projects"]["status"] == "described"
    assert k["areas"]["Projects"]["summary"] == k0["areas"]["Projects"]["summary"]
    assert k["areas"]["Projects"]["open_when"] == "creating, opening or removing projects"
    assert k["areas"]["Preferences"]["status"] == "unverified"
    assert k["cards"] == k0["cards"]
    g = json.loads(tmp_path.joinpath("fake", "graph.json").read_text(encoding="utf-8"))
    assert all(s["status"] in ("seen", "described") for s in g["states"].values())


def test_malformed_seed_answer_is_reported_not_written(tmp_path):
    rep = seed("fake", docs(tmp_path), StubAgent(seed=lambda a, d: {"areas": "oops"}), models=tmp_path)
    assert rep["error"] and "areas" in rep["error"]
    assert not tmp_path.joinpath("fake", "knowledge.json").exists()
