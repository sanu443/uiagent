"""`uiagent explore ...` against Studio's HTTP API with the fake app and the stub Agent (uiagent/commands/explore.py)."""
import threading

import pytest

from .commandline import Cli
from .test_background import FakeDesktops
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_jobs import Studio, fired, make_app
from .test_studio_research import answer


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Studio()
    s.searches = []
    s.httpd.web_search = lambda app: s.searches.append(app["name"]) or answer()
    assert s("POST", "/api/apps", {"name": "Fake"})[1]["id"] == "fake"
    yield s
    s.httpd.shutdown()


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


class Gate:
    """Holds the Exploration at the moment it reads the app, so a test can act while the job runs."""

    def __init__(self, studio):
        self.reached, self.open = threading.Event(), threading.Event()

        def backend(app):
            self.reached.set()
            assert self.open.wait(30)
            studio.apps.append(make_app())
            return studio.apps[-1]
        studio.httpd.explore_backend = backend


def test_a_plan_shows_its_estimate_and_runs_only_after_the_start_command(cli, studio):
    code, out, _ = cli("explore", "plan", "fake", "--actions", "4")
    assert code == 0 and "at most 4 actions" in out and "tokens" in out
    [start] = [line.split("uiagent ", 1)[1] for line in out.splitlines() if "explore start" in line]
    assert studio.apps == [] and studio.agent.calls == []                 # nothing attached, clicked or asked

    code, out, _ = cli(*start.split(), "--follow")
    assert code == 0 and "of 4 actions" in out and "Exploring Fake done: " in out
    assert "File > New Project..." in fired(studio)
    code, out, err = cli(*start.split())
    assert code == 1 and "done" in err                                    # a plan runs once


def test_a_plan_without_an_llm_says_what_is_missing(cli, studio):
    studio.httpd.explore_agent = lambda app: None                         # no claude CLI on this PC
    assert "claude CLI is not on PATH" in cli("explore", "plan", "fake")[1]
    assert "PATH" not in cli("explore", "plan", "fake", "--mode", "survey")[1]


def test_yes_starts_the_plan_at_once(cli, studio):
    code, data = cli.json("explore", "plan", "fake", "--mode", "survey", "--minutes", "2", "--depth", "2",
                          "--yes", "--follow")
    assert code == 0
    job = data["job"]
    assert (job["kind"], job["status"], job["budget"]) == ("survey", "done", {"actions": 60, "depth": 2, "seconds": 120})
    assert job["report"]["states_found"] >= 2 and studio.agent.calls == []
    assert cli("explore", "plan", "fake", "--follow")[0] == 1             # waiting for a plan nobody starts
    assert cli("explore", "plan", "fake", "--actions", "0")[0] == 1


def test_a_running_job_is_listed_followed_and_cancelled_from_other_commands(cli, studio):
    gate = Gate(studio)
    code, data = cli.json("explore", "plan", "fake", "--mode", "survey", "--yes")
    jid = data["job"]["id"]
    assert code == 0 and data["job"]["status"] == "running" and gate.reached.wait(10)
    assert [(j["id"], j["status"]) for j in cli.json("explore", "list", "fake")[1]["jobs"]] == [(jid, "running")]
    assert jid in cli("explore", "list", "fake")[1]
    code, data = cli.json("engine", "stop")                               # it would end the job
    assert code == 2 and data["answer"] == "--force" and "Survey of Fake" in data["question"]
    code, out, _ = cli("explore", "cancel", "fake", jid)
    assert code == 0 and "after its current action" in out
    gate.open.set()
    code, data = cli.json("explore", "follow", "fake", jid)
    assert code == 1 and data["job"]["status"] == "cancelled" and "stopped after" in data["error"]
    assert data["job"]["report"]["actions"] < 2
    code, out, _ = cli("explore", "cancel", "fake", jid)
    assert code == 0 and "already" in out


def test_a_cancelled_plan_never_runs_and_a_waiting_plan_is_not_followed(cli, studio):
    jid = cli.json("explore", "plan", "fake")[1]["job"]["id"]
    code, _, err = cli("explore", "follow", "fake", jid)
    assert code == 1 and f"uiagent explore start fake {jid}" in err
    assert cli.json("explore", "cancel", "fake", jid)[1]["job"]["status"] == "cancelled"
    assert cli("explore", "start", "fake", jid)[0] == 1
    assert studio.apps == []


