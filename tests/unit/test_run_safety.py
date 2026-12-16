"""An app that writes to a device is never closed or run twice by mistake (http-api ticket 12, third round; AGENT_MANUAL
"The hidden desktop's apps", THE CONTRACT "Long operations"): `POST /api/background/close` refuses an app that a running
operation or a session call is using, or that does not answer, unless `force`; a second run of a Script that is still
running is refused, and a run request sent again with the same `request_id` gets the operation it started. Through HTTP,
on the fake app (test_studio_operations.py) and the faked hidden desktop (test_studio_background.py)."""
import threading

import pytest

from uiagent import background as B
from uiagent import sessions as S

from .test_api_contract import question
from .test_studio import call
from .test_studio_background import desks, record  # noqa: F401 - fixtures
from .test_studio_operations import held, script, start, studio, wait_state  # noqa: F401 - fixtures
from .test_studio import dirs  # noqa: F401 - fixture


@pytest.fixture
def asked(monkeypatch, record):  # noqa: F811
    """The windows asked to close; asking closes the app."""
    out = []
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: (out.append(hwnd), record.pop(hwnd // 10, None)))
    return out


def running_run_on(studio, pid):  # noqa: F811
    """A step-list run in the middle of a step, on an app whose pid is `pid` -> (base, operation id, its gate)."""
    base, handed, srv = studio
    gate = threading.Event()
    make = held(handed, gate)

    def factory(app, s):
        fake = make(app, s)
        fake.pid = pid
        return fake
    srv.backend_factory = factory
    a, sid = script(base)
    return base, start(base, a, sid)["id"], gate


def test_an_app_a_running_run_uses_is_not_closed_unless_forced(studio, asked, monkeypatch):  # noqa: F811
    base, oid, gate = running_run_on(studio, 11)
    try:
        for body in ({"pids": [11]}, {}):
            code, out = call(base, "POST", "/api/background/close", {**body, "timeout": 0})
            assert code == 409 and question(out, "in_use"), out
            assert oid in out["error"] and asked == []
        code, out = call(base, "POST", "/api/background/close", {"pids": [12], "timeout": 0})
        assert code == 200 and [a["pid"] for a in out["closed"]] == [12]
        code, out = call(base, "POST", "/api/background/close", {"pids": [11], "timeout": 0, "force": True})
        assert code == 200 and [a["pid"] for a in out["closed"]] == [11]
    finally:
        gate.set()
    wait_state(base, oid)


def test_after_the_run_ended_its_app_closes(studio, asked):  # noqa: F811
    base, oid, gate = running_run_on(studio, 11)
    gate.set()
    wait_state(base, oid)
    code, out = call(base, "POST", "/api/background/close", {"pids": [11], "timeout": 0})
    assert code == 200 and [a["pid"] for a in out["closed"]] == [11]


def test_an_app_that_does_not_answer_is_not_closed_unless_forced(studio, asked, monkeypatch):  # noqa: F811
    base, _, _ = studio
    monkeypatch.setattr(B, "_is_hung", lambda hwnd: hwnd == 110)
    code, out = call(base, "POST", "/api/background/close", {"timeout": 0})
    assert code == 409 and question(out, "in_use") and "does not answer" in out["error"] and asked == []
    code, out = call(base, "POST", "/api/background/close", {"pids": [12], "timeout": 0})
    assert code == 200 and asked == [120]


def test_an_app_whose_session_call_is_running_or_gave_up_is_not_closed(studio, asked, monkeypatch):  # noqa: F811
    base, _, _ = studio
    gate = threading.Event()
    monkeypatch.setattr(S, "record", lambda name: {"name": name, "pid": 1, "running": True, "app_pid": 11,
                                                   "desktop": "uiagent"})

    def slow(name, tool, args, background=False, caller=None, timeout=None):
        if not gate.wait(timeout or 10):
            raise TimeoutError
        return {"content": [{"type": "text", "text": "{}"}]}
    monkeypatch.setattr(S, "call", slow)
    t = threading.Thread(target=call, args=(base, "POST", "/api/sessions/fl/call/ui_act", {"args": {}, "timeout": 30}))
    t.start()
    try:
        for _ in range(100):
            code, out = call(base, "POST", "/api/background/close", {"pids": [11], "timeout": 0})
            if code == 409:
                break
        assert code == 409 and "session fl" in out["error"] and asked == []
    finally:
        gate.set()
        t.join()
    code, out = call(base, "POST", "/api/sessions/fl/call/ui_act", {"args": {}, "timeout": 0.1})
    assert code == 200                                       # it answered: the app is free again
    gate.clear()
    code, out = call(base, "POST", "/api/sessions/fl/call/ui_act", {"args": {}, "timeout": 0.1})
    assert code == 504                                       # gave up: the app may still be working on it
    code, out = call(base, "POST", "/api/background/close", {"pids": [11], "timeout": 0})
    assert code == 409 and "session fl" in out["error"] and asked == []
    gate.set()


def test_a_second_run_of_a_script_that_still_runs_is_refused(studio):  # noqa: F811
    base, handed, srv = studio
    gate = threading.Event()
    srv.backend_factory = held(handed, gate)
    a, sid = script(base)
    first = start(base, a, sid)["id"]
    try:
        code, out = call(base, "POST", f"/api/apps/{a['id']}/scripts/{sid}/run", {"values": {"name": "Beta"}, "wait": False})
        assert code == 400 and out["operation"] == first and "running" in out["error"] and len(handed) == 1
    finally:
        gate.set()
    wait_state(base, first)
    assert start(base, a, sid)["id"] != first                 # once it ended, it runs again


def test_a_run_request_sent_again_with_its_request_id_gets_the_same_run(studio):  # noqa: F811
    base, handed, srv = studio
    gate = threading.Event()
    srv.backend_factory = held(handed, gate)
    a, sid = script(base)
    first = start(base, a, sid, {"request_id": "r-1"})["id"]
    try:
        again = start(base, a, sid, {"request_id": "r-1"})
        assert again["id"] == first and again["operation"]["state"] == "running" and len(handed) == 1
    finally:
        gate.set()
    wait_state(base, first)
    again = start(base, a, sid, {"request_id": "r-1"})
    assert again["id"] == first and again["operation"]["state"] == "done" and len(handed) == 1
    assert start(base, a, sid, {"request_id": "r-2"})["id"] != first and len(handed) == 2
