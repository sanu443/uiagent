"""Driving an app with one command per step: `uiagent call <tool>` and `uiagent session` (uiagent/sessions.py). The
session's process is a thread of this test with a fake Session in it, on a real pipe; "the app" is a real process, so
it can be closed. Only the last test starts a real session process;
real apps: tests/integration/test_call.py."""
import ctypes
import json
import re
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from uiagent import background as B
from uiagent import sessions as S
from uiagent.mcp_server import TOOLS, Server

from .commandline import Cli


class FakeSession:
    """One app per window title. A ref exists only once a snapshot of this very session gave it out."""

    def __init__(self, apps):
        self.apps, self.pid, self.policy, self.refs, self.calls = apps, None, "no-input", {}, []

    def windows(self, pattern=None):
        return [{"title": t, "pid": p.pid, "process": "app.exe"} for t, p in self.apps.items()]

    def attach(self, window=None, pid=None, process=None, timeout=0):
        for title, p in self.apps.items():
            if window == title or pid == p.pid:
                self.pid, self.title, self.refs = p.pid, title, {}
                return {"pid": p.pid, "process": "app.exe", "window": title}
        raise LookupError(f"no window matches window={window!r}")

    def launch(self, command, window=None, timeout=60):
        self.calls.append(("launch", command))
        return self.attach(window=window)

    def snapshot(self, root=None, **kw):
        self.calls.append(("snapshot", kw))
        self.refs["e1"] = f"OK of {self.title}"
        return f'[app] app\n  [e1] button "OK of {self.title}"'

    def act(self, action, target, value, **kw):
        from uiagent import actions as A
        A.check_cap(kw.get("policy") or self.policy)
        self.calls.append(("act", action, target, value, kw))
        if action == "close":
            next(p for p in self.apps.values() if p.pid == self.pid).kill()
            return {"ok": True, "changes": ["application closed"]}
        if target not in self.refs:
            raise LookupError(f"nothing matches {target!r}")
        return {"ok": True, "target": self.refs[target]}

    def expect(self, checks, timeout):
        return {"ok": checks[0]["target"] == "here", "results": ["looked"]}

    def screenshot(self, target=None):
        return b"\x89PNG fake"

    def batch(self, steps, stop_on_error=True):
        import os
        return {"ok": True, "steps": steps, "cwd": os.getcwd()}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """This PC: apps "One" and "Two" are running; sessions start in this process."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("UIAGENT_LOG", "off")
    monkeypatch.delenv("UIAGENT_MAX_POLICY", raising=False)
    monkeypatch.setattr(S, "TICK", 0.05)
    monkeypatch.setattr(B, "windows", lambda: [])
    monkeypatch.setattr(B, "kill", lambda pid: pytest.fail("a session did not end when asked"))    # it is this process
    apps = {t: subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) for t in ("One", "Two")}
    it = SimpleNamespace(apps=apps, hosts=[], desktops=[], threads=[])

    def detach(args, desktop=None, log=None, cwd=None, env=None):
        host = FakeSession(apps)
        it.hosts.append(host)
        it.desktops.append(desktop)
        a = args[2:]                                    # session serve NAME PIPE IDLE
        t = threading.Thread(target=S.serve, args=(a[0], a[1], float(a[2])), kwargs={"server": Server(host)}, daemon=True)
        t.start()
        it.threads.append(t)
        return SimpleNamespace(pid=0, poll=lambda: None if t.is_alive() else 0)
    monkeypatch.setattr(B, "detach", detach, raising=False)
    yield it
    for f in S.folder().glob("*.json"):
        S.detach(f.stem)
    for p in apps.values():
        p.kill()
    for t in it.threads:
        t.join(5)
        assert not t.is_alive()                         # no session stays behind


@pytest.fixture
def cli(pc, capsys):
    return Cli(None, capsys)


def until(check, seconds=5):
    end = time.time() + seconds
    while not check():
        assert time.time() < end, "timed out"
        time.sleep(0.02)


# ------------------------------------------------------------------ one command per step

def test_the_attachment_and_the_refs_last_between_commands(cli):
    code, out, err = cli("call", "ui_attach", "--window", "One")
    assert code == 0 and json.loads(out)["window"] == "One" and "session detach" in err
    code, out, err = cli("call", "ui_snapshot")
    assert code == 0 and '[e1] button "OK of One"' in out and err == ""
    code, data = cli.json("call", "ui_act", "--action", "click", "--target", "e1")
    assert code == 0 and data["ok"] and data["result"]["target"] == "OK of One"


def test_two_sessions_keep_their_own_app_and_refs(cli):
    cli("call", "ui_attach", "--window", "One")
    cli("call", "ui_attach", "--window", "Two", "--session", "second")
    cli("call", "ui_snapshot")
    assert cli("call", "ui_act", "--action", "click", "--target", "e1", "--session", "second")[0] == 1
    cli("call", "ui_snapshot", "--session", "second")
    for session, title in (("default", "One"), ("second", "Two")):
        _, data = cli.json("call", "ui_act", "--action", "click", "--target", "e1", "--session", session)
        assert data["result"]["target"] == f"OK of {title}"

    code, data = cli.json("session", "list")
    assert code == 0 and {(s["name"], s["window"]) for s in data["sessions"]} == {("default", "One"), ("second", "Two")}
    assert cli("session", "detach", "second")[0] == 0
    assert [s["name"] for s in cli.json("session", "list")[1]["sessions"]] == ["default"]
    assert cli("call", "ui_snapshot")[0] == 0               # the other one is still attached
    code, data = cli.json("call", "ui_snapshot", "--session", "second")
    assert code == 1 and "no session 'second'" in data["error"] and "ui_attach" in data["error"]


def test_detach_leaves_the_app_open_and_refuses_an_unknown_name(cli, pc):
    cli("call", "ui_attach", "--window", "One")
    assert cli("session", "detach")[0] == 0 and pc.apps["One"].poll() is None
    code, _, err = cli("session", "detach")
    assert code == 1 and "no session 'default'" in err


# ------------------------------------------------------------------ every tool, from the one list

def test_every_tool_is_a_command_with_the_arguments_of_its_schema():
    from uiagent.commands import parser
    commands = next(a for a in parser("call")._actions if a.choices).choices
    assert set(commands) == {name for name, _, _ in TOOLS}
    for name, _, schema in TOOLS:
        flags = {f for a in commands[name]._actions for f in a.option_strings}
        assert {"--" + p.replace("_", "-") for p in schema["properties"]} <= flags, name


def test_arguments_have_the_types_of_the_schema(cli, pc):
    cli("call", "ui_attach", "--pid", str(pc.apps["One"].pid))
    cli("call", "ui_snapshot", "--max-nodes", "7", "--interactive-only", "--no-include-offscreen")
    assert pc.hosts[0].calls[-1] == ("snapshot", {"max_nodes": 7, "interactive_only": True, "include_offscreen": False})
    _, data = cli.json("call", "ui_batch", "--steps", '[{"do": "click", "target": "e1"}]')
    assert data["result"]["steps"] == [{"do": "click", "target": "e1"}]


def test_arguments_as_one_json_object_from_a_file_or_stdin(cli, pc, tmp_path, monkeypatch):
    """PowerShell mangles quotes in arguments."""
    import io
    cli("call", "ui_attach", "--args", '{"window": "One"}')
    (tmp_path / "a.json").write_text('\ufeff{"steps": [{"do": "click", "target": "button \\"Ă\\""}]}', encoding="utf-8")
    _, data = cli.json("call", "ui_batch", "--args", f"@{tmp_path / 'a.json'}")
    assert data["result"]["steps"][0]["target"] == 'button "Ă"'
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"checks": [{"target": "here"}]}'))
    assert cli("call", "ui_verify", "--args", "-")[0] == 0


@pytest.mark.parametrize("args, said", [
    (["ui_act", "--target", "e1"], "--action"), (["ui_find", "--args", '{"selektor": "x"}'], "selektor"),
    (["ui_batch", "--steps", "[oops"], "JSON"), (["ui_find", "--args", "[1]"], "JSON object"),
    (["ui_act", "--action", "fly"], "fly")])
def test_wrong_arguments_exit_1_and_say_which(cli, args, said):
    cli("call", "ui_attach", "--window", "One")
    code, _, err = cli("call", *args)
    assert code == 1 and said in err


def test_a_check_that_does_not_hold_exits_1_with_its_result(cli):
    cli("call", "ui_attach", "--window", "One")
    code, out, _ = cli("call", "ui_verify", "--checks", '[{"target": "nowhere"}]')
    assert code == 1 and json.loads(out)["results"] == ["looked"]
    code, data = cli.json("call", "ui_verify", "--checks", '[{"target": "nowhere"}]')
    assert code == 1 and data["ok"] is False and data["result"]["results"] == ["looked"]


def test_a_screenshot_is_written_to_a_file(cli, tmp_path):
    cli("call", "ui_attach", "--window", "One")
    code, data = cli.json("call", "ui_screenshot", "--out", str(tmp_path / "x.png"))
    assert code == 0 and data["result"] == {"file": str(tmp_path / "x.png")}
    assert (tmp_path / "x.png").read_bytes() == b"\x89PNG fake"


def test_relative_paths_are_the_callers(cli, tmp_path, monkeypatch):
    cli("call", "ui_attach", "--window", "One")
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    assert cli.json("call", "ui_batch", "--steps", "[]")[1]["result"]["cwd"] == str(tmp_path / "work")


def test_windows_can_be_listed_before_there_is_a_session(cli, pc, monkeypatch):
    monkeypatch.setattr("uiagent.session.Session.windows", lambda self, f=None: [{"title": "Any", "filter": f}])
    code, data = cli.json("call", "ui_windows", "--filter", "x")
    assert code == 0 and data["result"] == [{"title": "Any", "filter": "x"}] and pc.hosts == []


# ------------------------------------------------------------------ the end of a session

def test_a_closed_app_is_a_clear_error(cli, pc):
    cli("call", "ui_attach", "--window", "One")
    pc.apps["One"].kill()
    pc.apps["One"].wait()
    code, data = cli.json("call", "ui_snapshot")
    assert code == 1 and f"pid {pc.apps['One'].pid}" in data["error"] and "closed" in data["error"] and "ui_attach" in data["error"]
    until(lambda: not pc.threads[0].is_alive())             # its session does not stay behind
    code, data = cli.json("call", "ui_snapshot")
    assert code == 1 and "closed" in data["error"]          # still says why
    [s] = cli.json("session", "list")[1]["sessions"]
    assert s["running"] is False and "closed" in s["ended"]
    assert cli("call", "ui_attach", "--window", "Two")[0] == 0      # the name can be used again


def test_the_session_ends_by_itself_when_its_app_closes_with_no_command(cli, pc):
    cli("call", "ui_attach", "--window", "One")
    pc.apps["One"].kill()
    until(lambda: not pc.threads[0].is_alive())


def test_closing_the_app_with_a_command_is_a_success(cli, pc):
    cli("call", "ui_attach", "--window", "One")
    code, out, _ = cli("call", "ui_act", "--action", "close")
    assert code == 0 and "application closed" in out


def test_an_unused_session_expires(cli, pc):
    cli("call", "ui_attach", "--window", "One", "--idle", "0.002")
    until(lambda: not pc.threads[0].is_alive())
    code, data = cli.json("call", "ui_snapshot")
    assert code == 1 and "no command for" in data["error"]


def test_a_session_whose_process_died_says_so(cli, pc, monkeypatch):
    cli("call", "ui_attach", "--window", "One")
    S.detach("default")
    (S.folder() / "default.json").write_text('{"name": "default", "pid": 4, "since": 1, "pipe": "gone"}', encoding="utf-8")
    code, data = cli.json("call", "ui_snapshot")
    assert code == 1 and "session 'default' ended" in data["error"]


def test_a_failed_attach_leaves_no_session(cli, pc):
    code, _, err = cli("call", "ui_attach", "--window", "None")
    assert code == 1 and "no window matches" in err
    until(lambda: not pc.threads[0].is_alive())
    assert cli.json("session", "list")[1]["sessions"] == []


def test_a_failed_attach_in_a_session_keeps_its_app(cli):
    cli("call", "ui_attach", "--window", "One")
    assert cli("call", "ui_attach", "--window", "None")[0] == 1
    assert "OK of One" in cli("call", "ui_snapshot")[1]


# ------------------------------------------------------------------ input policy

def test_the_policy_stays_no_input_and_the_pcs_cap_holds(cli, pc, monkeypatch):
    monkeypatch.setenv("UIAGENT_MAX_POLICY", "keyboard")
    cli("call", "ui_attach", "--window", "One")
    assert pc.hosts[0].policy == "no-input"
    code, _, err = cli("call", "ui_policy", "--policy", "mouse")
    assert code == 1 and "UIAGENT_MAX_POLICY" in err
    assert cli("call", "ui_policy", "--policy", "keyboard")[0] == 0


@pytest.mark.parametrize("given", [["--policy", "no-input"], ["--policy", "headless"], ["--args", '{"policy": "headless"}']])
def test_the_old_policy_name_is_taken_and_shown_as_no_input(cli, pc, given):
    cli("call", "ui_attach", "--window", "One")
    assert cli("call", "ui_policy", "--policy", "keyboard")[0] == 0
    code, out, _ = cli("call", "ui_policy", *given)
    assert code == 0 and "policy = no-input" in out and pc.hosts[0].policy == "no-input"


@pytest.mark.parametrize("cap, said", [("no-input", "UIAGENT_MAX_POLICY=no-input"), ("headless", "UIAGENT_MAX_POLICY=no-input"),
                                       ("nothing", "'nothing'")])
def test_a_cap_set_after_the_session_started_holds_too(cli, pc, monkeypatch, cap, said):
    cli("call", "ui_attach", "--window", "One")
    for own in ("", "mouse"):                           # the session's own cap: the lower of the two holds
        monkeypatch.setenv("UIAGENT_MAX_POLICY", own)
        monkeypatch.setattr(S, "_caller", lambda: {"cwd": ".", "cap": cap})
        code, _, err = cli("call", "ui_policy", "--policy", "keyboard")
        assert code == 1 and said in err


# ------------------------------------------------------------------ desktops

def test_the_session_is_on_the_users_desktop_or_the_hidden_one(cli, pc, monkeypatch):
    monkeypatch.setenv("UIAGENT_DESKTOP", "hidden-test")
    cli("call", "ui_attach", "--window", "One")
    cli("call", "ui_attach", "--window", "Two", "--session", "bg", "--background")
    assert pc.desktops == ["Default", "hidden-test"]


def test_background_is_refused_for_a_session_on_the_users_desktop(cli):
    cli("call", "ui_attach", "--window", "One")             # (the fake process is on this test's desktop)
    code, _, err = cli("call", "ui_snapshot", "--background")
    assert code == 1 and "--session" in err


def test_launching_an_app_that_is_open_elsewhere_is_a_question(cli, pc, monkeypatch):
    open_one = {"desktop": "Other", "hwnd": 1, "pid": 77, "process": "npp.exe", "title": "x", "visible": True, "enabled": True}
    monkeypatch.setattr(B, "name", B.here)                  # the fake process is "on the hidden desktop"
    monkeypatch.setattr(B, "track", lambda: None)
    monkeypatch.setattr(B, "windows", lambda: [open_one])
    launch = ("call", "ui_attach", "--launch", r'"C:\Program Files\npp.exe" -x', "--window", "One", "--background")
    code, data = cli.json(*launch)
    assert code == 2 and "pid 77" in data["question"] and data["answer"] == "--new-instance" and pc.hosts[0].calls == []
    assert cli(*launch, "--new-instance")[0] == 0


def test_a_registered_app_is_started_in_a_session_of_its_own(cli, pc, monkeypatch, tmp_path):
    """`ui_start` begins a session as `ui_attach` does, and asks the same question."""
    d = tmp_path / "apps" / "npp"
    d.mkdir(parents=True)
    (d / "app.json").write_text(json.dumps({"id": "npp", "window": "One", "exe": "npp.exe"}), encoding="utf-8")
    monkeypatch.setenv("UIAGENT_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(tmp_path / "studio"))
    code, data = cli.json("call", "ui_start", "--app", "npp", "--session", "s", "--no-explore")
    assert code == 0 and data["result"]["started"] is False
    assert cli("call", "ui_snapshot", "--session", "s")[0] == 0
    from uiagent import registered

    def asks(*_):
        raise B.AlreadyOpen("npp is already open on your desktop", "Ask the user.")
    monkeypatch.setattr(registered, "start", asks)
    code, data = cli.json("call", "ui_start", "--app", "npp", "--session", "s")
    assert code == 2 and data["answer"] == "--new-instance"


# ------------------------------------------------------------------ who may talk to it

def access_list(handle) -> str:
    """Windows' own text (SDDL) of who may open the object."""
    adv, sd, text = ctypes.WinDLL("advapi32"), ctypes.c_void_p(), ctypes.c_void_p()
    assert adv.GetSecurityInfo(ctypes.c_void_p(handle), 6, 4, None, None, None, None, ctypes.byref(sd)) == 0
    assert adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, ctypes.byref(text), None)
    return ctypes.wstring_at(text.value)


