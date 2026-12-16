"""Sessions and tool calls through the engine (uiagent/studio/sessions.py, AGENT_MANUAL "Sessions"): the routes relay to
the session processes of uiagent/sessions.py over their pipes. As in test_command_call.py, a session's process is a
thread of this test with a fake Session in it, on a real pipe, and "the apps" are real processes."""
import json
import threading
import time

import pytest

from uiagent import background as B
from uiagent import sessions as S

from .commandline import Cli
from .test_api_contract import question
from .test_command_call import FakeSession, pc, until  # noqa: F401 - fixtures
from .test_studio import call, dirs, server  # noqa: F401 - fixtures


def attach(server, name="default", **body):  # noqa: F811
    return call(server, "POST", f"/api/sessions/{name}/attach", body)


def tool(server, name, t, args=None, **body):  # noqa: F811
    return call(server, "POST", f"/api/sessions/{name}/call/{t}", {"args": args or {}, **body})


def test_a_session_keeps_its_app_and_refs_between_calls(server, pc):  # noqa: F811
    code, out = attach(server, args={"window": "One"})
    assert code == 200 and out["ok"] and out["result"]["window"] == "One"
    assert out["session"]["name"] == "default" and out["session"]["running"] is True
    code, out = tool(server, "default", "ui_snapshot")
    assert code == 200 and '[e1] button "OK of One"' in out["result"]
    code, out = tool(server, "default", "ui_act", {"action": "click", "target": "e1"})
    assert code == 200 and out["ok"] and out["result"]["target"] == "OK of One"


def test_two_sessions_on_two_apps_keep_their_own_app_and_refs(server, pc):  # noqa: F811
    attach(server, args={"window": "One"})
    attach(server, "second", args={"window": "Two"})
    tool(server, "default", "ui_snapshot")
    assert tool(server, "second", "ui_act", {"action": "click", "target": "e1"})[1]["ok"] is False    # no snapshot there yet
    tool(server, "second", "ui_snapshot")
    for name, title in (("default", "One"), ("second", "Two")):
        assert tool(server, name, "ui_act", {"action": "click", "target": "e1"})[1]["result"]["target"] == f"OK of {title}"
    code, out = call(server, "GET", "/api/sessions")
    assert code == 200 and {(s["name"], s["window"]) for s in out["sessions"]} == {("default", "One"), ("second", "Two")}
    assert call(server, "GET", "/api/sessions/second")[1]["app_pid"] == pc.apps["Two"].pid


def test_closing_a_session_leaves_its_app_open_and_the_other_session(server, pc):  # noqa: F811
    attach(server, args={"window": "One"})
    attach(server, "second", args={"window": "Two"})
    code, out = call(server, "DELETE", "/api/sessions/second")
    assert code == 200 and out == {"closed": "second", "app_open": True} and pc.apps["Two"].poll() is None
    assert [s["name"] for s in call(server, "GET", "/api/sessions")[1]["sessions"]] == ["default"]
    assert tool(server, "default", "ui_snapshot")[0] == 200
    code, out = tool(server, "second", "ui_snapshot")
    assert code == 404 and "no session 'second'" in out["error"]


@pytest.mark.parametrize("method, path", [("GET", "/api/sessions/nobody"), ("DELETE", "/api/sessions/nobody"),
                                          ("POST", "/api/sessions/nobody/kill"), ("POST", "/api/sessions/nobody/call/ui_snapshot"),
                                          ("POST", "/api/sessions/default/call/ui_fly")])
def test_an_unknown_session_or_tool_is_404(server, pc, method, path):  # noqa: F811
    code, out = call(server, method, path, {})
    assert code == 404 and out["error"]


def test_a_failed_attach_leaves_no_session_and_says_why(server, pc):  # noqa: F811
    code, out = attach(server, args={"window": "None"})
    assert code == 200 and out["ok"] is False and "no window matches" in out["error"]
    until(lambda: not pc.threads[0].is_alive())
    assert call(server, "GET", "/api/sessions")[1]["sessions"] == []


def test_a_closed_app_ends_the_session_and_a_call_says_so(server, pc):  # noqa: F811
    attach(server, args={"window": "One"})
    pc.apps["One"].kill()
    pc.apps["One"].wait()
    code, out = tool(server, "default", "ui_snapshot")
    assert code == 200 and out["ok"] is False and "closed" in out["ended"]
    until(lambda: not pc.threads[0].is_alive())
    code, out = tool(server, "default", "ui_snapshot")
    assert code == 200 and out["ok"] is False and "closed" in out["ended"]
    [s] = call(server, "GET", "/api/sessions")[1]["sessions"]
    assert s["running"] is False and "closed" in s["ended"]


