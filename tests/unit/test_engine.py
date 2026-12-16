"""The engine (Studio's server) started, found and stopped by commands (uiagent/studio/engine.py,
uiagent/commands/engine.py). Real processes on a temp data folder and free ports, never the user's Studio."""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from uiagent import background as B
from uiagent.studio import engine as E

from .commandline import Cli
from .test_mcp import ROOT
from .test_studio import dirs  # noqa: F401 - fixture


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def cli(dirs, capsys, monkeypatch):  # noqa: F811
    """No Studio is running and no --url is given: the commands find or start the engine themselves."""
    monkeypatch.setenv("UIAGENT_STUDIO_PORT", str(free_port()))
    monkeypatch.delenv("UIAGENT_STUDIO_URL", raising=False)
    yield Cli(None, capsys)
    if E.running():
        Cli(None, capsys)("engine", "stop", "--force")
    assert E.running() is None


def open_page(url):
    """What an open Studio window does: it holds one event stream (app.js)."""
    r = urllib.request.urlopen(urllib.request.Request(url + "/api/engine", headers={"Accept": "text/event-stream"}),
                               timeout=20)
    r.readline()                                        # the server has counted it
    return r


def until(check, seconds=10):
    end = time.time() + seconds
    while not check():
        assert time.time() < end, "timed out"
        time.sleep(0.05)


def test_one_command_registers_an_app_and_a_second_lists_it_with_no_studio_running(cli):
    code, data = cli.json("engine", "status")
    assert code == 0 and data["running"] is False           # asking does not start it
    code, out, err = cli("app", "add", "Notepad++", "--exe", r"C:\npp\notepad++.exe")
    assert code == 0 and "started the Studio engine" in err and "engine stop" in err
    code, data = cli.json("engine", "status")
    assert data["running"] and data["windows"] == 0 and data["started_by"] == "command"
    pid = data["pid"]
    code, out, err = cli("app", "list")
    assert code == 0 and "Notepad++" in out and err == ""   # the running one is used
    assert cli.json("engine", "status")[1]["pid"] == pid

    code, out, _ = cli("engine", "stop")
    assert code == 0 and cli.json("engine", "status")[1]["running"] is False
    code, out, _ = cli("engine", "stop")
    assert code == 0 and "not running" in out


def test_stop_asks_while_a_studio_window_uses_the_engine(cli):
    code, data = cli.json("engine", "start")
    assert code == 0 and data["started"] is True
    assert cli.json("engine", "start")[1]["started"] is False     # already there
    page = open_page(data["url"])
    code, asked = cli.json("engine", "stop")
    assert code == 2 and asked["answer"] == "--force" and asked["windows"] == 1
    assert cli.json("engine", "status")[1]["running"] is True
    page.close()
    until(lambda: cli.json("engine", "status")[1]["windows"] == 0)
    assert cli("engine", "stop")[0] == 0


