"""The engine's routes for the apps on the hidden desktop (`/api/background`, studio/background.py) and a run log's report
(`POST /api/report`), through HTTP. The desktops are faked as in test_background.py (`FakeDesktops`, `record`)."""
import json

import pytest

from uiagent import background as B
from uiagent import runlog as L

from .test_background import FakeDesktops
from .test_studio import call, dirs, server  # noqa: F401  (fixtures)


@pytest.fixture
def desks(monkeypatch):
    return FakeDesktops(monkeypatch)


@pytest.fixture
def record(monkeypatch, tmp_path, desks):
    """pids 11 (notepad++.exe) and 12 (eclipse.exe) recorded as started on the hidden desktop `uiagent`."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    alive = {11: 100, 12: 200}
    monkeypatch.setattr(B, "running_since", alive.get)
    d = tmp_path / "uiagent" / "background" / "uiagent"
    d.mkdir(parents=True)
    (d / "run.json").write_text('[{"pid": 11, "since": 100, "process": "notepad++.exe"},'
                                ' {"pid": 12, "since": 200, "process": "eclipse.exe"}]', encoding="utf-8")
    for pid in (11, 12, 99):
        desks.add("uiagent", pid=pid)
    return alive


def test_the_list_is_what_uiagent_started_there(server, record):
    status, out = call(server, "GET", "/api/background")
    assert status == 200 and out["desktop"] == "uiagent"
    assert [(a["pid"], a["process"], a["windows"]) for a in out["apps"]] == [
        (11, "notepad++.exe", ["notes.txt - Notepad++"]), (12, "eclipse.exe", ["notes.txt - Notepad++"])]


def test_close_closes_only_those_and_says_what_is_left(server, record, monkeypatch):
    asked = []
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: (asked.append(hwnd), record.pop(hwnd // 10)))
    status, out = call(server, "POST", "/api/background/close", {"pids": [12]})
    assert status == 200 and asked == [120]
    assert [a["pid"] for a in out["closed"]] == [12] and out["open"] == []
    assert [a["pid"] for a in call(server, "GET", "/api/background")[1]["apps"]] == [11]


def test_an_app_that_does_not_close_stays_open_unless_forced(server, record, monkeypatch):
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: None)          # it asks "Save?" and stays
    monkeypatch.setattr(B, "kill", record.pop)
    status, out = call(server, "POST", "/api/background/close", {"pids": [11], "timeout": 0})
    assert status == 200 and out["closed"] == [] and [a["pid"] for a in out["open"]] == [11]
    status, out = call(server, "POST", "/api/background/close", {"timeout": 0, "force": True})
    assert status == 200 and sorted(a["pid"] for a in out["closed"]) == [11, 12] and out["open"] == []


def test_a_process_uiagent_did_not_start_is_404_and_nothing_closes(server, record, monkeypatch):
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: pytest.fail("nothing may be asked to close"))
    status, out = call(server, "POST", "/api/background/close", {"pids": [11, 99]})
    assert status == 404 and "99" in out["error"]
    status, out = call(server, "POST", "/api/background/close", {"pids": ["eleven"]})
    assert status == 400


def test_an_engine_on_the_users_desktop_closes_them_from_the_hidden_one(server, record, desks, monkeypatch, tmp_path):
    """Window messages don't cross desktops: the engine runs `background close --json` there and gives its answer."""
    desks.here = "Default"
    started = []

    class Done:
        pid = 5

        def poll(self):
            return 0

    def detach(args, desktop=None, log=None, cwd=None, env=None):
        started.append((list(args), desktop))
        with open(log, "w", encoding="utf-8") as f:
            f.write(json.dumps({"closed": [{"pid": 11, "process": "notepad++.exe", "windows": []}], "open": []}))
        return Done()
    monkeypatch.setattr(B, "detach", detach)
    status, out = call(server, "POST", "/api/background/close", {"pids": [11], "force": True, "timeout": 5})
    assert status == 200 and out == {"closed": [{"pid": 11, "process": "notepad++.exe", "windows": []}], "open": []}
    assert started == [(["background", "close", "--json", "--timeout", "5", "--force", "11"], None)]


def test_nothing_started_is_an_empty_list_and_close_does_nothing(server, monkeypatch, tmp_path, desks):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert call(server, "GET", "/api/background") == (200, {"desktop": "uiagent", "apps": []})
    assert call(server, "POST", "/api/background/close", {}) == (200, {"closed": [], "open": []})


# ------------------------------------------------------------------ a run log's report

def test_the_report_of_a_log_is_the_commands(server, tmp_path):
    log = L.RunLog(tmp_path / "logs" / "r.jsonl", L.Sanitizer(()), "test")
    log.event("script.start", total=1, title="t")
    log.event("script.step", index=0, text="Click Start", ok=False, expected='button "Start" exists',
              found="target not found: button 'Start'")
    status, out = call(server, "POST", "/api/report", {"log": str(tmp_path / "logs"), "goal": "Start it"})
    assert status == 200 and out["log"] == str(log.path)
    assert "- Failed stage: GUI step 1 of 1: Click Start" in out["report"] and "- Test goal: Start it" in out["report"]
    assert out["self_check"] == []
    status, out = call(server, "POST", "/api/report", {"log": str(tmp_path / "nothing-here")})
    assert status == 400 and "nothing-here" in out["error"]
