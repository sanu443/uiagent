"""Reads and the tree through the engine (uiagent/studio/reads.py, AGENT_MANUAL "Reads and the tree"): the routes answer
from warm session processes (uiagent/sessions.py), never from a process per read. As in test_studio_sessions.py, a
session's process is a thread of this test on a real pipe; here it holds a real `Session` over a fake UI Automation
(fakeuia.py), so a route's JSON can be compared with what the matching command prints. "The app" is a real process."""
import json
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from uiagent import __main__ as M
from uiagent import background as B
from uiagent import sessions as S
from uiagent.mcp_server import Server
from uiagent.session import Session

from .fakeuia import Element as E
from .fakeuia import broken, install
from .test_command_call import until
from .test_studio import call, dirs, server  # noqa: F401 - fixtures

SECRET = "hunter2 & co"


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """One app ("Main", a real process) on a fake UI Automation; sessions start as threads of this test."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("UIAGENT_LOG", "off")
    monkeypatch.setenv("UIAGENT_LEARN", "0")
    monkeypatch.delenv("UIAGENT_MAX_POLICY", raising=False)
    monkeypatch.setattr(S, "TICK", 0.05)
    monkeypatch.setattr(B, "windows", lambda: [])
    app = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    it = SimpleNamespace(app=app, pid=app.pid, starts=[], threads=[], hidden=[])

    def elements():
        p = it.pid
        return [E("window", "Main",                    # runtime ids stay, as UIA's do: refs follow them
                  E("edit", "Name", patterns=("Value",), value="Ada", pid=p, rid=(42, 2)),
                  E("edit", "Password", patterns=("Value",), value=SECRET, password=True, pid=p, rid=(42, 3)),
                  E("button", "OK", patterns=("Invoke",), pid=p, rid=(42, 4)),
                  pid=p, rid=(42, 1))]
    it.elements = elements
    install(monkeypatch, lambda: it.elements())

    monkeypatch.setenv("UIAGENT_DESKTOP", "hidden-test")
    on = threading.local()                              # a session's thread is "on" the desktop it was started on
    here = B.here
    monkeypatch.setattr(B, "here", lambda: getattr(on, "desktop", None) or here())
    monkeypatch.setattr(B, "track", lambda: None)
    monkeypatch.setattr(B, "save", lambda: None)

    def detach(args, desktop=None, log=None, cwd=None, env=None):
        it.starts.append(desktop)
        a = args[2:]                                    # session serve NAME PIPE IDLE

        def serve():
            on.desktop = desktop
            S.serve(a[0], a[1], float(a[2]), server=Server(Session(learn=False)))
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        it.threads.append(t)
        return SimpleNamespace(pid=0, poll=lambda: None if t.is_alive() else 0)
    monkeypatch.setattr(B, "detach", detach, raising=False)
    monkeypatch.setattr(B, "kill", lambda pid: pytest.fail("a session did not end when asked"))
    yield it
    for f in S.folder().glob("*.json"):
        S.detach(f.stem)
    app.kill()
    for t in it.threads:
        t.join(5)
        assert not t.is_alive()


def command(capsys, *args):
    """What `uiagent <args>` prints, parsed."""
    capsys.readouterr()
    code = M.main(list(args))
    out = capsys.readouterr().out
    assert code == 0, out
    return json.loads(out)


def read(server, what, body=None, name=None):  # noqa: F811
    path = f"/api/sessions/{name}/read/{what}" if name else f"/api/read/{what}"
    return call(server, "POST", path, body or {})


def same_tree(a, b):
    """Two tree reads, without what differs between two reads of the same tree (when and how long)."""
    drop = ("time", "read_seconds", "type")             # type: the event name in a stream
    return {k: v for k, v in a.items() if k not in drop} == {k: v for k, v in b.items() if k not in drop}


# ------------------------------------------------------------------ in a session

def test_a_session_reads_the_tree_as_the_command_prints_it(server, pc, capsys):  # noqa: F811
    assert call(server, "POST", "/api/sessions/w/attach", {"args": {"window": "Main"}})[1]["ok"]
    code, out = read(server, "tree", name="w")
    assert code == 200 and out["ok"], out
    printed = command(capsys, "tree", "--pid", str(pc.pid))
    assert same_tree(out["result"], printed) and out["result"]["elements"] == 4
    assert SECRET not in json.dumps(out)


@pytest.mark.parametrize("what, args, flags", [
    ("windows", {}, []),
    ("snapshot", {"interactive": True}, ["--interactive"]),
    ("find", {"selector": "edit"}, ["edit"]),
    ("describe", {"selector": 'button "OK"'}, ['button "OK"']),
    ("find", {"selector": 'edit "Password"'}, ['edit "Password"']),
])
def test_each_read_in_a_session_is_the_commands_json(server, pc, capsys, what, args, flags):  # noqa: F811
    call(server, "POST", "/api/sessions/w/attach", {"args": {"window": "Main"}})
    code, out = read(server, what, {"args": args}, name="w")
    assert code == 200 and out["ok"], out
    app = [] if what == "windows" else ["--window", "Main"]
    assert out["result"] == command(capsys, what, *app, *flags, "--json")
    assert SECRET not in json.dumps(out)


# ------------------------------------------------------------------ naming the app instead of a session

def test_a_read_that_names_the_app_says_which_read_session_answered(server, pc):  # noqa: F811
    """Found by the black-box suite (http-api 07): the manual promised `session` in the answer, and there was none."""
    code, out = read(server, "find", {"window": "Main", "args": {"selector": "button"}})
    assert code == 200 and out["ok"], out
    assert out["session"]["name"].startswith("read-") and out["session"]["running"] is True, out
    listed = [x["name"] for x in call(server, "GET", "/api/sessions")[1]["sessions"]]
    assert out["session"]["name"] in listed
    assert read(server, "tree", {"window": "Main"})[1]["session"]["name"] == out["session"]["name"]   # reused


def test_reads_that_name_the_app_start_one_warm_session_and_no_process_per_read(server, pc, capsys):  # noqa: F811
    for what, args in [("tree", {}), ("snapshot", {}), ("find", {"selector": "button"}), ("tree", {}),
                       ("describe", {"selector": 'button "OK"'})] * 3:
        code, out = read(server, what, {"window": "Main", "args": args})
        assert code == 200 and out["ok"], out
    assert pc.starts == ["Default"]                     # one process, on the user's desktop
    code, out = read(server, "find", {"pid": pc.pid, "args": {"selector": "button"}})
    assert out["result"] == command(capsys, "find", "--window", "Main", "button", "--json")
    code, out = read(server, "windows", {})                 # names no app: any read session on that desktop
    assert out["ok"] and out["result"][0]["title"] == "Main" and len(pc.starts) == 1
    [rec] = [r for r in S.sessions() if r.get("app_pid")]
    assert rec["name"].startswith("read-") and rec["window"] == "Main"


def test_a_read_in_the_background_has_its_own_session_on_the_hidden_desktop(server, pc):  # noqa: F811
    read(server, "tree", {"window": "Main"})
    code, out = read(server, "tree", {"window": "Main", "background": True})
    assert code == 200 and out["ok"]
    assert pc.starts == ["Default", "hidden-test"]
    read(server, "tree", {"window": "Main", "background": True})
    assert len(pc.starts) == 2


def test_a_read_of_an_app_that_is_not_there_says_so_and_keeps_nothing(server, pc):  # noqa: F811
    code, out = read(server, "tree", {"window": "Nobody", "wait_window": 0})
    assert code == 200 and out["ok"] is False and "no window matches" in out["error"]
    until(lambda: not pc.threads[0].is_alive())
    assert S.sessions() == []
    assert read(server, "tree", {})[0] == 400                    # which app?
    assert read(server, "fly", {"window": "Main"})[0] == 404
    assert read(server, "find", {"window": "Main"})[1]["ok"] is False      # no selector


def test_a_read_session_ends_with_its_app_and_the_next_read_says_so(server, pc):  # noqa: F811
    read(server, "tree", {"window": "Main"})
    pc.app.kill()
    pc.app.wait()
    code, out = read(server, "tree", {"window": "Main", "wait_window": 0})
    assert code == 200 and out["ok"] is False and ("closed" in out.get("ended", "") or out["error"])


def test_a_read_right_after_the_app_closed_never_gets_the_closed_apps_session(server, pc, monkeypatch):  # noqa: F811
    """Found by the black-box suite (2026-12-17): a watch asked for right after the app was closed got the closed copy's
    session, which had not noticed yet, and ended at once as `closed` instead of waiting for the next copy."""
    monkeypatch.setattr(S, "TICK", 60)                  # the session notices only when asked
    body = {"window": "Main", "args": {"selector": "button"}}
    first = read(server, "find", body)[1]["session"]
    pc.app.kill()
    pc.app.wait()
    again = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        pc.pid = again.pid
        code, out = read(server, "find", body)
        assert code == 200 and out["ok"], out
        assert out["session"]["name"] != first["name"] and out["session"]["app_pid"] == again.pid
    finally:
        again.kill()


def test_windows_with_no_read_session_starts_one_for_the_desktop_and_keeps_it(server, pc):  # noqa: F811
    code, out = read(server, "windows", {"background": True})
    assert code == 200 and out["ok"] and out["result"][0]["title"] == "Main" and pc.starts == ["hidden-test"]
    assert read(server, "windows", {"background": True})[1]["ok"] and len(pc.starts) == 1
    [rec] = S.sessions()
    assert rec["running"] and "app_pid" not in rec


# ------------------------------------------------------------------ an app that doesn't answer

def test_a_read_of_an_app_that_does_not_answer_fails_with_the_documented_error(server, pc, monkeypatch):  # noqa: F811
    from uiagent import _uia
    assert read(server, "tree", {"window": "Main"})[1]["ok"]
    monkeypatch.setattr(_uia, "not_answering", lambda pid: [0x1234] if pid == pc.pid else [])
    for what, args in (("tree", {}), ("snapshot", {}), ("find", {"selector": "button"})):
        code, out = read(server, what, {"window": "Main", "args": args})
        assert code == 200 and out["ok"] is False and "does not answer" in out["error"] and "0x1234" in out["error"]
    monkeypatch.setattr(_uia, "not_answering", lambda pid: [])
    assert read(server, "tree", {"window": "Main"})[1]["ok"]       # it answers again: so does the read


# ------------------------------------------------------------------ the tree watch, a long operation

def watch(server, **body):  # noqa: F811
    code, out = call(server, "POST", "/api/read/tree/watch", {"window": "Main", "interval": 0.05, "wait": False, **body})
    assert code == 200 and out["id"], out
    return out["id"]


def evts(server, oid, after=0):  # noqa: F811
    from .test_studio_operations import frames
    code, raw = call(server, "GET", f"/api/operations/{oid}/events?after={after}")
    assert code == 200
    return frames(raw)


def test_the_watch_is_a_long_operation_with_a_tree_event_per_change(server, pc, capsys):  # noqa: F811
    from .test_studio_operations import wait_state
    oid = watch(server)
    until(lambda: call(server, "GET", f"/api/operations/{oid}")[1]["events"] >= 1)
    first = pc.elements
    pc.elements = lambda: [*first(), E("window", "Saved", pid=pc.pid, rid=(42, 9))]
    until(lambda: call(server, "GET", f"/api/operations/{oid}")[1]["events"] >= 2)
    code, out = call(server, "POST", f"/api/operations/{oid}/cancel", {})
    assert code == 200 and out["cancelled"]
    op = wait_state(server, oid)
    assert op["state"] == "cancelled" and op["kind"] == "watch"
    got = evts(server, oid)
    assert [n for n, _ in got] == list(range(1, len(got) + 1))
    trees = [e for _, e in got if e["type"] == "tree"]
    assert [[w["name"] for w in t["windows"]] for t in trees] == [["Main"], ["Main", "Saved"]]   # once per change
    pc.elements = first
    assert same_tree(trees[0], command(capsys, "tree", "--pid", str(pc.pid)))
    assert got[-1][1]["type"] == "done" and got[-1][1]["reason"] == "cancelled" and got[-1][1]["trees"] == 2
    assert evts(server, oid, after=len(got) - 1) == got[-1:]               # picked up again from any point
    assert pc.starts == ["Default"] and SECRET not in json.dumps(got)      # every read in one warm session


def test_the_watch_ends_when_the_app_closes_or_its_time_is_up(server, pc):  # noqa: F811
    from .test_studio_operations import wait_state
    oid = watch(server, seconds=0.5)
    op = wait_state(server, oid)
    assert op["state"] == "done" and op["result"]["reason"] == "time"
    oid = watch(server)
    until(lambda: call(server, "GET", f"/api/operations/{oid}")[1]["events"] >= 1)
    pc.app.kill()
    op = wait_state(server, oid)
    assert op["state"] == "done" and op["result"]["reason"] == "closed"
    assert evts(server, oid)[-1][1] == {"type": "done", **op["result"]}


def test_the_watch_streams_when_asked_and_refuses_bad_values(server, pc):  # noqa: F811
    from .test_studio_operations import frames
    code, raw = call(server, "POST", "/api/read/tree/watch", {"window": "Main", "seconds": 0.3, "interval": 0.05})
    got = frames(raw)
    assert code == 200 and got[0][1]["type"] == "tree" and got[-1][1]["type"] == "done"
    assert call(server, "POST", "/api/read/tree/watch", {"window": "Main", "interval": -1})[0] == 400
    code, out = call(server, "POST", "/api/read/tree/watch", {"window": "Nobody", "wait_window": 0})
    assert code == 200 and out["ok"] is False and "no window matches" in out["error"]


def test_a_reader_that_gets_the_watchs_done_finds_it_ended(monkeypatch):
    from uiagent.studio import operations as OPS
    from uiagent.studio import treewatch as TW

    from .test_studio_operations import SeenWhenAdded

    def gone(name, op, args, timeout=None):
        raise S.SessionError("ended")
    monkeypatch.setattr(TW.S, "ask", gone)
    monkeypatch.setattr(TW.S, "record", lambda name: {"ended": "its app was closed (pid 7)"})
    op = OPS.Operation("watch")
    op.events = SeenWhenAdded(op)
    result = TW.watch(op, "s1", None, 0.05, 1)
    assert op.events.running_at == [("done", False)] and op.state == "done" and op.result == result


def test_a_hung_attach_holds_up_reads_of_that_app_only(monkeypatch):
    from uiagent.studio import reads as RD
    hung, entered, opened = threading.Event(), threading.Event(), []

    def attach(name, args, background, idle, caller=None, timeout=None):
        if args.get("process") == "hung.exe":
            entered.set()
            hung.wait(10)                               # UI Automation waits on the hung app
        opened.append(args.get("process"))
        return {"content": []}
    monkeypatch.setattr(RD.S, "sessions", lambda: [])
    monkeypatch.setattr(RD.S, "attach", attach)
    first = threading.Thread(target=RD.session_for, args=({"process": "hung.exe"}, "tree"), daemon=True)
    first.start()
    assert entered.wait(5)
    other = threading.Thread(target=RD.session_for, args=({"process": "notepad.exe"}, "tree"), daemon=True)
    other.start()
    other.join(3)
    try:
        assert opened == ["notepad.exe"]
    finally:
        hung.set()
        first.join(5)
