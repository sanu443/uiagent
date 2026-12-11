"""Web research when adding an app (ticket 12), through the Studio HTTP API with a fake web search, the fake app
and the stub Agent: the research lands in the App Model's online/ subtree (index -> topic pages -> source notes,
all unverified, linked from the app index), then a Survey runs.
"""
import json
from pathlib import Path

import pytest

from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_jobs import Studio

ARTICLE = "FULL ARTICLE TEXT " * 400            # what a raw page dump would look like
LONG_FACT = "Projects live in a workspace folder. " * 40


def answer():
    return {"purpose": "An IDE for Java projects.",
            "topics": [
                {"name": "Projects and workspaces", "summary": "Work is organised in projects inside a workspace.",
                 "sources": [{"url": "https://help.example.org/workspace.html", "title": "Workspace basics",
                              "date": "2026-03-01", "content": ARTICLE,
                              "facts": ["A workspace is a folder holding projects.", LONG_FACT]},
                             {"url": "https://wiki.example.org/Projects", "title": "Projects",
                              "facts": ["File > New > Project creates a project."]}]},
                {"name": "Debugging", "summary": "Breakpoints and the Debug perspective.", "html": ARTICLE,
                 "sources": [{"url": "https://help.example.org/debug.html", "title": "Debugging",
                              "date": "2025-11-20", "facts": ["Debug As starts a debug session."]},
                             {"url": "javascript:alert(1)", "title": "bad", "facts": ["dropped"]}]}]}


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Studio()
    s.searches = []

    def web_search(app):
        s.searches.append(app["name"])
        return answer()
    s.httpd.web_search = web_search
    yield s
    s.httpd.shutdown()


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_adding_a_new_app_researches_it_on_the_web_then_surveys_it(studio):
    code, a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "research": True})
    assert code == 200 and a["job"]["kind"] == "research" and a["job"]["status"] == "running"
    evs = studio.follow(a["id"], a["job"]["id"])
    lines = [e["line"] for e in evs]
    assert any(l.startswith("Researching Fake on the web") for l in lines)
    assert any(l.startswith("Survey of Fake") for l in lines)
    assert evs[-1]["type"] == "done" and evs[-1]["ok"] and all("\n" not in l for l in lines)
    assert studio.searches == ["Fake"]
    assert "File > New Project..." in studio.apps[0].fired()                      # the Survey ran
    assert studio.agent.calls == []                                               # a Survey: no LLM

    root = Path(a["model_dir"])
    index = read(root / "index.md")
    assert "](online/index.md)" in index and "An IDE for Java projects." in index
    online = read(root / "online" / "index.md")
    assert "[Projects and workspaces](topics/projects-and-workspaces.md)" in online
    assert "[Debugging](topics/debugging.md)" in online and "`unverified`" in online
    topic = read(root / "online" / "topics" / "projects-and-workspaces.md")
    assert "Work is organised in projects inside a workspace." in topic and "[← online research](../index.md)" in topic
    links = [l for l in topic.splitlines() if "](../sources/" in l]
    assert len(links) == 2
    src_page = links[0].split("](../sources/")[1].split(")")[0]
    note = read(root / "online" / "sources" / src_page)
    assert "https://help.example.org/workspace.html" in note and "2026-03-01" in note
    assert "- A workspace is a folder holding projects. `unverified`" in note

    everything = "".join(read(p) for p in root.rglob("*") if p.is_file() and p.suffix in (".md", ".json"))
    assert "FULL ARTICLE TEXT" not in everything                                  # no raw article dumps
    assert LONG_FACT not in everything                                            # facts are short notes
    assert "javascript:" not in everything
    k = json.loads(read(root / "knowledge.json"))["online"]
    assert all(t["status"] == "unverified" for t in k["topics"].values())
    assert all(s["status"] == "unverified" and all(f["status"] == "unverified" for f in s["facts"])
               for s in k["sources"].values())
    job = studio("GET", f"/api/apps/{a['id']}/jobs/{a['job']['id']}")[1]["job"]
    assert job["report"]["research"]["topics"] == 2 and job["report"]["research"]["sources"] == 3
    assert job["report"]["survey"]["states_found"] >= 2


def test_only_a_never_explored_app_is_researched(studio):
    code, a = studio("POST", "/api/apps", {"name": "Plain"})                     # not asked for
    assert code == 200 and "job" not in a
    first = studio("POST", "/api/apps", {"name": "Fake", "research": True})[1]
    studio.follow(first["id"], first["job"]["id"])
    again = studio("POST", "/api/apps", {"name": "Fake again", "model_dir": first["model_dir"], "research": True})[1]
    assert "job" not in again and studio.searches == ["Fake"]                     # its App Model exists


def test_research_failing_still_surveys_and_says_so(studio):
    def broken(app):
        raise RuntimeError("web search unavailable")
    studio.httpd.web_search = broken
    a = studio("POST", "/api/apps", {"name": "Fake", "research": True})[1]
    evs = studio.follow(a["id"], a["job"]["id"])
    assert evs[-1]["ok"] and "web research failed" in evs[-1]["line"]
    assert not (Path(a["model_dir"]) / "online").exists()
    assert "File > New Project..." in studio.apps[0].fired()
