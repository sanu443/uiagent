"""Test runs and repair through the Studio HTTP API with the fake app (scriptapp.py) and the fake provider.

Ticket 16: a Test run uses the playground Project when there is one and warns before acting on a real one; a failed
Test run goes into the Script chat by itself (the step, expected vs found); "Repair with agent" on any failed run opens
a Script chat seeded with the failure, or says the App Model is needed; a repaired Script stays a draft that needs a
passing run before it can be published.
"""
from pathlib import Path

import pytest

from .fakeprovider import FakeProvider
from .scriptapp import projects
from .test_api_contract import question
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_params import TWO, WIZ
from .test_studio_projects import GENERAL, PC, Proj, project_app
from .test_studio_chats import answer
from .test_studio_scripts import events

# What an agent's first draft got wrong: the wizard's button is "Finish", not "Create".
BROKEN = dict(TWO, steps=TWO["steps"][:4] + [{"do": "click", "target": f'{WIZ} >> button "Create"'}] + TWO["steps"][5:])


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Proj(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


def app(studio, dirs, model=True, playground=True):  # noqa: F811
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    if model:
        (Path(a["model_dir"]) / "index.md").write_text("# Fake\n")
    out = {}
    for name in ("real", "play"):
        (dirs / "work" / name).mkdir(parents=True)
        out[name] = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(dirs / "work" / name)})[1]
    if playground:
        out["play"] = studio("POST", f"/api/apps/{a['id']}/projects/{out['play']['id']}", {"playground": True})[1]
    # the running app shows the Project a run is for (the playground, else the real one)
    studio.pc.app = project_app(out["play" if playground else "real"]["path"])
    return a, out


def drafted(studio, a, script):
    """A Script drafted in a chat (as "New script" does): (script id, chat id)."""
    studio.fake.turns.append(answer(script))
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    [made] = [e for e in studio.say(a["id"], chat["id"], "Make a project") if e["type"] == "script"]
    return made["id"], chat["id"]


def test_a_test_run_uses_the_playground_project(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    code, stream = studio("POST", f"{url}/run", {"test": True, "values": {"name": "T1"}})
    assert code == 200 and events(stream)[-1]["ok"] and projects(studio.pc.app) == ["T1"]
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]
    assert (rec["test"], rec["project"], rec["values"]["where"]) == (True, ps["play"]["id"], ps["play"]["path"])


def test_without_a_playground_a_test_run_warns_before_acting_on_a_real_project(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs, playground=False)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": GENERAL})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    body = {"test": True, "project": ps["real"]["id"], "values": {"name": "T2"}}
    code, warn = studio("POST", f"{url}/run", body)
    assert code == 409 and "playground" in question(warn, "no_playground")["no_playground"]["warning"]
    assert studio.pc.app.log == [] and studio("GET", f"{url}/runs")[1]["runs"] == []
    code, stream = studio("POST", f"{url}/run", {**body, "confirm_real": True})
    assert code == 200 and events(stream)[-1]["ok"] and projects(studio.pc.app) == ["T2"]


def test_an_authors_run_on_a_real_project_is_a_test_run_with_the_warning(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs)                                        # there is a playground, but the Author chose real
    studio.pc.app = project_app(ps["real"]["path"])
    sid, cid = drafted(studio, a, dict(BROKEN, params=GENERAL["params"]))
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    body = {"test": True, "project": ps["real"]["id"], "values": {"name": "T5"}}
    code, warn = studio("POST", f"{url}/run", body)
    assert code == 409 and "real" in question(warn, "real_project")["real_project"]["warning"] and studio.pc.app.log == []
    code, stream = studio("POST", f"{url}/run", {**body, "confirm_real": True})
    evs = events(stream)
    [done] = [e for e in evs if e["type"] == "done"]
    assert code == 200 and done["ok"] is False and [e["chat"] for e in evs if e["type"] == "repair"] == [cid]
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]
    assert (rec["test"], rec["project"], rec["values"]["where"]) == (True, ps["real"]["id"], ps["real"]["path"])


