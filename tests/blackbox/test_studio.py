"""Group "studio": Studio's own records through the engine's API, as AGENT_MANUAL.md promises (API REFERENCE; the routes are
those of the commands `app`, `project`, `settings`, `engine`, `provider`): apps and Projects added, shown, changed and
forgotten; settings; the engine, started once and reused, that stops only after asking while it works; the providers'
state, read without signing anyone in or out (a fake `claude` records every call). Each result is read back by another
route. Statuses: 200 done, 400 refused, 404 no such thing, 409 a question."""
import time
from pathlib import Path

from . import procs
from .box import NOTEPAD_PP


def apps(box) -> dict:
    return {a["id"]: a for a in box.api.get("/api/state")["apps"]}


def test_an_app_and_its_projects_are_added_changed_and_forgotten(box):
    api = box.api
    program = box.dir / "bb-nothing.exe"                 # nothing runs it: nothing can attach to the user's apps
    app = box.add_app("Demo", program)
    assert app == "demo"
    a = apps(box)[app]
    assert (a["name"], a["exe"], a["process"]) == ("Demo", str(program), "bb-nothing.exe") and a["model_dir"]
    api.post("/api/apps", {**a, "name": "Demo two", "window": "^Demo two$"})
    a = apps(box)[app]
    assert (a["name"], a["exe"], a["window"]) == ("Demo two", str(program), "^Demo two$")      # the same app, changed
    assert list(apps(box)) == [app]
    api.post("/api/apps", {"exe": str(program)}, ok=400)                                     # no name

    play, other = box.dir / "play", box.dir / "other"
    play.mkdir()
    other.mkdir()
    api.post(f"/api/apps/{app}/projects", {"path": str(play), "playground": True})
    api.post(f"/api/apps/{app}/projects", {"path": str(other), "name": "Other"})
    projects = {p["name"]: p for p in api.get(f"/api/apps/{app}/projects")["projects"]}
    assert set(projects) == {"play", "Other"} and projects["play"]["path"] == str(play)
    assert projects["play"]["playground"] and not projects["Other"]["playground"]
    shown = api.get(f"/api/apps/{app}/projects/{projects['Other']['id']}")
    assert shown["project"]["path"] == str(other) and shown["scripts"] == []
    api.post(f"/api/apps/{app}/projects/{projects['Other']['id']}", {"name": "Renamed", "playground": True})
    projects = {p["name"]: p for p in api.get(f"/api/apps/{app}/projects")["projects"]}
    assert set(projects) == {"play", "Renamed"} and projects["Renamed"]["playground"] and not projects["play"]["playground"]
    # its read-only Project Exploration, again: the app isn't running, so the job fails and the profile stays empty
    renamed = projects["Renamed"]["id"]
    job = api.post(f"/api/apps/{app}/projects/{renamed}/explore")["job"]
    for _ in range(120):
        job = api.get(f"/api/apps/{app}/jobs/{job['id']}")["job"]
        if job["status"] not in ("awaiting_ok", "running"):
            break
        time.sleep(0.5)
    assert job["status"] == "failed" and "not running" in job["line"], job
    profile = api.get(f"/api/apps/{app}/projects/{renamed}/profile")
    assert profile["project"] == "Renamed" and profile["entries"] == {}, profile
    api.delete(f"/api/apps/{app}/projects/{projects['play']['id']}")
    assert [p["name"] for p in api.get(f"/api/apps/{app}/projects")["projects"]] == ["Renamed"]
    assert play.is_dir()                                                                    # its files stay
    api.get(f"/api/apps/{app}/projects/{projects['play']['id']}", ok=404)

    # a plan is only a plan: shown, then dropped; nothing ran
    job = api.post(f"/api/apps/{app}/explore", {"mode": "survey", "budget": {"actions": 3}})["job"]
    assert api.get(f"/api/apps/{app}/jobs/{job['id']}")["job"]["status"] == "awaiting_ok"
    api.post(f"/api/apps/{app}/jobs/{job['id']}/cancel")
    assert api.get(f"/api/apps/{app}/jobs/{job['id']}")["job"]["status"] == "cancelled"
    assert box.background() == []

    model = Path(a["model_dir"])
    (model / "notes.md").write_text("kept", encoding="utf-8")
    api.delete(f"/api/apps/{app}")
    assert app not in apps(box)
    api.get(f"/api/apps/{app}/projects", ok=404)
    assert (model / "notes.md").read_text(encoding="utf-8") == "kept"                      # its App Model stays on disk

    sample = api.post("/api/apps/sample")
    assert sample["id"] == "eclipse-sample" and "eclipse-sample" in apps(box)
    assert api.get("/api/apps/eclipse-sample/model")["capabilities"]