def test_a_call_that_hangs_times_out_then_the_session_is_killed_and_nothing_else_waits(server, pc, monkeypatch):  # noqa: F811
    attach(server, args={"window": "One"})
    attach(server, "second", args={"window": "Two"})
    release = threading.Event()
    pc.hosts[0].snapshot = lambda root=None, **kw: release.wait(30) and "late"     # UIA that does not answer
    killed = []
    monkeypatch.setattr(B, "kill", lambda pid: killed.append(pid) or release.set())  # (its process is this test)
    began = time.monotonic()
    code, out = tool(server, "default", "ui_snapshot", timeout=0.5)
    assert code == 504 and out["timed_out"] is True and out["session"] == "default" and "/kill" in out["error"]
    assert time.monotonic() - began < 5
    assert call(server, "GET", "/api/engine")[1]["busy"] == []                     # the request gave up: no work left
    assert tool(server, "second", "ui_snapshot")[1]["ok"]                           # the other session answers
    assert call(server, "GET", "/api/state")[0] == 200                              # and the engine
    code, out = call(server, "POST", "/api/sessions/default/kill")
    assert code == 200 and out == {"killed": "default", "was_running": True} and killed == [S.record("default")["pid"]]
    s = call(server, "GET", "/api/sessions/default")[1]
    assert s["running"] is False and s["ended"] == "killed"
    code, out = tool(server, "default", "ui_snapshot")
    assert code == 200 and out["ok"] is False and out["ended"] == "killed"
    assert pc.apps["One"].poll() is None                                            # the app stays open


def test_a_long_call_counts_as_work_of_the_engine(server, pc):  # noqa: F811
    attach(server, args={"window": "One"})
    seen = []
    pc.hosts[0].snapshot = lambda root=None, **kw: seen.append(call(server, "GET", "/api/engine")[1]["busy"]) or "ok"
    assert tool(server, "default", "ui_snapshot")[1]["result"] == "ok"
    assert seen == [["session default: ui_snapshot"]]


def test_launching_an_app_open_on_the_users_desktop_is_the_already_open_question(server, pc, monkeypatch):  # noqa: F811
    open_one = {"desktop": "Other", "hwnd": 1, "pid": 77, "process": "npp.exe", "title": "x", "visible": True, "enabled": True}
    monkeypatch.setattr(B, "name", B.here)                  # the fake process is "on the hidden desktop"
    monkeypatch.setattr(B, "track", lambda: None)
    monkeypatch.setattr(B, "windows", lambda: [open_one])
    args = {"launch": r'"C:\Program Files\npp.exe" -x', "window": "One"}
    code, out = attach(server, args=args, background=True)
    question(out, "already_open")
    assert code == 409 and "pid 77" in out["error"] and pc.hosts[0].calls == []
    code, out = attach(server, args={**args, "new_instance": True}, background=True)
    assert code == 200 and out["ok"] and pc.hosts[-1].calls == [("launch", args["launch"])]


def test_a_session_starts_on_the_users_desktop_or_the_hidden_one(server, pc, monkeypatch):  # noqa: F811
    monkeypatch.setenv("UIAGENT_DESKTOP", "hidden-test")
    attach(server, args={"window": "One"})
    attach(server, "bg", args={"window": "Two"}, background=True)
    assert pc.desktops == ["Default", "hidden-test"]


def test_the_policy_stays_no_input_unless_asked_and_the_cap_holds(server, pc, monkeypatch):  # noqa: F811
    code, out = attach(server, args={"window": "One"})
    assert pc.hosts[0].policy == "no-input"
    code, out = attach(server, "kb", args={"window": "Two"}, policy="keyboard")
    assert code == 200 and out["ok"] and pc.hosts[1].policy == "keyboard"
    code, out = tool(server, "default", "ui_policy", {"policy": "mouse"}, cap="keyboard")      # the client's cap
    assert out["ok"] is False and "UIAGENT_MAX_POLICY" in out["error"] and pc.hosts[0].policy == "no-input"
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "no-input")                                       # the engine's cap
    code, out = tool(server, "default", "ui_policy", {"policy": "keyboard"}, cap="mouse")
    assert out["ok"] is False and "UIAGENT_MAX_POLICY=no-input" in out["error"]


def test_relative_paths_are_the_clients_folder(server, pc, tmp_path):  # noqa: F811
    attach(server, args={"window": "One"})
    (tmp_path / "work").mkdir()
    out = tool(server, "default", "ui_batch", {"steps": []}, cwd=str(tmp_path / "work"))[1]
    assert out["result"]["cwd"] == str(tmp_path / "work")
    code, out = tool(server, "default", "ui_batch", {"steps": []}, cwd="work")
    assert code == 400 and "absolute" in out["error"]


def test_a_screenshot_comes_as_base64(server, pc):  # noqa: F811
    import base64
    attach(server, args={"window": "One"})
    out = tool(server, "default", "ui_screenshot")[1]
    assert out["result"]["mime_type"] == "image/png" and base64.b64decode(out["result"]["image"]) == b"\x89PNG fake"