def test_the_pipe_is_for_this_user_only(cli):
    from multiprocessing.connection import Client
    cli("call", "ui_attach", "--window", "One")
    conn = Client(S.address(S.record("default")["pipe"]), family="AF_PIPE")
    try:
        [who] = re.fullmatch(r"D:P\(A;;FA;;;([^;()]+)\)", access_list(conn.fileno())).groups()     # one entry, full access
    finally:
        conn.close()
    me = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    sid = me.strip().split(",")[-1].strip('"')
    assert who == sid or who == "LA" and sid.endswith("-500")      # LA: SDDL's short name of that account


def test_the_pipe_refuses_network_clients(cli):
    """Through \\\\localhost the same user counts as a network client (a stdlib pipe lets that in)."""
    import _winapi as W
    cli("call", "ui_attach", "--window", "One")
    path = S.address(S.record("default")["pipe"]).replace("\\\\.\\", "\\\\localhost\\")
    with pytest.raises(OSError):
        W.CreateFile(path, W.GENERIC_READ | W.GENERIC_WRITE, 0, 0, W.OPEN_EXISTING, 0, 0)
    assert cli("call", "ui_snapshot")[0] == 0


def test_a_pipe_of_another_process_is_not_trusted(cli, monkeypatch):
    cli("call", "ui_attach", "--window", "One")
    with monkeypatch.context() as m:
        m.setattr(S, "_server_pid", lambda conn: 4)
        code, _, err = cli("call", "ui_snapshot")
    assert code == 1 and "another process" in err


