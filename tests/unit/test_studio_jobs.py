"""Exploration from Studio (ticket 11) through the HTTP API, with the fake app (fakeapp.py) behind the Backend,
the stub Agent (stubagent.py) and the fake provider (fakeprovider.py).

A general Exploration is planned with an estimate and runs only after the user's OK; a focused one comes from a
chat, where the agent's `uiagent-explore` block (Goal + skip list) becomes a plan waiting for the same OK. Both run
as a background job whose progress streams as events; the report is fetched on request.
"""
import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from .fakeapp import FakeApp, btn, dialog, edit, main_window
from .fakeprovider import FakeProvider
from .stubagent import StubAgent
from .test_studio import call, dirs  # noqa: F401 - fixture
from .test_studio_scripts import events


def make_app():
    return FakeApp(main=main_window(("tree", "Projects", {})),
                   menus={"File > New Project...": "New Project", "Window > Settings...": "Settings"},
                   dialogs={"New Project": dialog("New Project", *edit("Name"), btn("Finish")),
                            "Settings": dialog("Settings", ("checkbox", "Autosave", {"patterns": ("toggle",)}))})


class Studio:
    """A Studio server with the fakes injected: one fake app per Backend request, one stub Agent."""

    def __init__(self):
        from uiagent.studio.jobs import Jobs
        from uiagent.studio.server import Conversations, Handler
        self.apps, self.agent, self.fake = [], StubAgent(), FakeProvider()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.conversation_factory = self.fake.factory
        self.httpd.conversations = Conversations()
        self.httpd.jobs = Jobs()
        self.httpd.explore_backend = self.backend
        self.httpd.explore_agent = lambda app: self.agent
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def backend(self, app):
        self.apps.append(make_app())
        return self.apps[-1]

    def __call__(self, method, path, body=None, headers=None):
        return call(self.base, method, path, body, headers)

    def follow(self, app_id, job_id):
        """The job's event stream until it ends (GET, as the page's EventSource reads it)."""
        with urllib.request.urlopen(f"{self.base}/api/apps/{app_id}/jobs/{job_id}/events", timeout=30) as r:
            return events(r.read().decode())


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Studio()
    yield s
    s.httpd.shutdown()


def fired(studio):
    return [x for app in studio.apps for x in app.fired()]


def test_general_exploration_shows_an_estimate_and_clicks_nothing_before_ok(studio):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    code, plan = studio("POST", f"/api/apps/{a['id']}/explore", {"mode": "general", "budget": {"actions": 4}})
    assert code == 200
    job = plan["job"]
    assert job["status"] == "awaiting_ok" and job["kind"] == "general"
    est = job["estimate"]
    assert est["actions"] == 4 and est["seconds"] > 0 and est["tokens"] > 0 and est["agent"] is True
    assert est["text"].startswith("About ")
    time.sleep(0.2)
    assert studio.apps == [] and studio.agent.calls == []           # nothing attached, clicked or asked

    assert studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {}, {"X-Studio": ""})[0] == 403
    code, started = studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})
    assert code == 200 and started["job"]["status"] in ("running", "done")
    evs = studio.follow(a["id"], job["id"])
    kinds = [e["type"] for e in evs]
    assert kinds[0] == "status" and "progress" in kinds and kinds[-1] == "done" and evs[-1]["ok"] is True
    assert all(isinstance(e.get("line"), str) and "\n" not in e["line"] for e in evs)   # one line each
    assert "File > New Project..." in fired(studio)

    got = studio("GET", f"/api/apps/{a['id']}/jobs/{job['id']}")[1]["job"]
    assert got["status"] == "done" and got["report"]["states_found"] >= 2 and got["report"]["actions"] <= 4
    listed = studio("GET", f"/api/apps/{a['id']}/jobs")[1]["jobs"]
    assert [j["id"] for j in listed] == [job["id"]] and "report" not in listed[0]   # the report only on click
    summary = studio("GET", f"/api/apps/{a['id']}/model")[1]
    assert summary["states"] >= 2 and summary["has_index"]          # the App Model was updated
    assert studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})[0] == 400   # runs once


