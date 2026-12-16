"""`uiagent python ...` (an app's Python Scripts) against Studio's HTTP API (uiagent/commands/python.py)."""
import json
import time

import pytest

from .commandline import Cli
from .test_studio import dirs, server  # noqa: F401 - fixtures

CODE = """# uiagent-script: {"title": "Say hello", "group": "Tests", "params": {"who": "World", "loud": false, "times": 1}}
from uiagent import script
p = script.params({"who": "World", "loud": False, "times": 1})
with script.step("greet"):
    print("HELLO" if p["loud"] is True else "hello", p["who"], p["times"])
with script.step("fail on Nobody"):
    assert p["who"] != "Nobody", "nobody is there"
"""


@pytest.fixture
def cli(server, capsys):  # noqa: F811
    cli = Cli(server, capsys)
    assert cli("app", "add", "Fake", "--exe", r"C:\fake\fake.exe")[0] == 0
    return cli


@pytest.fixture
def source(tmp_path):
    f = tmp_path / "hello.py"
    f.write_text(CODE, encoding="utf-8")
    return f


def test_a_python_script_is_saved_listed_read_and_deleted(cli, source):
    assert "no Python Scripts" in cli("python", "list", "fake")[1]
    code, data = cli.json("python", "save", "fake", str(source))
    assert code == 0 and data["script"]["path"] == "tests/say_hello.py"
    code, out, _ = cli("python", "list", "fake")
    assert code == 0 and "tests/say_hello.py" in out and "Say hello" in out
    code, out, _ = cli("python", "show", "fake", "tests/say_hello.py")
    assert code == 0 and out.splitlines()[1:] == CODE.splitlines()[1:]          # can be redirected into a file
    assert cli.json("python", "show", "fake", "tests/say_hello.py")[1]["script"]["param_values"]["who"] == "World"
    assert cli("python", "delete", "fake", "tests/say_hello.py")[0] == 0
    assert cli.json("python", "list", "fake")[1]["scripts"] == []
    for command in ("show", "run", "params", "delete"):
        code, data = cli.json("python", command, "fake", "tests/say_hello.py")
        assert code == 1 and "tests/say_hello.py" in data["error"]


def test_saving_over_another_script_asks_and_its_own_path_replaces_it(cli, source):
    cli("python", "save", "fake", str(source))
    source.write_text(CODE + "# changed\n", encoding="utf-8")
    code, data = cli.json("python", "save", "fake", str(source))
    assert code == 2 and "tests/say_hello.py" in data["question"] and data["answer"] == "--path tests/say_hello.py"
    assert "# changed" not in cli("python", "show", "fake", "tests/say_hello.py")[1]
    assert cli("python", "save", "fake", str(source), "--path", "tests/say_hello.py")[0] == 0
    assert "# changed" in cli("python", "show", "fake", "tests/say_hello.py")[1]
    code, data = cli.json("python", "save", "fake", str(source), "--title", "Say bye", "--group", "Other")
    assert code == 0 and data["script"]["path"] == "other/say_bye.py"
    assert cli.json("python", "list", "fake")[1]["scripts"][0]["title"] == "Say bye"


def test_a_run_prints_steps_and_output_and_takes_overrides(cli, source, tmp_path):
    cli("python", "save", "fake", str(source))
    code, out, _ = cli("python", "run", "fake", "tests/say_hello.py", "--param", "who=Ana")
    assert code == 0 and "hello Ana 1" in out and "greet" in out and "PASSED" in out
    f = tmp_path / "v.json"
    f.write_text(json.dumps({"who": "Nobody"}))
    code, data = cli.json("python", "run", "fake", "tests/say_hello.py", "--params-file", str(f))
    assert code == 1 and [s["ok"] for s in data["steps"]] == [True, False]
    assert any("nobody is there" in x for x in data["output"])
    code, data = cli.json("python", "run", "fake", "tests/say_hello.py", "--param", "whom=x")
    assert code == 1 and "whom" in data["error"] and "steps" not in data


