"""App Model export and import: one zip with the app version; import merges, higher Knowledge status wins. Ticket 19."""
import json
import zipfile

import pytest

from uiagent.explore import explore, practice
from uiagent.explore.exchange import export_model, import_model

from .stubagent import StubAgent
from .test_explore_practice import GOAL, Sandbox, good_cap, make_app


def learned(models):
    """An App Model with States, cards, an area and a verified Capability, as Exploration writes it."""
    app = make_app()
    explore("fake", app, agent=StubAgent(), models=models, probe=False)
    practice("fake", app, StubAgent(propose=good_cap), GOAL, sandbox=Sandbox(app), models=models)
    return models / "fake"


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
            for p in folder.rglob("*") if p.is_file() and p.parts[len(folder.parts)] != "runs"}


def read(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def test_round_trip_into_an_empty_folder_reproduces_the_app_model(tmp_path):
    src = learned(tmp_path / "a")
    manifest = export_model(src, tmp_path / "fake.zip")
    assert manifest["app"] == "fake" and manifest["app_version"] == "1.0"     # the version it was learned on
    with zipfile.ZipFile(tmp_path / "fake.zip") as z:
        assert json.loads(z.read("manifest.json"))["app_version"] == "1.0"
    dest = tmp_path / "b" / "fake"
    import_model(dest, tmp_path / "fake.zip")
    assert tree(dest) == tree(src)


def edit(folder, name, fn):
    data = read(folder, name)
    fn(data)
    (folder / name).write_text(json.dumps(data), encoding="utf-8")


def test_merge_never_downgrades_a_verified_item_and_takes_what_knows_more(tmp_path):
    mine = learned(tmp_path / "mine")
    theirs = learned(tmp_path / "theirs")
    np_sid = next(s for s, st in read(mine, "graph.json")["states"].items() if st["title"] == "New Project")
    edit(mine, "graph.json", lambda g: g["states"][np_sid].update(status="verified"))

    def older(cap):                              # their Capability failed and differs; their card says less
        cap.update(status="unverified", steps=[{"do": "menu", "value": "File > Other"}])
    edit(theirs, "capabilities/create-project.json", older)
    edit(theirs, "graph.json", lambda g: g["states"][np_sid].update(status="seen"))
    edit(theirs, "knowledge.json", lambda k: (k["cards"][np_sid].update(purpose="their guess"),
                                              k["terms"].update(Workspace={"meaning": "a folder", "status": "seen"}),
                                              k["areas"]["Projects"].update(status="verified", summary="their summary")))
    export_model(theirs, tmp_path / "theirs.zip")

    rep = import_model(mine, tmp_path / "theirs.zip")
    cap = read(mine, "capabilities/create-project.json")
    assert cap["status"] == "verified" and cap["steps"] == good_cap()["steps"]
    assert read(mine, "graph.json")["states"][np_sid]["status"] == "verified"
    k = read(mine, "knowledge.json")
    assert k["cards"][np_sid]["purpose"] == "purpose of New Project"
    assert k["terms"]["Workspace"]["meaning"] == "a folder"                        # new item added
    assert k["areas"]["Projects"]["summary"] == "their summary"                     # higher status taken
    assert rep["added"] >= 1 and rep["upgraded"] >= 1 and rep["kept"] >= 2
    assert "**Workspace**: a folder" in (mine / "index.md").read_text(encoding="utf-8")   # tree re-rendered


def test_online_pages_and_profile_travel_and_never_overwrite_local_ones(tmp_path):
    src = learned(tmp_path / "a")
    (src / "online" / "topics").mkdir(parents=True)
    (src / "online" / "index.md").write_text("their online index", encoding="utf-8")
    (src / "online" / "topics" / "wizards.md").write_text("their topic", encoding="utf-8")
    (src / "profile.json").write_text('{"deny": ["Delete"]}', encoding="utf-8")
    export_model(src, tmp_path / "a.zip")
    dest = tmp_path / "b" / "fake"
    (dest / "online").mkdir(parents=True)
    (dest / "online" / "index.md").write_text("my online index", encoding="utf-8")
    import_model(dest, tmp_path / "a.zip")
    assert (dest / "online" / "index.md").read_text(encoding="utf-8") == "my online index"
    assert (dest / "online" / "topics" / "wizards.md").read_text(encoding="utf-8") == "their topic"
    assert read(dest, "profile.json") == {"deny": ["Delete"]}


@pytest.mark.parametrize("name", ["../evil.md", "online/../../evil.md", "/abs/evil.md", "C:/evil.md",
                                  "online\\..\\..\\evil.md"])
def test_import_refuses_a_path_outside_the_app_model_and_writes_nothing(tmp_path, name):
    export_model(learned(tmp_path / "a"), tmp_path / "a.zip")
    with zipfile.ZipFile(tmp_path / "a.zip", "a") as z:
        z.writestr(name, "pwned")
    dest = tmp_path / "b" / "inner" / "fake"
    with pytest.raises(ValueError, match="unsafe path"):
        import_model(dest, tmp_path / "a.zip")
    assert not (tmp_path / "b").exists() and not list(tmp_path.rglob("evil.md"))


def test_import_refuses_a_file_that_is_not_an_app_model_export(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("graph.json", "{}")
    with pytest.raises(ValueError, match="not an App Model export"):
        import_model(tmp_path / "m", tmp_path / "x.zip")
    with pytest.raises(ValueError, match="not an App Model export"):
        import_model(tmp_path / "m", b"plain text")
