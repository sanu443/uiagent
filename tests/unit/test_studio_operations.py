"""Long operations (http-api ticket 06, docs/api.md "Long operations"): a run started with an id that returns at once,
its events read from any point and again after a disconnect, cancel, a final state. Through HTTP, on the fake app."""
import http.client
import json
import threading
import time
from urllib.parse import urlparse

from .scriptapp import finish, projects
from .test_studio import call, dirs  # noqa: F401 - fixture
from .test_studio_scripts import CREATE, WIZ, events, new_app, results

import pytest


@pytest.fixture
def studio(dirs):  # noqa: F811
    """Studio on a free port with the fake app; yields (base url, the fake apps handed out, the server)."""
    from http.server import ThreadingHTTPServer
    from uiagent.studio.server import Handler
    from .scriptapp import make_app
    handed = []

    def factory(app, script):
        handed.append(make_app())
        return handed[-1]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.backend_factory = factory
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", handed, httpd
    httpd.shutdown()


def frames(stream: str) -> list:
    """(id, event) of each frame of a text/event-stream."""
    out = []
    for chunk in stream.split("\n\n"):
        lines = chunk.splitlines()
        data = next((ln[6:] for ln in lines if ln.startswith("data: ")), None)
        if data is not None:
            n = next((ln[4:] for ln in lines if ln.startswith("id: ")), None)
            out.append((int(n) if n else None, json.loads(data)))
    return out