def test_a_jobs_events_are_numbered_and_read_again_from_any_point(studio):
    from .test_studio_operations import frames
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    job = studio("POST", f"/api/apps/{a['id']}/explore", {"mode": "general", "budget": {"actions": 2}})[1]["job"]
    studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})
    every = frames(studio("GET", f"/api/apps/{a['id']}/jobs/{job['id']}/events")[1])
    assert [n for n, _ in every] == list(range(1, len(every) + 1)) and every[-1][1]["type"] == "done"
    assert frames(studio("GET", f"/api/apps/{a['id']}/jobs/{job['id']}/events?after=1")[1]) == every[1:]
    assert frames(studio("GET", f"/api/apps/{a['id']}/jobs/{job['id']}/events",
                         headers={"Last-Event-ID": str(len(every))})[1]) == []


def test_a_cancelled_plan_never_runs(studio):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    job = studio("POST", f"/api/apps/{a['id']}/explore", {"mode": "general"})[1]["job"]
    assert job["estimate"]["actions"] == 200                         # a general Exploration's default budget
    code, r = studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/cancel", {})
    assert code == 200 and r["job"]["status"] == "cancelled"
    assert studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})[0] == 400
    assert studio.apps == []
    assert studio("POST", f"/api/apps/{a['id']}/explore", {"mode": "nope"})[0] == 400


def plan_answer(goal, skip):
    block = json.dumps({"goal": goal, "skip": skip})
    return f"I'll explore the project workflow only.\n\n```uiagent-explore\n{block}\n```\n\nPress Start when it looks right."


def test_focused_exploration_from_a_chat_waits_for_ok_then_skips_what_the_user_excluded(studio):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    studio.fake.turns = [plan_answer("project workflow: create projects", ["Settings"])]
    code, stream = studio("POST", f"/api/apps/{a['id']}/chat",
                          {"chat_id": chat["id"], "message": "Explore the project workflow, not the settings"})
    evs = events(stream)
    [ev] = [e for e in evs if e["type"] == "explore"]
    job = ev["job"]
    assert job["status"] == "awaiting_ok" and job["kind"] == "focused"
    assert job["goal"] == "project workflow: create projects" and job["skip"] == ["Settings"]
    assert job["estimate"]["text"]
    time.sleep(0.2)
    assert studio.apps == []                                          # nothing clicked before the OK
    # the plan is in the transcript, so a reopened chat still shows it
    saved = studio("GET", f"/api/apps/{a['id']}/chats/{chat['id']}")[1]
    assert any(p.get("t") == "explore" and p["job"]["id"] == job["id"] for p in saved["messages"][-1]["parts"])
    # the brief tells the agent how to hand over a plan
    assert "uiagent-explore" in studio.fake.chat_convs[0].system

    studio("POST", f"/api/apps/{a['id']}/jobs/{job['id']}/start", {})
    done = studio.follow(a["id"], job["id"])[-1]
    assert done["type"] == "done" and done["ok"]
    assert "Window > Settings..." not in fired(studio) and "File > New Project..." in fired(studio)
    g = json.loads(open(f"{a['model_dir']}/graph.json", encoding="utf-8").read())
    [settings] = [i for i in g["frontier"].values() if i["label"] == "Window > Settings..."]
    assert settings["status"] == "pruned" and settings["reason"] == "skip list: settings"
    assert any(k == "triage" and c["goal"] == "project workflow: create projects" for k, c in studio.agent.calls)


def test_a_malformed_plan_block_starts_nothing_and_says_why(studio):
    a = studio("POST", "/api/apps", {"name": "Fake"})[1]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"provider": "claude"})[1]
    studio.fake.turns = ["```uiagent-explore\n{\"skip\": [\"x\"]}\n```"]
    evs = events(studio("POST", f"/api/apps/{a['id']}/chat", {"chat_id": chat["id"], "message": "explore"})[1])
    [err] = [e for e in evs if e["type"] == "explore_error"]
    assert "goal" in err["error"]
    assert studio("GET", f"/api/apps/{a['id']}/jobs")[1]["jobs"] == []