def test_sessions_of_the_command_line_and_of_the_api_are_the_same(server, pc, capsys):  # noqa: F811
    cli = Cli(None, capsys)
    assert cli("call", "ui_attach", "--window", "One", "--session", "fromcli")[0] == 0
    attach(server, "fromapi", args={"window": "Two"})
    tool(server, "fromcli", "ui_snapshot")
    assert {s["name"] for s in call(server, "GET", "/api/sessions")[1]["sessions"]} == {"fromcli", "fromapi"}
    _, data = cli.json("call", "ui_act", "--action", "click", "--target", "e1", "--session", "fromcli")
    assert data["result"]["target"] == "OK of One"                  # the refs the API's snapshot gave out
    assert "OK of Two" in cli("call", "ui_snapshot", "--session", "fromapi")[1]
    assert {s["name"] for s in cli.json("session", "list")[1]["sessions"]} == {"fromcli", "fromapi"}


def test_a_registered_app_is_started_in_a_session(server, pc, monkeypatch, tmp_path):  # noqa: F811
    d = tmp_path / "ws" / "apps" / "npp"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"id": "npp", "window": "One", "exe": "npp.exe"}), encoding="utf-8")
    monkeypatch.setenv("UIAGENT_WORKSPACE", str(tmp_path / "ws"))
    w = {"desktop": B.USER_DESKTOP, "hwnd": 1, "pid": pc.apps["One"].pid, "process": "npp.exe", "title": "One", "visible": True}
    monkeypatch.setattr(B, "windows", lambda: [w])           # it runs on the session's desktop: attached, nothing starts
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp", "explore": False}})
    assert code == 200 and out["ok"] and out["result"]["started"] is False and out["session"]["running"]
    assert tool(server, "s", "ui_snapshot")[1]["ok"]


def registered(tmp_path, monkeypatch, profile=None, window="Three"):
    """A workspace app "npp" with no App Model (and `profile` as its profile.json); its window `window`."""
    d = tmp_path / "ws" / "apps" / "npp"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"id": "npp", "name": "Npp", "window": window, "exe": r"C:\npp\npp.exe"}),
                                encoding="utf-8")
    if profile is not None:
        (d / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    monkeypatch.setenv("UIAGENT_WORKSPACE", str(tmp_path / "ws"))
    return d


@pytest.fixture
def starts(monkeypatch):
    """What ui_start was asked to start: [(app id, new_instance)]; nothing really starts."""
    from uiagent import registered as RG
    seen = []

    def start(session, app, new_instance=False):
        seen.append((app["id"], new_instance))
        return {"pid": 1, "process": "npp.exe", "window": app["window"], "started": True}
    monkeypatch.setattr(RG, "start", start)
    return seen


def test_start_asks_explore_first_before_anything_starts(server, pc, monkeypatch, tmp_path, starts):  # noqa: F811
    """The incident of ticket 11: a `start` with no answer started the app. Now it is the question, as at the commands."""
    registered(tmp_path, monkeypatch, {"new_instance": ["${app_exe}", "-settingsDir=${own_settings}"]})
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp"}, "background": True})
    question(out, "explore_first")
    assert code == 409 and "no App Model" in out["error"] and starts == [] and pc.hosts == []
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp"}, "explore": False})
    assert code == 200 and out["ok"], out                      # the answer at the top level works as well as in args
    from uiagent.explore import first as EF
    assert EF.answer("npp") == "no"                             # remembered, as POST .../explore-first would


def test_start_uses_the_apps_own_settings_and_never_the_users_unasked(server, pc, monkeypatch, tmp_path, starts):  # noqa: F811
    registered(tmp_path, monkeypatch, {"new_instance": ["${app_exe}", "-settingsDir=${own_settings}"]})
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp", "explore": False}})
    assert code == 200 and starts == [("npp", True)]           # not running: the profile's own-settings command line


def test_start_without_settings_of_its_own_is_a_question(server, pc, monkeypatch, tmp_path, starts):  # noqa: F811
    registered(tmp_path, monkeypatch, {"new_instance": ["${app_exe}", "/x"], "shares_user_settings": True})
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp", "explore": False}})
    question(out, "no_playground")
    assert code == 409 and "own settings" in out["error"] and starts == []
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp", "explore": False}, "confirm_real": True})
    assert code == 200 and starts == [("npp", False)]          # the user's yes: started as it is


def test_start_attaches_to_the_app_running_on_its_desktop_without_asking_about_settings(server, pc, monkeypatch,  # noqa: F811
                                                                                       tmp_path, starts):
    registered(tmp_path, monkeypatch, window="One")
    w = {"desktop": B.USER_DESKTOP, "hwnd": 1, "pid": 5, "process": "npp.exe", "title": "One", "visible": True}
    monkeypatch.setattr(B, "windows", lambda: [w])
    code, out = call(server, "POST", "/api/sessions/s/start", {"args": {"app": "npp", "explore": False}})
    assert code == 200 and starts == [("npp", False)]