def test_show_prints_the_report_and_a_failed_exploration_exits_1(cli, studio):
    jid = cli.json("explore", "plan", "fake", "--mode", "survey", "--yes", "--follow")[1]["job"]["id"]
    code, out, _ = cli("explore", "show", "fake", jid)
    assert code == 0 and "Survey of Fake done: " in out and '"states_found"' in out

    def broken(app):
        raise RuntimeError("the app did not open a window")
    studio.httpd.explore_backend = broken
    code, data = cli.json("explore", "plan", "fake", "--mode", "survey", "--yes", "--follow")
    assert code == 1 and "did not open a window" in data["error"] and data["job"]["status"] == "failed"
    assert cli("explore", "show", "fake", "j0")[0] == 1


def test_following_goes_on_when_the_stream_ends_before_the_job(cli, studio):
    """The engine ends a stream after an hour; the job may take longer."""
    jobs = studio.httpd.jobs
    real = jobs.stream
    jobs.stream = lambda job, **kw: real(job, **{**kw, "timeout": 0.2})
    gate = Gate(studio)
    jid = cli.json("explore", "plan", "fake", "--mode", "survey", "--yes")[1]["job"]["id"]
    threading.Timer(1.0, gate.open.set).start()
    code, out, _ = cli("explore", "follow", "fake", jid)
    assert code == 0 and out.count("Survey of Fake: starting") == 1 and "Survey of Fake done: " in out


def test_web_research_of_a_registered_app_is_planned_and_started_like_an_exploration(cli, studio):
    code, data = cli.json("explore", "plan", "fake", "--mode", "research", "--actions", "3")
    assert code == 0
    job = data["job"]
    assert job["status"] == "awaiting_ok" and job["estimate"]["actions"] == 3
    assert "web" in job["estimate"]["text"] and "no LLM" not in job["estimate"]["text"]
    assert studio.searches == [] and studio.apps == []
    code, out, _ = cli("explore", "start", "fake", job["id"], "--follow")
    assert code == 0 and "2 topics from 3 sources" in out
    assert studio.searches == ["Fake"] and len(studio.apps) == 1
    report = cli.json("explore", "show", "fake", job["id"])[1]["job"]["report"]
    assert report["survey"]["actions"] <= 3


def test_an_added_app_names_the_command_that_follows_its_research(cli, studio):
    out = cli("app", "add", "Other", "--exe", r"C:\x\other.exe", "--research")[1]
    [follow] = [line.split("uiagent ", 1)[1] for line in out.splitlines() if "explore follow" in line]
    code, out, _ = cli(*follow.split())
    assert code == 0 and "2 topics from 3 sources" in out


def test_cancelling_during_the_web_search_skips_the_survey(cli, studio):
    searching, found = threading.Event(), threading.Event()

    def web_search(app):
        searching.set()
        assert found.wait(30)
        return answer()
    studio.httpd.web_search = web_search
    jid = cli.json("explore", "plan", "fake", "--mode", "research", "--yes")[1]["job"]["id"]
    assert searching.wait(10)
    cli("explore", "cancel", "fake", jid)
    found.set()
    code, data = cli.json("explore", "follow", "fake", jid)
    assert code == 1 and data["job"]["status"] == "cancelled" and studio.apps == []
    assert data["job"]["report"]["research"]["topics"] == 2               # what was found stays


def test_cancelling_during_the_survey_of_a_research_job_stops_it(cli, studio):
    gate = Gate(studio)
    jid = cli.json("explore", "plan", "fake", "--mode", "research", "--yes")[1]["job"]["id"]
    assert gate.reached.wait(10)
    cli("explore", "cancel", "fake", jid)
    gate.open.set()
    code, data = cli.json("explore", "follow", "fake", jid)
    assert code == 1 and data["job"]["status"] == "cancelled"
    assert data["job"]["report"]["survey"]["actions"] < 2


# ------------------------------------------------------------------ an engine on the hidden desktop

@pytest.fixture
def hidden(studio, monkeypatch):
    """The engine is on the hidden desktop and the real way to start the app is used; `open_on` says where the app has
    windows, `launched` which command lines started it."""
    from uiagent import background as B
    from uiagent import script as SC
    from uiagent.studio import runs as R
    desks = FakeDesktops(monkeypatch)
    desks.monkeypatch = monkeypatch
    desks.launched = []
    studio.httpd.explore_backend = None

    def launch(app, command=None):
        desks.launched.append(command)

    def attach(script):
        if not desks.launched:
            raise SC.AppNotRunning("not running")
        return studio.backend(None)
    monkeypatch.setattr(R, "launch", launch)
    monkeypatch.setattr(SC, "backend_for", attach)
    app = studio("POST", "/api/apps", {"name": "Npp", "exe": r"C:\npp\notepad++.exe"})[1]
    with open(f"{app['model_dir']}/profile.json", "w") as f:
        f.write('{"new_instance": ["${app_exe}", "-multiInst"]}')
    return desks