def test_a_client_that_says_nothing_does_not_block_the_session(cli, monkeypatch):
    from multiprocessing.connection import Client
    cli("call", "ui_attach", "--window", "One")
    silent = Client(S.address(S.record("default")["pipe"]), family="AF_PIPE")
    try:
        assert cli("call", "ui_snapshot")[0] == 0
    finally:
        silent.close()


@pytest.mark.parametrize("name", ["../x", "a b", "", "a/b"])
def test_a_session_name_is_a_plain_word(cli, name):
    code, _, err = cli("call", "ui_attach", "--window", "One", "--session", name)
    assert code == 1 and "session name" in err


def test_a_real_session_process_starts_answers_and_leaves_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("UIAGENT_LOG", "off")
    began, real = [], B.detach
    monkeypatch.setattr(B, "detach", lambda *a, **kw: began.append(real(*a, **kw)) or began[-1])
    code, _, err = Cli(None, capsys)("call", "ui_attach", "--window", "^no such window$", "--timeout", "0")
    assert code == 1 and "no window matches" in err
    until(lambda: began[0].poll() is not None)
    assert began[0].poll() == 0 and S.sessions() == []
    assert list(S.folder().iterdir()) == []


@pytest.mark.parametrize("answers, want", [(True, {"isError": True}), (False, None)])
def test_an_answer_sent_just_after_the_record_went_is_not_lost(monkeypatch, answers, want):
    """A failed first attach removes the session's record, then answers: a look between the two is not "no session"."""
    from uiagent import sessions as S

    class Conn:
        polls = 0

        def send_bytes(self, data):
            pass

        def poll(self, seconds):
            self.polls += 1
            return answers and self.polls > 1

        def recv_bytes(self):
            return b'{"isError": true}'

        def close(self):
            pass
    monkeypatch.setattr(S.C, "Client", lambda *a, **k: Conn())
    monkeypatch.setattr(S, "_server_pid", lambda conn: 7)
    monkeypatch.setattr(S, "record", lambda name: None)
    monkeypatch.setattr(S, "sessions", lambda: [])
    rec = {"name": "s", "pid": 7, "pipe": "x"}
    if want is None:
        with pytest.raises(S.SessionError, match="no session 's'"):
            S._ask(rec, {"op": "call"})
    else:
        assert S._ask(rec, {"op": "call"}) == want
