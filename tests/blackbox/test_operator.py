"""Group "operator": running published Scripts through the engine's API, as AGENT_MANUAL.md promises (API REFERENCE; the routes
of the command `operator`): a run of the published revision, not a newer draft (the Witness sees which one ran), on
Notepad++ started on the hidden desktop; the run history; export to a zip and import into a clean data folder (a second
engine), with the Author's Parameter files and without this PC's. Statuses: 200 done, 400 a wrong value, 404 no such
Script or revision, 409 a question."""
from .box import NOTEPAD_PP
from .checks import npp_new_tab_with_text
from .test_authoring import script


def steps(preview: dict) -> str:
    return "\n".join(s["text"] for s in preview["steps"])


def test_the_published_revision_runs_not_the_newer_draft_and_moves_to_a_clean_data_folder(box):
    api = box.api
    app = box.register_notepad_pp()
    sid = api.post(f"/api/apps/{app}/scripts", {"script": script("new-tab")})["id"]
    base = f"/api/apps/{app}/scripts/{sid}"
    api.post(f"{base}/sets", {"scope": "author", "name": "Small", "values": {"text": "From the Author"}})
    assert api.post(f"{base}/publish", {})["published"] == 1
    # a newer draft that types into the first tab, with no new tab: if it ran, the Witness would never see a new tab
    assert api.post(base, {"script": script("first-tab")})["revision"] == 2
    assert [s["id"] for s in api.get(f"/api/apps/{app}/published")["scripts"]] == [sid]
    published = api.get(f"{base}/published")
    assert published["revision"] == 1 and "Open a new tab" in published["steps_text"]
    api.post(f"{base}/sets", {"scope": "operator", "name": "Mine", "values": {"text": "Published"}, "default": True})
    assert "Type Published" in steps(api.post(f"{base}/preview", {"published": True}))
    assert "Wait for the empty first tab" in steps(api.post(f"{base}/preview", {}))

    with box.witness(process="notepad++.exe", wait=120) as w:
        ran = api.run_script(app, sid, published=True, new_instance=True)
        assert ran.done["ok"], ran.events
        npp_new_tab_with_text(w, "Published")
    wrong = api.run_script(app, sid, ok=400, published=True, values={"text": " "})          # a wrong value: nothing runs
    assert "text" in wrong.body["errors"]
    runs = api.get(f"{base}/runs")["runs"]
    assert [(r["values"]["text"], r["revision"], r["ok"]) for r in runs] == [("Published", 1, True)], runs
    one = api.get(f"{base}/runs/{runs[0]['id']}")
    assert [s["ok"] for s in one["steps"]] == [True] * 5 and "Type Published" in [s["text"] for s in one["steps"]], one
    box.api.post("/api/background/close", {"force": True})

    zipped = api.get(f"{base}/export", raw=True)
    assert zipped[:2] == b"PK"
    clean = box.env(UIAGENT_STUDIO_DIR=box.dir / "clean" / "studio", UIAGENT_MODEL_DIR=box.dir / "clean" / "models",
                    UIAGENT_DOCS_ROOT=box.dir / "clean" / "docs")
    there = box.engine(env=clean)
    assert there.url != api.url
    asked = there.post("/api/scripts/import", ok=409, data=zipped)
    assert (asked["asks"], asked["answer_with"]) == ("needs_app", "app_path"), asked
    new = there.post("/api/scripts/import", ok=200, data=zipped, query={"app_path": str(NOTEPAD_PP)})
    assert new["revision"] == 1, new
    assert [s["id"] for s in there.get(f"/api/apps/{new['app']}/published")["scripts"]] == [new["script"]]
    sets = there.get(f"/api/apps/{new['app']}/scripts/{new['script']}/sets")["sets"]
    assert [f"{x['scope']}/{x['id']}" for x in sets] == ["author/small"]                      # this PC's own file stayed
    assert "Open a new tab" in there.get(f"/api/apps/{new['app']}/scripts/{new['script']}/published")["steps_text"]
    assert there.get(f"/api/apps/{new['app']}/scripts/{new['script']}/runs")["runs"] == []
    there.post("/api/engine/stop", {"force": True})


def test_a_script_that_is_not_published_does_not_run(box):
    """The group's test that must fail: a draft never published is refused, starts nothing and records no run."""
    api = box.api
    app = box.register_notepad_pp(playground=False)
    sid = api.post(f"/api/apps/{app}/scripts", {"script": script("new-tab")})["id"]
    assert api.get(f"/api/apps/{app}/published")["scripts"] == []
    api.get(f"/api/apps/{app}/scripts/{sid}/published", ok=404)
    refused = api.run_script(app, sid, ok=404, published=True, new_instance=True)
    assert "publish" in refused.body["error"].lower(), refused.body
    assert box.background() == [] and api.get(f"/api/apps/{app}/scripts/{sid}/runs")["runs"] == []