def test_the_parameter_file_is_shown_and_changed_and_runs_use_it(cli, source):
    cli("python", "save", "fake", str(source))
    assert "who = World" in cli("python", "params", "fake", "tests/say_hello.py")[1]
    code, data = cli.json("python", "params", "fake", "tests/say_hello.py", "--param", "who=Ana", "--param", "loud=true")
    assert code == 0 and data["values"] == {"who": "Ana", "loud": True, "times": 1}
    assert "HELLO Ana 1" in cli("python", "run", "fake", "tests/say_hello.py")[1]
    cli("python", "params", "fake", "tests/say_hello.py", "--param", "loud=false")          # what is left out stays
    assert "hello Ana 1" in cli("python", "run", "fake", "tests/say_hello.py")[1]
    code, data = cli.json("python", "params", "fake", "tests/say_hello.py", "--param", "whom=x")
    assert code == 1 and "whom" in data["error"]


def test_a_background_run_asks_first_when_the_app_is_open_on_the_users_desktop(cli, source, monkeypatch):
    from uiagent import background as B
    cli("python", "save", "fake", str(source))
    assert cli("python", "run", "fake", "tests/say_hello.py", "--background")[0] == 1       # this engine is not there
    monkeypatch.setattr(B, "here", B.name)
    monkeypatch.setattr(B, "started", list)
    monkeypatch.setattr("uiagent.studio.engine.ask", lambda url: {"url": url, "desktop": B.name()})
    open_one = {"desktop": "Default", "hwnd": 1, "pid": 5, "process": "fake.exe", "title": "Main", "visible": True}
    monkeypatch.setattr(B, "windows", lambda: [open_one])
    code, data = cli.json("python", "run", "fake", "tests/say_hello.py", "--background")
    assert code == 2 and data["answer"] == "--background --new-instance" and not data.get("output")
    code, out, _ = cli("python", "run", "fake", "tests/say_hello.py", "--background", "--new-instance")
    assert code == 0 and "hello World 1" in out


def test_a_run_ends_with_its_script_though_a_program_it_started_stays_open(cli, tmp_path):
    """A console program gets the Script's output pipe too, so the pipe stays open after the Script."""
    stop, f = tmp_path / "stop", tmp_path / "leave.py"
    f.write_text('# uiagent-script: {"title": "Leave", "group": "Tests"}\nimport subprocess, sys\n'
                 f"subprocess.Popen([sys.executable, '-c', \"import os, time\\nfor _ in range(300):\\n"
                 f" time.sleep(0.1)\\n if os.path.exists({stop.as_posix()!r}): break\"], stdout=sys.stdout)\n"
                 "print('left it open')\n", encoding="utf-8")
    cli("python", "save", "fake", str(f))
    start = time.monotonic()
    try:
        code, out, _ = cli("python", "run", "fake", "tests/leave.py")
        assert code == 0 and "left it open" in out and time.monotonic() - start < 15
    finally:
        stop.touch()


def test_on_the_users_desktop_a_run_never_goes_into_the_users_copy_unasked(cli, source, monkeypatch):
    """Ticket 18: the engine is on the user's desktop and the app is open there."""
    from uiagent import background as B
    cli("python", "save", "fake", str(source))
    monkeypatch.delenv("UIAGENT_DESKTOP", raising=False)
    monkeypatch.setattr(B, "here", lambda: "Default")
    open_one = {"desktop": "Default", "hwnd": 1, "pid": 5, "process": "fake.exe", "title": "Main", "visible": True}
    monkeypatch.setattr(B, "windows", lambda: [open_one])
    code, data = cli.json("python", "run", "fake", "tests/say_hello.py")
    assert code == 2 and data["answer"] == "--use-open" and not data.get("output")
    code, out, _ = cli("python", "run", "fake", "tests/say_hello.py", "--use-open")
    assert code == 0 and "hello World 1" in out