def test_a_failed_test_run_goes_into_the_script_chat_and_the_repair_stays_a_draft_until_a_run_passes(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs)
    sid, cid = drafted(studio, a, BROKEN)
    url = f"/api/apps/{a['id']}/scripts/{sid}"

    code, stream = studio("POST", f"{url}/run", {"test": True, "values": {"name": "T3"}})
    evs = events(stream)
    [done] = [e for e in evs if e["type"] == "done"]
    [rep] = [e for e in evs if e["type"] == "repair"]
    assert done["ok"] is False and rep["chat"] == cid                     # the Script's own chat
    chat = studio("GET", f"/api/apps/{a['id']}/chats/{cid}")[1]
    for part in ("step 5", "Click Create", 'button "Create"', "Found: "):  # step, expected, found
        assert part in chat["pending"], part
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]
    found = studio("GET", f"{url}/runs/{rec['id']}")[1]["steps"][-1]["found"]
    assert found and found in chat["pending"]

    # the UI sends it on: an empty message sends the failure to the agent, which answers with a fix
    studio.fake.turns.append(answer(TWO, "The button is Finish."))
    evs = studio.say(a["id"], cid, "")
    sent = studio.fake.chat_convs[-1].sent[-1]
    assert 'button "Create"' in sent and "Expected" in sent and "Found" in sent
    assert [e for e in evs if e["type"] == "script"][0]["revision"] == 2
    got = studio("GET", f"/api/apps/{a['id']}/chats/{cid}")[1]
    assert not got.get("pending") and 'button "Create"' in got["messages"][-2]["text"]

    view = studio("GET", url)[1]
    assert view["needs_passing_run"] is True and view["published"] is None   # never published by itself
    code, err = studio("POST", f"{url}/publish", {})
    assert code == 400 and "passing run" in err["error"]
    studio.pc.app = project_app(ps["play"]["path"])                        # the failed run left the wizard open
    code, stream = studio("POST", f"{url}/run", {"test": True, "values": {"name": "T4"}})
    assert events(stream)[-1]["ok"]
    assert studio("GET", url)[1]["needs_passing_run"] is False
    assert studio("POST", f"{url}/publish", {})[1]["published"] == 2

    # the repair is done: later changes from the same chat are ordinary drafts again
    assert not studio("GET", f"/api/apps/{a['id']}/chats/{cid}")[1].get("repair")
    studio.fake.turns.append(answer(dict(TWO, title="Create a project quickly"), "Renamed."))
    assert [e for e in studio.say(a["id"], cid, "Rename it") if e["type"] == "script"][0]["revision"] == 3
    assert studio("GET", url)[1]["needs_passing_run"] is False
    assert studio("POST", f"{url}/publish", {})[1]["published"] == 3


def repaired(studio, dirs):  # noqa: F811
    """A Script whose revision 2 is the agent's repair, not run yet: (app, its folders, its URL)."""
    a, ps = app(studio, dirs)
    sid, cid = drafted(studio, a, BROKEN)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    studio("POST", f"{url}/run", {"test": True, "values": {"name": "T"}})
    studio.fake.turns.append(answer(TWO, "The button is Finish."))
    studio.say(a["id"], cid, "")
    studio.pc.app = project_app(ps["play"]["path"])
    return a, ps, url


def passes(studio, ps, url):
    studio.pc.app = project_app(ps["play"]["path"])
    assert events(studio("POST", f"{url}/run", {"test": True, "values": {"name": "T"}})[1])[-1]["ok"]


def test_a_run_of_a_deleted_script_proves_nothing_about_a_new_one_with_its_name(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs)
    sid, _ = drafted(studio, a, TWO)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    studio("POST", url, {"script": dict(TWO, description="again")})
    passes(studio, ps, url)                                                 # revision 2 of the first Script
    studio("DELETE", url)
    assert drafted(studio, a, BROKEN)[0] == sid
    chat = studio("GET", f"{url}/chats")[1]["chats"][0]["id"]
    studio.pc.app = project_app(ps["play"]["path"])
    studio("POST", f"{url}/run", {"test": True, "values": {"name": "T"}})
    studio.fake.turns.append(answer(dict(TWO, description="repaired"), "Fixed."))
    studio.say(a["id"], chat, "")
    view = studio("GET", url)[1]
    assert view["revision"] == 2 and view["needs_passing_run"] is True
    code, err = studio("POST", f"{url}/publish", {})
    assert code == 400 and "passing run" in err["error"]
    passes(studio, ps, url)
    assert studio("POST", f"{url}/publish", {})[1]["published"] == 2


def test_rolling_back_to_an_unproven_repair_does_not_prove_it(studio, dirs):  # noqa: F811
    a, ps, url = repaired(studio, dirs)
    assert studio("POST", f"{url}/rollback", {"revision": 2})[1]["revision"] == 3
    assert studio("GET", url)[1]["needs_passing_run"] is True
    code, err = studio("POST", f"{url}/publish", {})
    assert code == 400 and "passing run" in err["error"]
    passes(studio, ps, url)
    assert studio("POST", f"{url}/publish", {})[0] == 200
    assert studio("POST", f"{url}/rollback", {"revision": 2})[1]["revision"] == 4        # proven by now: the same content
    assert studio("POST", f"{url}/publish", {})[1]["published"] == 4


def test_repair_with_agent_opens_a_script_chat_seeded_with_the_failure(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": BROKEN})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    code, stream = studio("POST", f"{url}/run", {"values": {"name": "R1"}})
    assert events(stream)[-1]["ok"] is False and not [e for e in events(stream) if e["type"] == "repair"]
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]

    code, chat = studio("POST", f"{url}/runs/{rec['id']}/repair")
    assert code == 200 and chat["script"] == sid and chat["title"].startswith("Repair")
    assert "step 5" in chat["pending"] and 'button "Create"' in chat["pending"] and "R1" in chat["pending"]
    assert chat["id"] in [c["id"] for c in studio("GET", f"{url}/chats")[1]["chats"]]


def test_without_an_app_model_repair_explains_why_it_cant(studio, dirs):  # noqa: F811
    a, ps = app(studio, dirs, model=False)
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": BROKEN})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    studio("POST", f"{url}/run", {"values": {"name": "R2"}})
    [rec] = studio("GET", f"{url}/runs")[1]["runs"]
    code, err = studio("POST", f"{url}/runs/{rec['id']}/repair")
    assert code == 409 and question(err, "needs_app_model")["needs_app_model"] is True and "App Model" in err["error"]
    assert studio("GET", f"{url}/chats")[1]["chats"] == []