def wait_state(base, oid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        code, op = call(base, "GET", f"/api/operations/{oid}")
        assert code == 200
        if op["state"] != "running":
            return op
        time.sleep(0.05)
    raise AssertionError(f"operation {oid} still running")


def held(handed, gate: threading.Event):
    """Make the next fake app's Finish wait for `gate`: a run in the middle of a step."""
    def factory(app, script):
        from .scriptapp import make_app
        fake = make_app()
        fake.rules[("New Project", "Finish")] = lambda *a: (gate.wait(10), finish(*a))
        handed.append(fake)
        return fake
    return factory


def start(base, a, sid, body=None):
    code, r = call(base, "POST", f"/api/apps/{a['id']}/scripts/{sid}/run", {"values": {"name": "Alpha"}, "wait": False,
                                                                           **(body or {})})
    assert code == 200, r
    return r


def script(base):
    a = new_app(base)
    return a, call(base, "POST", f"/api/apps/{a['id']}/scripts", {"script": CREATE})[1]["id"]


def test_a_run_started_without_waiting_returns_its_id_and_is_read_by_it(studio):
    base, handed, srv = studio
    a, sid = script(base)
    r = start(base, a, sid)
    assert r["id"] and r["operation"]["kind"] == "run"
    op = wait_state(base, r["id"])
    assert op["state"] == "done" and op["result"]["ok"] is True and op["result"]["run"]
    code, stream = call(base, "GET", f"/api/operations/{r['id']}/events")
    got = frames(stream)
    assert [n for n, _ in got] == list(range(1, len(got) + 1))
    assert [e["type"] for _, e in got][0] == "start" and got[-1][1]["type"] == "done"
    assert results([e for _, e in got])[-1]["ok"] is True
    assert projects(handed[0]) == ["Alpha"]


def test_events_are_read_from_any_point_by_after_or_last_event_id(studio):
    base, _, srv = studio
    a, sid = script(base)
    oid = start(base, a, sid)["id"]
    wait_state(base, oid)
    every = frames(call(base, "GET", f"/api/operations/{oid}/events")[1])
    assert frames(call(base, "GET", f"/api/operations/{oid}/events?after=3")[1]) == every[3:]
    assert frames(call(base, "GET", f"/api/operations/{oid}/events", headers={"Last-Event-ID": "5"})[1]) == every[5:]
    assert frames(call(base, "GET", f"/api/operations/{oid}/events?after={len(every)}")[1]) == []


def test_a_run_survives_its_reader_going_away_and_is_picked_up_by_id(studio):
    base, handed, srv = studio
    gate = threading.Event()
    srv.backend_factory = held(handed, gate)
    a, sid = script(base)
    u = urlparse(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.request("POST", f"/api/apps/{a['id']}/scripts/{sid}/run", json.dumps({"values": {"name": "Alpha"}}),
                 {"Content-Type": "application/json", "X-Studio": "1"})
    resp = conn.getresponse()
    assert resp.status == 200 and resp.headers["X-Operation"]
    oid = resp.headers["X-Operation"]
    first = resp.fp.readline()                      # the stream has begun: now the reader goes away
    assert first.startswith(b"id: ")
    conn.close()
    time.sleep(0.3)
    gate.set()
    op = wait_state(base, oid)
    assert op["state"] == "done" and op["result"]["ok"] is True
    assert projects(handed[0]) == ["Alpha"]
    code, run = call(base, "GET", f"/api/apps/{a['id']}/scripts/{sid}/runs/{op['result']['run']}")
    assert run["ok"] is True and "error" not in run


def test_only_cancel_stops_a_run_and_its_state_says_so(studio):
    base, handed, srv = studio
    gate = threading.Event()
    srv.backend_factory = held(handed, gate)
    a, sid = script(base)
    oid = start(base, a, sid)["id"]
    time.sleep(0.3)
    code, r = call(base, "POST", f"/api/operations/{oid}/cancel", {})
    assert code == 200 and r["cancelled"] is True
    gate.set()
    op = wait_state(base, oid)
    assert op["state"] == "cancelled"
    evs = [e for _, e in frames(call(base, "GET", f"/api/operations/{oid}/events")[1])]
    assert evs[-1]["type"] == "done" and evs[-1]["ok"] is False
    assert not [e for e in evs if e["type"] == "step" and e["text"].startswith("Wait for New Project to close")]
    run = call(base, "GET", f"/api/apps/{a['id']}/scripts/{sid}/runs/{op['result']['run']}")[1]
    assert run["error"] == "cancelled"
    assert call(base, "POST", f"/api/operations/{oid}/cancel", {})[1]["cancelled"] is False


def test_operations_are_listed_and_an_unknown_one_is_404(studio):
    base, _, srv = studio
    a, sid = script(base)
    oid = start(base, a, sid)["id"]
    wait_state(base, oid)
    code, r = call(base, "GET", "/api/operations")
    assert code == 200 and oid in [o["id"] for o in r["operations"]]
    assert call(base, "GET", "/api/operations/nope")[0] == 404
    assert call(base, "GET", "/api/operations/nope/events")[0] == 404


def test_the_default_run_request_still_streams_the_run(studio):
    base, _, srv = studio
    a, sid = script(base)
    code, stream = call(base, "POST", f"/api/apps/{a['id']}/scripts/{sid}/run", {"values": {"name": "Alpha"}})
    assert code == 200
    evs = events(stream)
    assert evs[-1]["type"] == "done" and evs[-1]["ok"] is True


# ------------------------------------------------------------------------------- a Script file run by the engine

BROKEN = {**CREATE, "steps": [CREATE["steps"][0], CREATE["steps"][1],
                              {"do": "click", "target": f'{WIZ} >> button "No such button"'},
                              *CREATE["steps"][2:]]}
PY = ("from uiagent.script import step\n"
      "with step('first'):\n    print('hello')\n"
      "with step('second'):\n    raise ValueError('broken here')\n"
      "with step('third'):\n    print('never')\n")


def file_run(base, body):
    code, r = call(base, "POST", "/api/runs", {"wait": False, **body})
    assert code == 200, r
    return wait_state(base, r["id"], 60), [e for _, e in frames(call(base, "GET", f"/api/operations/{r['id']}/events")[1])]


def test_a_broken_python_file_fails_at_the_broken_step(studio, tmp_path):
    base, _, _ = studio
    (tmp_path / "s.py").write_text(PY, encoding="utf-8")
    op, evs = file_run(base, {"command": "run-py", "target": "s.py", "cwd": str(tmp_path)})
    assert op["state"] == "done" and op["result"]["ok"] is False and op["result"]["code"] != 0
    steps = [(e["name"], e["ok"]) for e in evs if e["type"] == "step"]
    assert steps == [("first", True), ("second", False)]
    assert "hello" in [e["text"] for e in evs if e["type"] == "line"]
    assert evs[-1]["type"] == "exit" and evs[-1]["code"] == op["result"]["code"]


def test_test_of_a_broken_step_list_fails_at_that_step_with_its_log_and_report(studio, tmp_path, monkeypatch):
    base, _, _ = studio
    monkeypatch.setenv("UIAGENT_SCRIPT_BACKEND", "tests.unit.scriptapp:backend")
    (tmp_path / "broken.json").write_text(json.dumps(BROKEN), encoding="utf-8")
    op, evs = file_run(base, {"command": "test", "target": "broken.json", "cwd": str(tmp_path),
                              "log": str(tmp_path / "logs"), "params": {"name": "Alpha"}})
    r = op["result"]
    assert op["state"] == "done" and r["ok"] is False and r["code"] == 1
    steps = [e for e in evs if e["type"] == "step"]
    assert [s["ok"] for s in steps] == [True, True, False] and "No such button" in steps[-1]["name"]
    assert r["log"].startswith(str(tmp_path / "logs")) and "No such button" in r["report"]


def test_test_of_a_good_step_list_passes(studio, tmp_path, monkeypatch):
    base, _, _ = studio
    monkeypatch.setenv("UIAGENT_SCRIPT_BACKEND", "tests.unit.scriptapp:backend")
    (tmp_path / "good.json").write_text(json.dumps(CREATE), encoding="utf-8")
    op, evs = file_run(base, {"command": "test", "target": "good.json", "cwd": str(tmp_path),
                              "log": str(tmp_path / "logs")})
    assert op["result"]["ok"] is True and "report" not in op["result"]
    assert all(e["ok"] for e in evs if e["type"] == "step") and len([e for e in evs if e["type"] == "step"]) == 6


def test_a_file_run_is_cancelled_and_its_process_ends(studio, tmp_path):
    base, _, _ = studio
    (tmp_path / "slow.py").write_text("import os, time\nprint('pid', os.getpid(), flush=True)\ntime.sleep(60)\n",
                                      encoding="utf-8")
    code, r = call(base, "POST", "/api/runs", {"command": "run-py", "target": "slow.py", "cwd": str(tmp_path),
                                               "wait": False})
    end = time.time() + 20
    pid = None
    while pid is None and time.time() < end:
        evs = [e for _, e in frames_now(base, r["id"])]
        pid = next((int(e["text"].split()[1]) for e in evs if e["type"] == "line" and e["text"].startswith("pid ")), None)
        time.sleep(0.1)
    assert pid
    assert call(base, "POST", f"/api/operations/{r['id']}/cancel", {})[1]["cancelled"] is True
    op = wait_state(base, r["id"])
    assert op["state"] == "cancelled"
    from uiagent import background as B
    assert B.running_since(pid) is None


def frames_now(base, oid):
    """The events so far of a running operation, without waiting for its end."""
    u = urlparse(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
    conn.request("GET", f"/api/operations/{oid}")
    n = json.loads(conn.getresponse().read())["events"]
    conn.close()
    if not n:
        return []
    out, conn = [], http.client.HTTPConnection(u.hostname, u.port, timeout=5)
    conn.request("GET", f"/api/operations/{oid}/events")
    resp = conn.getresponse()
    while len(out) < n:
        chunk = b""
        while not chunk.endswith(b"\n\n"):
            chunk += resp.fp.readline()
        out += frames(chunk.decode())
    conn.close()
    return out


def test_file_run_refusals(studio, tmp_path):
    base, _, _ = studio
    assert call(base, "POST", "/api/runs", {"command": "rm", "target": "x"})[0] == 400
    assert call(base, "POST", "/api/runs", {"command": "run-py", "target": "missing.py", "cwd": str(tmp_path)})[0] == 404
    assert call(base, "POST", "/api/runs", {"command": "test", "target": "noapp/noscript", "cwd": str(tmp_path)})[0] == 404


def test_a_background_file_run_asks_when_the_app_is_open_on_the_users_desktop(studio, tmp_path, monkeypatch):
    from uiagent import background as B
    from .test_api_contract import question
    base, _, _ = studio
    monkeypatch.setattr(B, "open_on", lambda app: {B.USER_DESKTOP: {"process": "fake.exe", "pid": 42}})
    (tmp_path / "good.json").write_text(json.dumps(CREATE), encoding="utf-8")
    body = {"command": "test", "target": "good.json", "cwd": str(tmp_path), "background": True}
    code, r = call(base, "POST", "/api/runs", body)
    assert code == 409 and r["already_open"] is True and r["answer_with"] == "new_instance"
    question(r, "already_open")
    from uiagent.studio.runfiles import command_line
    assert command_line("test", "good.json", {**body, "new_instance": True})[-2:] == ["--background", "--new-instance"]


# ------------------------------------------------------------------------------- a chat turn is one too

@pytest.fixture
def chats(dirs):  # noqa: F811
    from .fakeprovider import FakeProvider
    from .test_studio_chats import Studio
    s = Studio(FakeProvider())
    yield s
    s.httpd.shutdown()


def test_a_chat_turn_is_an_operation_read_and_cancelled_by_its_id(chats):
    a = chats("POST", "/api/apps", {"name": "Fake"})[1]["id"]
    cid = chats("POST", f"/api/apps/{a}/chats", {"provider": "claude"})[1]["id"]
    working, stopped = threading.Event(), threading.Event()
    chats.fake.turns.append([{"type": "text", "text": "Working"}, working.set, lambda: stopped.wait(10),
                             {"type": "text", "text": " and done"}])
    code, r = chats("POST", f"/api/apps/{a}/chat", {"chat_id": cid, "message": "do it", "wait": False})
    assert code == 200 and r["chat"] == cid and r["id"]
    assert working.wait(10)
    op = chats("GET", f"/api/operations/{r['id']}")[1]
    assert op["kind"] == "turn" and op["state"] == "running" and op["app"] == a
    assert chats("POST", f"/api/operations/{r['id']}/cancel", {})[1]["cancelled"] is True
    stopped.set()
    op = wait_state(chats.base, r["id"])
    assert op["state"] == "cancelled" and op["result"]["ended"] == "cancelled"
    got = frames(chats("GET", f"/api/operations/{r['id']}/events")[1])
    assert got[-1][1]["type"] == "done" and got[-1][1]["ended"] == "cancelled"
    assert frames(chats("GET", f"/api/apps/{a}/chat/events?chat={cid}&after=1")[1]) == got[1:]