def test_a_background_exploration_starts_the_app_there_with_settings_of_its_own(cli, hidden):
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 0 and data["job"]["report"]["states_found"] >= 2
    assert hidden.launched == [[r"C:\npp\notepad++.exe", "-multiInst"]]      # the profile's new_instance (ticket 18)


def test_an_exploration_in_the_background_says_what_stays_open(cli, studio, hidden, monkeypatch):
    from uiagent import background as B
    studio.httpd.engine = {"desktop": B.name()}
    monkeypatch.setattr(B, "started", lambda: [{"pid": 9, "process": "notepad++.exe", "windows": []}])
    code, out, _ = cli("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 0 and "notepad++.exe (pid 9)" in out
    assert cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")[1]["still_open"][0]["pid"] == 9


def test_an_app_open_on_the_users_desktop_is_a_question_before_anything_runs(cli, hidden):
    hidden.add("Default")
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes")
    assert code == 2 and data["answer"] == "--new-instance" and "already open" in data["question"]
    jid = data["job"]["id"]                                     # the plan is still there to start
    assert cli("explore", "start", "npp", jid)[0] == 2
    assert hidden.launched == []
    code, data = cli.json("explore", "start", "npp", jid, "--new-instance", "--follow")
    assert code == 0 and hidden.launched == [[r"C:\npp\notepad++.exe", "-multiInst"]]


def test_an_exploration_starts_a_closed_app_on_its_playground(cli, studio, hidden, tmp_path):
    """Started plainly, Eclipse stops at its launcher, which offers the user's own workspace."""
    [app] = [a for a in cli.json("app", "list")[1]["apps"] if a["id"] == "npp"]
    with open(f"{app['model_dir']}/profile.json", "w") as f:
        f.write('{"open_project": ["${app_exe}", "-data", "${project}"]}')
    play = tmp_path / "play"
    play.mkdir()
    assert studio("POST", "/api/apps/npp/projects", {"path": str(play), "playground": True})[0] == 200
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 0 and data["job"]["report"]["states_found"] >= 2
    assert hidden.launched == [[r"C:\npp\notepad++.exe", "-data", str(play)]]


# ------------------------------------------------------------------ an engine on the user's desktop (ticket 18)

@pytest.fixture
def users(hidden):
    """The same, with the engine on the user's desktop: what is open there is the user's own app. `attach` finds the app
    when it was started or has a window on this desktop."""
    from uiagent import script as SC
    hidden.here = "Default"
    hidden.attached = []

    def attach(script):
        if not hidden.launched and not any(w["desktop"] == hidden.here for w in hidden.list):
            raise SC.AppNotRunning("not running")
        hidden.attached.append(script)
        return make_app()
    import uiagent.script
    hidden.monkeypatch.setattr(uiagent.script, "backend_for", attach)
    return hidden


def test_an_app_open_on_the_users_desktop_is_never_explored_without_use_open(cli, users):
    users.add("Default")
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 2 and data["answer"] == "--use-open" and data["user_desktop"] is True
    assert "--background" in data["question"] and "your desktop" in data["question"]
    assert users.attached == [] and users.launched == []           # nothing touched, nothing started
    code, data = cli.json("explore", "start", "npp", data["job"]["id"], "--use-open", "--follow")
    assert code == 0 and users.attached and users.launched == []   # the user said so: it works in the open one


def test_on_the_users_desktop_a_closed_app_starts_with_the_profiles_own_settings(cli, users):
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 0 and users.launched == [[r"C:\npp\notepad++.exe", "-multiInst"]]


@pytest.mark.parametrize("where", ["Default", "uiagent"])
def test_without_a_playground_or_own_settings_nothing_starts_until_real(cli, users, studio, where):
    import os
    users.here = where
    [app] = [a for a in cli.json("app", "list")[1]["apps"] if a["id"] == "npp"]
    os.remove(f"{app['model_dir']}/profile.json")
    code, data = cli.json("explore", "plan", "npp", "--mode", "survey", "--yes", "--follow")
    assert code == 2 and data["answer"] == "--real" and users.launched == []
    assert "uiagent project import npp FOLDER --playground" in data["question"] and "your own settings" in data["question"]
    code, data = cli.json("explore", "start", "npp", data["job"]["id"], "--real", "--follow")
    assert code == 0 and users.launched == [None]                   # the user said so: started plainly


def test_background_needs_the_engine_on_the_hidden_desktop(cli, studio, users):
    studio.httpd.engine = {"desktop": "Default"}
    code, out, err = cli("explore", "plan", "npp", "--mode", "survey", "--background")
    assert code == 1 and "uiagent engine stop" in err
    studio.httpd.engine = {"desktop": "uiagent"}
    assert cli("explore", "plan", "npp", "--mode", "survey", "--background")[0] == 0
