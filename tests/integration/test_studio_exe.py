"""The two exes of one build (build-exe.ps1): `uiagent.exe` (console, every command) and `uiagent-studio.exe` (Studio as a
window program, no console). Black box: both exes are run as processes, nothing of uiagent is imported. `UIAGENT_EXE`: the
built uiagent.exe; the Studio exe is the file next to it. Studio's data is a temp folder, its port a free one; no window
opens (`studio --no-window`). The window itself was checked by hand (docs/release.md, "The two exes")."""
import json
import os
import socket
import struct
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXE = Path(os.environ["UIAGENT_EXE"]) if os.environ.get("UIAGENT_EXE") else None
STUDIO = EXE.with_name("uiagent-studio.exe") if EXE else None
pytestmark = pytest.mark.skipif(not (EXE and EXE.is_file() and STUDIO.is_file()),
                                reason="UIAGENT_EXE (with uiagent-studio.exe next to it) not set")
NPP_SCRIPT = ROOT / "workspace" / "apps" / "notepad-plus-plus" / "scripts" / "new-tab" / "script.json"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def env(tmp_path):
    """One data folder for both exes, and none of the variables that would point them elsewhere."""
    e = {k: v for k, v in os.environ.items() if not k.startswith("UIAGENT_")}
    for var, sub in (("UIAGENT_STUDIO_DIR", "studio"), ("UIAGENT_DOCS_ROOT", "docs"), ("UIAGENT_MODEL_DIR", "models"),
                     ("UIAGENT_MAP_DIR", "map")):
        (tmp_path / sub).mkdir()
        e[var] = str(tmp_path / sub)
    e.update(UIAGENT_LOG="off", UIAGENT_STUDIO_PORT=str(free_port()))
    yield e
    run(EXE, "engine", "stop", "--force", env=e, ok=None)


def run(exe, *args, env, ok=0, stdin=None):
    p = subprocess.run([str(exe), *args], env=env, input=stdin, capture_output=True, text=True, encoding="utf-8",
                       timeout=120)
    assert ok is None or p.returncode == ok, f"{exe.name} {args}: exit {p.returncode}\n{p.stdout}\n{p.stderr}"
    return p


def js(*args, env):
    return json.loads(run(EXE, *args, "--json", env=env).stdout)


def subsystem(exe: Path) -> int:
    """The PE header's Subsystem: 2 = a window program (no console), 3 = a console program."""
    data = exe.read_bytes()[:4096]
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    return struct.unpack_from("<H", data, pe + 24 + 68)[0]


def test_both_exes_are_one_build_and_say_which_one_they_are(env):
    console = run(EXE, "--version", env=env).stdout.strip()
    window = run(STUDIO, "--version", env=env).stdout.strip()
    head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()
    assert head and f"uiagent {head} " in console, (head, console)
    assert "(exe, built " in console and window == console.replace("(exe, built ", "(studio exe, built "), (console, window)


def test_the_studio_exe_has_no_console_and_uiagent_exe_has_one():
    assert subsystem(STUDIO) == 2 and subsystem(EXE) == 3


def test_studio_from_the_studio_exe_sees_what_uiagent_exe_made_and_serves_its_commands(env):
    app = js("app", "add", "Editor", "--exe", r"C:\npp\notepad++.exe", env=env)["app"]["id"]   # a command's engine
    sid = js("script", "save", app, str(NPP_SCRIPT), env=env)["script"]["id"]
    js("engine", "stop", "--force", env=env)
    studio = subprocess.Popen([str(STUDIO), "studio", "--no-window"], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        end = time.time() + 60
        while not (info := js("engine", "status", env=env)).get("running"):
            assert time.time() < end and studio.poll() is None, "the Studio exe's engine did not come up"
            time.sleep(0.5)
        assert "(studio exe" in info["version"] and info["started_by"] == "user", info
        assert [a["name"] for a in js("app", "list", env=env)["apps"]] == ["Editor"]
        assert sid in json.dumps(js("script", "list", app, env=env))
        js("app", "add", "Second", "--exe", r"C:\second\second.exe", env=env)   # uiagent.exe through the Studio exe's engine
        assert js("engine", "status", env=env)["pid"] == info["pid"]
        js("engine", "stop", "--force", env=env)
        assert studio.wait(30) == 0
    finally:
        if studio.poll() is None:
            studio.kill()
    js("app", "list", env=env)                                                    # a command's engine again: same data
    assert sorted(a["name"] for a in js("app", "list", env=env)["apps"]) == ["Editor", "Second"]


def test_the_studio_exe_serves_mcp_over_stdio(env):
    """Studio's chats start the MCP server as the exe that runs them (frozen.self_command): the window exe too."""
    hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}})
    out = run(STUDIO, "mcp", env=env, stdin=hello + "\n").stdout
    assert json.loads(out.splitlines()[0])["result"]["serverInfo"]["name"] == "uiagent", out