def test_stop_asks_for_an_engine_the_user_started(cli):
    p = subprocess.Popen([sys.executable, "-m", "uiagent", "studio", "--no-window"], cwd=ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until(E.running, 30)
        code, data = cli.json("engine", "stop")
        assert code == 2 and data["started_by"] == "user"
        assert cli("engine", "stop", "--force")[0] == 0
        assert p.wait(10) == 0
    finally:
        p.kill()


def test_a_second_studio_on_the_same_data_uses_the_running_engine(cli):
    url = cli.json("engine", "start")[1]["url"]
    r = subprocess.run([sys.executable, "-m", "uiagent", "studio", "--no-window"], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and url in r.stdout and "already running" in r.stdout
    r = subprocess.run([sys.executable, "-m", "uiagent", "studio", "--no-window", "--port", str(free_port())], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 1 and url in r.stdout             # the port asked for is not served


@pytest.fixture
def hidden(monkeypatch):
    """The desktop of background runs, for this test only."""
    monkeypatch.setenv("UIAGENT_DESKTOP", f"uiagent-unit-{os.getpid()}")
    yield
    shutil.rmtree(B._records(), ignore_errors=True)


def test_opening_studio_replaces_an_idle_engine_on_the_hidden_desktop(cli, hidden):
    """What it starts there would be invisible to the user whose window it is."""
    old = cli.json("engine", "start", "--background")[1]
    assert old["desktop"].startswith("uiagent-unit-")
    p = subprocess.Popen([sys.executable, "-m", "uiagent", "studio", "--no-window"], cwd=ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until(lambda: (E.running() or old)["pid"] != old["pid"], 30)
        info = E.running()
        assert info["desktop"] == B.here() and info["started_by"] == "user"
    finally:
        cli("engine", "stop", "--force")
        p.kill()


def test_opening_studio_says_the_way_out_when_the_hidden_engine_is_in_use(cli, hidden):
    old = cli.json("engine", "start", "--background")[1]
    page = open_page(old["url"])
    r = subprocess.run([sys.executable, "-m", "uiagent", "studio"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 1 and "hidden desktop" in r.stdout and "uiagent engine stop --force" in r.stdout
    assert "opened in" not in r.stdout and E.running()["pid"] == old["pid"]
    page.close()


def test_commands_started_together_share_one_engine(cli):
    found = []
    threads = [threading.Thread(target=lambda: found.append(E.ensure(say=lambda text: None)["pid"])) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(found) == 3 and len(set(found)) == 1
    assert cli("engine", "stop")[0] == 0
    time.sleep(3)                                       # the ones that came second must not take over now
    assert E.running() is None


def test_a_taken_port_does_not_stop_the_engine(cli, monkeypatch):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        monkeypatch.setenv("UIAGENT_STUDIO_PORT", str(other.getsockname()[1]))
        code, data = cli.json("engine", "start")
        assert code == 0 and not data["url"].endswith(f":{other.getsockname()[1]}")
        assert cli("app", "list")[0] == 0


def test_an_engine_of_another_data_folder_is_not_used(cli, dirs, monkeypatch):  # noqa: F811
    first = cli.json("engine", "start")[1]
    record = (dirs / "studio" / "engine.json").read_text()
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(dirs / "other"))
    (dirs / "other").mkdir()
    (dirs / "other" / "engine.json").write_text(record)      # a stale record whose port another engine now has
    assert cli.json("engine", "status")[1]["running"] is False
    second = cli.json("engine", "start")[1]
    assert second["pid"] != first["pid"] and second["url"] != first["url"]
    assert cli("engine", "stop")[0] == 0
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(dirs / "studio"))
    assert cli.json("engine", "status")[1]["pid"] == first["pid"]


def test_a_named_address_is_never_started(cli):
    code, data = cli.json("app", "list", "--url", "http://127.0.0.1:9")
    assert code == 1 and "not reachable" in data["error"]
    assert E.running() is None


def test_an_engine_that_cannot_start_says_why(cli, monkeypatch):
    monkeypatch.setenv("UIAGENT_STUDIO_PORT", "not-a-port")
    code, data = cli.json("app", "list")
    assert code == 1 and "engine.log" in data["error"] and "not-a-port" in data["error"]


def test_the_stop_route_asks_by_itself(cli):
    url = cli.json("engine", "start")[1]["url"]
    page = open_page(url)
    req = urllib.request.Request(url + "/api/engine/stop", data=b"{}", headers={"X-Studio": "1"}, method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 409 and json.loads(e.value.read())["windows"] == 1
    page.close()


# ---- the Studio exe's engine has no console: it ends when no Studio window has used it for a while (uiagent-studio.exe)

class _Engine:
    """What `end_when_unused` sees of a server: its open windows, its work, and shutdown."""
    def __init__(self):
        self.windows, self.work, self.ended = 0, [], threading.Event()

    def shutdown(self):
        self.ended.set()


def _watch(server, **kw):
    t = threading.Thread(target=E.end_when_unused, args=(server,), kwargs={"poll": 0.02, **kw}, daemon=True)
    t.start()
    return t


def test_the_studio_exe_engine_ends_after_its_last_window_closed():
    s = _Engine()
    _watch(s, grace=0.3, first=60)
    s.windows = 1
    time.sleep(0.5)
    assert not s.ended.is_set()                     # a window is open
    s.windows = 0
    assert not s.ended.wait(0.15)                   # a reload of the page reconnects within the grace time
    assert s.ended.wait(2)


def test_the_studio_exe_engine_waits_while_it_works_and_while_a_page_reconnects():
    s = _Engine()
    _watch(s, grace=0.3, first=60)
    s.windows = 1
    time.sleep(0.1)
    s.windows, s.work = 0, ["run new-tab"]
    assert not s.ended.wait(0.8)                    # busy with a run: it goes on
    s.work = []
    time.sleep(0.15)
    s.windows = 1                                   # reconnected in time
    assert not s.ended.wait(0.6)
    s.windows = 0
    assert s.ended.wait(2)


def test_the_studio_exe_engine_ends_when_no_window_ever_came():
    s = _Engine()
    _watch(s, grace=0.2, first=0.5)
    assert s.ended.wait(3)