def test_a_program_is_found_by_its_name(box):
    if not NOTEPAD_PP.exists():
        import pytest
        pytest.skip(f"Notepad++ is not installed at {NOTEPAD_PP}")
    found = box.api.get("/api/programs", query={"q": "notepad++"}, timeout=600)["programs"]
    assert str(NOTEPAD_PP).lower() in [p["exe"].lower() for p in found], found


def test_settings_are_changed_and_a_wrong_one_changes_nothing(box):
    """The group's test that must fail: an unknown key or a wrong value is a 400 naming it, and leaves every setting as
    it was. The Box's PATH has no provider CLI, so the state says Claude Code is not installed."""
    api = box.api
    state = api.get("/api/state")
    assert state["settings"]["provider"] == "copilot" and state["providers"]["claude"]["installed"] is False
    after = api.post("/api/settings", {"provider": "claude", "models": {"claude": "sonnet"}})
    assert after["provider"] == "claude" and after["models"]["claude"] == "sonnet"
    assert api.get("/api/state")["settings"] == after
    for wrong, named in (({"provider": "nobody"}, "provider"), ({"no_such_key": 1}, "no_such_key"),
                         ({"sidebar": "left", "approval_wait": "soon"}, "approval_wait")):
        assert named in api.post("/api/settings", wrong, ok=400)["error"], wrong
    assert api.get("/api/state")["settings"] == after
    tools = {t["name"]: t["kind"] for t in api.get("/api/tools")["tools"]}
    assert tools["ui_snapshot"] == "read" and tools["ui_act"] == "act"
    assert tools["ui_start"] == "read" and "ui_start" in after["tools"]         # every new chat may start its app


def test_the_engine_is_reused_and_stops_only_after_asking_while_busy(box):
    """Busy: a chat turn of the fake `claude` that waits. No app is started here."""
    fake = box.fake_claude("Slow answer.")
    api = box.api
    first = api.get("/api/engine")
    assert first["busy"] == []
    engine = procs.record(first["pid"])
    app = box.add_app("Slow", box.dir / "bb-nothing.exe")
    cid = api.post(f"/api/apps/{app}/chats", {"provider": "claude"})["id"]
    (fake / "delay.txt").write_text("90")
    assert api.post(f"/api/apps/{app}/chat", {"chat_id": cid, "message": "Take your time", "wait": False})["ok"]
    busy = api.get("/api/engine")
    assert busy["busy"], busy
    asked = api.post("/api/engine/stop", {}, ok=409)
    assert (asked["asks"], asked["answer_with"]) == ("in_use", "force") and "working" in asked["error"], asked
    assert api.get("/api/engine")["pid"] == first["pid"]                        # still running
    assert api.post("/api/engine/stop", {"force": True})["stopping"] is True
    end = time.monotonic() + 30
    while (procs.alive(engine) or (box.data / "studio" / "engine.json").exists()) and time.monotonic() < end:
        time.sleep(0.2)
    assert not procs.alive(engine) and not (box.data / "studio" / "engine.json").exists()


def test_provider_state_is_read_without_signing_anyone_in_or_out(box):
    """With a fake `claude` the status and the models call only its `auth status`. The Copilot state is uiagent's own
    (its own COPILOT_HOME in the data folder): not installed, nothing connected."""
    fake = box.fake_claude()
    api = box.api
    claude = api.get("/api/providers/claude/status")
    assert claude["installed"] and claude["signed_in"] and claude["account"] == "fake@example.invalid", claude
    assert "sonnet" in [m["id"] for m in api.get("/api/providers/claude/models")["models"]]
    copilot = api.get("/api/providers/copilot/status")
    assert copilot["installed"] is False and copilot["signed_in"] is False, copilot
    api.get("/api/providers/nobody/status", ok=404)
    # connecting Copilot: no flow waits; an environment token as the sign-in needs no flow; disconnect removes
    # only uiagent's own accounts (none here)
    assert api.get("/api/providers/copilot/connect")["state"] == "none"
    assert api.post("/api/providers/copilot/connect/cancel")["state"] == "none"
    assert api.post("/api/providers/copilot/connect", {"use_env": "NOT_A_TOKEN_VAR"}, ok=400)["error"]
    chosen = api.post("/api/providers/copilot/connect", {"use_env": "GH_TOKEN"})
    assert chosen["state"] == "token_env" and api.get("/api/state")["settings"]["copilot_token_env"] == "GH_TOKEN"
    gone = api.post("/api/providers/copilot/disconnect")
    assert gone["removed"] == [] and Path(gone["copilot_home"]).is_relative_to(box.dir), gone
    assert api.get("/api/state")["settings"]["copilot_token_env"] == ""
    calls = (fake / "calls.txt").read_text(encoding="utf-8").splitlines()
    assert calls and all(c == "auth status" for c in calls), calls
