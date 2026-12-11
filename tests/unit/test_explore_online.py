"""Online research in the App Model (explore/online.py, explore/research.py) and how an App Model import merges it
(explore/exchange.py): topics and sources are items with a Knowledge status, merged like the rest."""
import json

from uiagent.explore import exchange as XC
from uiagent.explore.research import research


def search(topics):
    return lambda app: {"topics": [{"name": n, "summary": f"about {n}",
                                    "sources": [{"url": f"https://x.example/{n.lower()}", "title": n, "facts": [f"{n} fact"]}]}
                                   for n in topics]}


def test_import_adds_online_topics_and_sources_it_lacks_and_keeps_the_better_known_ones(tmp_path):
    mine, theirs = tmp_path / "mine", tmp_path / "theirs"
    research(mine, {"name": "Fake"}, search(["Projects"]))
    research(theirs, {"name": "Fake"}, search(["Projects", "Debugging"]))
    k = json.loads((mine / "knowledge.json").read_text(encoding="utf-8"))
    sid = next(iter(k["online"]["sources"]))
    k["online"]["sources"][sid]["status"] = "verified"           # observed here since
    k["online"]["topics"]["Projects"]["summary"] = "mine, observed"
    k["online"]["topics"]["Projects"]["status"] = "described"
    (mine / "knowledge.json").write_text(json.dumps(k), encoding="utf-8")

    rep = XC.import_model(mine, XC.export_bytes(theirs)[0])
    assert rep["added"] >= 2
    got = json.loads((mine / "knowledge.json").read_text(encoding="utf-8"))["online"]
    assert set(got["topics"]) == {"Projects", "Debugging"}
    assert got["topics"]["Projects"]["summary"] == "mine, observed" and got["sources"][sid]["status"] == "verified"
    index = (mine / "online" / "index.md").read_text(encoding="utf-8")
    assert "[Debugging](topics/debugging.md)" in index and "mine, observed" in index
    assert (mine / "online" / "topics" / "debugging.md").exists()
